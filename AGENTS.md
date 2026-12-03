# ffmpeg-macos-build

Builds the macOS (Apple Silicon) `ffmpeg` and `ffprobe` that analyze-loudness and analyze-spectrum bundle. See
README.md for what the build holds and how releases are laid out.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt   # python3: a Python 3.12 or later
.venv/bin/python build.py      # sources -> work/, release files -> dist/
.venv/bin/python check.py      # checks work/prefix/bin and dist/
python3 check_upstream.py      # exits 1 when an upstream release is newer than sources.json
```

## Rules

- `sources.json` is the only place that names a source version; changing one means changing its `version`, `url`
  and `sha256` together, in a pull request whose `build.yml` run passes.
- Keep the build LGPL: no `--enable-gpl`, `--enable-version3` or GPL libraries. `check.py` fails a GPL build.
- Keep the binaries linking only libraries macOS ships, and `MACOSX_DEPLOYMENT_TARGET` at the oldest macOS the
  analyze apps support (`LSMinimumSystemVersion` in their specs).
- A release is a tag `v<ffmpeg version>-<n>` pushed by a person; `release.yml` leaves a draft that a person
  publishes. CI never pushes tags or publishes releases.
- Third-party actions are pinned to a full commit SHA with a version comment.
