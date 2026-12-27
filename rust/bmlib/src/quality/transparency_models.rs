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

//! The model's reading of a paper's transparency statements, as a reply.
//!
//! Not [`crate::transparency`], the API analyzer, which asks CrossRef and
//! PubMed. This is what a model says it finds in the paper's own text: five
//! statements (funding, conflicts of interest, data availability, author
//! contributions, registration), each judged and quoted, and the facts that
//! belong to them (funders, conflicts, registry IDs).
//!
//! The strict-evidence rule is the one PRISMA's agent keeps: a claim with no
//! located quote is shown as `not_reported` and flagged `unbacked`. Only
//! `registration` may be `not_applicable`. The judgements are this module's own
//! ([`StatementJudgement`], #911): PRISMA's `reported_elsewhere` is not one of
//! them. The reply holds no number, and none is read. Reached by module path,
//! not re-exported at the `quality` root.
//!
//! A port of `bmlib/quality/transparency_models.py`.

use serde_json::{json, Value};

use super::pico_agent::verify_quotes;
use super::pico_models::{PicoCitation, PicoContradictedQuote};
use super::registry_ids::{is_registry_id, normalise, quote_holds_id};
use crate::agents::json_type_name;
use crate::pyvalue::python_strip;
use crate::transparency::analyzer::is_industry_funder;

/// The log target of this module's warnings (Python's logger name).
const LOG_TARGET: &str = "bmlib.quality.transparency_models";

/// A transparency statement the model is asked about.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Statement {
    /// Who paid for the study.
    Funding,
    /// The authors' declared conflicts of interest.
    ConflictsOfInterest,
    /// Whether and how the data can be had.
    DataAvailability,
    /// What each author did.
    AuthorContributions,
    /// The trial or review registration.
    Registration,
}

impl Statement {
    /// Every statement, in the order the reply and the display use.
    pub const ALL: [Statement; 5] = [
        Statement::Funding,
        Statement::ConflictsOfInterest,
        Statement::DataAvailability,
        Statement::AuthorContributions,
        Statement::Registration,
    ];

    /// The reply's string for this statement.
    #[must_use]
    pub fn as_str(self) -> &'static str {
        match self {
            Statement::Funding => "funding",
            Statement::ConflictsOfInterest => "conflicts_of_interest",
            Statement::DataAvailability => "data_availability",
            Statement::AuthorContributions => "author_contributions",
            Statement::Registration => "registration",
        }
    }

    /// What a digest must keep, verbatim, to judge this statement alone (the
    /// re-check's query). Python's `Statement.condense_query`; the contract
    /// pins it.
    #[must_use]
    pub fn condense_query(self) -> &'static str {
        match self {
            Statement::Funding => {
                r##"Keep verbatim every sentence that says who funded or supported the study, wherever it sits (for example the title page, abstract, end-matter, acknowledgements, author notes, footnotes or the methods): funding or financial-support statements, grants and grant numbers, sponsors, the role of the funder, and statements of no funding."##
            }
            Statement::ConflictsOfInterest => {
                r##"Keep verbatim every sentence that declares or denies the authors' conflicts or competing interests, wherever it sits (for example end-matter, acknowledgements, author notes, footnotes, the methods or the title page): disclosure statements (per author or general), consulting fees, employment, shares, honoraria and statements of none."##
            }
            Statement::DataAvailability => {
                r##"Keep verbatim every sentence that says whether and how the study's data, code or materials can be had, wherever it sits (for example end-matter, acknowledgements, author notes, footnotes, the methods, the abstract or supplementary material): data availability statements, repositories and accession numbers, requests to the authors, access restrictions, and statements that data are not available."##
            }
            Statement::AuthorContributions => {
                r##"Keep verbatim every sentence that says what each author did, wherever it sits (for example end-matter, acknowledgements, author notes, footnotes, the methods or the title page): author contribution statements, CRediT roles, initials with tasks, and who designed, collected, analysed or wrote."##
            }
            Statement::Registration => {
                r##"Keep verbatim every sentence that names the study's design (trial, systematic review, observational study, case report, laboratory study) and every sentence about registration or a protocol, wherever it sits (for example the title, abstract, methods, end-matter, acknowledgements or footnotes): registry names, registry IDs, PROSPERO, OSF, INPLASY, ClinicalTrials.gov, and statements that the study was not registered."##
            }
        }
    }

    /// The statement a reply string names, or `None`.
    #[must_use]
    pub fn parse(value: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|s| s.as_str() == value)
    }
}

/// How fully the paper makes a statement (the reply's vocabulary).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StatementJudgement {
    /// Fully reported.
    Reported,
    /// Partly reported.
    PartlyReported,
    /// Not reported.
    NotReported,
    /// The statement does not apply to this paper (`registration` only).
    NotApplicable,
}

impl StatementJudgement {
    /// The reply's string for this judgement.
    #[must_use]
    pub fn as_str(self) -> &'static str {
        match self {
            StatementJudgement::Reported => "reported",
            StatementJudgement::PartlyReported => "partly_reported",
            StatementJudgement::NotReported => "not_reported",
            StatementJudgement::NotApplicable => "not_applicable",
        }
    }

    /// The judgement a reply string names, or `None`.
    #[must_use]
    pub fn parse(value: &str) -> Option<Self> {
        [
            StatementJudgement::Reported,
            StatementJudgement::PartlyReported,
            StatementJudgement::NotReported,
            StatementJudgement::NotApplicable,
        ]
        .into_iter()
        .find(|j| j.as_str() == value)
    }
}

/// How open the paper says its data are.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DataLevel {
    /// Openly available.
    Open,
    /// Available on request.
    OnRequest,
    /// Restricted access.
    Restricted,
    /// Not available.
    NotAvailable,
}

impl DataLevel {
    /// The reply's string for this level.
    #[must_use]
    pub fn as_str(self) -> &'static str {
        match self {
            DataLevel::Open => "open",
            DataLevel::OnRequest => "on_request",
            DataLevel::Restricted => "restricted",
            DataLevel::NotAvailable => "not_available",
        }
    }

    /// The level a reply string names, or `None`.
    #[must_use]
    pub fn parse(value: &str) -> Option<Self> {
        [
            DataLevel::Open,
            DataLevel::OnRequest,
            DataLevel::Restricted,
            DataLevel::NotAvailable,
        ]
        .into_iter()
        .find(|l| l.as_str() == value)
    }
}

/// What verifying one item's quotes found (PICO's four results).
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Quoted {
    /// The paper's spans for the quotes found.
    pub citations: Vec<PicoCitation>,
    /// Quotes not found, verbatim.
    pub quotes_not_found: Vec<String>,
    /// Quotes the paper contradicts.
    pub quotes_contradicted: Vec<PicoContradictedQuote>,
    /// Quotes dropped as unusable.
    pub quotes_dropped: usize,
}

impl Quoted {
    /// True when no quote was located in the paper.
    #[must_use]
    pub fn unbacked(&self) -> bool {
        self.citations.is_empty()
    }

    /// Python's `to_dict()`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        json!({
            "citations": self.citations.iter().map(PicoCitation::to_json).collect::<Vec<_>>(),
            "quotes_not_found": self.quotes_not_found,
            "quotes_contradicted": self
                .quotes_contradicted
                .iter()
                .map(PicoContradictedQuote::to_json)
                .collect::<Vec<_>>(),
            "quotes_dropped": self.quotes_dropped,
        })
    }

    /// Python's `from_dict()`: rebuild from [`to_json`](Self::to_json) output.
    ///
    /// # Errors
    ///
    /// A message naming the field that is absent or of the wrong type.
    pub fn from_json(value: &Value) -> Result<Self, String> {
        Ok(Quoted {
            citations: list(value, "citations")?
                .iter()
                .map(PicoCitation::from_json)
                .collect::<Result<_, _>>()?,
            quotes_not_found: list(value, "quotes_not_found")?
                .iter()
                .map(|q| text_of(Some(q), "quotes_not_found"))
                .collect::<Result<_, _>>()?,
            quotes_contradicted: list(value, "quotes_contradicted")?
                .iter()
                .map(PicoContradictedQuote::from_json)
                .collect::<Result<_, _>>()?,
            quotes_dropped: count(value, "quotes_dropped")?,
        })
    }
}

/// The type name a refusal message uses (Python's), `NoneType` when absent.
fn type_name(value: Option<&Value>) -> &'static str {
    value.map_or("NoneType", json_type_name)
}

/// A stored field read as text, or a message naming it.
fn text_of(value: Option<&Value>, key: &str) -> Result<String, String> {
    value
        .and_then(Value::as_str)
        .map(str::to_string)
        .ok_or_else(|| format!("{key:?} is a {}, not str", type_name(value)))
}

/// A stored field read as a list, or a message naming it.
fn list<'a>(value: &'a Value, key: &str) -> Result<&'a Vec<Value>, String> {
    let field = value.get(key);
    field
        .and_then(Value::as_array)
        .ok_or_else(|| format!("{key:?} is a {}, not list", type_name(field)))
}

/// A stored field read as a count, or a message naming it.
fn count(value: &Value, key: &str) -> Result<usize, String> {
    value
        .get(key)
        .and_then(Value::as_u64)
        .and_then(|n| usize::try_from(n).ok())
        .ok_or_else(|| format!("{key:?} is not a count"))
}

/// A stored field read as a boolean, or a message naming it.
fn flag(value: &Value, key: &str) -> Result<bool, String> {
    let field = value.get(key);
    field
        .and_then(Value::as_bool)
        .ok_or_else(|| format!("{key:?} is a {}, not bool", type_name(field)))
}

/// A stored text field that may be null, or a message naming it.
fn opt_text(value: &Value, key: &str) -> Result<Option<String>, String> {
    match value.get(key) {
        None | Some(Value::Null) => Ok(None),
        other => text_of(other, key).map(Some),
    }
}

/// A stored word, parsed by `parse`, or a message naming it.
fn word<T>(value: &Value, key: &str, parse: fn(&str) -> Option<T>) -> Result<T, String> {
    let text = text_of(value.get(key), key)?;
    parse(&text).ok_or_else(|| format!("{key:?} holds the unknown word {text:?}"))
}

/// One statement as shown: the model's claim, and what the evidence allows.
#[derive(Debug, Clone, PartialEq)]
pub struct StatementAssessment {
    /// The statement.
    pub statement: Statement,
    /// The model's claim.
    pub model_judgement: StatementJudgement,
    /// The judgement shown.
    pub judgement: StatementJudgement,
    /// Whether the claim was shown as `not_reported` for want of a quote.
    pub unbacked: bool,
    /// The model's explanation.
    pub explanation: String,
    /// The model's data level, kept as given.
    pub data_level: Option<DataLevel>,
    /// What the statement's quotes found.
    pub quoted: Quoted,
}

impl StatementAssessment {
    /// Python's `to_dict()`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        json!({
            "statement": self.statement.as_str(),
            "model_judgement": self.model_judgement.as_str(),
            "judgement": self.judgement.as_str(),
            "unbacked": self.unbacked,
            "explanation": self.explanation,
            "data_level": self.data_level.map(DataLevel::as_str),
            "quoted": self.quoted.to_json(),
        })
    }

    /// Python's `from_dict()`: rebuild from [`to_json`](Self::to_json) output.
    ///
    /// # Errors
    ///
    /// A message naming the field that is absent, of the wrong type, or not a known word.
    pub fn from_json(value: &Value) -> Result<Self, String> {
        Ok(StatementAssessment {
            statement: word(value, "statement", Statement::parse)?,
            model_judgement: word(value, "model_judgement", StatementJudgement::parse)?,
            judgement: word(value, "judgement", StatementJudgement::parse)?,
            unbacked: flag(value, "unbacked")?,
            explanation: text_of(value.get("explanation"), "explanation")?,
            data_level: match value.get("data_level") {
                None | Some(Value::Null) => None,
                Some(_) => Some(word(value, "data_level", DataLevel::parse)?),
            },
            quoted: Quoted::from_json(value.get("quoted").unwrap_or(&Value::Null))?,
        })
    }
}

/// A funder the paper names; `industry` is the name predicate's call, not the model's.
#[derive(Debug, Clone, PartialEq)]
pub struct Funder {
    /// The funder's name, as the model gave it.
    pub name: String,
    /// Whether the name looks like a commercial entity.
    pub industry: bool,
    /// What the quotes found.
    pub quoted: Quoted,
}

impl Funder {
    /// Python's `to_dict()`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        json!({"name": self.name, "industry": self.industry, "quoted": self.quoted.to_json()})
    }

    /// Python's `from_dict()`: rebuild from [`to_json`](Self::to_json) output.
    ///
    /// # Errors
    ///
    /// A message naming the field that is absent or of the wrong type.
    pub fn from_json(value: &Value) -> Result<Self, String> {
        Ok(Funder {
            name: text_of(value.get("name"), "name")?,
            industry: flag(value, "industry")?,
            quoted: Quoted::from_json(value.get("quoted").unwrap_or(&Value::Null))?,
        })
    }
}

/// A conflict of interest the paper declares, for one author when it says which.
#[derive(Debug, Clone, PartialEq)]
pub struct Conflict {
    /// The author, when the paper says which.
    pub author: Option<String>,
    /// What is declared.
    pub declared: String,
    /// What the quotes found.
    pub quoted: Quoted,
}

impl Conflict {
    /// Python's `to_dict()`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        json!({"author": self.author, "declared": self.declared, "quoted": self.quoted.to_json()})
    }

    /// Python's `from_dict()`: rebuild from [`to_json`](Self::to_json) output.
    ///
    /// # Errors
    ///
    /// A message naming the field that is absent or of the wrong type.
    pub fn from_json(value: &Value) -> Result<Self, String> {
        Ok(Conflict {
            author: opt_text(value, "author")?,
            declared: text_of(value.get("declared"), "declared")?,
            quoted: Quoted::from_json(value.get("quoted").unwrap_or(&Value::Null))?,
        })
    }
}

/// A registry ID the model named, that [`is_registry_id`] accepts.
///
/// `quoted` says only that its quotes are in the paper;
/// [`id_in_quotes`](Self::id_in_quotes) says whether one of them prints this ID.
#[derive(Debug, Clone, PartialEq)]
pub struct RegistryId {
    /// The ID, stripped.
    pub id: String,
    /// What the quotes found.
    pub quoted: Quoted,
}

impl RegistryId {
    /// True when a located quote, as the paper words it, prints this ID (#876).
    ///
    /// False for an ID with no located quote, and for one the model got wrong
    /// beside a real quote: neither is verified.
    #[must_use]
    pub fn id_in_quotes(&self) -> bool {
        self.quoted
            .citations
            .iter()
            .any(|c| quote_holds_id(&c.text, &self.id))
    }

    /// Python's `to_dict()`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        json!({"id": self.id, "quoted": self.quoted.to_json()})
    }

    /// Python's `from_dict()`: rebuild from [`to_json`](Self::to_json) output.
    ///
    /// # Errors
    ///
    /// A message naming the field that is absent or of the wrong type.
    pub fn from_json(value: &Value) -> Result<Self, String> {
        Ok(RegistryId {
            id: text_of(value.get("id"), "id")?,
            quoted: Quoted::from_json(value.get("quoted").unwrap_or(&Value::Null))?,
        })
    }
}

/// A read reply: the statements, in the order asked, and their facts.
///
/// `refused_ids` are registry IDs the model named that no registry pattern
/// accepts, kept as given.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct TransparencyReply {
    /// The statements, in the order asked.
    pub statements: Vec<StatementAssessment>,
    /// Funders of the `funding` statement.
    pub funders: Vec<Funder>,
    /// Conflicts of the `conflicts_of_interest` statement.
    pub conflicts: Vec<Conflict>,
    /// Registry IDs of the `registration` statement.
    pub registry_ids: Vec<RegistryId>,
    /// Registry IDs no pattern accepts.
    pub refused_ids: Vec<String>,
    /// The paper's length before condensing, when it was condensed.
    pub condensed_from_chars: Option<usize>,
}

impl TransparencyReply {
    /// Python's `to_dict()`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        json!({
            "statements": self.statements.iter().map(StatementAssessment::to_json).collect::<Vec<_>>(),
            "funders": self.funders.iter().map(Funder::to_json).collect::<Vec<_>>(),
            "conflicts": self.conflicts.iter().map(Conflict::to_json).collect::<Vec<_>>(),
            "registry_ids": self.registry_ids.iter().map(RegistryId::to_json).collect::<Vec<_>>(),
            "refused_ids": self.refused_ids,
            "condensed_from_chars": self.condensed_from_chars,
        })
    }

    /// Python's `from_dict()`: rebuild from [`to_json`](Self::to_json) output.
    ///
    /// # Errors
    ///
    /// A message naming the field that is absent, of the wrong type, or not a known word.
    pub fn from_json(value: &Value) -> Result<Self, String> {
        Ok(TransparencyReply {
            statements: list(value, "statements")?
                .iter()
                .map(StatementAssessment::from_json)
                .collect::<Result<_, _>>()?,
            funders: list(value, "funders")?
                .iter()
                .map(Funder::from_json)
                .collect::<Result<_, _>>()?,
            conflicts: list(value, "conflicts")?
                .iter()
                .map(Conflict::from_json)
                .collect::<Result<_, _>>()?,
            registry_ids: list(value, "registry_ids")?
                .iter()
                .map(RegistryId::from_json)
                .collect::<Result<_, _>>()?,
            refused_ids: list(value, "refused_ids")?
                .iter()
                .map(|i| text_of(Some(i), "refused_ids"))
                .collect::<Result<_, _>>()?,
            condensed_from_chars: match value.get("condensed_from_chars") {
                None | Some(Value::Null) => None,
                Some(_) => Some(count(value, "condensed_from_chars")?),
            },
        })
    }
}

/// A reply's text field; `None` when absent unless `required`; other types are refused.
fn reply_text(value: Option<&Value>, what: &str, required: bool) -> Result<Option<String>, String> {
    match value {
        None | Some(Value::Null) if !required => Ok(None),
        Some(Value::String(text)) => Ok(Some(text.clone())),
        other => Err(format!("{what} is a {}, not text", type_name(other))),
    }
}

/// A reply's list of objects, empty when absent.
fn entries<'a>(data: &'a Value, key: &str) -> Result<&'a [Value], String> {
    match data.get(key) {
        None | Some(Value::Null) => Ok(&[]),
        Some(Value::Array(items)) => {
            if let Some(bad) = items.iter().find(|e| !e.is_object()) {
                return Err(format!(
                    "an entry of {key} is a {}, not an object",
                    json_type_name(bad)
                ));
            }
            Ok(items)
        }
        other => Err(format!("{key} is a {}, not a list", type_name(other))),
    }
}

/// One of a word list's words, or a refusal quoting what the reply said.
fn reply_word<T>(
    value: Option<&Value>,
    what: &str,
    prefix: &str,
    parse: fn(&str) -> Option<T>,
) -> Result<T, String> {
    let Some(Value::String(text)) = value else {
        return Err(format!(
            "{prefix}{what} is a {}, not text",
            type_name(value)
        ));
    };
    parse(text).ok_or_else(|| {
        format!(
            "{prefix}unknown {what} {}",
            serde_json::to_string(text).unwrap_or_default()
        )
    })
}

/// Verify a reply's `quotes` against the paper.
fn quoted(entry: &Value, text: &str, min_similarity: f64) -> Result<Quoted, String> {
    let (citations, quotes_not_found, quotes_contradicted, quotes_dropped) =
        verify_quotes(entry.get("quotes"), text, min_similarity).map_err(|e| e.to_string())?;
    Ok(Quoted {
        citations,
        quotes_not_found,
        quotes_contradicted,
        quotes_dropped,
    })
}

/// Add `other`'s results to `into`: each span once, as one item's are.
fn fold_quoted(into: &mut Quoted, other: Quoted) {
    for c in other.citations {
        if !into
            .citations
            .iter()
            .any(|k| (k.start, k.end) == (c.start, c.end))
        {
            into.citations.push(c);
        }
    }
    into.quotes_not_found.extend(other.quotes_not_found);
    into.quotes_contradicted.extend(other.quotes_contradicted);
    into.quotes_dropped += other.quotes_dropped;
}

/// One statement's entry, under the strict-evidence rule.
fn read_statement(
    entry: &Value,
    statement: Statement,
    text: &str,
    min_similarity: f64,
) -> Result<StatementAssessment, String> {
    let name = statement.as_str();
    let prefix = format!("{name}: ");
    let claimed = reply_word(
        entry.get("judgement"),
        "judgement",
        &prefix,
        StatementJudgement::parse,
    )?;
    let data_level = match entry.get("data_level") {
        None | Some(Value::Null) => None,
        Some(_) if statement != Statement::DataAvailability => {
            log::warn!(
                target: LOG_TARGET,
                "transparency reply has a data_level for {name}, which is not read; only \
                 data_availability has one"
            );
            None
        }
        level => Some(reply_word(level, "data_level", &prefix, DataLevel::parse)?),
    };
    let quoted = quoted(entry, text, min_similarity)?;
    let unbacked = claimed != StatementJudgement::NotReported
        && (quoted.unbacked()
            || (claimed == StatementJudgement::NotApplicable
                && statement != Statement::Registration));
    Ok(StatementAssessment {
        statement,
        model_judgement: claimed,
        judgement: if unbacked {
            StatementJudgement::NotReported
        } else {
            claimed
        },
        unbacked,
        explanation: reply_text(
            entry.get("explanation"),
            &format!("{name}: explanation"),
            false,
        )?
        .unwrap_or_default(),
        data_level,
        quoted,
    })
}

/// Read a reply and verify every quote against `text`.
///
/// Exactly the `asked` statements must come back, each once. Facts belong to a
/// statement: funders to `funding`, conflicts to `conflicts_of_interest`,
/// registry IDs to `registration`. Facts of a statement not asked are dropped
/// with a WARN, as is a `data_level` on a statement other than
/// `data_availability`, which is not read. A registry ID no pattern accepts is
/// listed in `refused_ids`. An accepted ID equal to an earlier one by the
/// registry rules (case, white space, a PROSPERO word, EudraCT and its
/// connectors, ANZCTR's `p`) is folded into it: the first spelling is kept,
/// with both IDs' quotes (#872).
/// An accepted ID its quotes do not print is kept too;
/// [`RegistryId::id_in_quotes`] tells it apart (#876).
/// `industry` comes from [`is_industry_funder`], never the model.
///
/// # Errors
///
/// A message naming what is wrong: a shape, an unknown, repeated, unasked or
/// missing statement, an unknown judgement, `reported_elsewhere`, an unknown
/// data level (only on `data_availability`), a fact without its text, or `min_similarity` refused. The message lets a
/// re-ask name it.
pub fn read_transparency_reply(
    data: &Value,
    asked: &[Statement],
    text: &str,
    min_similarity: f64,
) -> Result<TransparencyReply, String> {
    if !data.is_object() {
        return Err(format!(
            "reply is a {}, not an object",
            json_type_name(data)
        ));
    }
    let statements = match data.get("statements") {
        Some(Value::Array(items)) => items,
        other => {
            return Err(format!("statements is a {}, not a list", type_name(other)));
        }
    };
    let mut by_statement: Vec<(Statement, &Value)> = Vec::new();
    for entry in statements {
        if !entry.is_object() {
            return Err(format!(
                "a statement is a {}, not an object",
                json_type_name(entry)
            ));
        }
        let statement = reply_word(entry.get("statement"), "statement", "", Statement::parse)?;
        if !asked.contains(&statement) {
            return Err(format!("statement {} was not asked", statement.as_str()));
        }
        if by_statement.iter().any(|(s, _)| *s == statement) {
            return Err(format!("duplicate statement {}", statement.as_str()));
        }
        by_statement.push((statement, entry));
    }
    let mut reply = TransparencyReply::default();
    for &statement in asked {
        let Some((_, entry)) = by_statement.iter().find(|(s, _)| *s == statement) else {
            return Err(format!("statement {} is missing", statement.as_str()));
        };
        reply
            .statements
            .push(read_statement(entry, statement, text, min_similarity)?);
    }

    let facts = |key: &str, owner: Statement| -> Result<&[Value], String> {
        if asked.contains(&owner) {
            return entries(data, key);
        }
        if !matches!(data.get(key), None | Some(Value::Null)) && data.get(key) != Some(&json!([])) {
            log::warn!(
                target: LOG_TARGET,
                "transparency reply has {key}, but {} was not asked; they are not read",
                owner.as_str()
            );
        }
        Ok(&[])
    };
    for entry in facts("funders", Statement::Funding)? {
        let name = reply_text(entry.get("name"), "a funder's name", true)?.unwrap_or_default();
        if python_strip(&name).is_empty() {
            return Err("a funder's name is blank".to_string());
        }
        reply.funders.push(Funder {
            industry: is_industry_funder(&name),
            name,
            quoted: quoted(entry, text, min_similarity)?,
        });
    }
    for entry in facts("conflicts", Statement::ConflictsOfInterest)? {
        reply.conflicts.push(Conflict {
            author: reply_text(entry.get("author"), "a conflict's author", false)?,
            declared: reply_text(entry.get("declared"), "a conflict's declared", true)?
                .unwrap_or_default(),
            quoted: quoted(entry, text, min_similarity)?,
        });
    }
    // Each kept ID's normal form, at its index in `registry_ids`.
    let mut kept: Vec<String> = Vec::new();
    for entry in facts("registry_ids", Statement::Registration)? {
        let raw = reply_text(entry.get("id"), "a registry id", true)?.unwrap_or_default();
        if !is_registry_id(&raw) {
            reply.refused_ids.push(raw);
            continue;
        }
        let quoted = quoted(entry, text, min_similarity)?;
        let key = normalise(&raw);
        match kept.iter().position(|k| *k == key) {
            Some(i) => fold_quoted(&mut reply.registry_ids[i].quoted, quoted),
            None => {
                kept.push(key);
                reply.registry_ids.push(RegistryId {
                    id: python_strip(&raw).to_string(),
                    quoted,
                });
            }
        }
    }
    Ok(reply)
}
