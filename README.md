# ffmpeg-macos-build

[日本語](README.ja.md)

Builds `ffmpeg` and `ffprobe` for macOS on Apple Silicon from source, for the macOS releases of
[analyze-loudness](https://github.com/semnil/analyze-loudness) and
[analyze-spectrum](https://github.com/semnil/analyze-spectrum).

## What the build holds

| Component | License | Why |
|---|---|---|
| [FFmpeg](https://ffmpeg.org/) | LGPL 2.1 or later | the analyses (`ebur128`, decoding and resampling) |
| [libopus](https://opus-codec.org/) | BSD 3-Clause | the Opus encoder yt-dlp runs when it extracts audio |
| [dav1d](https://code.videolan.org/videolan/dav1d) | BSD 2-Clause | decoding AV1 video (FFmpeg's own AV1 decoder works only with hardware acceleration, which this build leaves out) |

FFmpeg links dynamically to the copies of zlib and libxml2 that macOS provides in `/usr/lib`. When an analysis app opens a local Dynamic Adaptive Streaming over HTTP (DASH) file, FFmpeg uses libxml2 to read the `.mpd` manifest that describes the media segments. The release includes neither system library.

`sources.json` records the inputs to the build.

- For the FFmpeg and dav1d release archives, it records the version, URL and SHA256 checksum.
- For libopus, it records the signed Git release tag, the tag object and its commit, and the URL and SHA256 checksum of the deep neural network (DNN) model data specified by that commit.

Meson builds libopus from the pinned commit. The signature does not cover generated files such as `configure` in the release archive.

The build uses the following settings.

- It links libopus and dav1d statically, enables zlib and libxml2 from macOS, and detects nothing else
  (`--disable-autodetect`), so the binaries link only libraries macOS ships (the macOS SDK has no pkg-config file for
  libxml2, so `build.py` writes one into `work/prefix` for FFmpeg's `configure`).
- It excludes GPL components, so FFmpeg is licensed under the LGPL version 2.1 or later.
- It targets macOS 11.0 and later (`MACOSX_DEPLOYMENT_TARGET=11.0`), the oldest macOS the analyze apps support.

## Releases

Each release `v<ffmpeg version>-<n>` holds:

- `ffmpeg.zip` and `ffprobe.zip`, each with one binary, and a `.sha256` file next to each zip (sha256sum format);
- the source trees the binaries were built from: the FFmpeg and dav1d release tarballs and
  `opus-<version>-<commit>.tar.gz` (`git archive` of the libopus commit);
- `BUILD-INFO.txt`: the sources (their SHA256, and the libopus tag and commit), the compiler, the configuration
  (`ffmpeg -version`) and the SHA256 of the binaries. It also names the URL and SHA256 of the libopus DNN model data,
  which the libopus meson build needs to find but none of the files it compiles reads (the DNN features stay off), so
  the release leaves it out;
- `NOTICES.txt` and its `.sha256` file: the copyright notices and licences of the libopus and dav1d code in the
  binaries: each library's `COPYING`, then the notices of its files. Their BSD licences ask a binary redistribution to reproduce each notice, and many source files carry
  notices of their own besides the libraries' `COPYING`. `notices.py` collects them from the comments of the files
  the build compiled (the sources and the headers they include, as the ninja of each library recorded them).

The source trees in the release and the build scripts at the release's tag are the complete corresponding source of
the binaries.

## Building

On macOS on Apple Silicon with the Xcode command line tools and Python 3.12 or later. The first command takes
`python3` when `python3 --version` says 3.12 or later; otherwise put the command or the full path of an installed
Python 3.12 or later in its place (the `/usr/bin/python3` of the command line tools is 3.9, which cannot install the
pinned build tools):

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/python build.py
.venv/bin/python check.py
```

`build.py` downloads the sources into `work/`, builds there and writes the release files into `dist/`. `check.py`
checks the binaries: the libraries they link, the oldest macOS they are built for, the version and license, a loudness
measurement, the Opus encoder, reading a local DASH manifest, AV1 decoding, and that `NOTICES.txt` is what
`notices.py` collects from the build.

## Workflows

| Workflow | When | What |
|---|---|---|
| `upstream.yml` | the `repository_dispatch` event `check-upstream`, by hand on main | writes the FFmpeg, libopus and dav1d releases newer than `sources.json` into it, each checked against its signature (`check_upstream.py --update`), and opens a pull request with the GitHub App's token with its auto-merge on |
| `dependabot-auto-merge.yml` | every pull request | enables auto-merge for a single verified Dependabot commit that updates a workflow action or Python dependency by a patch or minor version. Leaves other authors' settings alone |
| `workflow-checks-test.yml` | pull requests changing the dependency update configuration or its tests | checks the update sources and schedule and tests the auto-merge decisions |
| `build.yml` | every push and pull request, by hand | builds and checks on `macos-15` and keeps `dist/` as an artifact; main's ruleset requires it, so auto-merge waits for it |
| `release.yml` | a push of `sources.json` to main; a pushed tag `v*` | builds, checks and puts `dist/` into a draft release: the next `v<ffmpeg version>-<n>` at the pushed commit, or the pushed tag; opens an issue `Publish the draft release <tag>` assigned to the repository's owner, so that GitHub notifies the owner; a person publishes the draft |
| `published.yml` | a published release | closes the issue `release.yml` opened for it |

So an FFmpeg, libopus or dav1d release reaches a draft release with no one's hand; a person publishes every draft.
libopus signs its release tags, not its tarballs: `check_upstream.py` checks the tag's signature by the key in
`keys/opus.asc`, that the signed tag names the version and its commit, and the model data against the SHA256 the
commit's `autogen.sh` names. A change other than `sources.json` is released by pushing a tag. `release.yml` run again for
the same commit or tag never deletes or replaces a release; when an earlier run left a draft missing some files, it
fails, and a person deletes that draft and runs it again.

The dav1d signing key in `keys/videolan.asc` is a 1024-bit DSA key that expired on 2026-08-01; gpg reports a
signature by it as `VALIDSIG` (with `EXPKEYSIG`) and exits 0, which `check_upstream.py` accepts. When VideoLAN signs
with another key, the check fails and no pull request is opened until the key and its fingerprint in `SIGNING_KEYS`
are replaced. The libopus signing key in `keys/opus.asc` is valid until 2027-10-18.

`upstream.yml` has no schedule: GitHub disables the scheduled workflows of a public repository after 60 days without
activity, and this repository can go longer than that between releases. The daily `ffmpeg-build-dispatch.yml` of
analyze-loudness and analyze-spectrum sends `check-upstream` instead; one check runs at a time, and a run opens no
pull request while one of an earlier run is open. The same 60-day rule applies to each analyze app: when one goes 60
days without activity, it stops sending, and the other still sends. When both stop, the daily check stops: enabling
the `ffmpeg-build-dispatch.yml` of either app again resumes it from that app's next send, and running
`upstream.yml` by hand on main runs one check.

What the automation needs in the repository settings:

- the GitHub App of the analyze apps' `ffmpeg-watch.yml` installed on this repository, with the repository variable
  `FFMPEG_WATCH_APP_CLIENT_ID` and the secret `FFMPEG_WATCH_APP_PRIVATE_KEY` (the `build.yml` run of a pull
  request opened with `GITHUB_TOKEN` waits for a person to approve it, so the required check would not start by
  itself);
- "Allow auto-merge" on;
- a ruleset on `main` that requires `Build and Check on macOS 🍎` and `auto-merge` (`upstream.yml` refuses to turn
  auto-merge on without the required build check).

## License

The scripts in this repository are under the [MIT License](LICENSE). The binaries are under the licenses of the
components above.
