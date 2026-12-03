"""Compare the versions sources.json pins with the newest releases upstream.

    python check_upstream.py           # report; exit 1 when one is newer
    python check_upstream.py --update  # write the newer releases into sources.json, each checked as below

--update downloads each newer tarball and checks it before it writes the entry (version, url, sha256):

- FFmpeg: the signature next to the tarball (.asc) must be good and made by the FFmpeg release signing key in
  keys/ffmpeg-devel.asc (FFmpeg publishes no SHA256 file);
- dav1d: the .sha256 file next to the tarball, and the signature next to it, made by the VideoLAN release signing key
  in keys/videolan.asc;
- libopus: the tarball's line in the SHA256SUMS.txt of its release directory, the only check libopus publishes. That
  file comes from the tarball's own host, so it shows the download is whole, not that the host was not tampered with.

SIGNING_KEYS pins the primary key fingerprint each signature must come from.

It prints one line per updated source on stdout, and nothing else, so that a workflow can use the output as the pull
request's description; when an update is not signed (libopus), a last line says the pull request waits for a person.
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
    "opus": ("https://downloads.xiph.org/releases/opus/", r"opus-([0-9]+(?:\.[0-9]+)+)\.tar\.gz\b"),
    "dav1d": ("https://downloads.videolan.org/pub/videolan/dav1d/", r'href="([0-9]+(?:\.[0-9]+)+)/"'),
}
URLS = {
    "ffmpeg": "https://ffmpeg.org/releases/ffmpeg-{version}.tar.xz",
    "opus": "https://downloads.xiph.org/releases/opus/opus-{version}.tar.gz",
    "dav1d": "https://downloads.videolan.org/pub/videolan/dav1d/{version}/dav1d-{version}.tar.xz",
}
# The keyring and the primary key fingerprint a source's signature must come from:
# "FFmpeg release signing key <ffmpeg-devel@ffmpeg.org>" from https://ffmpeg.org/ffmpeg-devel.asc, and
# "VideoLAN Release Signing Key" from keyserver.ubuntu.com (a 1024-bit DSA key whose self-signature expired on
# 2026-08-01; gpg still reports its signatures of dav1d 1.5.3 to 1.5.5 as VALIDSIG, with EXPKEYSIG).
SIGNING_KEYS = {
    "ffmpeg": (build.ROOT / "keys" / "ffmpeg-devel.asc", "FCF986EA15E6E293A5644F10B4322F04D67658D8"),
    "dav1d": (build.ROOT / "keys" / "videolan.asc", "65F7C6B4206BD057A7EB73787180713BE58D1ADC"),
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
    keyring, fingerprint = SIGNING_KEYS[name]
    signature = tarball.with_name(tarball.name + ".asc")
    signature.write_bytes(get(url + ".asc"))
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, GNUPGHOME=home)
        subprocess.run(["gpg", "--batch", "--quiet", "--import", str(keyring)], env=env, check=True,
                       capture_output=True)
        result = subprocess.run(["gpg", "--batch", "--status-fd", "1", "--verify", str(signature), str(tarball)],
                                env=env, capture_output=True, text=True)
    # VALIDSIG <signing key fingerprint> ... <primary key fingerprint>
    valid = [line.split() for line in result.stdout.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
    if result.returncode != 0 or not valid or valid[0][-1] != fingerprint:
        sys.exit(f"{url}: no good signature by {fingerprint}:\n{result.stdout}{result.stderr}")


def published_sha256(name: str, version: str, url: str) -> str | None:
    """The SHA256 upstream publishes for the tarball, or None for FFmpeg, which publishes a signature instead."""
    filename = url.rsplit("/", 1)[1]
    if name == "opus":
        listing = get(url.rsplit("/", 1)[0] + "/SHA256SUMS.txt").decode("utf-8")
    elif name == "dav1d":
        listing = get(url + ".sha256").decode("utf-8")
    else:
        return None
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1].lstrip("*") == filename and re.fullmatch(r"[0-9a-f]{64}", fields[0]):
            return fields[0]
    sys.exit(f"{name} {version}: no SHA256 line for {filename} in what upstream publishes")


def checked_entry(name: str, version: str, work: Path) -> dict:
    url = URLS[name].format(version=version)
    tarball = work / url.rsplit("/", 1)[1]
    tarball.write_bytes(get(url))
    digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
    if name != "ffmpeg" and digest != published_sha256(name, version, url):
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
    for name, (url, pattern) in LISTINGS.items():
        latest = newest(url, pattern)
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
            print(f"- {name} {pinned[name]['version']} -> {version} ({entry['url']}, sha256 {entry['sha256']})")
            pinned[name] = entry
    unsigned = [name for name in newer if name not in SIGNING_KEYS]
    if unsigned:
        print(f"\n{', '.join(unsigned)} publishes no signature, only a SHA256 from the tarball's own host, so this "
              "pull request waits for a person to merge it.")
    if newer:
        (build.ROOT / "sources.json").write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"auto_merge={'false' if unsigned else 'true'}\n")


if __name__ == "__main__":
    main()
