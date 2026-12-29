# FFI distribution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** each bmlib release also publishes bmlib-ffi as release files, a Swift package (`hherb/bmlib-swift`) and an Android library (`org.bmlib:bmlib-android`).

**Architecture:** shell scripts under `rust/bmlib-ffi/scripts/` build and package; one Python script, `scripts/release_ffi.py`, makes every decision (version, what is missing, the manifest) and is unit-tested; `.github/workflows/release-ffi.yml` only calls them. Every script runs on a developer's Mac as it does in CI.

**Tech Stack:** Rust + UniFFI 0.32.2, SwiftPM tools 5.9, Gradle 8.13, Android Gradle Plugin 8.13.2, Kotlin 2.0.21, vanniktech maven-publish 0.35.0, cargo-ndk 3.5.4, cargo-about 0.9.3, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-29-ffi-distribution-design.md`

## Global Constraints

- Every output carries the **crate's** version (`rust/Cargo.toml`), never Python's.
- Bindings and binaries come from one commit; a build whose `bmlib_build_info()` is dirty or names another commit is refused.
- Nothing published is replaced, and no version number is used twice.
- Names: files `BmlibFFI-<v>.xcframework.zip`, `BmlibSwift-<v>.zip`, `bmlib-android-<v>.aar`; product and module `Bmlib`; binary target `BmlibFFI`; Kotlin package `org.bmlib.ffi`; Swift tags without `v`.
- iOS 17.0, macOS 14.0, `minSdk` 26, ABIs `arm64-v8a` and `x86_64`, NDK 29.0.14206865, JNA 5.19.1, Rust 1.98.0 in CI.
- **maven-publish stays at 0.35.0**: 0.36.0 and later need Kotlin 2.2 and Gradle 9, and Kotlin 2.0.21 is bmlibrarian_lite's.
- AGPL-3.0-or-later with no exception; AGPL header on every new source file.
- Generated files under `rust/` are gitignored: `build.rs` calls the build dirty otherwise.
- Third-party actions are pinned to a commit. Inputs reach shell through `env:`, never `${{ }}` inside `run:`.
- `release.yml` is not touched.

## Review Focus

1. A Python-only release (crate version already out): the workflow is green, publishes nothing and says so. (Task 1)
2. Swift is out and Maven was refused: naming the tag publishes Maven alone. (Task 1)
3. A version used on Maven or bmlib-swift with no release files behind it: refused, not completed. (Task 1)
4. The zip flattens the macOS framework's symlinks, so an app fails to sign: the unpacked zip still has them. (Task 3)
5. A shrunk Android release build strips JNA and crashes at the first call: the keep rules are in the AAR. (Task 4)

---

### Task 1: `scripts/release_ffi.py`, the decisions

**Files:** Create `scripts/release_ffi.py`, `tests/test_release_ffi.py` (loads the script by path, as `tests/test_check_kotlin_binding_names.py` does).

**Interfaces — produces:**

```python
class ReleaseError(Exception): ...          # message is shown as the CI error

@dataclass(frozen=True)
class Published:
    files: Mapping[str, frozenset[str]]     # release tag -> its attached file names
    swift_tags: frozenset[str]
    on_maven: bool

@dataclass(frozen=True)
class Plan:
    files: tuple[str, ...]                  # file names still to attach
    swift: bool
    maven: bool
    note: str

def crate_version(cargo_toml: str) -> str           # [workspace.package] version, via tomllib
def file_names(version: str) -> tuple[str, str, str]
def plan_release(version: str, tag: str, published: Published) -> Plan
def package_manifest(version: str, *, url: str | None, checksum: str | None) -> str
```

CLI: `version`; `plan --tag vX.Y.Z` (reads GitHub through `gh api`, Maven by a HEAD on `https://repo1.maven.org/maven2/org/bmlib/bmlib-android/<v>/bmlib-android-<v>.pom`; writes `files`, `swift`, `maven` and `version` to `$GITHUB_OUTPUT`, the note to stdout and `$GITHUB_STEP_SUMMARY`); `manifest --url U --checksum C` or `manifest --local`.

- [ ] **Step 1: Write the failing tests**

```python
V = "0.7.0"
FILES = release_ffi.file_names(V)
NOTHING = Published(files={}, swift_tags=frozenset(), on_maven=False)

def test_a_new_version_publishes_everything():
    p = plan_release(V, "v0.16.0", NOTHING)
    assert (p.files, p.swift, p.maven) == (FILES, True, True)

def test_a_python_only_release_publishes_nothing():      # even where a bad Swift tag was deleted
    out = Published({"v0.16.0": frozenset(FILES)}, frozenset(), True)
    p = plan_release(V, "v0.16.1", out)
    assert (p.files, p.swift, p.maven) == ((), False, False)
    assert "v0.16.0" in p.note

def test_a_half_finished_release_publishes_what_is_missing():
    out = Published({"v0.16.0": frozenset(FILES)}, frozenset({V}), False)
    p = plan_release(V, "v0.16.0", out)
    assert (p.files, p.swift, p.maven) == ((), False, True)

def test_missing_files_alone_are_attached():
    out = Published({"v0.16.0": frozenset(FILES[:1])}, frozenset(), False)
    assert plan_release(V, "v0.16.0", out).files == FILES[1:]

@pytest.mark.parametrize("out", [
    Published({}, frozenset({V}), False), Published({}, frozenset(), True)])
def test_a_used_version_without_files_is_refused(out):
    with pytest.raises(ReleaseError, match="new crate version"):
        plan_release(V, "v0.16.0", out)

@pytest.mark.parametrize("tag", ["0.16.0", "v0.16", "v0.16.0; rm -rf /", "main", "v0.16.0\n"])
def test_a_tag_that_is_no_release_tag_is_refused(tag): ...   # ReleaseError

def test_the_manifest_with_a_url():      # contains url:, checksum:, .iOS(.v17), .macOS(.v14), first line "// swift-tools-version: 5.9"
def test_the_local_manifest():           # contains path: "BmlibFFI.xcframework", no url
def test_a_url_without_a_checksum_is_refused(): ...          # ReleaseError
def test_the_workspace_version_is_read():
    assert crate_version('[workspace.package]\nversion = "0.7.0"\n') == "0.7.0"
    assert re.fullmatch(r"\d+\.\d+\.\d+", crate_version(REAL_CARGO_TOML.read_text()))
```

Also, with `subprocess.run` and the HTTP call stubbed: a Maven answer of 200 is published, 404 is not, **anything else raises `ReleaseError`** (a failed lookup must not read as "not published"); a failing `gh` raises.

- [ ] **Step 2:** `uv run pytest tests/test_release_ffi.py -q` → fails, no such script.
- [ ] **Step 3:** Implement. The owner of a version is the release tag holding any of its files. `bmlib-swift` not existing yet (404) counts as no tags; any other error raises.
- [ ] **Step 4:** Tests pass; `uvx ruff@0.15.20 check . && uvx ruff@0.15.20 format --check .`.
- [ ] **Step 5:** Commit `feat(ffi): decide what a release still has to publish`.

### Task 2: Privacy manifest and third-party notices

**Files:** Create `rust/bmlib-ffi/apple/PrivacyInfo.xcprivacy`, `rust/bmlib-ffi/about.toml`, `rust/bmlib-ffi/about.hbs`, `rust/bmlib-ffi/scripts/notices.sh`. Modify `rust/bmlib-ffi/scripts/build-xcframework.sh`.

**Interfaces — produces:** `notices.sh <out-file>`; every dynamic slice holds `PrivacyInfo.xcprivacy`.

- [ ] **Step 1:** In `build-xcframework.sh`, before the final move, add a check that fails unless every dynamic slice has the manifest: `ios-*/BmlibFFI.framework/PrivacyInfo.xcprivacy` and `macos-*/BmlibFFI.framework/Versions/A/Resources/PrivacyInfo.xcprivacy`. Run the build; it fails.
- [ ] **Step 2:** Write the manifest: `NSPrivacyTracking` false, empty `NSPrivacyTrackingDomains` and `NSPrivacyCollectedDataTypes`, one accessed type `NSPrivacyAccessedAPICategoryFileTimestamp` with `C617.1` and `3B52.1`. Copy it in `shallow_framework` and `deep_framework`. `plutil -lint` it.
- [ ] **Step 3:** Run again; it passes. Confirm with `nm -u` that no other required-reason symbol is imported (`mach_absolute_time`, `statfs`, `statvfs`, `getattrlist`).
- [ ] **Step 4:** `about.toml`: `accepted` lists exactly the licences the shipped targets use (AGPL-3.0-or-later, Apache-2.0, MIT, MPL-2.0, Unicode-3.0, BSL-1.0, Zlib and Unlicense only where chosen), `targets` the five Apple and two Android triples, build and dev dependencies ignored. `about.hbs` prints plain text: licence, crates with their repository URL, licence text.
- [ ] **Step 5:** `notices.sh` runs `cargo about generate --locked --fail`. Check: the output names `uniffi_core` and `MPL-2.0`; removing MPL-2.0 from `accepted` makes it exit non-zero; restore.
- [ ] **Step 6:** Commit `feat(ffi): ship a privacy manifest and third-party notices`.

### Task 3: The Swift package

**Files:** Create `rust/bmlib-ffi/apple/README.md`, `rust/bmlib-ffi/apple/Extensions.swift`, `rust/bmlib-ffi/apple/smoke/{Package.swift,Tests/SmokeTests/SmokeTests.swift}`, `rust/bmlib-ffi/scripts/package-swift.sh`, `rust/bmlib-ffi/scripts/smoke-swift.sh`.

**Interfaces — consumes** Task 1's `version` and `manifest --local`, Task 2's `notices.sh`, `build-xcframework.sh <out>`. **Produces** `package-swift.sh <xcframework-out> <dest>` (writes the two zips) and `smoke-swift.sh <package-dir> <version> <commit>`.

- [ ] **Step 1: Write the smoke test**

```swift
func testTheBuildIsTheOneExpected() {
    let info = bmlibBuildInfo()
    XCTAssertEqual(info.version, env("BMLIB_EXPECT_VERSION"))
    XCTAssertEqual(info.commit, env("BMLIB_EXPECT_COMMIT"))
    XCTAssertFalse(info.dirty)
}
func testParsesAnArticle() throws {
    XCTAssertEqual(try parseJatsBytes(xml: article).title, "A <smoke> test")   // deposited as &lt;smoke&gt;
}
func testALibraryErrorReadsAsBmlibsText()  // String(describing:) equals localizedDescription, not the case's name
```

A missing `BMLIB_EXPECT_*` fails the test. The smoke `Package.swift` takes the package folder from `BMLIB_PACKAGE_DIR`; SwiftPM's identity is that folder's last component.

- [ ] **Step 2:** Run it with no package → fails to resolve.
- [ ] **Step 3:** `package-swift.sh` lays out `BmlibSwift/` (`Package.swift`, `Sources/Bmlib/{bmlib_ffi,Extensions}.swift`, `BmlibFFI.xcframework`, `README.md`, `LICENSE`, `THIRD-PARTY-NOTICES.txt`) and zips with `zip -qry`. `Extensions.swift` holds `extension LibraryError: CustomStringConvertible {}`. It then unpacks both zips and fails unless `macos-*/BmlibFFI.framework/BmlibFFI` is still a symbolic link and `codesign --sign - ` accepts the framework.
- [ ] **Step 4:** `smoke-swift.sh` runs `swift test` on macOS, then `xcodebuild build-for-testing` for `generic/platform=iOS Simulator` and `generic/platform=iOS` with `CODE_SIGNING_ALLOWED=NO`.
- [ ] **Step 5:** Commit first (a dirty tree is refused), build, package, run the smoke test on the *unpacked zip* → passes. Edit a file under `rust/` and rebuild → the dirty check fails; restore.
- [ ] **Step 6:** Commit `feat(ffi): package the xcframework as a Swift package`.

### Task 4: The Android library

**Files:** Create `rust/bmlib-ffi/android/{settings.gradle.kts,build.gradle.kts,gradle.properties,consumer-rules.pro,.gitignore}`, `rust/bmlib-ffi/android/src/test/kotlin/org/bmlib/ffi/SmokeTest.kt`, `rust/bmlib-ffi/scripts/build-android.sh`, `scripts/check_aar.py`, `tests/test_check_aar.py`.

**Interfaces — produces** `build-android.sh <dest>` (fills the gitignored `android/generated/{kotlin,jniLibs,host}`, runs the unit tests, writes `<dest>/bmlib-android-<v>.aar`); `check_aar.problems(aar: Path) -> list[str]`, exit 1 when any.

- [ ] **Step 1: Tests for `check_aar.py`**, over small zips built in `tmp_path` with hand-made ELF64 headers: a good AAR has no problems; each of these is named: `jni/x86_64/libbmlib_ffi.so` missing, an extra ABI, a `PT_LOAD` alignment of 4096, `proguard.txt` without `-keep class com.sun.jna.** { *; }`, `classes.jar` without `org/bmlib/ffi/`, no notices file.
- [ ] **Step 2:** Run → fail. Implement with `zipfile` and `struct`. Run → pass.
- [ ] **Step 3:** `SmokeTest.kt`: the three assertions of Task 3's smoke test in Kotlin (JUnit 4; the last on `toString()`), reading the same two variables, `jna.library.path` set to `generated/host`.
- [ ] **Step 4:** The Gradle project: namespace `org.bmlib.ffi`, `compileSdk` 36, `minSdk` 26, Java 17, `api("net.java.dev.jna:jna:5.19.1@aar")`, tests on the plain jar; `consumer-rules.pro` is bmlibrarian_lite's four rules (its `app/proguard-rules.pro:60-63`). `mavenPublishing`: `AndroidSingleVariantLibrary("release", sourcesJar = true, publishJavadocJar = true)`, coordinates `org.bmlib:bmlib-android:<-PbmlibVersion>`, POM with AGPL-3.0-or-later, developer `hherb` by GitHub URL and **no email**, SCM on `github.com/hherb/bmlib`. Signing only when `signingInMemoryKey` is set.
- [ ] **Step 5:** `build-android.sh`: `.so` files through `with-remapped-paths.sh cargo ndk`, the host library and Kotlin from the unstripped host build, `check_kotlin_binding_names.py`, Gradle `testReleaseUnitTest assembleRelease`, then `check_aar.py`. It fails if the test report shows no test run or one skipped. It uses `gradle` from the path and refuses any version but 8.13.
- [ ] **Step 6:** Run it, then `publishToMavenLocal -Dmaven.repo.local=<temp>`; the folder holds the `.aar`, `.pom`, `-sources.jar` and `-javadoc.jar`, and the POM lists JNA with `<type>aar</type>`.
- [ ] **Step 7:** Commit `feat(ffi): an Android library for Maven Central`.

### Task 5: The workflow

**Files:** Create `.github/workflows/release-ffi.yml`, `rust/bmlib-ffi/scripts/publish-swift.sh`.

**Interfaces — consumes** everything above. `publish-swift.sh <version> <tag> <clone-dir>` changes only the clone; the push is its last command.

- [ ] **Step 1:** Triggers: `release: published`; `pull_request` on `rust/bmlib/src/**`, `rust/bmlib/Cargo.toml`, `rust/bmlib-ffi/**`, `rust/Cargo.toml`, `rust/Cargo.lock`, `scripts/release_ffi.py`, `scripts/check_aar.py`, the workflow itself; `workflow_dispatch` with `tag` (string, empty by default) and `maven_trial` (boolean, false). Permissions `contents: read`; a concurrency group that is cancelled only for pull requests.
- [ ] **Step 2:** Jobs:

| Job | Runner | Condition, beyond its needs |
|---|---|---|
| `check` | ubuntu | release, or dispatch with a tag; elsewhere it outputs "build only" |
| `build-apple` | macos-15 | something is to be built |
| `build-android` | ubuntu | the same |
| `attach` | ubuntu, `contents: write` | `plan.files` not empty; `gh release upload` **without** `--clobber` |
| `publish-swift` | macos-15, environment `bmlib-swift` | `plan.swift`, and `attach` succeeded or was skipped |
| `publish-maven` | ubuntu, environment `maven-central` | `plan.maven` → `publishAndReleaseToMavenCentral`; or `maven_trial` → `publishToMavenCentral`, which stops at Central's validation |

Both builds check out one commit, passed on by `check`. Secrets: `BMLIB_SWIFT_DEPLOY_KEY`; `MAVEN_CENTRAL_USERNAME`, `MAVEN_CENTRAL_PASSWORD`, `SIGNING_KEY`, `SIGNING_PASSWORD`.
- [ ] **Step 3:** `publish-swift.sh`: refuse an existing tag; download both zips from their public addresses; `swift package compute-checksum`; write `Package.swift` with the address; run `smoke-swift.sh` on the clone; commit, tag `<version>`, `git push --atomic origin HEAD:main refs/tags/<version>`. Test it with a `BMLIB_FILES_DIR` override against a bare local repository in the scratch folder: the first run pushes one commit and one tag, the second is refused and pushes nothing.
- [ ] **Step 4:** Lint with `actionlint`. Commit `ci(ffi): build on pull requests, publish on release`. Push the branch, open the PR; both builds must be green there before the PR is called ready.

### Task 6: Documentation

**Files:** Modify `rust/bmlib-ffi/README.md`, `rust/bmlib-ffi/Cargo.toml` and `src/lib.rs` ("SPIKE"), `CHANGELOG.md`, `rust/bmlib/CHANGELOG.md`, `ROADMAP.md`, `HANDOVER.md`, `HANDOVER_RUST.md`, `CLAUDE.md` (test mapping).

- [ ] **Step 1:** The FFI README opens with *Use it in an app* (the spec's two snippets, the local-folder way, the licence in one plain sentence) and gains *Publishing*: the triggers, finishing a release, the first-time set-up in order (namespace TXT record, token, GPG key, deploy key, two environments), and the trial in bmlibrarian_lite.
- [ ] **Step 2:** HANDOVER: this branch, what is owed by the maintainer, that a breaking FFI change bumps the crate's minor version, and the release recipe's new step. Prune it towards 500 lines.
- [ ] **Step 3:** Full gate, in parallel where independent: the Python suite with PostgreSQL required, ruff, mypy, the oracle check, `cargo fmt`, clippy, `cargo test -p bmlib-ffi`.
- [ ] **Step 4:** Commit `docs(ffi): how to use and publish the packages`; push; update the PR body.

## Outside this plan

Creating `hherb/bmlib-swift` (with one initial commit, so the clone has a `main`) waits for the maintainer's word. The accounts, keys and environments are the maintainer's. The first real publication is the next release.
