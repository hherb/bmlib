# bmlib-ffi — bmlib for Swift and Android

`bmlib-ffi` exposes part of the [`bmlib`](../bmlib) crate to Swift (iOS/macOS)
and Kotlin (Android) through [UniFFI](https://mozilla.github.io/uniffi-rs/), so
an app calls bmlib's Rust instead of porting each bmlib fix twice. It began as
bmlibrarian_lite's WP-2 spike, whose measurements are in that repository's
`doc/cross_platform/bmlib_sync/uniffi_spike.md`.

## Use it in an app

**The first published version is 0.7.0, with bmlib 0.16.0.** The packages may appear
some time after that release.

Swift, iOS 17 or macOS 14 and later (Xcode's *Add Package Dependencies* takes
the same address):

```swift
.package(url: "https://github.com/hherb/bmlib-swift", .upToNextMinor(from: "X.Y.Z"))
// import Bmlib
```

Android, `minSdk` 26; JNA and the R8 keep rules come with it:

```kotlin
implementation("org.bmlib:bmlib-android:X.Y.Z")
// import org.bmlib.ffi.parseJatsBytes
```

- **The version is the crate's**, not the Python library's. Before 1.0 a new
  minor version may break the interface, and a new error case or record field
  is such a break. So use `.upToNextMinor`: SwiftPM's plain `from:` accepts
  everything below 1.0.0.
- **An Android app must limit itself to the two ABIs shipped**
  (`ndk { abiFilters += listOf("arm64-v8a", "x86_64") }`). JNA brings 32-bit
  libraries too, so without the filter a 32-bit device installs the app and
  fails at its first call.
- **An app that keeps its packages in its own repository** unpacks
  `BmlibSwift-X.Y.Z.zip` from the bmlib release: the same package with the
  xcframework inside. `bmlib-android-X.Y.Z.aar` is there too; with the bare file
  the app adds `net.java.dev.jna:jna:5.19.1@aar` itself.
- **Licence: AGPL-3.0-or-later, with no exception.** An app that uses these
  packages must offer its own source code under a compatible licence. The other
  software in the binary is listed in the `THIRD-PARTY-NOTICES.txt` each package
  carries.

The crate itself is not on crates.io (`publish = false`).

## What it exposes

| Item | Kind | Notes |
|---|---|---|
| `parse_jats(xml) -> JatsArticle` | function | bmlib's JATS reader. **Discards the audit**: its lines go only to the `log` facade, which records nothing unless the app installs a logger. Throws `JatsError` |
| `parse_jats_audited(xml, known_pmc_id) -> JatsParseReport` | function | The article plus the audit: `warnings` (publisher losses), `debug` (the lines bmlib logs at DEBUG, such as an article whose contributor list names nobody), `diagnostics` (reader defects; empty on a correct reader) and `article_label` (the article's identifiers, to prefix them with). `known_pmc_id` is `nil` / `null` for none |
| `parse_jats_bytes(xml) -> JatsArticle`, `parse_jats_audited_bytes(xml, known_pmc_id) -> JatsParseReport` | functions | The same two for a document's bytes as served or stored (`Data` / `ByteArray`), so no app decodes them itself (#491). The byte-order mark and the XML declaration decide the encoding, as in bmlib's own tiers: UTF-8, UTF-16, ISO-8859-1 or US-ASCII. Anything else throws `JatsError.Encoding` |
| `bmlib_build_info() -> BmlibBuildInfo` | function | Which build this is (#493, #496): `version`, `commit` (40 hex digits, or `unknown` outside a git checkout), `dirty` (the Rust workspace held changes the commit does not) and `jats_output_version` (see *The contract the records keep*) |
| `bmlib_version() -> String` | function | The Rust workspace version (`0.7.0`), shared by bmlib and bmlib-ffi; the same for every commit of it, so it cannot identify a build: `bmlib_build_info()` can |
| `JatsArticle` and its parts | records | Owned FFI copies of `bmlib::fulltext::models`, field for field and in bmlib's order. Tables are HTML (`html_content`), as in bmlib |
| `retraction_status(doi, export, crossref, publication_types) -> RetractionVerdict` | function | bmlib#504's rule: `Retracted`, `Concern`, `Clear` or `Unchecked`, the deciding notice, and the lookups that did not answer. `export: nil` means the export was **not consulted**; `[]` means consulted, nothing found |
| `crossref_retraction_requests(dois, mailto) -> CrossrefRequests` | function | Batched Crossref URLs (50 DOIs, at most 4,000 characters) with the DOIs each covers; `unsendable` DOIs (a comma) get `crossref: nil` |
| `parse_crossref_retraction_response(status, body, requested_dois) -> [doi: CrossrefResult]` | function | `Served` (carrying its normalised DOI: `retraction_status` reads it as no answer for any other paper, #508), `NotKnown` or `Unreachable`, keyed by the normalised DOI (doi.org prefix stripped, lower-cased: the same strings as each batch's `dois`). A failed batch makes every DOI in it `Unreachable`. The app owns the transport and the pacing |
| `build_retraction_index(csv, data_as_of) -> RetractionIndexBuild`, `RetractionIndex` | function, object | The Retraction Watch export as one file: `to_bytes()` to store, `RetractionIndex.fromBytes` to reopen, `lookup(doi, pmid)` (`nil` = not consulted), `data_as_of()`, `notice_count()`. Throws `RetractionIndexError.Unusable` — read it as "not consulted". A download truncated on a row boundary still builds: compare `notice_count()` with the index it replaces |
| `PaperLibrary`, `LibraryScan` and their records | objects | The shared paper library (`bmlib::library`): `PaperLibrary.open(root:)` a folder (on iOS `library_open_in(picked)` for a fresh pick and `PaperLibrary.findIn(picked:)` for a resolved bookmark, below), then `scan`, `read` (digest checked), `save`, `recordUse`, `release`, `removeFile`, `removeFolder`. `scan()` gives a `LibraryScan` with `folders`, `problems`, `find(ids)`, `findDigest`, `group`, `usedBy`, and for an app's own lookup chain `newestSource(ids, kind)` and `listsUse(who, file)`. Throws `LibraryError`. See "The shared paper library" below |
| `paper_ids_canonical(pmid, doi, pmcid)`, `installation_new(app, id, label)` | functions | bmlib's validating constructors, to check values before storing them. Throw `LibraryError.BadIdentifier` / `.BadInstallation` |
| `library_ids(pmid, doi, pmcid)`, `paper_ids_contradiction(theirs, ours)` | functions | The full-text service's library rules for an app's own lookup chain (#784): a request's identifiers, each made canonical on its own (`LibraryIds`, never throws), and the first field on which two sets name different papers (`IdContradiction`) |
| `ForeignHttpClient`, `BmlibFullTextService` | sketch | **Behind the non-default `http-sketch` feature, so in no binary or binding the apps ship** (#492). The app's transport adapted to bmlib's `HttpClient`, and a probe of the round trip |

The error is `JatsError` in Swift (`JatsError.Xml(reason:)`) and
`JatsException` in Kotlin (`JatsException.Xml`), with four cases:

- **`Xml`**: the document is not well-formed.
- **`NestingTooDeep(depth, limit)`**: the document nests past 256 elements (see below).
- **`Resource`**: the parse thread could not start, so a later call may succeed.
- **`Encoding`**: the bytes are not text in an encoding bmlib reads. Only the
  `_bytes` functions throw it.

**A case added later breaks every exhaustive `switch` and `when`.** UniFFI
0.32.2 carries Rust's `#[non_exhaustive]` into its Rust scaffolding only, not
into the Swift or Kotlin it generates, so a new case is a breaking change and
goes out in a release that says so.

Error fields are named `reason`, never `message`: a `message` field collides
with Kotlin's `Throwable.message` and does not compile. No exported type is
named after one of the binding's imports (`Library`, `Pointer`, `Structure`)
or a Kotlin default import (`List`, `String`): the import shadows the type, or
the type the default, and the Android build breaks. CI's `ffi` job runs
`scripts/check_kotlin_binding_names.py` over the generated binding.

### The shared paper library

The contract is bmlib's `tests/fixtures/library_cases.json` and the sample
library `tests/fixtures/library/sample/`. This crate's tests
(`src/library_tests.rs`) run the fixture's identifier, installation, open,
`open_in`, scan, find, find_digest, group, read, `save_scenarios`,
`component` and (Unix only) `special_entries` cases through the FFI. The two
other sections, `folder_names` and `records`, test functions the FFI does not
export. The rules are bmlib's manual (`docs/manual/library.md`).

- **Every `PaperLibrary` call but `root` does disk I/O on the calling thread.**
  Call them off the main thread.
- **On iOS the user picks a folder, and bmlib says which folder is the
  library** (#1009), so that two apps come to the same one: `picked` if it
  holds the marker, else its folder `Paper library`, else that folder is made.
  Call `library_open_in(picked)` after a pick and tell the user whether
  `made` is set (a second app that made a library instead of finding the first
  app's has picked another folder). Keep the bookmark of the picked folder,
  and after resolving it call `PaperLibrary.findIn(picked:)`, which never makes
  a library: one that is gone is an error to show, not an empty library.
- **`root` is a path.** On Apple platforms, it is the path of the resolved
  security-scoped bookmark. The app keeps the bookmark's access for as long as
  it uses the library.
- **What comes in is validated.** Identifiers go through
  `PaperIds::canonical`, so raw values (`"00111"`, a `doi.org` URL) are
  accepted and come back canonical. An installation goes through
  `Installation::new`. A refusal throws `BadIdentifier` or
  `BadInstallation`, and nothing is written.
- **A `LibraryScan` is a snapshot.** Scan again after a save.
- **Store `sha256` and `kind`** of a saved file's `FileRef`. Find the file
  again with `findDigest(sha256:kind:)` in the library at hand: the same
  bytes saved as two kinds are two files, and without the kind the first kind
  present is returned (#767). A digest that is not 64 lowercase
  hex digits throws `BadIdentifier` (field `sha256`), where bmlib's own
  `find_digest` finds nothing, so a mis-stored digest does not read as "not in
  the library". `usedBy` and `release` refuse it the same way.
- **`usedBy` is `null` for a folder the scan did not find.** Otherwise it is a
  `FileUsers`: the `installations` whose record lists the file, and
  `complete`, which is `false` when the folder holds a record the scan did not
  count (unreadable, newer, misnamed, not downloaded, or being written; see
  `problems`). Say so before offering to remove a file when it is `false`.
- **`LibraryProblem.BidiControl`** names a record (`file`) whose `title`,
  `first_author` or `origin` (`field`) held a bidirectional control as
  stored (#865). The record is counted and read with a space there, so
  `complete` stays `true`; show the problem, since such text may have been
  written to read as another paper.
- **Nothing is deleted automatically.** `removeFile` and `removeFolder` are
  for the user's manual clear only.
- **`LibraryError`'s text is bmlib's wording**, fit to show the user. Its
  `Display` is exported. Kotlin's `toString()` returns it (not `message`,
  which is UniFFI's list of the fields). In Swift, UniFFI
  0.32.2 generates `description` without declaring the conformance. The `Bmlib`
  package declares it (`apple/Extensions.swift`), so `errorDescription` and
  `localizedDescription` read as bmlib's text. An app that compiles
  `bmlib_ffi.swift` itself adds
  `extension LibraryError: CustomStringConvertible {}`, and removes it when it
  moves to the package.
- `group()`'s indices are `Int32` / `Int`, which is what Kotlin indexes a
  list with (see *The contract the records keep*).
- `FullTextService`'s use of a library (`with_library`) is not exposed: the
  FFI's service is the sketch above. An app with its own lookup chain (Swift's
  `FullTextService` in BioMedLit) reads by the service's rules instead (#784):
  `libraryIds` for the request's identifiers, `LibraryScan.newestSource` for
  the file it may serve (then `read`, digest checked), `paperIdsContradiction`
  on a library JATS's own identifiers (`parseJats`, then `libraryIds`) against
  the request's, and `listsUse` before `recordUse`.

### Retraction status

The contract is bmlib's `tests/fixtures/retraction_status.json`; the apps'
suites are to assert against the same file. Unlike the JATS records, the retraction
types use **optionals** for absent values: an undated notice is not one dated
`""`, and an export that was not consulted (`nil`) is not one that found
nothing (`[]`). `parse_crossref_retraction_response` takes the HTTP status as
an `Int32` / `Int`; a value that is no HTTP status (negative, or past 65,535)
makes every DOI of the batch `Unreachable`.

### The contract the records keep

- **An empty string means the document did not deposit the value.** Nothing
  is invented: no derived title, no numbered label, no formatted citation.
  Only the hrefs (`graphic_url`) are optional. A record's doc comments say what
  each field's empty value means; `has_body`, `citation` and `affiliations` are
  the ones to read before using.
- **An absent argument is `nil` / `null`** (#496): `known_pmc_id`, and every
  optional argument of the library and retraction functions. The empty-string
  rule above is for a record's field, where it follows bmlib's own model.
- **Every integer is signed** (#496). A count, a size or a version is an
  `Int64` / `Long`; an HTTP status or an index into a list is an `Int32` /
  `Int`. Kotlin's unsigned types do not mix with its others. A negative size
  in a `RetractionWatchCopy` passed back is refused as `BadName`. CI's `ffi`
  job fails on a Kotlin binding that exports an unsigned type.
- **`jats_output_version` says when to parse again** (#496). It is bumped
  with every change that can move what `parse_jats` returns, so an app that
  keeps parsed articles stores it beside them and parses again when
  `bmlib_build_info()` reports another. The commit cannot say that: most
  commits leave the reader alone. A test pins it to a digest of the reader's
  code (`jats_reader.rs`, `jats_text.rs`, `models.rs`), so a change there
  fails until someone decides whether the output can have moved.
- **The Retraction Watch store's types carry its name** (#496):
  `RetractionWatchCopy`, `RetractionWatchRecord`, `RetractionWatchProblem`,
  `RetractionWatchListing`, `RetractionWatchRead`, `RetractionWatchRemoval`
  and `RetractionWatchFailedRemoval`. Swift and Kotlin have one flat namespace
  for the binding's types.
- **Fields are only ever appended.** The Kotlin data classes destructure by
  position and the Swift memberwise initialisers take fields in order. A field
  bmlib adds to its model fails to compile in `src/lib.rs` until it is carried
  across or named as left behind, and `src/tests.rs` holds the values to
  bmlib's own, over a fixture with every field set and over the JATS
  corpus bmlib's reader is held to Python on.

### Nesting depth

The XML reader and bmlib's walk over its tree each recurse once per element.
A stack overflow is not a panic: it kills the app, and no error can report it.
So a document nesting more than **256** elements is refused before parsing.
The deepest article measured nests 43: `PMC12162105`, among the 97,909 in
PMC's `PMC012xxxxxx` baseline package. The parse runs on a thread of its own,
with a stack sized for that depth, so the caller's stack size does not matter.
bmlib's own Rust entry points are not guarded yet (#495).

## Features and profile

- `bmlib` is a dependency **without default features**, so neither the
  bundled SQLite (`sqlite`) nor `ureq`/rustls (`http-ureq`) is compiled. The
  apps own their storage and their transport. This holds for a `-p bmlib-ffi`
  build, which is what every command here runs. A workspace-wide `cargo build`
  also builds the `bmlib` member with its defaults, and feature unification
  then links them in here too.
- `full` turns both back on. Nothing exported needs them; it exists so the
  saving can be measured.
- `bindgen` builds the two generator binaries (`uniffi-bindgen`,
  `uniffi-bindgen-swift`).
- `http-sketch` compiles the HTTP callback sketch (#492). Off by default.
- Ship with `--profile release-ffi` (workspace `Cargo.toml`): fat LTO,
  `opt-level = "s"`, symbols stripped. `panic` stays `unwind`, so UniFFI turns
  a Rust panic in a function returning `Result` into a foreign error instead
  of a crash. Swift calls a non-throwing function (`bmlib_version`) with
  `try!`, so a panic there still traps.

UniFFI is pinned exactly (`=0.32.2`). The generated bindings check the
library's checksums at first call, so the bindings and the binary must come
from the same source revision and the same UniFFI version. The bindings are
generated from the host `--release` build, and the shipped slices are the
`release-ffi` build of the same revision.

The crate needs Rust 1.88 (its own `rust-version`, above the workspace's 1.85):
uniffi's `cargo_metadata` needs 1.86, and the `bindgen` feature's askama needs
1.88.

## Building

Run everything from `rust/`.

### Prerequisites

```bash
rustup target add aarch64-apple-ios aarch64-apple-ios-sim x86_64-apple-ios \
                  aarch64-apple-darwin x86_64-apple-darwin          # Apple
# Apple also needs Xcode's command-line tools (xcodebuild, lipo,
# install_name_tool, strip, dwarfdump) and python3, which the script uses.
rustup target add aarch64-linux-android x86_64-linux-android        # Android
cargo install cargo-ndk                                              # Android
export ANDROID_NDK_HOME=~/Library/Android/sdk/ndk/<version>          # Android
```

### Apple: xcframework + Swift bindings

```bash
bmlib-ffi/scripts/build-xcframework.sh <out-dir>            # dynamic frameworks (default)
bmlib-ffi/scripts/build-xcframework.sh <out-dir> --static   # static libraries, for comparison
```

The script builds in a temporary directory and replaces `<out-dir>`'s contents
only once everything has succeeded. Every slice is built through
`bmlib-ffi/scripts/with-remapped-paths.sh`, which remaps the bmlib checkout,
`CARGO_HOME` and the toolchain's sysroot to fixed paths (#490). So no builder's
home directory is compiled into a slice, and two checkouts at different paths
build the same bytes, which a CI rebuild-and-compare guard needs. It reads cargo's target directory from
`cargo metadata`, so `CARGO_TARGET_DIR` is honoured.

Writes `<out-dir>/BmlibFFI.xcframework` (slices `ios-arm64`,
`ios-arm64_x86_64-simulator`, `macos-arm64_x86_64`; minimum iOS 17.0, macOS
14.0) and `<out-dir>/Swift/bmlib_ffi.swift`. A consumer adds the xcframework as
a `binaryTarget` named `BmlibFFI` and compiles the Swift file in a target that
depends on it (bmlibrarian_lite: `Packages/BioMedLit`, target `BmlibCore`).

The macOS slice is universal because an app's macOS archive builds arm64 and
x86_64; an arm64-only slice fails the x86_64 link.

Each dynamic slice carries its dSYM, `<slice>/dSYMs/BmlibFFI.framework.dSYM`,
so an app's archive includes it and a crash in bmlib symbolicates to a file
and line. The script builds with `debug = "line-tables-only"` and
`split-debuginfo = "packed"`, set through `CARGO_PROFILE_RELEASE_FFI_*`
variables rather than in `Cargo.toml`, so the Android `.so` (same profile) is
unchanged; rustc writes the dSYM before the profile's strip, and the shipped
dylibs stay stripped. Before packaging, the script checks that each slice's
dSYM has the framework binary's UUIDs, since `xcodebuild` accepts one that
does not. ld hashes its debug map, which names every object file, into the
dylib's UUID; the link passes `-oso_prefix .` so those names are relative to
the workspace, and two checkouts at different paths get the same UUID (with a
target directory outside `rust/` they stay absolute). Measured 2026-11-11 on
this source: about 5.3 MB per architecture (26.5 MB for the five; 6.5 MB
gzipped). The `--static` variant is built without debug info and carries no
dSYM.

Dynamic frameworks are the default because the committed artifact is an order
of magnitude smaller. The stripped static archives carry every dependency's
objects until the app's linker dead-strips them. The totals are under
"Sizes".

### The Retraction Watch export

`PaperLibrary.retractionWatch()` (or `RetractionWatchStore.at(dir)` in the
app's own storage without a library) is the export's folder: `list`, `save`,
`read` (digest-checked; build the lookup with `RetractionIndex` from
`RetractionWatchRead.bytes`), `recordUse` and `removeUnused`. Every call does disk I/O
on the calling thread. `src/retraction_watch_tests.rs` runs the scenarios of
bmlib's `tests/fixtures/library_retraction_watch.json` through the FFI.

### Android: .so files + Kotlin bindings

```bash
bmlib-ffi/scripts/with-remapped-paths.sh \
    cargo ndk -t arm64-v8a -t x86_64 -p 26 -o <jniLibs-dir> \
    build -p bmlib-ffi --profile release-ffi

cargo build -p bmlib-ffi --features bindgen --lib --bins --release
./target/release/uniffi-bindgen generate --no-format \
    --library target/release/libbmlib_ffi.dylib --language kotlin --out-dir <dir>
```

Kotlin settings (package `org.bmlib.ffi`, Android cleaner) are in
`uniffi.toml`. The bindings use JNA: an app depends on
`net.java.dev.jna:jna:<v>@aar`, JVM unit tests on the plain JAR, with the host
build of this crate on `jna.library.path`. bmlibrarian_lite's
`app/build.gradle.kts` runs both cargo steps as Gradle tasks when it is given a
bmlib checkout (`bmlib.dir` / `BMLIB_DIR`). Run the `.so` build through
`with-remapped-paths.sh`, as above, for the same reason as the Apple slices.

### Bindings from the host build

`uniffi-bindgen` and `uniffi-bindgen-swift` read the UniFFI metadata out of a
built library ("library mode"). Use the unstripped host build:
`target/release/libbmlib_ffi.dylib` on a macOS host, or `libbmlib_ffi.so` on
Linux. The `release-ffi` slices are symbol-stripped.

### Trying it from Python

The same generator writes Python bindings, which is the quickest way to look at
what the reader returns without building an app:

```bash
./target/release/uniffi-bindgen generate --library target/release/libbmlib_ffi.dylib \
    --language python --out-dir /tmp/py && cp target/release/libbmlib_ffi.dylib /tmp/py/
python3 -c 'import sys; sys.path.insert(0, "/tmp/py"); import bmlib_ffi; \
    print(bmlib_ffi.parse_jats(open("article.xml").read()).title)'
```

### The packages

`package-swift.sh` turns `build-xcframework.sh`'s output into the two zips, and
`build-android.sh` builds the AAR; both also run in CI. Each output is then used
as an app would: `smoke-swift.sh` runs `apple/smoke` against the unpacked
package and links it for iOS, and `build-android.sh` runs
`android/src/test` on this machine's build and `scripts/check_aar.py` on the
AAR. A build from uncommitted changes under `rust/` fails those tests, so commit
first.

```bash
cargo install cargo-about --version 0.9.3 --locked --features cli    # both
bmlib-ffi/scripts/build-xcframework.sh <xcf> && bmlib-ffi/scripts/package-swift.sh <xcf> <dest>
ANDROID_HOME=~/Library/Android/sdk GRADLE=<gradle 8.13> bmlib-ffi/scripts/build-android.sh <dest>
```

- **A new dependency under a licence `about.toml` does not list fails the
  build.** Read the licence, then list it.
- **`apple/PrivacyInfo.xcprivacy` is a statement to Apple** about why the binary
  calls `stat`, `fstat` and `lstat`. After adding a dependency, look for other
  required-reason calls with `nm -u` on a slice.
- **`android/` stays on maven-publish 0.35.0 and Kotlin 2.0.21**: later plugins
  need Kotlin 2.2, and an app's older compiler cannot read a much newer
  library.

## Publishing

`.github/workflows/release-ffi.yml` runs when a bmlib release is published. It
builds from the release's commit, attaches the three files, pushes one commit
and one tag to [hherb/bmlib-swift](https://github.com/hherb/bmlib-swift), and
uploads to Maven Central **once the maintainer approves** the `maven-central`
environment. A pull request that touches what the binary is built from runs the
same builds and publishes nothing.

- **Nothing published is replaced and no version is used twice.** A crate version
  belongs to the first release tag that carried it. A later release with the same
  crate version publishes nothing here and says so, whatever changed in the Rust.
  To ship a fix, bump the crate's version; **bump the minor version if the
  interface breaks**.
- **A release that stopped half-way**:
  `gh workflow run release-ffi.yml --ref vX.Y.Z`. It publishes only what is
  missing. Re-running the failed jobs instead can fail, since they keep the first
  run's list of what was missing.
- **Before the release**: take `files-apple` and `files-android` from the release
  pull request's run and try them in bmlibrarian_lite. CI runs nothing on
  an Android device or emulator.

Once, before the first release (the maintainer's, since it handles keys):

1. **Maven Central**: at central.sonatype.com add the namespace `org.bmlib`,
   verify it with the TXT record on `bmlib.org`, and generate a user token.
   Keep the domain registered.
2. **A signing key**: `gpg --full-generate-key`, then
   `gpg --keyserver keys.openpgp.org --send-keys <id>`. Keep a copy of the key
   and its passphrase somewhere safe.
3. **A deploy key**: `ssh-keygen -t ed25519 -f bmlib-swift-key -N ""`; its
   `.pub` goes to bmlib-swift, *Settings, Deploy keys*, with write access.
4. **Two environments in hherb/bmlib**, *Settings, Environments*:
   - `bmlib-swift` with the secret `BMLIB_SWIFT_DEPLOY_KEY` (the private key);
   - `maven-central`, **with yourself as required reviewer**, and the secrets
     `MAVEN_CENTRAL_USERNAME` and `MAVEN_CENTRAL_PASSWORD` (the token's two
     halves), `SIGNING_KEY` (`gpg --armor --export-secret-keys <id>`) and
     `SIGNING_PASSWORD`.
5. **Try it**: `gh workflow run release-ffi.yml -f maven_trial=true` (on `main`).
   It uploads for validation only; **drop the deployment** in the portal afterwards, do not
   publish it.

## Sizes

### The xcframework, at this revision

Measured 2026-10-18 by running `build-xcframework.sh` (dynamic, then
`--static`) on an Apple-silicon Mac, with sizes from `stat -f %z` and
`du -sk`. Re-derive them by running the script again:

| | Dynamic frameworks | Static archives (stripped) |
|---|---|---|
| `ios-arm64` | 634,104 bytes | 10,303,368 bytes |
| `ios-arm64_x86_64-simulator` (two architectures) | 1,245,272 bytes | 20,335,624 bytes |
| `macos-arm64_x86_64` (two architectures) | 1,278,536 bytes | 20,786,680 bytes |
| Whole xcframework (`du -sk`) | 3,192 KiB | 50,312 KiB |

The table predates the dynamic slices' dSYMs, which add about 26.5 MB (above).

What the dynamic xcframework costs in git is a delta: about 0.8 MB packed per
bmlib bump, because the slices delta-compress (bmlibrarian_lite's record, below).

### Per architecture, and in an app (bmlibrarian_lite's measurement)

These are from bmlibrarian_lite's `doc/cross_platform/bmlib_sync/uniffi_spike.md`
§3 (2026-10-17, `release-ffi`, stripped, at the spike's first revision), and
are not re-derivable from this repository. The Android figures need
bmlibrarian_lite's Gradle build. The static column predates the universal macOS
slice, which is why it has no macOS x86_64 entry and why its total (39 MB) is
below the 49 MiB above.

| Slice | Dynamic library | Static archive (stripped) |
|---|---|---|
| iOS arm64 | 0.67 MB (0.72 MB with `full`) | 10.4 MB (16.2 MB with `full`) |
| iOS simulator arm64 | 0.67 MB | 10.4 MB |
| iOS simulator x86_64 | 0.64 MB | 10.1 MB |
| macOS arm64 | 0.67 MB | 10.4 MB |
| macOS x86_64 | 0.64 MB | — |
| Android arm64-v8a | 0.82 MB (0.89 MB with `full`) | — |
| Android x86_64 | 0.87 MB (0.94 MB with `full`) | — |

bmlibrarian_lite's stub iOS app links the library statically with
`-dead_strip`. There it adds 0.65 MB (0.71 MB with `full`), for the iOS arm64,
simulator and macOS arm64 builds that record measured. So the trim saves only
about 50 KB in the shipped app. What it really saves is the C (SQLite) and
assembly (ring) cross-builds, and 6 MB per static slice.
