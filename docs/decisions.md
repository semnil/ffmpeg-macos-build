# Decisions

> 日本語版は [decisions.ja.md](decisions.ja.md) を参照してください。

Closed decisions about this repository: what was chosen, why, what was rejected and what would reopen a decision.
How things work today is in README.md and AGENTS.md.

## The analyze apps bundle a macOS ffmpeg built here

- **Decision** (2026-12-03, operator): analyze-loudness and analyze-spectrum bundle the macOS `ffmpeg` and `ffprobe`
  this repository builds from source, instead of a third-party build.
- **Reason**: osxexperts.net, the source until then, answered HTTP 429 to the apps' scheduled fetches and to the
  downloads of its zips (the ffmpeg-watch runs of both apps on 2026-12-03 failed on it), which also stopped their macOS
  release builds. Neither osxexperts.net nor ffmpeg.martin-riedl.de lets the exact source of a build be named; a build
  from pinned tarballs does, and leaving out the GPL components makes it LGPL 2.1 or later.
- **Measured before the decision** (2026-12-03): on `macos-15` the build takes about 5 minutes (FFmpeg about 4); the
  binaries of v9.1-1 are 23,165,256 (ffmpeg) and 22,956,824 (ffprobe) bytes, against 66,848,272 and 66,656,944 for
  the ffmpeg.martin-riedl.de 9.1 build; on 16 files
  (10 audio formats and 6 video codecs) the integrated loudness, LRA and true peak equal those of that build.
- **Rejected alternatives**: ffmpeg.martin-riedl.de (GPL v3 builds whose build script has no tags, so the script of a
  build cannot be named); waiting for osxexperts.net's 429 to stop; Homebrew's ffmpeg (it links 18 libraries under
  `/opt/homebrew`).

## Upstream releases reach a draft release unattended; a person publishes it

- **Decision** (2026-12-03, operator): `upstream.yml` writes newer upstream releases into `sources.json`, opens the pull
  request with the GitHub App's token and turns its auto-merge on; GitHub merges it once main's required check
  (`build.yml`'s macOS build) passes, and the push of `sources.json` makes `release.yml` draft the next release. A
  person publishes the draft. A libopus update is the exception: a person merges it (next section).
- **Reason**: an update is a change of one file whose build and checks run in CI. In 2026 there were 10 upstream
  releases to take (7 of FFmpeg's newest series, 2 of dav1d, 1 of libopus). The analyze apps already merge the pin of
  a third-party ffmpeg without review (their ffmpeg-watch) and keep the publication of their releases to a person.
- **What the checks rest on**: FFmpeg publishes no SHA256 file, only a signature, so `check_upstream.py` checks it with
  the release signing key kept in `keys/ffmpeg-devel.asc` (fingerprint `FCF986EA15E6E293A5644F10B4322F04D67658D8`).
  dav1d is checked against its `.sha256` and its signature (next section). libopus is checked against its
  `SHA256SUMS.txt` only.
- **Why the App's token**: a pull request or push made with `GITHUB_TOKEN` starts no other workflow (GitHub's
  "GITHUB_TOKEN" documentation; `workflow_dispatch` and `repository_dispatch` are the exceptions), so `build.yml`
  would not run on the pull request.
- **Rejected alternatives**: keeping every step by hand (a failing scheduled check, then a person's pull request, merge,
  tag and publication); opening the pull request automatically and leaving the merge to a person; publishing the
  release automatically too, which would change the rule that a person publishes a draft release.

## dav1d is checked against its signature, and libopus waits for a person

- **Decision** (2026-12-03, operator, after a security review of this change): a dav1d update is also checked against
  the signature next to its tarball, made by the "VideoLAN Release Signing Key" (`keys/videolan.asc`, fingerprint
  `65F7C6B4206BD057A7EB73787180713BE58D1ADC`), and is merged automatically like FFmpeg. A pull request with a libopus
  update gets no auto-merge; a person merges it.
- **Reason**: a SHA256 fetched from the tarball's own host shows that the download is whole, not that the host was
  not tampered with. libopus publishes no signature, and the SHA256 that opus-codec.org's download page lists comes
  from the same address as downloads.xiph.org (140.211.167.215, catfish.xiph.org, by `dig`); xiph/opus on GitHub has
  no releases. In 2026 that is 1 of the 10 updates.
- **Limits of the dav1d key**: it is a 1024-bit DSA key, taken from keyserver.ubuntu.com, whose self-signature expired
  on 2026-08-01. gpg reports its signatures of dav1d 1.5.3, 1.5.4 and 1.5.5 as `VALIDSIG` with `EXPKEYSIG` and exits 0.
  No VideoLAN page found states its fingerprint (the videolan.org FAQ and security pages, dav1d's README). When VideoLAN
  signs with another key, the check fails and the pull request is not opened until the key is replaced.
- **Rejected alternatives**: auto-merging FFmpeg only, leaving dav1d to a person too; keeping the SHA256 checks of both
  and accepting the risk of a tampered host.

## The daily check is started from the analyze apps

- **Decision** (2026-12-03, operator): `upstream.yml` has no schedule and runs on the `repository_dispatch` event
  `check-upstream`, which the daily `ffmpeg-build-dispatch.yml` of analyze-loudness and analyze-spectrum sends with the
  App's token.
- **Reason**: GitHub disables the scheduled workflows of a public repository after 60 days without activity ("Disabling
  and enabling a workflow"), and FFmpeg's newest series went 63 days without a release (9.0.2 on 2026-09-18 to 9.1 on
  2026-11-20). The documentation names scheduled workflows only. The analyze apps had at most 33 days between days
  with commits on their default branch from 2026-06-01, and both run ffmpeg-watch daily. Sending the event needs the
  Contents permission, which the App already has.
- **Limits**: if an analyze app goes 60 days without activity, its sender stops; the other one still sends. Both send
  every day, at different times, and `upstream.yml` runs one at a time and opens no pull request while an earlier one
  is open.
- **Rejected alternatives**: re-enabling `upstream.yml` from the analyze apps through the API, which needs the Actions
  permission the App does not have and misses up to a day; only failing in the analyze apps when its state reads
  `disabled_inactivity`, which needs a person each time; making activity here on a schedule, because the documentation
  does not say what counts as activity and a bot's commits to the default branch break the repository's rules.
