"""Compare the versions sources.json pins with the newest releases upstream.

    python check_upstream.py           # report; exit 1 when one is newer
    python check_upstream.py --update  # write the newer releases into sources.json, each checked as below

--update fetches each newer release and checks it before it writes the entry:

- FFmpeg: the signature next to the tarball (.asc) must be good and made by the FFmpeg release signing key in
  keys/ffmpeg-devel.asc (FFmpeg publishes no SHA256 file); the entry is the version, url and sha256 of the tarball;
- dav1d: the .sha256 file next to the tarball, and the signature next to it, made by the VideoLAN release signing key
  in keys/videolan.asc; the entry as for FFmpeg;
- libopus: its release tag v<version> in its git repository must be signed by Jean-Marc Valin's key in keys/opus.asc
  and name the tag and a commit; the DNN model data its meson build reads is the file the commit's autogen.sh names by
  SHA256, downloaded and checked against it. The entry is the version, the repository, the tag, the tag object, the
  commit and the url and sha256 of the model data. Its release tarball is not used: it carries files that no signature
  covers (configure and the rest of the autotools output), and its SHA256 comes only from the tarball's own host.

SIGNING_KEYS pins the primary key fingerprint each signature must come from.

It prints one line per updated source on stdout, and nothing else, so that a workflow can use the output as the pull
request's description; when an update is not signed, a last line says the pull request waits for a person.
Under GitHub Actions it also writes auto_merge=true or false to $GITHUB_OUTPUT: true only when every update is signed.
It exits 1 when a check fails, leaving sources.json as it was.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import build

LISTINGS = {
    "ffmpeg": ("https://ffmpeg.org/releases/", r"ffmpeg-([0-9]+(?:\.[0-9]+)+)\.tar\.xz\b"),
    "dav1d": ("https://downloads.videolan.org/pub/videolan/dav1d/", r'href="([0-9]+(?:\.[0-9]+)+)/"'),
}
URLS = {
    "ffmpeg": "https://ffmpeg.org/releases/ffmpeg-{version}.tar.xz",
    "dav1d": "https://downloads.videolan.org/pub/videolan/dav1d/{version}/dav1d-{version}.tar.xz",
}
# libopus: its git repository (GitHub's mirror of gitlab.xiph.org/xiph/opus) and release tags v<version>, and where
# its autogen.sh downloads the model data from.
OPUS_GIT = "https://github.com/xiph/opus.git"
OPUS_TAG = re.compile(r"refs/tags/v([0-9]+(?:\.[0-9]+)+)")
OPUS_MODEL = "https://media.xiph.org/opus/models/opus_data-{sha256}.tar.gz"
# The keyring and the primary key fingerprint a source's signature must come from:
# "FFmpeg release signing key <ffmpeg-devel@ffmpeg.org>" from https://ffmpeg.org/ffmpeg-devel.asc,
# "VideoLAN Release Signing Key" from keyserver.ubuntu.com (a 1024-bit DSA key that expired on
# 2026-08-01; gpg reports a signature by it as VALIDSIG, with EXPKEYSIG, and exits 0), and
# "Jean-Marc Valin (Main) <jmvalin@jmvalin.ca>" from keyserver.ubuntu.com (valid until 2027-10-18), which signs the
# libopus release tags; GitHub verifies them with the same key on his account (jmvalin).
SIGNING_KEYS = {
    "ffmpeg": (build.ROOT / "keys" / "ffmpeg-devel.asc", "FCF986EA15E6E293A5644F10B4322F04D67658D8"),
    "dav1d": (build.ROOT / "keys" / "videolan.asc", "65F7C6B4206BD057A7EB73787180713BE58D1ADC"),
    "opus": (build.ROOT / "keys" / "opus.asc", "43E96DE704A2D88B339759C35E5DD9A36F9189C8"),
}


def key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "ffmpeg-macos-build"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def newest(url: str, pattern: str) -> str:
    versions = set(re.findall(pattern, get(url).decode("utf-8", errors="replace")))
    if not versions:
        sys.exit(f"{url} lists no release")
    return max(versions, key=key)


def verify_signature(name: str, tarball: Path, url: str) -> None:
    signature = tarball.with_name(tarball.name + ".asc")
    signature.write_bytes(get(url + ".asc"))
    verify(name, signature, tarball, url)


def verify(name: str, signature: Path, data: Path, url: str) -> None:
    """The detached signature must be good and made by the key SIGNING_KEYS pins for the source."""
    keyring, fingerprint = SIGNING_KEYS[name]
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, GNUPGHOME=home)
        subprocess.run(["gpg", "--batch", "--quiet", "--import", str(keyring)], env=env, check=True,
                       capture_output=True)
        result = subprocess.run(["gpg", "--batch", "--status-fd", "1", "--verify", str(signature), str(data)],
                                env=env, capture_output=True, text=True)
    # VALIDSIG <signing key fingerprint> ... <primary key fingerprint>
    valid = [line.split() for line in result.stdout.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
    if result.returncode != 0 or not valid or valid[0][-1] != fingerprint:
        sys.exit(f"{url}: no good signature by {fingerprint}:\n{result.stdout}{result.stderr}")


def published_sha256(name: str, version: str, url: str) -> str | None:
    """The SHA256 upstream publishes for the tarball, or None for FFmpeg, which publishes a signature instead."""
    filename = url.rsplit("/", 1)[1]
    if name == "dav1d":
        listing = get(url + ".sha256").decode("utf-8")
    else:
        return None
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1].lstrip("*") == filename and re.fullmatch(r"[0-9a-f]{64}", fields[0]):
            return fields[0]
    sys.exit(f"{name} {version}: no SHA256 line for {filename} in what upstream publishes")


def newest_opus() -> str:
    out = subprocess.run(["git", "ls-remote", "--tags", "--refs", OPUS_GIT], capture_output=True, text=True,
                         check=True).stdout
    versions = {match.group(1) for line in out.splitlines() if (match := OPUS_TAG.fullmatch(line.split()[-1]))}
    if not versions:
        sys.exit(f"{OPUS_GIT} has no release tag v<version>")
    return max(versions, key=key)


def checked_opus(version: str, work: Path) -> dict:
    """Fetch the release tag of libopus, check its signature and what it names, and check the model data its commit
    names. The tag's signature covers the tag object, which names the commit, whose tree holds autogen.sh."""
    tag = f"v{version}"
    repo = work / "opus.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(repo)], check=True)
    ref = f"refs/tags/{tag}"
    subprocess.run(["git", "--git-dir", str(repo), "fetch", "--quiet", "--depth", "1", "--no-tags", OPUS_GIT,
                    f"+{ref}:{ref}"], check=True)
    tag_object = build.git(["rev-parse", ref], repo)
    if build.git(["cat-file", "-t", tag_object], repo) != "tag":
        sys.exit(f"{OPUS_GIT} {tag} is not an annotated (signed) tag")
    raw = subprocess.run(["git", "--git-dir", str(repo), "cat-file", "tag", tag_object], capture_output=True,
                         check=True).stdout
    # A signed tag object is the tag (headers and message) followed by its ASCII-armoured signature.
    start = raw.find(b"-----BEGIN PGP SIGNATURE-----")
    if start < 0:
        sys.exit(f"{OPUS_GIT} {tag} carries no signature")
    payload, signature = work / "opus-tag", work / "opus-tag.asc"
    payload.write_bytes(raw[:start])
    signature.write_bytes(raw[start:])
    verify("opus", signature, payload, f"{OPUS_GIT} {tag}")
    headers = dict(line.split(" ", 1) for line in raw[:start].decode("utf-8").split("\n\n", 1)[0].splitlines())
    commit = build.git(["rev-parse", f"{ref}^{{commit}}"], repo)
    if headers.get("tag") != tag or headers.get("type") != "commit" or headers.get("object") != commit:
        sys.exit(f"{OPUS_GIT} {tag}: the signed tag names {headers.get('type')} {headers.get('object')} as "
                 f"{headers.get('tag')!r}, not the commit {commit} as {tag!r}")
    autogen = build.git(["show", f"{commit}:autogen.sh"], repo)
    found = re.findall(r'dnn/download_model\.sh "([0-9a-f]{64})"', autogen)
    if len(found) != 1:
        sys.exit(f"{OPUS_GIT} {tag}: autogen.sh names no single model SHA256 ({found})")
    model_sha256 = found[0]
    model_url = OPUS_MODEL.format(sha256=model_sha256)
    digest = hashlib.sha256(get(model_url)).hexdigest()
    if digest != model_sha256:
        sys.exit(f"{model_url} has SHA256 {digest}, which the commit {commit} of {tag} does not name")
    return {"version": version, "git": OPUS_GIT, "tag": tag, "tag_object": tag_object, "commit": commit,
            "model": {"url": model_url, "sha256": model_sha256}}


def checked_entry(name: str, version: str, work: Path) -> dict:
    if name == "opus":
        return checked_opus(version, work)
    url = URLS[name].format(version=version)
    tarball = work / url.rsplit("/", 1)[1]
    tarball.write_bytes(get(url))
    digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
    if name == "dav1d" and digest != published_sha256(name, version, url):
        sys.exit(f"{url} has SHA256 {digest}, which upstream does not publish for it")
    if name in SIGNING_KEYS:
        verify_signature(name, tarball, url)
    return {"version": version, "url": url, "sha256": digest}


def main() -> None:
    update = sys.argv[1:] == ["--update"]
    if sys.argv[1:] not in ([], ["--update"]):
        sys.exit("usage: check_upstream.py [--update]")
    pinned = build.sources()
    newer = {}
    listings = {**{name: (url, lambda url=url, pattern=pattern: newest(url, pattern))
                   for name, (url, pattern) in LISTINGS.items()},
                "opus": (OPUS_GIT, newest_opus)}
    for name, (url, find) in listings.items():
        latest = find()
        current = pinned[name]["version"]
        print(f"{name}: pinned {current}, newest {latest} ({url})", file=sys.stderr if update else sys.stdout)
        if key(latest) > key(current):
            newer[name] = latest
    if not update:
        if newer:
            sys.exit("newer than sources.json: " + ", ".join(f"{n} {v}" for n, v in newer.items()))
        return
    with tempfile.TemporaryDirectory() as work:
        for name, version in newer.items():
            entry = checked_entry(name, version, Path(work))
            if name == "opus":
                where = (f"{entry['git']} {entry['tag']}, commit {entry['commit']}, model sha256 "
                         f"{entry['model']['sha256']}")
            else:
                where = f"{entry['url']}, sha256 {entry['sha256']}"
            print(f"- {name} {pinned[name]['version']} -> {version} ({where})")
            pinned[name] = entry
    unsigned = [name for name in newer if name not in SIGNING_KEYS]
    if unsigned:
        print(f"\n{', '.join(unsigned)} has no signature this script checks, so this pull request waits for a person "
              "to merge it.")
    if newer:
        (build.ROOT / "sources.json").write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"auto_merge={'false' if unsigned else 'true'}\n")


if __name__ == "__main__":
    main()
