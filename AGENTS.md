# ffmpeg-macos-build

Builds the macOS (Apple Silicon) `ffmpeg` and `ffprobe` that analyze-loudness and analyze-spectrum bundle. See
README.md for what the build holds and how releases are laid out.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt   # python3: a Python 3.12 or later
.venv/bin/python build.py      # sources -> work/, release files -> dist/
.venv/bin/python check.py      # checks work/prefix/bin and dist/
python3 check_upstream.py      # exits 1 when an upstream release is newer than sources.json
python3 check_upstream.py --update   # writes those releases into sources.json, checked (upstream.yml runs this)
```

## Rules

- This file is English only. Keep the English and Japanese READMEs in sync.
- `sources.json` is the only place that names a source version; changing one means changing its whole entry together
  (`version`, `url` and `sha256`; for libopus `version`, `tag`, `tag_object`, `commit` and `model`), in a pull request
  whose `build.yml` run passes. `upstream.yml` opens those pull requests
  itself (README.md, "Workflows").
- `keys/ffmpeg-devel.asc` (FFmpeg), `keys/videolan.asc` (dav1d) and `keys/opus.asc` (libopus's release tags) are the
  release signing keys `check_upstream.py` checks signatures with, and `SIGNING_KEYS` pins their fingerprints; replace
  a key and its fingerprint together. A source without a signature `check_upstream.py` checks never gets auto-merge.
- Only the original public key files listed above are exempt from the rule against publishing third-party
  identity details. Keep them as distributed. In documentation, docstrings, comments and pull requests,
  identify each key by its path and omit the signer's name, email address and account handle.
- libopus is built from the commit of its signed release tag with meson, never from its release tarball: the
  tarball's autotools output (`configure` and the rest) is covered by no signature.
- Keep the build LGPL: no `--enable-gpl`, `--enable-version3` or GPL libraries. `check.py` fails a GPL build.
- Keep the binaries linking only libraries macOS ships, and `MACOSX_DEPLOYMENT_TARGET` at the oldest macOS the
  analyze apps support (`LSMinimumSystemVersion` in their specs).
- A release is `v<ffmpeg version>-<n>`. `release.yml` drafts the next number for a push of `sources.json` to main,
  and drafts a tag a person pushed for any other change, then opens an issue assigned to the owner (a draft sends no
  notification of its own); `published.yml` closes it. A person publishes the draft; CI never pushes tags or
  publishes releases (a draft has no tag until it is published).
- Third-party actions are pinned to a full commit SHA with a version comment.
