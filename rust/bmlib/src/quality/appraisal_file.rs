// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

//! The appraisal file: one reviewer's RoB 2 appraisals and the machine runs they met.
//!
//! `docs/manual/appraisal_file.md` is the format. [`read_appraisal_file`] turns
//! bytes into an [`AppraisalFile`] or returns an [`AppraisalFileError`] holding
//! the first fault as `<path>: <reason>`; [`write_appraisal_file`] is its inverse
//! and runs the reader's checks on what it writes. Python's
//! `bmlib.quality.appraisal_file` is the same module, held to the same fixture
//! (`tests/fixtures/appraisal_file.json`), message for message.
//!
//! How the reader walks a file (the order decides which fault is reported):
//!
//! * Text that is not JSON is said first, wherever it is. Then a member name
//!   an object gives twice: the one whose second copy comes first in the text,
//!   at the object's path.
//! * After those two, at the top level `format`, then `format_version`, are
//!   read before any other member. Elsewhere an object's unknown fields come
//!   first (the one that sorts first by code point is named), then its fields
//!   in the format's table order, then its cross-field rules. List items go in
//!   order.
//! * A step's (kind, domain, outcome) combination is checked as soon as the
//!   three are read, because its `result` is read by kind.
//! * A repeat (uuid, paired run, domain and outcome, question, overall outcome,
//!   step, an outcome's `from_proposed`) is found when the later item has been
//!   read whole.
//! * An unpaired run's step outcomes are checked against its outcomes step's
//!   outcomes after the whole step list is read, steps in order.
//! * A run is held to the appraisals in the file (pairing both ways, the text,
//!   its step outcomes, then, as the appraisal's first paired run, the
//!   appraisal's `from_proposed`) after its uuid's repeat check.
//!
//! The manual's *Check order* (`docs/manual/appraisal_file.md`) lists the rest.

use std::cell::{Cell, RefCell};
use std::collections::{HashMap, HashSet};
use std::fmt;
use std::sync::LazyLock;

use chrono::NaiveDateTime;
use regex::Regex;
use serde::de::{DeserializeSeed, Deserializer, Error as _, MapAccess, SeqAccess, Visitor};
use serde::ser::{Error as _, SerializeStruct};
use serde::{Serialize, Serializer};
use serde_json::{Map, Value};

use super::evidence_ladder::{EffectScale, Level};
use super::rob2_algorithm::{
    allowed_answers, questions, Answer, Domain, Judgement, ROB2_ALGORITHM_VERSION,
};

/// The file's `format` member.
pub const FORMAT: &str = "bmlib.rob_appraisals";

/// The version this reader reads; a newer file is refused.
pub const FORMAT_VERSION: u64 = 1;

/// The largest file the reader looks at.
pub const MAX_APPRAISAL_FILE_BYTES: usize = 128 * 1024 * 1024;

/// The largest whole number (what a JSON number holds exactly in every language).
pub const MAX_WHOLE_NUMBER: u64 = (1 << 53) - 1;

/// The least a failure's `status` may be (the models' own range, #894).
pub const MIN_HTTP_STATUS: u64 = 100;

/// The most a failure's `status` may be.
pub const MAX_HTTP_STATUS: u64 = 599;

/// The least a quote's `similarity` may be.
pub const MIN_SIMILARITY: f64 = 0.0;

/// The most a quote's `similarity` may be.
pub const MAX_SIMILARITY: f64 = 1.0;

/// The first consent text version; `consent.version` below it is refused.
pub const MIN_CONSENT_VERSION: u64 = 1;

/// The longest `reviewer.name`, in code points (#984).
pub const MAX_REVIEWER_NAME_CHARS: usize = 80;

/// How many code points of a member name from the file a refusal shows (#984).
pub const MAX_SHOWN_NAME_CHARS: usize = 80;

/// The members of [`Lost`], merged into the object that has them.
const LOST_FIELDS: [&str; 4] = [
    "quotes",
    "quotes_not_found",
    "quotes_contradicted",
    "quotes_dropped",
];

/// The `strptime` pattern of a wire time (after the shape has matched).
const TIME_FORMAT: &str = "%Y-%m-%dT%H:%M:%SZ";

/// Compile a pattern that must match a whole text.
fn whole(pattern: &str) -> Regex {
    Regex::new(&format!("^(?:{pattern})$")).expect("a valid pattern")
}

/// A lower-case `8-4-4-4-12` hex UUID, whole.
static UUID: LazyLock<Regex> =
    LazyLock::new(|| whole("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"));
/// The shape of a wire time `YYYY-MM-DDTHH:MM:SSZ`, whole (the calendar is checked apart).
static TIME: LazyLock<Regex> =
    LazyLock::new(|| whole("[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"));
/// A lower-case hex SHA-256, whole.
static SHA256: LazyLock<Regex> = LazyLock::new(|| whole("[0-9a-f]{64}"));
/// A PMID (no leading zero), whole.
static PMID: LazyLock<Regex> = LazyLock::new(|| whole("[1-9][0-9]*"));
/// A preprint accession `PPR` and digits, whole.
static PPR: LazyLock<Regex> = LazyLock::new(|| whole("PPR[0-9]+"));
/// A DOI's prefix `10.NNNN/` at the start (the suffix is checked by hand).
static DOI_PREFIX: LazyLock<Regex> =
    LazyLock::new(|| Regex::new("^10\\.[0-9]{4,9}/").expect("a valid pattern"));
/// A PMC ID `PMC` and digits, whole.
static PMC_ID: LazyLock<Regex> = LazyLock::new(|| whole("PMC[0-9]+"));
/// A signalling-question id such as `1.1`, whole.
static QUESTION: LazyLock<Regex> = LazyLock::new(|| whole("[1-9]\\.[1-9][0-9]*"));

/// Why a file was refused; its `Display` is `<path>: <reason>`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppraisalFileError {
    path: String,
    reason: String,
    detail: Option<String>,
}

impl AppraisalFileError {
    /// Where the fault is (`file` for the file as a whole).
    pub fn path(&self) -> &str {
        &self.path
    }

    /// What is wrong there.
    pub fn reason(&self) -> &str {
        &self.reason
    }

    /// Where in the bytes, when known, kept out of the message: `byte <n>`
    /// (from 0) for `is not UTF-8`, `line <l>, column <c>` for `is not JSON`.
    /// Not promised equal to Python's for JSON (#830): serde_json counts a
    /// column in bytes and stops at its own point.
    pub fn detail(&self) -> Option<&str> {
        self.detail.as_deref()
    }
}

impl fmt::Display for AppraisalFileError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: {}", self.path, self.reason)
    }
}

impl std::error::Error for AppraisalFileError {}

/// What reading or checking a part of a file gives.
type Res<T> = Result<T, AppraisalFileError>;

/// The refusal for *path* (empty means the file as a whole).
fn fail<T>(path: &str, reason: &str) -> Res<T> {
    let path = if path.is_empty() { "file" } else { path };
    Err(AppraisalFileError {
        path: path.to_string(),
        reason: reason.to_string(),
        detail: None,
    })
}

/// The refusal of the file as a whole for *reason*, at *detail* in its bytes.
fn fail_file_at<T>(reason: &str, detail: String) -> Res<T> {
    Err(AppraisalFileError {
        path: "file".to_string(),
        reason: reason.to_string(),
        detail: Some(detail),
    })
}

/// A member name the file made up, as a refusal shows it (#984).
///
/// The inside of its JSON string, with the control characters and line breaks
/// JSON leaves as they are escaped too, so a name cannot forge a line in a log.
/// Past [`MAX_SHOWN_NAME_CHARS`] code points it is cut and ends in `…`.
fn shown(name: &str) -> String {
    let mut chars = name.chars();
    let head: String = chars.by_ref().take(MAX_SHOWN_NAME_CHARS).collect();
    // A `Value`'s `Display` is `serde_json::to_string`, which cannot fail on text.
    let json = Value::from(head).to_string();
    let mut out = String::with_capacity(json.len());
    for c in json[1..json.len() - 1].chars() {
        if c.is_control() || matches!(c, '\u{2028}' | '\u{2029}') {
            out.push_str(&format!("\\u{:04x}", u32::from(c)));
        } else {
            out.push(c);
        }
    }
    if chars.next().is_some() {
        out.push('…');
    }
    out
}

// --- enums read by their wire text ------------------------------------------

/// An enum with a fixed list of wire values, read by the file reader.
pub(crate) trait WireEnum: Copy + 'static {
    /// Every wire value with its variant, in the order the format lists them.
    const ALL: &'static [(&'static str, Self)];
}

/// The wire text of *e*, as the format writes it.
pub(super) fn wire_text<E: WireEnum + PartialEq>(e: E) -> &'static str {
    E::ALL.iter().find(|(_, v)| *v == e).map_or("", |(t, _)| t)
}

/// Define an enum of wire values: serialises as its text, reads by that text.
macro_rules! wire_enum {
    ($(#[$meta:meta])* $name:ident { $($(#[$vmeta:meta])* $var:ident = $text:literal),+ $(,)? }) => {
        $(#[$meta])*
        #[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize)]
        pub enum $name {
            $($(#[$vmeta])* #[serde(rename = $text)] $var),+
        }
        impl WireEnum for $name {
            const ALL: &'static [(&'static str, Self)] = &[$(($text, $name::$var)),+];
        }
    };
}

impl WireEnum for Answer {
    const ALL: &'static [(&'static str, Self)] = &[
        ("Y", Answer::Y),
        ("PY", Answer::Py),
        ("PN", Answer::Pn),
        ("N", Answer::N),
        ("NI", Answer::Ni),
    ];
}

impl WireEnum for Judgement {
    const ALL: &'static [(&'static str, Self)] = &[
        ("low", Judgement::Low),
        ("some_concerns", Judgement::SomeConcerns),
        ("high", Judgement::High),
    ];
}

impl WireEnum for Domain {
    const ALL: &'static [(&'static str, Self)] = &[
        ("D1", Domain::D1),
        ("D2", Domain::D2),
        ("D3", Domain::D3),
        ("D4", Domain::D4),
        ("D5", Domain::D5),
    ];
}

impl WireEnum for Level {
    const ALL: &'static [(&'static str, Self)] = &[
        ("high", Level::High),
        ("moderate", Level::Moderate),
        ("low", Level::Low),
        ("very_low", Level::VeryLow),
    ];
}

impl WireEnum for EffectScale {
    const ALL: &'static [(&'static str, Self)] = &[
        ("ratio", EffectScale::Ratio),
        ("difference", EffectScale::Difference),
    ];
}

wire_enum! {
    /// Whether an export sends what changed or everything.
    ExportKind {
        /// What changed since the last export.
        Incremental = "incremental",
        /// Everything.
        Full = "full",
    }
}

wire_enum! {
    /// A reviewer's declared expertise.
    Expertise {
        /// A student.
        Student = "student",
        /// A trainee.
        Trainee = "trainee",
        /// A specialist.
        Specialist = "specialist",
        /// A methodologist.
        Methodologist = "methodologist",
    }
}

wire_enum! {
    /// The first record, or one made after the machine's answer was shown.
    VersionKind {
        /// Made before the machine's answer was shown.
        FirstRecord = "first_record",
        /// Made after the reveal.
        AfterReveal = "after_reveal",
    }
}

wire_enum! {
    /// How the escalation question went.
    EscalationState {
        /// The question was not needed.
        NotNeeded = "not_needed",
        /// The question was asked.
        Asked = "asked",
        /// The question failed.
        Failed = "failed",
    }
}

wire_enum! {
    /// What a step of a machine run does.
    StepKind {
        /// The study design.
        Design = "design",
        /// The proposed outcomes.
        Outcomes = "outcomes",
        /// One RoB 2 domain.
        Domain = "domain",
        /// The escalation question.
        Escalation = "escalation",
    }
}

wire_enum! {
    /// Where a step stands.
    StepStatus {
        /// Not run yet.
        Pending = "pending",
        /// Run, with a result.
        Done = "done",
        /// Run and failed.
        Failed = "failed",
    }
}

wire_enum! {
    /// Whether a machine run went all the way.
    RunStatus {
        /// It has not finished: a step is left to run, or a second look failed.
        Incomplete = "incomplete",
        /// It ran to the end.
        Complete = "complete",
    }
}

wire_enum! {
    /// How far a run got, set as soon as it is known, whatever its `status`.
    RunKind {
        /// The paper's design is not covered.
        NotCovered = "not_covered",
        /// The paper has no primary outcome.
        NoPrimaryOutcome = "no_primary_outcome",
        /// The paper was assessed.
        Assessed = "assessed",
    }
}

// --- scalar readers: (value, path) -> value, or a refusal -------------------

/// A JSON string.
fn text(v: &Value, path: &str) -> Res<String> {
    match v {
        Value::String(s) => Ok(s.clone()),
        _ => fail(path, "is not text"),
    }
}

/// A non-empty JSON string.
fn text_plus(v: &Value, path: &str) -> Res<String> {
    let s = text(v, path)?;
    if s.is_empty() {
        return fail(path, "is empty");
    }
    Ok(s)
}

/// A non-empty JSON string of at most [`MAX_REVIEWER_NAME_CHARS`] code points.
fn reviewer_name(v: &Value, path: &str) -> Res<String> {
    let name = text_plus(v, path)?;
    if name.chars().count() > MAX_REVIEWER_NAME_CHARS {
        return fail(
            path,
            &format!("is longer than {MAX_REVIEWER_NAME_CHARS} characters"),
        );
    }
    Ok(name)
}

/// A whole number from 0 to 2^53-1 (a float, even `1.0`, is not one).
fn int(v: &Value, path: &str) -> Res<u64> {
    let Value::Number(n) = v else {
        return fail(path, "is not a whole number");
    };
    if let Some(u) = n.as_u64() {
        if u > MAX_WHOLE_NUMBER {
            return fail(path, "is out of range");
        }
        return Ok(u);
    }
    if n.is_i64() {
        return fail(path, "is negative");
    }
    fail(path, "is not a whole number")
}

/// A finite JSON number; an integer is held as a float.
fn num(v: &Value, path: &str) -> Res<f64> {
    match v.as_f64() {
        Some(x) if x.is_finite() => Ok(x),
        _ => fail(path, "is not a number"),
    }
}

/// A JSON true or false.
fn boolean(v: &Value, path: &str) -> Res<bool> {
    match v {
        Value::Bool(b) => Ok(*b),
        _ => fail(path, "is not true or false"),
    }
}

/// Text that must match *regex* whole, else the refusal *reason*.
fn matching(v: &Value, path: &str, regex: &Regex, reason: &str) -> Res<String> {
    let s = text(v, path)?;
    if !regex.is_match(&s) {
        return fail(path, reason);
    }
    Ok(s)
}

/// A lower-case `8-4-4-4-12` hex UUID.
fn uuid(v: &Value, path: &str) -> Res<String> {
    matching(v, path, &UUID, "is not a UUID")
}

/// A lower-case SHA-256.
fn sha256(v: &Value, path: &str) -> Res<String> {
    matching(v, path, &SHA256, "is not a lower-case SHA-256")
}

/// A PMID.
fn pmid(v: &Value, path: &str) -> Res<String> {
    matching(v, path, &PMID, "is not a PMID")
}

/// A preprint accession.
fn ppr(v: &Value, path: &str) -> Res<String> {
    matching(v, path, &PPR, "is not a preprint accession")
}

/// A PMC ID.
fn pmc_id(v: &Value, path: &str) -> Res<String> {
    matching(v, path, &PMC_ID, "is not a PMC ID")
}

/// A signalling-question id such as `1.1`.
fn question(v: &Value, path: &str) -> Res<String> {
    matching(v, path, &QUESTION, "is not a question id")
}

/// A UTC time `YYYY-MM-DDTHH:MM:SSZ` that exists on the calendar: year 0001 or
/// later and second 00 to 59 (chrono accepts year 0 and a leap second).
fn time(v: &Value, path: &str) -> Res<String> {
    let s = text(v, path)?;
    if !TIME.is_match(&s)
        || s.starts_with("0000")
        || s.ends_with(":60Z")
        || NaiveDateTime::parse_from_str(&s, TIME_FORMAT).is_err()
    {
        return fail(path, "is not a UTC time (YYYY-MM-DDTHH:MM:SSZ)");
    }
    Ok(s)
}

/// A DOI `10.NNNN/...` with no ASCII capital (A-Z); the suffix has no
/// whitespace or control character. Only ASCII case is checked: case mapping
/// elsewhere follows each runtime's Unicode tables, which differ between Python
/// and Rust versions.
fn doi(v: &Value, path: &str) -> Res<String> {
    let s = text(v, path)?;
    let suffix = DOI_PREFIX.find(&s).map_or("", |m| &s[m.end()..]);
    if suffix.is_empty()
        || s.bytes().any(|b| b.is_ascii_uppercase())
        || suffix.chars().any(|c| c.is_whitespace() || c.is_control())
    {
        return fail(path, "is not a lower-case DOI");
    }
    Ok(s)
}

/// One of an enum's wire values.
fn enum_of<E: WireEnum>(v: &Value, path: &str) -> Res<E> {
    if let Value::String(s) = v {
        if let Some((_, e)) = E::ALL.iter().find(|(t, _)| t == s) {
            return Ok(*e);
        }
    }
    let all: Vec<&str> = E::ALL.iter().map(|(t, _)| *t).collect();
    fail(path, &format!("is not one of {}", all.join(", ")))
}

/// A whole number that fits 32 bits, as the models hold a count of people.
fn count(v: &Value, path: &str) -> Res<u64> {
    let n = int(v, path)?;
    if n > u64::from(u32::MAX) {
        return fail(path, "is out of range");
    }
    Ok(n)
}

/// An HTTP status, 100 to 599.
fn http_status(v: &Value, path: &str) -> Res<u64> {
    let n = int(v, path)?;
    if !(MIN_HTTP_STATUS..=MAX_HTTP_STATUS).contains(&n) {
        return fail(path, "is not an HTTP status");
    }
    Ok(n)
}

/// A confidence level as a fraction above 0 and below 1 (0.95, never 95).
fn level(v: &Value, path: &str) -> Res<f64> {
    let x = num(v, path)?;
    if !(x > 0.0 && x < 1.0) {
        return fail(path, "is not above 0 and below 1");
    }
    Ok(x)
}

/// The parts of an outcome's result, confirmed or proposed.
struct ResultParts<'a> {
    measure: &'a Option<String>,
    scale: Option<EffectScale>,
    estimate: Option<f64>,
    ci_low: Option<f64>,
    ci_high: Option<f64>,
    ci_level: Option<f64>,
    n_analysed: Option<u64>,
}

/// Hold an outcome's result to what `ReportedResult::validate` accepts (#894).
///
/// A result is wholly absent, or has its measure, scale and estimate; then
/// both bounds or neither, a ratio above 0, and the estimate within its bounds.
fn check_result(o: &Obj<'_>, r: &ResultParts<'_>) -> Res<()> {
    let (Some(_), Some(scale), Some(estimate)) = (r.measure, r.scale, r.estimate) else {
        let given = r.measure.is_some()
            || r.scale.is_some()
            || r.estimate.is_some()
            || r.ci_low.is_some()
            || r.ci_high.is_some()
            || r.ci_level.is_some()
            || r.n_analysed.is_some();
        if given {
            return fail(
                &o.path,
                "has a result without its measure, scale or estimate",
            );
        }
        return Ok(());
    };
    if r.ci_low.is_some() && r.ci_high.is_none() {
        return fail(&o.at("ci_low"), "is given without ci_high");
    }
    if r.ci_high.is_some() && r.ci_low.is_none() {
        return fail(&o.at("ci_high"), "is given without ci_low");
    }
    if scale == EffectScale::Ratio {
        for (name, value) in [
            ("estimate", Some(estimate)),
            ("ci_low", r.ci_low),
            ("ci_high", r.ci_high),
        ] {
            if value.is_some_and(|x| x <= 0.0) {
                return fail(&o.at(name), "is not above 0 on the ratio scale");
            }
        }
    }
    if r.ci_low.is_some_and(|low| low > estimate) {
        return fail(&o.at("ci_low"), "is above estimate");
    }
    if r.ci_high.is_some_and(|high| high < estimate) {
        return fail(&o.at("ci_high"), "is below estimate");
    }
    Ok(())
}

/// A number from 0 to 1.
fn similarity(v: &Value, path: &str) -> Res<f64> {
    let x = num(v, path)?;
    if !(MIN_SIMILARITY..=MAX_SIMILARITY).contains(&x) {
        return fail(path, "is not between 0 and 1");
    }
    Ok(x)
}

/// A JSON object, carried as data (its members unchecked).
fn object(v: &Value, path: &str) -> Res<Map<String, Value>> {
    match v {
        Value::Object(m) => Ok(m.clone()),
        _ => fail(path, "is not an object"),
    }
}

// --- the object reader -------------------------------------------------------

/// One JSON object being read: its path and members.
struct Obj<'a> {
    map: &'a Map<String, Value>,
    path: String,
}

impl<'a> Obj<'a> {
    /// The object at *path*, with its members not yet checked for unknown ones.
    fn open(v: &'a Value, path: &str) -> Res<Self> {
        match v {
            Value::Object(map) => Ok(Obj {
                map,
                path: path.to_string(),
            }),
            _ => fail(path, "is not an object"),
        }
    }

    /// The object at *path*, refusing a member not in *names*.
    fn new(v: &'a Value, path: &str, names: &[&str]) -> Res<Self> {
        let o = Self::open(v, path)?;
        o.refuse_unknown(names)?;
        Ok(o)
    }

    /// As [`Obj::new`], for an object that also holds the [`Lost`] members.
    fn with_lost(v: &'a Value, path: &str, names: &[&str]) -> Res<Self> {
        Self::new(v, path, &[names, &LOST_FIELDS].concat())
    }

    /// Refuse the unknown member that sorts first by code point (UTF-8 byte order
    /// is code-point order), as [`shown`].
    fn refuse_unknown(&self, names: &[&str]) -> Res<()> {
        match self
            .map
            .keys()
            .filter(|k| !names.contains(&k.as_str()))
            .min()
        {
            Some(k) => fail(
                &self.path,
                &format!("has an unknown field \"{}\"", shown(k)),
            ),
            None => Ok(()),
        }
    }

    /// The path of member *name*.
    fn at(&self, name: &str) -> String {
        if self.path.is_empty() {
            name.to_string()
        } else {
            format!("{}.{name}", self.path)
        }
    }

    /// Member *name* as decoded; `is missing` when absent (`null` is present).
    fn raw(&self, name: &str) -> Res<&'a Value> {
        match self.map.get(name) {
            Some(v) => Ok(v),
            None => fail(&self.at(name), "is missing"),
        }
    }

    /// Member *name* through *read*.
    fn field<T>(&self, name: &str, read: impl Fn(&Value, &str) -> Res<T>) -> Res<T> {
        read(self.raw(name)?, &self.at(name))
    }

    /// Member *name* through *read*; `null` gives `None`.
    fn opt<T>(&self, name: &str, read: impl Fn(&Value, &str) -> Res<T>) -> Res<Option<T>> {
        match self.raw(name)? {
            Value::Null => Ok(None),
            v => read(v, &self.at(name)).map(Some),
        }
    }

    /// The items of list member *name* with their paths.
    fn items(&self, name: &str) -> Res<Vec<(&'a Value, String)>> {
        match self.raw(name)? {
            Value::Array(items) => Ok(items
                .iter()
                .enumerate()
                .map(|(i, item)| (item, format!("{}[{i}]", self.at(name))))
                .collect()),
            _ => fail(&self.at(name), "is not a list"),
        }
    }

    /// List member *name*, each item through *read*.
    fn list<T>(&self, name: &str, read: impl Fn(&Value, &str) -> Res<T>) -> Res<Vec<T>> {
        self.items(name)?
            .into_iter()
            .map(|(v, p)| read(v, &p))
            .collect()
    }
}

/// Remember *key* at *path*; refuse it when already seen (naming the first's path).
fn no_repeat<K: std::hash::Hash + Eq>(
    seen: &mut HashMap<K, String>,
    key: K,
    path: &str,
) -> Res<()> {
    if let Some(first) = seen.get(&key) {
        return fail(path, &format!("repeats {first}"));
    }
    seen.insert(key, path.to_string());
    Ok(())
}

thread_local! {
    /// Set while [`write_appraisal_file`] serializes: a `num` that is not finite is
    /// then written as text, which the reader refuses at the field's path (#830).
    static NAME_NOT_FINITE: Cell<bool> = const { Cell::new(false) };
}

/// Write a `num` field: finite, else the write fails (a NaN would become
/// `null`), or, inside [`write_appraisal_file`], it is written as text so that
/// the reader names the field.
fn ser_num<S: Serializer>(v: &f64, s: S) -> Result<S::Ok, S::Error> {
    if v.is_finite() {
        s.serialize_f64(*v)
    } else if NAME_NOT_FINITE.get() {
        s.serialize_str("not finite")
    } else {
        Err(S::Error::custom("a number that is not finite"))
    }
}

/// Write an optional `num` field (`None` as `null`).
fn ser_num_opt<S: Serializer>(v: &Option<f64>, s: S) -> Result<S::Ok, S::Error> {
    match v {
        Some(x) => ser_num(x, s),
        None => s.serialize_none(),
    }
}

// --- small parts ---------------------------------------------------------------

/// The app that wrote the file.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Producer {
    /// The app's name.
    pub app: String,
    /// The app's version.
    pub app_version: String,
    /// The bmlib version it used.
    pub bmlib_version: String,
}

impl Producer {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["app", "app_version", "bmlib_version"])?;
        Ok(Producer {
            app: o.field("app", text_plus)?,
            app_version: o.field("app_version", text_plus)?,
            bmlib_version: o.field("bmlib_version", text_plus)?,
        })
    }
}

/// The export: who and when.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ExportInfo {
    /// The export's UUID.
    pub uuid: String,
    /// Incremental or full.
    pub kind: ExportKind,
    /// When it was made (UTC time text).
    pub exported_at: String,
    /// The app that made it.
    pub producer: Producer,
}

impl ExportInfo {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["uuid", "kind", "exported_at", "producer"])?;
        Ok(ExportInfo {
            uuid: o.field("uuid", uuid)?,
            kind: o.field("kind", enum_of)?,
            exported_at: o.field("exported_at", time)?,
            producer: o.field("producer", Producer::from_json)?,
        })
    }
}

/// What the reviewer agreed to, and when.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Consent {
    /// The consent text's version, 1 or more.
    pub version: u64,
    /// When consent was given (UTC time text).
    pub given_at: String,
    /// Whether the reviewer's name may be in the file.
    pub name_included: bool,
}

impl Consent {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["version", "given_at", "name_included"])?;
        let version = o.field("version", int)?;
        if version < MIN_CONSENT_VERSION {
            return fail(&o.at("version"), "is not a known version");
        }
        Ok(Consent {
            version,
            given_at: o.field("given_at", time)?,
            name_included: o.field("name_included", boolean)?,
        })
    }
}

/// The reviewer; `name` is text exactly when `consent.name_included`.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Reviewer {
    /// The reviewer's UUID.
    pub uuid: String,
    /// The reviewer's name, when included.
    pub name: Option<String>,
    /// The declared expertise.
    pub expertise: Expertise,
    /// The consent.
    pub consent: Consent,
}

impl Reviewer {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["uuid", "name", "expertise", "consent"])?;
        let uuid = o.field("uuid", uuid)?;
        let name = o.opt("name", reviewer_name)?;
        let expertise = o.field("expertise", enum_of)?;
        let consent = o.field("consent", Consent::from_json)?;
        if name.is_some() != consent.name_included {
            return fail(
                &o.at("name"),
                "must be text exactly when consent.name_included is true",
            );
        }
        Ok(Reviewer {
            uuid,
            name,
            expertise,
            consent,
        })
    }
}

/// The canonical text a record is about, by converter version and SHA-256.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct TextRef {
    /// The converter's version.
    pub converter_version: String,
    /// The SHA-256 of `CanonicalText.text` as UTF-8.
    pub sha256: String,
}

impl TextRef {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["converter_version", "sha256"])?;
        Ok(TextRef {
            converter_version: o.field("converter_version", text_plus)?,
            sha256: o.field("sha256", sha256)?,
        })
    }
}

/// A paper by identifiers (any may be absent) and its text's SHA-256.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct PaperRef {
    /// The PubMed ID.
    pub pmid: Option<String>,
    /// The preprint accession.
    pub ppr: Option<String>,
    /// The DOI, lower case.
    pub doi: Option<String>,
    /// The PMC ID.
    pub pmc_id: Option<String>,
    /// The title.
    pub title: Option<String>,
    /// The canonical text.
    pub text: TextRef,
}

impl PaperRef {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["pmid", "ppr", "doi", "pmc_id", "title", "text"])?;
        Ok(PaperRef {
            pmid: o.opt("pmid", pmid)?,
            ppr: o.opt("ppr", ppr)?,
            doi: o.opt("doi", doi)?,
            pmc_id: o.opt("pmc_id", pmc_id)?,
            title: o.opt("title", text)?,
            text: o.field("text", TextRef::from_json)?,
        })
    }
}

/// One step of an evidence ladder.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct LadderStepRecord {
    /// Why the step was taken.
    pub reason: String,
    /// The judgement it rests on.
    pub judgement: Option<Judgement>,
    /// The number it looked at.
    pub n: Option<u64>,
    /// The threshold it compared with.
    pub threshold: Option<u64>,
    /// How many levels it moved.
    pub levels: u64,
}

impl LadderStepRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &["reason", "judgement", "n", "threshold", "levels"],
        )?;
        Ok(LadderStepRecord {
            reason: o.field("reason", text_plus)?,
            judgement: o.opt("judgement", enum_of)?,
            n: o.opt("n", int)?,
            threshold: o.opt("threshold", int)?,
            levels: o.field("levels", int)?,
        })
    }
}

/// An evidence ladder as stored.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct LadderRecord {
    /// The level it started at.
    pub start: Option<Level>,
    /// The level it ended at.
    pub level: Option<Level>,
    /// The weight of that level.
    #[serde(serialize_with = "ser_num_opt")]
    pub weight: Option<f64>,
    /// Why no ladder could be built.
    pub error: Option<String>,
    /// The steps taken.
    pub steps: Vec<LadderStepRecord>,
}

impl LadderRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["start", "level", "weight", "error", "steps"])?;
        Ok(LadderRecord {
            start: o.opt("start", enum_of)?,
            level: o.opt("level", enum_of)?,
            weight: o.opt("weight", num)?,
            error: o.opt("error", text_plus)?,
            steps: o.list("steps", LadderStepRecord::from_json)?,
        })
    }
}

// --- the reviewer's side -------------------------------------------------------

/// The span of the paper a reviewer marked (code points into the canonical text).
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Mark {
    /// First code point.
    pub start: u64,
    /// One past the last code point.
    pub end: u64,
    /// The marked text.
    pub text: String,
}

/// A mark's or quote's span: `end` after `start`, and `text` the span's length.
///
/// `text` is the paper's text at the span, so it is `end - start` code points.
fn check_span(o: &Obj, start: u64, end: u64, text: &str) -> Res<()> {
    if end <= start {
        return fail(&o.at("end"), "is not after start");
    }
    if text.chars().count() as u64 != end - start {
        return fail(&o.at("text"), "is not end - start code points long");
    }
    Ok(())
}

impl Mark {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["start", "end", "text"])?;
        let (start, end) = (o.field("start", int)?, o.field("end", int)?);
        let text = o.field("text", text_plus)?;
        check_span(&o, start, end, &text)?;
        Ok(Mark { start, end, text })
    }
}

/// Which sources beside the paper the reviewer used for an answer.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct SourcesUsed {
    /// The trial protocol.
    pub protocol: bool,
    /// A trial registry.
    pub registry: bool,
    /// Supplementary material.
    pub supplement: bool,
}

impl SourcesUsed {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["protocol", "registry", "supplement"])?;
        Ok(SourcesUsed {
            protocol: o.field("protocol", boolean)?,
            registry: o.field("registry", boolean)?,
            supplement: o.field("supplement", boolean)?,
        })
    }
}

/// The current RoB 2 rules: *q* is one of the domain's questions, *answer* is
/// allowed for it.
fn check_rules(o: &Obj, domain: Domain, q: &str, answer: Option<Answer>) -> Res<()> {
    if !questions(domain).contains(&q) {
        return fail(
            &o.at("question"),
            &format!("is not a question of {}", wire_text(domain)),
        );
    }
    if answer.is_some_and(|a| !allowed_answers(q).contains(&a)) {
        return fail(&o.at("answer"), &format!("is not allowed for {q}"));
    }
    Ok(())
}

/// A reviewer's answer to one signalling question.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ReaderAnswer {
    /// The question id, such as `1.1`.
    pub question: String,
    /// The answer, if given.
    pub answer: Option<Answer>,
    /// The span the reviewer marked.
    pub mark: Option<Mark>,
    /// The sources used.
    pub used: SourcesUsed,
}

impl ReaderAnswer {
    /// Read and check the wire form at *path*; *rules_known* adds the RoB 2 rules.
    fn from_json(v: &Value, path: &str, domain: Domain, rules_known: bool) -> Res<Self> {
        let o = Obj::new(v, path, &["question", "answer", "mark", "used"])?;
        let question = o.field("question", question)?;
        let answer = o.opt("answer", enum_of)?;
        let mark = o.opt("mark", Mark::from_json)?;
        let used = o.field("used", SourcesUsed::from_json)?;
        if rules_known {
            check_rules(&o, domain, &question, answer)?;
        }
        Ok(ReaderAnswer {
            question,
            answer,
            mark,
            used,
        })
    }
}

/// The reviewer's answers and judgement for one domain (and outcome, but D1).
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ReaderDomain {
    /// The domain.
    pub domain: Domain,
    /// The outcome index (null for D1).
    pub outcome: Option<u64>,
    /// The answers, no two to one question.
    pub answers: Vec<ReaderAnswer>,
    /// The judgement the rules derived.
    pub derived: Option<Judgement>,
    /// The judgement the reviewer chose instead.
    pub r#override: Option<Judgement>,
    /// The reviewer's note.
    pub note: Option<String>,
}

impl ReaderDomain {
    /// Read and check the wire form at *path* (*n_outcomes* of the appraisal).
    fn from_json(v: &Value, path: &str, n_outcomes: usize, rules_known: bool) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &[
                "domain", "outcome", "answers", "derived", "override", "note",
            ],
        )?;
        let domain: Domain = o.field("domain", enum_of)?;
        let outcome = o.opt("outcome", int)?;
        let mut seen = HashMap::new();
        let mut answers = Vec::new();
        for (item, p) in o.items("answers")? {
            let a = ReaderAnswer::from_json(item, &p, domain, rules_known)?;
            no_repeat(&mut seen, a.question.clone(), &format!("{p}.question"))?;
            answers.push(a);
        }
        let derived = o.opt("derived", enum_of)?;
        let r#override = o.opt("override", enum_of)?;
        let note = o.opt("note", text)?;
        if domain == Domain::D1 && outcome.is_some() {
            return fail(&o.at("outcome"), "must be null for D1");
        }
        if domain != Domain::D1 && outcome.is_none() {
            return fail(&o.at("outcome"), "must be an outcome index");
        }
        if outcome.is_some_and(|i| i >= n_outcomes as u64) {
            return fail(&o.at("outcome"), "is not an index into outcomes");
        }
        Ok(ReaderDomain {
            domain,
            outcome,
            answers,
            derived,
            r#override,
            note,
        })
    }
}

/// The reviewer's overall judgement and ladder for one outcome.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ReaderOverall {
    /// The outcome index.
    pub outcome: u64,
    /// Whether the reviewer escalated.
    pub escalate: Option<bool>,
    /// The judgement the rules derived.
    pub derived: Option<Judgement>,
    /// The judgement the reviewer chose instead.
    pub r#override: Option<Judgement>,
    /// The evidence ladder.
    pub ladder: Option<LadderRecord>,
}

impl ReaderOverall {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str, n_outcomes: usize) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &["outcome", "escalate", "derived", "override", "ladder"],
        )?;
        let outcome = o.field("outcome", int)?;
        let escalate = o.opt("escalate", boolean)?;
        let derived = o.opt("derived", enum_of)?;
        let r#override = o.opt("override", enum_of)?;
        let ladder = o.opt("ladder", LadderRecord::from_json)?;
        if outcome >= n_outcomes as u64 {
            return fail(&o.at("outcome"), "is not an index into outcomes");
        }
        Ok(ReaderOverall {
            outcome,
            escalate,
            derived,
            r#override,
            ladder,
        })
    }
}

/// One saved version of an appraisal.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct AppraisalVersion {
    /// Its position in the appraisal's versions.
    pub number: u64,
    /// First record, or after the reveal.
    pub kind: VersionKind,
    /// The RoB 2 algorithm version it was made under.
    pub algorithm_version: String,
    /// The ladder version.
    pub ladder_version: String,
    /// When it was created (UTC time text).
    pub created_at: String,
    /// When it was frozen.
    pub frozen_at: Option<String>,
    /// When it was closed.
    pub closed_at: Option<String>,
    /// The domains.
    pub domains: Vec<ReaderDomain>,
    /// The overall judgements.
    pub overalls: Vec<ReaderOverall>,
}

impl AppraisalVersion {
    /// Whether this version was made under the rules this bmlib knows.
    pub fn rules_known(&self) -> bool {
        self.algorithm_version == ROB2_ALGORITHM_VERSION
    }

    /// Read and check the wire form at *path*, the *index*-th of its appraisal.
    fn from_json(v: &Value, path: &str, index: usize, n_outcomes: usize) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &[
                "number",
                "kind",
                "algorithm_version",
                "ladder_version",
                "created_at",
                "frozen_at",
                "closed_at",
                "domains",
                "overalls",
            ],
        )?;
        let number = o.field("number", int)?;
        let kind: VersionKind = o.field("kind", enum_of)?;
        let algorithm_version = o.field("algorithm_version", text_plus)?;
        let ladder_version = o.field("ladder_version", text_plus)?;
        let created_at = o.field("created_at", time)?;
        let frozen_at = o.opt("frozen_at", time)?;
        let closed_at = o.opt("closed_at", time)?;
        let known = algorithm_version == ROB2_ALGORITHM_VERSION;
        let mut domains = Vec::new();
        let mut first = HashMap::new();
        for (item, p) in o.items("domains")? {
            let d = ReaderDomain::from_json(item, &p, n_outcomes, known)?;
            no_repeat(&mut first, (d.domain as u8, d.outcome), &p)?;
            domains.push(d);
        }
        let mut overalls = Vec::new();
        let mut first_overall = HashMap::new();
        for (item, p) in o.items("overalls")? {
            let ov = ReaderOverall::from_json(item, &p, n_outcomes)?;
            no_repeat(&mut first_overall, ov.outcome, &format!("{p}.outcome"))?;
            overalls.push(ov);
        }
        if number != index as u64 {
            return fail(&o.at("number"), &format!("is not {index}"));
        }
        let (expected, name) = if index == 0 {
            (VersionKind::FirstRecord, "first_record")
        } else {
            (VersionKind::AfterReveal, "after_reveal")
        };
        if kind != expected {
            return fail(&o.at("kind"), &format!("must be {name}"));
        }
        Ok(AppraisalVersion {
            number,
            kind,
            algorithm_version,
            ladder_version,
            created_at,
            frozen_at,
            closed_at,
            domains,
            overalls,
        })
    }
}

/// An outcome the reviewer confirmed for the appraisal.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct AppraisalOutcome {
    /// The outcome's name.
    pub name: String,
    /// When it was measured.
    pub timepoint: Option<String>,
    /// How it was measured.
    pub measure: Option<String>,
    /// Ratio or difference.
    pub scale: Option<EffectScale>,
    /// The effect estimate.
    #[serde(serialize_with = "ser_num_opt")]
    pub estimate: Option<f64>,
    /// The lower confidence limit.
    #[serde(serialize_with = "ser_num_opt")]
    pub ci_low: Option<f64>,
    /// The upper confidence limit.
    #[serde(serialize_with = "ser_num_opt")]
    pub ci_high: Option<f64>,
    /// The confidence level.
    #[serde(serialize_with = "ser_num_opt")]
    pub ci_level: Option<f64>,
    /// How many were analysed.
    pub n_analysed: Option<u64>,
    /// The index in the first paired run's outcome proposals (no two outcomes
    /// of an appraisal share one).
    pub from_proposed: Option<u64>,
}

impl AppraisalOutcome {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &[
                "name",
                "timepoint",
                "measure",
                "scale",
                "estimate",
                "ci_low",
                "ci_high",
                "ci_level",
                "n_analysed",
                "from_proposed",
            ],
        )?;
        let outcome = AppraisalOutcome {
            name: o.field("name", text_plus)?,
            timepoint: o.opt("timepoint", text)?,
            measure: o.opt("measure", text)?,
            scale: o.opt("scale", enum_of)?,
            estimate: o.opt("estimate", num)?,
            ci_low: o.opt("ci_low", num)?,
            ci_high: o.opt("ci_high", num)?,
            ci_level: o.opt("ci_level", level)?,
            n_analysed: o.opt("n_analysed", count)?,
            from_proposed: o.opt("from_proposed", int)?,
        };
        check_result(
            &o,
            &ResultParts {
                measure: &outcome.measure,
                scale: outcome.scale,
                estimate: outcome.estimate,
                ci_low: outcome.ci_low,
                ci_high: outcome.ci_high,
                ci_level: outcome.ci_level,
                n_analysed: outcome.n_analysed,
            },
        )?;
        Ok(outcome)
    }
}

/// One reviewer's appraisal of one paper, with its versions.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Appraisal {
    /// The appraisal's UUID.
    pub uuid: String,
    /// The paper.
    pub paper: PaperRef,
    /// Whether the machine's answer was hidden at the start.
    pub blind: bool,
    /// The reviewer's expertise when the appraisal started.
    pub expertise_at_start: Option<Expertise>,
    /// When it started.
    pub started_at: String,
    /// When the outcomes were confirmed.
    pub confirmed_at: Option<String>,
    /// When the machine's answer was revealed.
    pub revealed_at: Option<String>,
    /// When it was last saved.
    pub saved_at: Option<String>,
    /// When it was set aside.
    pub set_aside_at: Option<String>,
    /// The study design.
    pub design: Option<String>,
    /// The RCT layout.
    pub rct_layout: Option<String>,
    /// The confirmed outcomes.
    pub outcomes: Vec<AppraisalOutcome>,
    /// The machine runs it was paired with, oldest first, no repeats.
    pub paired_runs: Vec<String>,
    /// The paired run compared with.
    pub compared_run: Option<String>,
    /// The saved versions.
    pub versions: Vec<AppraisalVersion>,
}

impl Appraisal {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &[
                "uuid",
                "paper",
                "blind",
                "expertise_at_start",
                "started_at",
                "confirmed_at",
                "revealed_at",
                "saved_at",
                "set_aside_at",
                "design",
                "rct_layout",
                "outcomes",
                "paired_runs",
                "compared_run",
                "versions",
            ],
        )?;
        let uuid_ = o.field("uuid", uuid)?;
        let paper = o.field("paper", PaperRef::from_json)?;
        let blind = o.field("blind", boolean)?;
        let expertise_at_start = o.opt("expertise_at_start", enum_of)?;
        let started_at = o.field("started_at", time)?;
        let confirmed_at = o.opt("confirmed_at", time)?;
        let revealed_at = o.opt("revealed_at", time)?;
        let saved_at = o.opt("saved_at", time)?;
        let set_aside_at = o.opt("set_aside_at", time)?;
        let design = o.opt("design", text_plus)?;
        let rct_layout = o.opt("rct_layout", text_plus)?;
        let mut outcomes = Vec::new();
        let mut seen_from = HashMap::new();
        for (item, p) in o.items("outcomes")? {
            let oc = AppraisalOutcome::from_json(item, &p)?;
            if let Some(from) = oc.from_proposed {
                no_repeat(&mut seen_from, from, &format!("{p}.from_proposed"))?;
            }
            outcomes.push(oc);
        }
        let mut paired_runs = Vec::new();
        let mut seen = HashMap::new();
        for (item, p) in o.items("paired_runs")? {
            let run = uuid(item, &p)?;
            no_repeat(&mut seen, run.clone(), &p)?;
            paired_runs.push(run);
        }
        let compared_run = o.opt("compared_run", uuid)?;
        let mut versions = Vec::new();
        for (i, (item, p)) in o.items("versions")?.into_iter().enumerate() {
            versions.push(AppraisalVersion::from_json(item, &p, i, outcomes.len())?);
        }
        if compared_run
            .as_ref()
            .is_some_and(|c| !paired_runs.contains(c))
        {
            return fail(&o.at("compared_run"), "is not one of paired_runs");
        }
        Ok(Appraisal {
            uuid: uuid_,
            paper,
            blind,
            expertise_at_start,
            started_at,
            confirmed_at,
            revealed_at,
            saved_at,
            set_aside_at,
            design,
            rct_layout,
            outcomes,
            paired_runs,
            compared_run,
            versions,
        })
    }
}

// --- the machine's side ----------------------------------------------------------

/// A quote found in the paper: the paper's own span, never the model's copy.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct QuoteRecord {
    /// What the quote was for, such as `quote` or `second_look`: text, not a
    /// closed list, so a later prompt's new role never locks an older reader out.
    pub role: String,
    /// The paper's text at the span.
    pub text: String,
    /// First code point.
    pub start: u64,
    /// One past the last code point.
    pub end: u64,
    /// How closely the model's quote matched, 0 to 1.
    #[serde(serialize_with = "ser_num")]
    pub similarity: f64,
    /// Whether the match was exact.
    pub exact: bool,
}

impl QuoteRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &["role", "text", "start", "end", "similarity", "exact"],
        )?;
        let role = o.field("role", text_plus)?;
        let text = o.field("text", text_plus)?;
        let (start, end) = (o.field("start", int)?, o.field("end", int)?);
        let similarity = o.field("similarity", similarity)?;
        let exact = o.field("exact", boolean)?;
        check_span(&o, start, end, &text)?;
        Ok(QuoteRecord {
            role,
            text,
            start,
            end,
            similarity,
            exact,
        })
    }
}

/// A quote the paper contradicts.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ContradictedRecord {
    /// The model's quote.
    pub quote: String,
    /// What the paper says instead.
    pub contradiction: String,
}

impl ContradictedRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["quote", "contradiction"])?;
        Ok(ContradictedRecord {
            quote: o.field("quote", text_plus)?,
            contradiction: o.field("contradiction", text_plus)?,
        })
    }
}

/// What happened to the model's quotes; merged into the object that has them.
#[derive(Debug, Clone, PartialEq, Default, Serialize)]
pub struct Lost {
    /// The quotes located in the paper.
    pub quotes: Vec<QuoteRecord>,
    /// Quotes that could not be located.
    pub quotes_not_found: Vec<String>,
    /// Quotes the paper contradicts.
    pub quotes_contradicted: Vec<ContradictedRecord>,
    /// How many quotes were dropped.
    pub quotes_dropped: u64,
}

impl Lost {
    /// Read the Lost members of *o* (which has already refused unknown members).
    fn read(o: &Obj) -> Res<Self> {
        Ok(Lost {
            quotes: o.list("quotes", QuoteRecord::from_json)?,
            quotes_not_found: o.list("quotes_not_found", text_plus)?,
            quotes_contradicted: o.list("quotes_contradicted", ContradictedRecord::from_json)?,
            quotes_dropped: o.field("quotes_dropped", int)?,
        })
    }
}

/// The result of a design step.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct DesignResult {
    /// The study design.
    pub design: String,
    /// The RCT layout.
    pub rct_layout: Option<String>,
    /// The model's reasoning.
    pub reasoning: String,
    /// What happened to its quotes.
    #[serde(flatten)]
    pub lost: Lost,
}

impl DesignResult {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::with_lost(v, path, &["design", "rct_layout", "reasoning"])?;
        Ok(DesignResult {
            design: o.field("design", text_plus)?,
            rct_layout: o.opt("rct_layout", text_plus)?,
            reasoning: o.field("reasoning", text)?,
            lost: Lost::read(&o)?,
        })
    }
}

/// An outcome the machine proposed.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct OutcomeRecord {
    /// The outcome's name.
    pub name: String,
    /// When it was measured.
    pub timepoint: Option<String>,
    /// How it was measured.
    pub measure: Option<String>,
    /// Ratio or difference.
    pub scale: Option<EffectScale>,
    /// The effect estimate.
    #[serde(serialize_with = "ser_num_opt")]
    pub estimate: Option<f64>,
    /// The lower confidence limit.
    #[serde(serialize_with = "ser_num_opt")]
    pub ci_low: Option<f64>,
    /// The upper confidence limit.
    #[serde(serialize_with = "ser_num_opt")]
    pub ci_high: Option<f64>,
    /// The confidence level.
    #[serde(serialize_with = "ser_num_opt")]
    pub ci_level: Option<f64>,
    /// How many were analysed.
    pub n_analysed: Option<u64>,
    /// Why the result could not be read.
    pub result_error: Option<String>,
    /// What happened to its quotes.
    #[serde(flatten)]
    pub lost: Lost,
}

impl OutcomeRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::with_lost(
            v,
            path,
            &[
                "name",
                "timepoint",
                "measure",
                "scale",
                "estimate",
                "ci_low",
                "ci_high",
                "ci_level",
                "n_analysed",
                "result_error",
            ],
        )?;
        let outcome = OutcomeRecord {
            name: o.field("name", text_plus)?,
            timepoint: o.opt("timepoint", text)?,
            measure: o.opt("measure", text)?,
            scale: o.opt("scale", enum_of)?,
            estimate: o.opt("estimate", num)?,
            ci_low: o.opt("ci_low", num)?,
            ci_high: o.opt("ci_high", num)?,
            ci_level: o.opt("ci_level", level)?,
            n_analysed: o.opt("n_analysed", count)?,
            result_error: o.opt("result_error", text_plus)?,
            lost: Lost::read(&o)?,
        };
        check_result(
            &o,
            &ResultParts {
                measure: &outcome.measure,
                scale: outcome.scale,
                estimate: outcome.estimate,
                ci_low: outcome.ci_low,
                ci_high: outcome.ci_high,
                ci_level: outcome.ci_level,
                n_analysed: outcome.n_analysed,
            },
        )?;
        if outcome.result_error.is_some() && outcome.estimate.is_some() {
            return fail(&o.at("result_error"), "is given with a result");
        }
        Ok(outcome)
    }
}

/// The result of an outcomes step.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct OutcomesResult {
    /// The proposed outcomes.
    pub outcomes: Vec<OutcomeRecord>,
}

impl OutcomesResult {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["outcomes"])?;
        Ok(OutcomesResult {
            outcomes: o.list("outcomes", OutcomeRecord::from_json)?,
        })
    }
}

/// The machine's answer to one signalling question (never `null`).
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MachineAnswerRecord {
    /// The question id.
    pub question: String,
    /// The answer.
    pub answer: Answer,
    /// The model's reasoning.
    pub reasoning: String,
    /// What happened to its quotes.
    #[serde(flatten)]
    pub lost: Lost,
}

impl MachineAnswerRecord {
    /// Read and check the wire form at *path*; *rules_known* adds the RoB 2 rules.
    fn from_json(v: &Value, path: &str, domain: Domain, rules_known: bool) -> Res<Self> {
        let o = Obj::with_lost(v, path, &["question", "answer", "reasoning"])?;
        let question = o.field("question", question)?;
        let answer: Answer = o.field("answer", enum_of)?;
        let reasoning = o.field("reasoning", text)?;
        let lost = Lost::read(&o)?;
        if rules_known {
            check_rules(&o, domain, &question, Some(answer))?;
        }
        Ok(MachineAnswerRecord {
            question,
            answer,
            reasoning,
            lost,
        })
    }
}

/// A fact the machine collected for domain 5.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct FactRecord {
    /// The fact.
    pub fact: String,
    /// Whether the paper claims it.
    pub claimed: bool,
    /// The verdict on it.
    pub verdict: String,
    /// What happened to its quotes.
    #[serde(flatten)]
    pub lost: Lost,
}

impl FactRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::with_lost(v, path, &["fact", "claimed", "verdict"])?;
        Ok(FactRecord {
            fact: o.field("fact", text_plus)?,
            claimed: o.field("claimed", boolean)?,
            verdict: o.field("verdict", text_plus)?,
            lost: Lost::read(&o)?,
        })
    }
}

/// Whether a second look at a measurement was asked, and how it ended.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct SecondLook {
    /// Whether it was asked.
    pub asked: bool,
    /// Whether a failure may be retried.
    pub retryable: bool,
    /// The error, if it failed.
    pub error: Option<String>,
    /// The HTTP status, if any.
    pub status: Option<u64>,
}

impl SecondLook {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["asked", "retryable", "error", "status"])?;
        let look = SecondLook {
            asked: o.field("asked", boolean)?,
            retryable: o.field("retryable", boolean)?,
            error: o.opt("error", text_plus)?,
            status: o.opt("status", http_status)?,
        };
        if look.error.is_none() && (look.retryable || look.status.is_some()) {
            return fail(path, "is retryable or has a status without an error");
        }
        Ok(look)
    }
}

/// A measurement the machine looked at for domain 5.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MeasurementRecord {
    /// The measurement's label.
    pub label: String,
    /// The second look.
    pub second_look: SecondLook,
    /// What happened to its quotes.
    #[serde(flatten)]
    pub lost: Lost,
}

impl MeasurementRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::with_lost(v, path, &["label", "second_look"])?;
        Ok(MeasurementRecord {
            label: o.field("label", text_plus)?,
            second_look: o.field("second_look", SecondLook::from_json)?,
            lost: Lost::read(&o)?,
        })
    }
}

/// Whether the analysis differs from the plan.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct AnalysisRecord {
    /// Whether it differs.
    pub differs: bool,
    /// What happened to its quotes.
    #[serde(flatten)]
    pub lost: Lost,
}

impl AnalysisRecord {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::with_lost(v, path, &["differs"])?;
        Ok(AnalysisRecord {
            differs: o.field("differs", boolean)?,
            lost: Lost::read(&o)?,
        })
    }
}

/// What the machine looked at for domain 5.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct D5Record {
    /// The facts.
    pub facts: Vec<FactRecord>,
    /// The measurements.
    pub measurements: Vec<MeasurementRecord>,
    /// The analysis check.
    pub analysis: Option<AnalysisRecord>,
}

impl D5Record {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["facts", "measurements", "analysis"])?;
        Ok(D5Record {
            facts: o.list("facts", FactRecord::from_json)?,
            measurements: o.list("measurements", MeasurementRecord::from_json)?,
            analysis: o.opt("analysis", AnalysisRecord::from_json)?,
        })
    }
}

/// The result of a domain step.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct DomainRecord {
    /// The domain's judgement.
    pub judgement: Judgement,
    /// Questions the machine ignored.
    pub ignored: Vec<String>,
    /// The outcome the facts were about.
    pub facts_outcome: Option<String>,
    /// The answers.
    pub answers: Vec<MachineAnswerRecord>,
    /// Domain 5's extra record (only on D5).
    pub d5: Option<D5Record>,
}

impl DomainRecord {
    /// Read and check the wire form at *path*, the result of a *domain* step.
    fn from_json(v: &Value, path: &str, domain: Domain, rules_known: bool) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &["judgement", "ignored", "facts_outcome", "answers", "d5"],
        )?;
        let judgement = o.field("judgement", enum_of)?;
        let ignored = o.list("ignored", question)?;
        let facts_outcome = o.opt("facts_outcome", text_plus)?;
        let mut answers = Vec::new();
        let mut seen = HashMap::new();
        for (item, p) in o.items("answers")? {
            let a = MachineAnswerRecord::from_json(item, &p, domain, rules_known)?;
            no_repeat(&mut seen, a.question.clone(), &format!("{p}.question"))?;
            answers.push(a);
        }
        if !o.raw("d5")?.is_null() && domain != Domain::D5 {
            return fail(&o.at("d5"), "is only for D5");
        }
        let d5 = o.opt("d5", D5Record::from_json)?;
        Ok(DomainRecord {
            judgement,
            ignored,
            facts_outcome,
            answers,
            d5,
        })
    }
}

/// The result of an escalation step.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct EscalationResult {
    /// How the escalation question went.
    pub escalation: EscalationState,
    /// Whether to escalate.
    pub escalate: Option<bool>,
    /// The model's reasoning.
    pub reasoning: Option<String>,
    /// The overall judgement.
    pub overall: Option<Judgement>,
    /// The evidence ladder.
    pub ladder: Option<LadderRecord>,
}

impl EscalationResult {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &["escalation", "escalate", "reasoning", "overall", "ladder"],
        )?;
        Ok(EscalationResult {
            escalation: o.field("escalation", enum_of)?,
            escalate: o.opt("escalate", boolean)?,
            reasoning: o.opt("reasoning", text)?,
            overall: o.opt("overall", enum_of)?,
            ladder: o.opt("ladder", LadderRecord::from_json)?,
        })
    }
}

/// A step's result; which one follows the step's `kind`.
#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(untagged)]
pub enum StepResult {
    /// A design step's result.
    Design(DesignResult),
    /// An outcomes step's result.
    Outcomes(OutcomesResult),
    /// A domain step's result.
    Domain(DomainRecord),
    /// An escalation step's result.
    Escalation(EscalationResult),
}

/// Why a step failed.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct StepFailure {
    /// The failure message.
    pub message: String,
    /// Whether it may be retried.
    pub retryable: bool,
    /// The HTTP status, if any.
    pub status: Option<u64>,
}

impl StepFailure {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(v, path, &["message", "retryable", "status"])?;
        Ok(StepFailure {
            message: o.field("message", text_plus)?,
            retryable: o.field("retryable", boolean)?,
            status: o.opt("status", http_status)?,
        })
    }
}

/// Whether (kind, domain, outcome) is one of the combinations a step may have.
fn valid_step(kind: StepKind, domain: Option<Domain>, outcome: Option<u64>) -> bool {
    match kind {
        StepKind::Design | StepKind::Outcomes => domain.is_none() && outcome.is_none(),
        StepKind::Domain => match domain {
            Some(Domain::D1) => outcome.is_none(),
            Some(_) => outcome.is_some(),
            None => false,
        },
        StepKind::Escalation => domain.is_none() && outcome.is_some(),
    }
}

/// One step of a machine run.
///
/// `outcome` indexes the confirmed `outcomes` of the appraisal the run is
/// paired with, or, for an unpaired run, its own outcomes step's `outcomes`.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct RunStep {
    /// What the step does.
    pub kind: StepKind,
    /// The domain (domain steps only).
    pub domain: Option<Domain>,
    /// The outcome index (domain steps but D1, and escalation).
    pub outcome: Option<u64>,
    /// Where the step stands.
    pub status: StepStatus,
    /// Whether the text was condensed to fit the model.
    pub condensed: Option<bool>,
    /// Why it failed.
    pub failure: Option<StepFailure>,
    /// Its result, present exactly when done.
    pub result: Option<StepResult>,
}

impl RunStep {
    /// Read and check the wire form at *path* (*rules_known* of its run).
    fn from_json(v: &Value, path: &str, rules_known: bool) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &[
                "kind",
                "domain",
                "outcome",
                "status",
                "condensed",
                "failure",
                "result",
            ],
        )?;
        let kind: StepKind = o.field("kind", enum_of)?;
        let domain: Option<Domain> = o.opt("domain", enum_of)?;
        let outcome = o.opt("outcome", int)?;
        if !valid_step(kind, domain, outcome) {
            return fail(path, "is not a valid step (kind, domain, outcome)");
        }
        let status: StepStatus = o.field("status", enum_of)?;
        let condensed = o.opt("condensed", boolean)?;
        let failure = o.opt("failure", StepFailure::from_json)?;
        let raw = o.raw("result")?;
        if status == StepStatus::Failed && failure.is_none() {
            return fail(&o.at("failure"), "is missing on a failed step");
        }
        if failure.is_some() && status == StepStatus::Done {
            return fail(&o.at("failure"), "is only for a pending or failed step");
        }
        if (status == StepStatus::Done) == raw.is_null() {
            return fail(
                &o.at("result"),
                "must be present exactly when status is done",
            );
        }
        let p = o.at("result");
        let result = if raw.is_null() {
            None
        } else {
            Some(match kind {
                StepKind::Design => StepResult::Design(DesignResult::from_json(raw, &p)?),
                StepKind::Outcomes => StepResult::Outcomes(OutcomesResult::from_json(raw, &p)?),
                StepKind::Domain => StepResult::Domain(DomainRecord::from_json(
                    raw,
                    &p,
                    domain.expect("a domain step has a domain"),
                    rules_known,
                )?),
                StepKind::Escalation => {
                    StepResult::Escalation(EscalationResult::from_json(raw, &p)?)
                }
            })
        };
        Ok(RunStep {
            kind,
            domain,
            outcome,
            status,
            condensed,
            failure,
            result,
        })
    }
}

/// The prompt, algorithm and ladder versions a run used; settings are carried as data.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct RunVersions {
    /// The design prompt's version.
    pub design_prompt: u64,
    /// The outcome prompt's version.
    pub outcome_prompt: u64,
    /// The RoB 2 prompt's version.
    pub rob2_prompt: u64,
    /// The RoB 2 algorithm version.
    pub algorithm: String,
    /// The ladder version.
    pub ladder: String,
    /// The ladder settings, members unchecked.
    pub ladder_settings: Map<String, Value>,
}

impl RunVersions {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &[
                "design_prompt",
                "outcome_prompt",
                "rob2_prompt",
                "algorithm",
                "ladder",
                "ladder_settings",
            ],
        )?;
        Ok(RunVersions {
            design_prompt: o.field("design_prompt", int)?,
            outcome_prompt: o.field("outcome_prompt", int)?,
            rob2_prompt: o.field("rob2_prompt", int)?,
            algorithm: o.field("algorithm", text_plus)?,
            ladder: o.field("ladder", text_plus)?,
            ladder_settings: o.field("ladder_settings", object)?,
        })
    }
}

/// An unpaired run's step outcomes index its own done outcomes step's outcomes.
///
/// A paired run's steps index the appraisal's confirmed outcomes instead
/// (`check_pairing`, when the appraisal is in the file). An unpaired run is
/// checked only once its outcomes step is done: before that it has no outcomes
/// to index. *items* are the steps' wire items with their paths.
fn check_own_outcomes(steps: &[RunStep], items: &[(&Value, String)]) -> Res<()> {
    let Some(proposed) = steps.iter().find_map(|s| match &s.result {
        Some(StepResult::Outcomes(r)) => Some(r.outcomes.len() as u64),
        _ => None,
    }) else {
        return Ok(());
    };
    for (s, (_, path)) in steps.iter().zip(items) {
        if s.outcome.is_some_and(|i| i >= proposed) {
            return fail(&format!("{path}.outcome"), "is not an index into outcomes");
        }
    }
    Ok(())
}

/// A run against the appraisals in the file (read after its uuid's repeat check).
///
/// A run's `appraisal`, when in the file, must list the run in its `paired_runs`
/// and be on the same text, and the run's step outcomes index its confirmed
/// `outcomes`; every appraisal in the file that lists the run must be the one the
/// run names. When the run is that appraisal's first paired run and its outcomes
/// step is done, each confirmed outcome's `from_proposed` indexes the step's
/// `outcomes` (#838). A record not in the file is not checked.
///
/// *named* is each appraisal's index by uuid (the uuids are unique by then), and
/// *listing* the indexes, in file order, of the appraisals whose `paired_runs`
/// names a run: looked up, not scanned, so a file is not read in time quadratic
/// in its records (#907).
fn check_pairing(
    run: &MachineRun,
    path: &str,
    appraisals: &[Appraisal],
    named: &HashMap<&str, usize>,
    listing: &HashMap<&str, Vec<usize>>,
) -> Res<()> {
    let at = format!("{path}.appraisal");
    let k = run.appraisal.as_deref().and_then(|u| named.get(u).copied());
    let listed = listing
        .get(run.uuid.as_str())
        .map_or(&[][..], Vec::as_slice);
    if let Some(k) = k.filter(|k| !listed.contains(k)) {
        return fail(
            &at,
            &format!("names appraisals[{k}], whose paired_runs leaves this run out"),
        );
    }
    if let Some(other) = listed.iter().find(|&&j| Some(j) != k) {
        return fail(
            &at,
            &format!("is not appraisals[{other}].uuid, whose paired_runs names this run"),
        );
    }
    let Some(k) = k else {
        return Ok(());
    };
    let a = &appraisals[k];
    if run.paper.text.sha256 != a.paper.text.sha256 {
        return fail(
            &format!("{path}.paper.text.sha256"),
            &format!("differs from appraisals[{k}].paper.text.sha256"),
        );
    }
    let n = a.outcomes.len() as u64;
    for (j, s) in run.steps.iter().enumerate() {
        if s.outcome.is_some_and(|i| i >= n) {
            return fail(
                &format!("{path}.steps[{j}].outcome"),
                "is not an index into outcomes",
            );
        }
    }
    if a.paired_runs.first() != Some(&run.uuid) {
        return Ok(());
    }
    for (j, s) in run.steps.iter().enumerate() {
        let Some(StepResult::Outcomes(r)) = &s.result else {
            continue;
        };
        let proposed = r.outcomes.len() as u64;
        for (i, oc) in a.outcomes.iter().enumerate() {
            if oc.from_proposed.is_some_and(|f| f >= proposed) {
                return fail(
                    &format!("appraisals[{k}].outcomes[{i}].from_proposed"),
                    &format!("is not an index into {path}.steps[{j}].result.outcomes"),
                );
            }
        }
    }
    Ok(())
}

/// One machine run over one paper.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MachineRun {
    /// The run's UUID.
    pub uuid: String,
    /// The paper.
    pub paper: PaperRef,
    /// The model used.
    pub model: String,
    /// When it was created (UTC time text).
    pub created_at: String,
    /// Incomplete or complete.
    pub status: RunStatus,
    /// How far the run got, set as soon as it is known: an incomplete run may
    /// be assessed (a failed second look keeps a run with every step done
    /// incomplete), so `kind` is not checked against `status`.
    pub kind: Option<RunKind>,
    /// Whether the text was too long for the model.
    pub too_long: bool,
    /// The versions it used.
    pub versions: RunVersions,
    /// The appraisal it is paired with.
    pub appraisal: Option<String>,
    /// Its steps.
    pub steps: Vec<RunStep>,
}

impl MachineRun {
    /// Read and check the wire form at *path*.
    fn from_json(v: &Value, path: &str) -> Res<Self> {
        let o = Obj::new(
            v,
            path,
            &[
                "uuid",
                "paper",
                "model",
                "created_at",
                "status",
                "kind",
                "too_long",
                "versions",
                "appraisal",
                "steps",
            ],
        )?;
        let uuid_ = o.field("uuid", uuid)?;
        let paper = o.field("paper", PaperRef::from_json)?;
        let model = o.field("model", text_plus)?;
        let created_at = o.field("created_at", time)?;
        let status = o.field("status", enum_of)?;
        let kind = o.opt("kind", enum_of)?;
        let too_long = o.field("too_long", boolean)?;
        let versions = o.field("versions", RunVersions::from_json)?;
        let appraisal = o.opt("appraisal", uuid)?;
        let known = versions.algorithm == ROB2_ALGORITHM_VERSION;
        let items = o.items("steps")?;
        let mut steps = Vec::new();
        let mut seen = HashMap::new();
        for (item, p) in &items {
            let s = RunStep::from_json(item, p, known)?;
            no_repeat(&mut seen, (s.kind, s.domain.map(|d| d as u8), s.outcome), p)?;
            steps.push(s);
        }
        if appraisal.is_none() {
            check_own_outcomes(&steps, &items)?;
        }
        Ok(MachineRun {
            uuid: uuid_,
            paper,
            model,
            created_at,
            status,
            kind,
            too_long,
            versions,
            appraisal,
            steps,
        })
    }
}

// --- the file ----------------------------------------------------------------------

/// A whole appraisal file. Its `format` and `format_version` are written as
/// [`FORMAT`] and [`FORMAT_VERSION`], the only ones read.
#[derive(Debug, Clone, PartialEq)]
pub struct AppraisalFile {
    /// The export.
    pub export: ExportInfo,
    /// The reviewer.
    pub reviewer: Reviewer,
    /// The appraisals, no two with one UUID.
    pub appraisals: Vec<Appraisal>,
    /// The machine runs, no two with one UUID.
    pub machine_runs: Vec<MachineRun>,
}

impl AppraisalFile {
    /// Read and check the wire form: `format` and `format_version` first.
    fn from_json(v: &Value) -> Res<Self> {
        let o = Obj::open(v, "")?;
        if o.raw("format")? != &Value::String(FORMAT.to_string()) {
            return fail(&o.at("format"), &format!("is not {FORMAT}"));
        }
        let path = o.at("format_version");
        let raw = o.raw("format_version")?;
        match raw.as_u64() {
            Some(version) => match version {
                FORMAT_VERSION => {}
                0 => return fail(&path, "is not a known version"),
                newer => {
                    return fail(
                        &path,
                        &format!(
                            "{newer} is newer than this reader's {FORMAT_VERSION}; update bmlib"
                        ),
                    )
                }
            },
            None if raw.is_i64() => return fail(&path, "is not a known version"),
            None => return fail(&path, "is not a whole number"),
        }
        o.refuse_unknown(&[
            "format",
            "format_version",
            "export",
            "reviewer",
            "appraisals",
            "machine_runs",
        ])?;
        let export = o.field("export", ExportInfo::from_json)?;
        let reviewer = o.field("reviewer", Reviewer::from_json)?;
        let mut appraisals = Vec::new();
        let mut seen = HashMap::new();
        for (item, p) in o.items("appraisals")? {
            let a = Appraisal::from_json(item, &p)?;
            no_repeat(&mut seen, a.uuid.clone(), &format!("{p}.uuid"))?;
            appraisals.push(a);
        }
        let named: HashMap<&str, usize> = appraisals
            .iter()
            .enumerate()
            .map(|(k, a)| (a.uuid.as_str(), k))
            .collect();
        let mut listing: HashMap<&str, Vec<usize>> = HashMap::new();
        for (k, a) in appraisals.iter().enumerate() {
            for run in &a.paired_runs {
                listing.entry(run.as_str()).or_default().push(k);
            }
        }
        let mut machine_runs = Vec::new();
        let mut seen_runs = HashMap::new();
        for (item, p) in o.items("machine_runs")? {
            let r = MachineRun::from_json(item, &p)?;
            no_repeat(&mut seen_runs, r.uuid.clone(), &format!("{p}.uuid"))?;
            check_pairing(&r, &p, &appraisals, &named, &listing)?;
            machine_runs.push(r);
        }
        Ok(AppraisalFile {
            export,
            reviewer,
            appraisals,
            machine_runs,
        })
    }
}

impl Serialize for AppraisalFile {
    fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
        let mut o = s.serialize_struct("AppraisalFile", 6)?;
        o.serialize_field("format", FORMAT)?;
        o.serialize_field("format_version", &FORMAT_VERSION)?;
        o.serialize_field("export", &self.export)?;
        o.serialize_field("reviewer", &self.reviewer)?;
        o.serialize_field("appraisals", &self.appraisals)?;
        o.serialize_field("machine_runs", &self.machine_runs)?;
        o.end()
    }
}

/// What reading a file gives.
#[derive(Debug, Clone, PartialEq)]
pub struct AppraisalFileRead {
    /// The file.
    pub file: AppraisalFile,
    /// The uuids (appraisals first, in file order) whose RoB 2 rules were not
    /// checked because their algorithm version is not this bmlib's
    /// [`ROB2_ALGORITHM_VERSION`]: an appraisal with any such version, a run
    /// whose `versions.algorithm` differs.
    pub rules_not_checked: Vec<String>,
}

/// One step of a path, from an object to a member or from a list to an item.
enum Step {
    Member(String),
    Item(usize),
}

/// A repeated member name, and the steps from its object up to the top.
type Repeat = (String, Vec<Step>);

/// Walks a JSON text for a member name an object gives twice (#828).
///
/// The walk ends with an error at the first second copy in the text, leaving
/// the name here; each object and list it unwinds through adds its own step,
/// so a path costs nothing in a file that repeats no name.
#[derive(Clone, Copy)]
struct RepeatedField<'a>(&'a RefCell<Option<Repeat>>);

impl RepeatedField<'_> {
    /// Note the step taken into the value that failed, if a repeat was found in it.
    fn unwound_through(self, step: Step) {
        if let Some((_, steps)) = self.0.borrow_mut().as_mut() {
            steps.push(step);
        }
    }
}

impl<'de> DeserializeSeed<'de> for RepeatedField<'_> {
    type Value = ();

    fn deserialize<D: Deserializer<'de>>(self, deserializer: D) -> Result<(), D::Error> {
        deserializer.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for RepeatedField<'_> {
    type Value = ();

    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("a JSON value")
    }

    fn visit_bool<E>(self, _: bool) -> Result<(), E> {
        Ok(())
    }

    fn visit_i64<E>(self, _: i64) -> Result<(), E> {
        Ok(())
    }

    fn visit_u64<E>(self, _: u64) -> Result<(), E> {
        Ok(())
    }

    fn visit_f64<E>(self, _: f64) -> Result<(), E> {
        Ok(())
    }

    fn visit_str<E>(self, _: &str) -> Result<(), E> {
        Ok(())
    }

    fn visit_unit<E>(self) -> Result<(), E> {
        Ok(())
    }

    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<(), A::Error> {
        let mut index = 0;
        loop {
            match seq.next_element_seed(self) {
                Ok(Some(())) => index += 1,
                Ok(None) => return Ok(()),
                Err(e) => {
                    self.unwound_through(Step::Item(index));
                    return Err(e);
                }
            }
        }
    }

    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<(), A::Error> {
        let mut seen = HashSet::new();
        while let Some(name) = map.next_key::<String>()? {
            if seen.contains(&name) {
                *self.0.borrow_mut() = Some((name, Vec::new()));
                return Err(A::Error::custom("a repeated field"));
            }
            if let Err(e) = map.next_value_seed(self) {
                self.unwound_through(Step::Member(name));
                return Err(e);
            }
            seen.insert(name);
        }
        Ok(())
    }
}

/// Refuse the repeated member name whose second copy comes first in *text*,
/// at its object's path. *text* is JSON already (serde_json has read it).
fn refuse_repeated(text: &str) -> Res<()> {
    let found = RefCell::new(None);
    let walked = RepeatedField(&found).deserialize(&mut serde_json::Deserializer::from_str(text));
    let Some((name, steps)) = found.into_inner() else {
        // No repeat: the walk ended well, or serde_json refused what it read a moment ago.
        return walked.or_else(|_| fail("", "is not JSON"));
    };
    let mut path = String::new();
    for step in steps.iter().rev() {
        match step {
            Step::Member(name) if path.is_empty() => path.push_str(&shown(name)),
            Step::Member(name) => {
                path.push('.');
                path.push_str(&shown(name));
            }
            Step::Item(index) => path.push_str(&format!("[{index}]")),
        }
    }
    fail(&path, &format!("has a repeated field \"{}\"", shown(&name)))
}

/// Read an appraisal file.
///
/// Returns the first fault as `<path>: <reason>` (see the module docs for the
/// order the file is walked in).
pub fn read_appraisal_file(data: &[u8]) -> Result<AppraisalFileRead, AppraisalFileError> {
    if data.len() > MAX_APPRAISAL_FILE_BYTES {
        return fail(
            "",
            &format!("is larger than {MAX_APPRAISAL_FILE_BYTES} bytes"),
        );
    }
    let text = match std::str::from_utf8(data) {
        Ok(text) => text,
        Err(e) => return fail_file_at("is not UTF-8", format!("byte {}", e.valid_up_to())),
    };
    // serde_json refuses NaN, Infinity, lone surrogates, a number it cannot
    // hold as a finite float, and nesting of 128 or more.
    let wire = match serde_json::from_str::<Value>(text) {
        Ok(wire) => wire,
        Err(e) => {
            let at = format!("line {}, column {}", e.line(), e.column());
            return fail_file_at("is not JSON", at);
        }
    };
    // `wire` holds the last copy of a repeated member only, so the text is
    // walked a second time (no values built) for a name given twice.
    refuse_repeated(text)?;
    let file = AppraisalFile::from_json(&wire)?;
    let mut rules_not_checked: Vec<String> = file
        .appraisals
        .iter()
        .filter(|a| !a.versions.iter().all(AppraisalVersion::rules_known))
        .map(|a| a.uuid.clone())
        .collect();
    rules_not_checked.extend(
        file.machine_runs
            .iter()
            .filter(|r| r.versions.algorithm != ROB2_ALGORITHM_VERSION)
            .map(|r| r.uuid.clone()),
    );
    Ok(AppraisalFileRead {
        file,
        rules_not_checked,
    })
}

/// The UTF-8 JSON of *file*, after the reader's own checks on it.
///
/// Every `None` is written as `null`, every `num` as a float. Returns what
/// [`read_appraisal_file`] would say of the file when it is refused: a `num`
/// that is not finite as `<path>: is not a number`, as Python's writer says.
pub fn write_appraisal_file(file: &AppraisalFile) -> Result<Vec<u8>, AppraisalFileError> {
    /// Clears the flag on every exit, an unwinding panic included.
    struct Naming;
    impl Drop for Naming {
        fn drop(&mut self) {
            NAME_NOT_FINITE.set(false);
        }
    }
    NAME_NOT_FINITE.set(true);
    let naming = Naming;
    let written = serde_json::to_vec_pretty(file);
    drop(naming);
    let Ok(data) = written else {
        return fail("", "is not JSON");
    };
    read_appraisal_file(&data)?; // the reader's checks, on the very bytes (size cap included)
    Ok(data)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A minimal valid file as wire JSON.
    fn minimal() -> Value {
        serde_json::json!({
            "format": FORMAT, "format_version": 1,
            "export": {"uuid": "00e0e0e0-0000-4000-8000-000000000000", "kind": "full",
                "exported_at": "2026-12-02T10:30:00Z",
                "producer": {"app": "a", "app_version": "1", "bmlib_version": "1"}},
            "reviewer": {"uuid": "00000bee-0000-4000-8000-000000000000", "name": null,
                "expertise": "student",
                "consent": {"version": 1, "given_at": "2026-12-01T09:00:00Z",
                    "name_included": false}},
            "appraisals": [], "machine_runs": []
        })
    }

    /// Read *v* as the bytes of a file.
    fn read_value(v: &Value) -> Result<AppraisalFileRead, AppraisalFileError> {
        read_appraisal_file(&serde_json::to_vec(v).expect("json"))
    }

    #[test]
    fn minimal_file_reads_and_writes_back() {
        let read = read_value(&minimal()).expect("reads");
        assert!(read.rules_not_checked.is_empty());
        let bytes = write_appraisal_file(&read.file).expect("writes");
        assert_eq!(
            serde_json::from_slice::<Value>(&bytes).expect("json"),
            minimal()
        );
    }

    #[test]
    fn over_the_cap_is_refused() {
        let data = vec![b' '; MAX_APPRAISAL_FILE_BYTES + 1];
        assert_eq!(
            read_appraisal_file(&data).expect_err("refused").to_string(),
            "file: is larger than 134217728 bytes"
        );
    }

    #[test]
    fn not_utf8_is_refused() {
        assert_eq!(
            read_appraisal_file(&[0xff, 0xfe])
                .expect_err("refused")
                .to_string(),
            "file: is not UTF-8"
        );
    }

    /// The first byte that is not UTF-8, from 0, as Python's `start` (#830).
    #[test]
    fn not_utf8_says_at_which_byte() {
        let cases: [(&[u8], &str); 5] = [
            (b"\xff", "byte 0"),
            (b"{\"a\": \"\xc3\xa9\xff\"}", "byte 9"),
            (b"{\"a\": \"\xc3", "byte 7"),
            (b"\xed\xa0\x80", "byte 0"), // an encoded surrogate
            (b"\xc0\x80", "byte 0"),     // an overlong encoding
        ];
        for (data, detail) in cases {
            let error = read_appraisal_file(data).expect_err("refused");
            assert_eq!(
                (error.to_string().as_str(), error.detail()),
                ("file: is not UTF-8", Some(detail))
            );
        }
    }

    #[test]
    fn not_json_says_where_and_keeps_it_out_of_the_message() {
        let error = read_appraisal_file(b"{\n  \"a\": }").expect_err("refused");
        assert_eq!(
            (error.path(), error.reason(), error.detail()),
            ("file", "is not JSON", Some("line 2, column 8"))
        );
        assert_eq!(error.to_string(), "file: is not JSON");
    }

    #[test]
    fn a_refusal_of_a_field_has_no_detail() {
        let error = read_appraisal_file(b"[]").expect_err("refused");
        assert_eq!(
            (error.to_string().as_str(), error.detail()),
            ("file: is not an object", None)
        );
    }

    #[test]
    fn the_writer_writes_format_and_its_version_first() {
        let file = read_value(&minimal()).expect("reads").file;
        let text = String::from_utf8(write_appraisal_file(&file).expect("writes")).expect("utf-8");
        assert!(text
            .starts_with("{\n  \"format\": \"bmlib.rob_appraisals\",\n  \"format_version\": 1,"));
    }

    #[test]
    fn writer_refuses_what_the_reader_refuses() {
        let mut file = read_value(&minimal()).expect("reads").file;
        file.export.uuid = "nope".to_string();
        assert_eq!(
            write_appraisal_file(&file)
                .expect_err("refused")
                .to_string(),
            "export.uuid: is not a UUID"
        );
    }

    #[test]
    fn the_writer_names_a_num_that_is_not_finite() {
        let mut file = read_value(&minimal()).expect("reads").file;
        file.appraisals.push(Appraisal {
            uuid: "0000000a-0000-4000-8000-000000000000".to_string(),
            paper: PaperRef {
                pmid: None,
                ppr: None,
                doi: None,
                pmc_id: None,
                title: None,
                text: TextRef {
                    converter_version: "1".to_string(),
                    sha256: "0".repeat(64),
                },
            },
            blind: false,
            expertise_at_start: None,
            started_at: "2026-12-01T09:00:00Z".to_string(),
            confirmed_at: None,
            revealed_at: None,
            saved_at: None,
            set_aside_at: None,
            design: None,
            rct_layout: None,
            outcomes: vec![AppraisalOutcome {
                name: "o".to_string(),
                timepoint: None,
                measure: None,
                scale: None,
                estimate: Some(f64::NAN),
                ci_low: None,
                ci_high: None,
                ci_level: None,
                n_analysed: None,
                from_proposed: None,
            }],
            paired_runs: vec![],
            compared_run: None,
            versions: vec![],
        });
        let error = write_appraisal_file(&file).expect_err("refused");
        assert_eq!(
            (error.path(), error.reason()),
            ("appraisals[0].outcomes[0].estimate", "is not a number")
        );
        for bad in [f64::INFINITY, f64::NEG_INFINITY] {
            file.appraisals[0].outcomes[0].estimate = Some(bad);
            assert_eq!(
                write_appraisal_file(&file)
                    .expect_err("refused")
                    .to_string(),
                "appraisals[0].outcomes[0].estimate: is not a number"
            );
        }
        // Outside the writer a non-finite num still cannot be serialized.
        assert!(serde_json::to_vec(&file).is_err());
    }

    /// Each reused enum's wire text in `ALL` is what serde writes for it.
    fn wire_text_is_serde_text<E: WireEnum + Serialize>() {
        for (text, e) in E::ALL {
            assert_eq!(serde_json::to_value(e).expect("json"), Value::from(*text));
        }
    }

    #[test]
    fn reused_enums_wire_text_matches_serde() {
        wire_text_is_serde_text::<Answer>();
        wire_text_is_serde_text::<Judgement>();
        wire_text_is_serde_text::<Domain>();
        wire_text_is_serde_text::<Level>();
        wire_text_is_serde_text::<EffectScale>();
    }

    #[test]
    fn a_number_that_is_not_finite_cannot_be_written() {
        let ladder = LadderRecord {
            start: None,
            level: None,
            weight: Some(f64::NAN),
            error: None,
            steps: vec![],
        };
        assert!(serde_json::to_vec(&ladder).is_err());
    }

    /// A top-level object whose `format` member is `depth - 1` arrays deep.
    fn nested(depth: usize) -> String {
        format!(
            "{{\"format\": {}0{}}}",
            "[".repeat(depth - 1),
            "]".repeat(depth - 1)
        )
    }

    #[test]
    fn nesting_boundary_matches_the_manual() {
        let refusal = |depth| read_appraisal_file(nested(depth).as_bytes()).expect_err("refused");
        assert_eq!(
            refusal(127).to_string(),
            "format: is not bmlib.rob_appraisals"
        );
        assert_eq!(refusal(128).to_string(), "file: is not JSON");
    }

    #[test]
    fn whole_numbers_follow_serde() {
        let at = |text: &str| {
            let v: Value = serde_json::from_str(text).expect("json");
            int(&v, "x").map_err(|e| e.to_string())
        };
        assert_eq!(at("5"), Ok(5));
        assert_eq!(at("-0").unwrap_err(), "x: is not a whole number");
        assert_eq!(at("1.0").unwrap_err(), "x: is not a whole number");
        assert_eq!(at("-3").unwrap_err(), "x: is negative");
        assert_eq!(at("9007199254740992").unwrap_err(), "x: is out of range");
        assert_eq!(
            at("-9223372036854775809").unwrap_err(),
            "x: is not a whole number"
        );
    }

    #[test]
    fn times_refuse_year_zero_and_second_sixty() {
        for bad in [
            "0000-01-01T00:00:00Z",
            "2026-12-31T23:59:60Z",
            "2026-02-30T00:00:00Z",
        ] {
            assert!(time(&Value::from(bad), "t").is_err(), "{bad}");
        }
        assert!(time(&Value::from("0001-01-01T00:00:00Z"), "t").is_ok());
    }

    #[test]
    fn dois_follow_the_manual() {
        let ok = |s: &str| doi(&Value::from(s), "d").is_ok();
        assert!(ok("10.1000/xyz"));
        assert!(!ok("10.1000/"));
        assert!(!ok("10.1000/Xyz"));
        assert!(!ok("10.1000/a b"));
        assert!(!ok("10.1000/a\u{1c}b"));
        assert!(!ok("10.100/x"));
        // a capital outside ASCII (U+A7CB, Unicode 16) is not checked
        assert!(ok("10.1000/a\u{a7cb}b"));
    }

    #[test]
    fn wire_text_is_the_format_text() {
        assert_eq!(wire_text(Domain::D3), "D3");
    }
}
