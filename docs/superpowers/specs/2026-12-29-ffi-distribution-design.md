# Distributing bmlib-ffi: a Swift package and an Android library

_2026-12-29. Status: draft, awaiting the maintainer's approval. Builds on PR
#977 (the settled FFI contract)._

## Intent

An iOS, macOS or Android app should be able to use bmlib's Rust code by adding
one dependency, with no Rust toolchain. Today each app checks out bmlib at a
pinned commit and runs cargo itself. bmlibrarian_lite does this in two CI
workflows and about 200 lines of Gradle.

## Goals

- A published bmlib release also publishes, without hand steps beyond one
  approval:
  1. files on the bmlib GitHub release;
  2. a new version of the Swift package `hherb/bmlib-swift`;
  3. a new version of an Android library on Maven Central.
- The same build runs on a pull request that touches it, so a release is never
  its first run.
- A failure here never blocks or delays the PyPI upload.

## Non-goals

- Changing what the FFI exports. HTTP (#492) and log forwarding (#694) stay
  separate.
- Moving bmlibrarian_lite over. That is its own PR in its own repository.
- Publishing 0.15.0 / crate 0.6.0 again: its FFI has the contract from before
  PR #977. The first version published here is the next release's.
- Linux, Windows, plain-JVM, 32-bit Android, tvOS, watchOS or visionOS builds.
- Uploading Android native debug symbols.
- A release of the FFI alone. A fix to it ships with the next bmlib release and
  a new crate version, as a crate fix does today.

## Anti-goals

- A published version whose bindings and binary come from different commits.
  UniFFI does not check record fields, so an app could misread data silently.
- Overwriting anything already published.

## Constraints

- **`Package.swift` cannot live in bmlib.** SwiftPM reads it from the
  repository's root at a version tag. It must hold the binary's checksum, and
  the binary holds its own commit's hash (`bmlib_build_info()`), so neither can
  be written first. bmlib's tags also carry the Python version, not the crate's.
- **bmlibrarian_lite accepts only packages inside its own repository** (its
  Xcode Cloud guard), so it needs a package that works from a local folder.
- **Maven Central is permanent.** A version can be neither replaced nor
  removed. It requires a verified namespace, a GPG signature on every file, a
  sources and a javadoc jar, and a complete POM.
- `bmlib.org` is not registered (checked 2026-12-29), so `org.bmlib` cannot be
  verified as a namespace without buying the domain. The Maven group need not
  match the Kotlin package, which stays `org.bmlib.ffi`.

## Approaches

| | Way | Trade-off |
|---|---|---|
| A | Files on the GitHub release only | No account or secret; every app updates by hand |
| B | A, plus `bmlib-swift` | Swift apps add a URL; a second repository and a deploy key |
| **C** | **B, plus Maven Central** | **Android apps add one line too; an account, a signing key, and versions that cannot be withdrawn** |

**The maintainer chose C** (2026-12-29); A had been recommended. C contains A
and B: the Swift package downloads the file A attaches.

## What an app's author does

```swift
// Package.swift, or Xcode's "Add Package Dependencies"
.package(url: "https://github.com/hherb/bmlib-swift", .upToNextMinor(from: "0.7.0"))
import Bmlib
```

```kotlin
// build.gradle.kts: JNA and the R8 rules come with it
implementation("io.github.hherb:bmlib-android:0.7.0")
import org.bmlib.ffi.parseJats
```

`0.7.0` stands for the next crate version. All three outputs carry the crate's
version, which `bmlib_version()` reports, never the Python version.

**A break in the FFI bumps the crate's minor version** (0.7 to 0.8), a new
error case or record field included. So the README advises `.upToNextMinor`:
SwiftPM's plain `from: "0.7.0"` accepts everything below 1.0.0, breaks too.

## The parts

### 1. Files on the bmlib release

| File | For |
|---|---|
| `BmlibFFI-<version>.xcframework.zip` | the Swift package's download |
| `BmlibSwift-<version>.zip` | a complete Swift package with the xcframework inside, for an app that keeps its packages in its own repository |
| `bmlib-android-<version>.aar` | an app that does not use Maven Central |

The macOS framework contains symbolic links, so the zips must keep them.

Every output carries two more files:

- **Third-party notices.** The binary links about 50 crates, mostly MIT or
  Apache-2.0, and UniFFI, which is MPL-2.0. The notices are generated from
  `Cargo.lock`, and a crate with a licence not yet accepted fails the build.
- **Apple only: a privacy manifest** (`PrivacyInfo.xcprivacy`) in each slice.
  The iOS binary calls `stat`, `fstat` and `lstat`, which Apple counts as
  file-timestamp access that needs a declared reason. It declares the two
  bmlibrarian_lite's app already does, `C617.1` and `3B52.1`, with no tracking
  and no collected data. `build-xcframework.sh` adds it.

### 2. `hherb/bmlib-swift`

Generated, never edited: `Package.swift` (tools 5.9, iOS 17, macOS 14),
`Sources/Bmlib/bmlib_ffi.swift`, `README.md` and `LICENSE`. Its library product
and module are `Bmlib`; the binary target is `BmlibFFI`. Each release is one
commit and one tag with no `v` (`0.7.0`).

It also declares `extension LibraryError: CustomStringConvertible {}`, which
the FFI's README tells every app to add. Adding it later would clash with an
app's own copy, so it goes in from the first version.

### 3. `io.github.hherb:bmlib-android`

A small Gradle project under `rust/bmlib-ffi/android/`: the generated Kotlin,
the `arm64-v8a` and `x86_64` libraries, `minSdk` 26, a dependency on JNA's
`@aar`, and the R8 keep rules bmlibrarian_lite already needed. Kotlin and the
Android plugin match bmlibrarian_lite's versions (2.0.21, 8.13.2), since an
older Kotlin compiler cannot read a much newer one's output. Published with
the `com.vanniktech.maven.publish` plugin.

### 4. The workflow, `.github/workflows/release-ffi.yml`

Separate from `release.yml`, so the PyPI upload does not depend on it.

```
            check (is this crate version already out?)
              |                         |
      build-apple (macos-15)    build-android (ubuntu)
              \_________________________/
                          |
                  attach release files
                    |            |
             publish-swift   publish-maven (waits for approval)
```

| Trigger | Runs |
|---|---|
| a published GitHub release | everything |
| a pull request touching what the binary is built from (`rust/bmlib/src`, `rust/bmlib-ffi`, the Cargo files) or the workflow | the two builds and their tests |
| by hand, no tag | the same; optionally a Maven upload that Central validates and that is then dropped, to try the secrets |
| by hand, naming a release tag | finishes that release: builds at the tag's commit and publishes only what is missing |

Rules:

- **Both builds use one commit and one pinned Rust version**, and refuse a
  build whose `bmlib_build_info()` is dirty or names another commit.
- **Nothing published is replaced, and no version number is used twice.** Each
  output is checked on its own, so Maven can be finished after Swift is out. A
  release files its crate version under its own tag; a later release with the
  same crate version publishes nothing here and says so. That holds even if a
  bad Swift tag was deleted: the fix is a new crate version.
- **An attached file is used as it is.** When finishing a release, the Swift
  step downloads it and does not rebuild it, so the checksum cannot move.
- **`publish-swift`** downloads the attached file from its public address,
  computes the checksum from that, and builds the package before it pushes.
- **`publish-maven`** waits for the maintainer's approval, as PyPI does.

### 5. Tests

- **Swift**: the finished `BmlibSwift` package is unpacked and a small test
  package that depends on it runs on macOS: it parses a JATS document and
  checks the version and commit. An iOS simulator build proves that slice links.
- **Android**: the AAR's own Kotlin runs the same check on the JVM against the
  host library. The AAR is checked to hold both ABIs, the keep rules and 16 KB
  page alignment (which Google Play requires).
- **Version check and manifest**: whatever is not a one-line shell command is a
  Python function with unit tests in `tests/`.
- **Not covered**: nothing runs on an Android device or emulator. So before
  the first release, bmlibrarian_lite is tried against the AAR and the
  `BmlibSwift` zip that the release pull request's own run built.

### 6. Documentation

The FFI README stops calling itself a spike and gains "Use it in an app".
CHANGELOG, ROADMAP, HANDOVER and the release recipe are updated.

## What only the maintainer can do

No key or password passes through a session.

1. Allow the creation of the public repository `hherb/bmlib-swift`.
2. Sign in to central.sonatype.com **with GitHub**, which normally grants
   `io.github.hherb` at once, and create a user token.
3. Create a GPG key and publish its public half.
4. Create a deploy key with write access for `bmlib-swift`.
5. Store these as secrets in two GitHub environments: `bmlib-swift`, and
   `maven-central` with the maintainer as required reviewer.

The builds, their tests and the release files need none of this, so work can
start before it is done.

## Calls made here, to correct if wrong

1. **The group is `io.github.hherb`**: free and verified through GitHub.
   Permanent once used. The alternative is `org.bmlibrarian`, by a DNS record
   on bmlibrarian.org.
2. **The names** `bmlib-swift`, `Bmlib` and `bmlib-android`.
3. **One approval, for Maven only.** A bad Swift tag can be deleted; a Maven
   version cannot.
4. **The privacy reasons** are copied from bmlibrarian_lite's app. They are a
   statement to Apple in the maintainer's name.

## Open: the maintainer's to answer

**Licence.** Everything ships as AGPL-3.0-or-later, as bmlib does. The
maintainer's own apps are unaffected, since a copyright holder is not bound by
their own licence. Other people's closed-source apps could not use the
packages, and the AGPL is widely held to conflict with the App Store's terms.
The draft assumes **no exception**, and the README says so plainly. An
exception could be added in any later version.

## Left to the builder

Script layout, job steps, how the test packages are written, action versions
(third-party actions pinned to a commit, as `release.yml` does), and caching.
