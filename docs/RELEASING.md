# Cutting a release

Before the steps below, run `scripts/check_llm_prices.py` (#996): it names each
built-in LLM price that no longer matches the listed one.

**Cutting a release** (0.4.0 through 0.16.0 were all cut this way; run
`cargo publish -p bmlib --dry-run` first, since it names yanked versions in
`Cargo.lock`, and count the markers with `git ls-files`, since a grep of
the tree also counts scratch files): bump the
version in the **five** places, promote the CHANGELOG's `[Unreleased]` body
under a dated heading with a prose summary (merging repeated sub-headings,
which sessions add at the top, with a check that every line survives, and
gathering any API break under *Changed — breaking*), promote the
`unreleased` markers in `docs/manual/` and `ROADMAP.md`, add the release's own `ROADMAP.md` row,
bump the Rust port's `BMLIB_VERSION` and re-run
`scripts/rerun_rust_oracle.py --write` (the `User-Agent` corpus carries the
version), commit on a `release/X.Y.Z` branch and open a PR. **The number is a claim
about the API, not about the data**, so state the data answer in prose every
time. **If the Rust changed, bump the crate's version** (its minor for a break):
`release-ffi.yml` publishes nothing under a version an earlier tag carried.
Try the PR's `files-apple` and `files-android` in bmlibrarian_lite.
After CI **and CodeQL** are green, merge with any button, then **tag
`main`'s tip rather than a particular commit** (#78):

```bash
git checkout main && git pull --ff-only
test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" || exit 1
grep -q '__version__ = "X.Y.Z"' bmlib/__init__.py || exit 1
git tag -a vX.Y.Z -m "bmlib X.Y.Z" && git push origin vX.Y.Z
```

These are **annotated** tags (`git rev-parse 'vX.Y.Z^{commit}'`). Then create
the GitHub release, which is **what publishes** — `release.yml` refuses to go
on unless the tag matches `bmlib.__version__`, runs `twine check --strict`,
asserts `py.typed` survived packaging, and uploads via Trusted Publishing.
**Hand the `pypi` and `maven-central` environment gates over rather than
approving them** — an upload is irreversible. Verify against `https://pypi.org/simple/bmlib/`, not
the JSON API. Rehearse with a `workflow_dispatch` run (TestPyPI only).

**Rehearse the release gates locally before opening the PR** — `uv build`,
`twine check --strict`, a clean-venv install asserting `py.typed` survived,
the wheel probed **one fresh interpreter per module** (#64). **Do not
upload by hand**: the publish job has no `skip-existing`.
