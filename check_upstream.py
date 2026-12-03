"""Compare the versions sources.json pins with the newest releases upstream.

    python check_upstream.py           # report; exit 1 when one is newer
    python check_upstream.py --update  # write the newer releases into sources.json, each checked as below

--update downloads each newer tarball and checks it before it writes the entry (version, url, sha256):

- FFmpeg: the signature next to the tarball (.asc) must be good and made by the FFmpeg release signing key in
  keys/ffmpeg-devel.asc, whose fingerprint FFMPEG_KEY pins (FFmpeg publishes no SHA256 file);
- libopus: the tarball's line in the SHA256SUMS.txt of its release directory;
- dav1d: the .sha256 file next to the tarball.

It prints one line per updated source, and nothing else on stdout, so that a workflow can use the output as the
pull request's description. It exits 1 when a check fails, leaving sources.json as it was.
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
# The primary key fingerprint of "FFmpeg release signing key <ffmpeg-devel@ffmpeg.org>" (keys/ffmpeg-devel.asc).
FFMPEG_KEY = "FCF986EA15E6E293A5644F10B4322F04D67658D8"
FFMPEG_KEYRING = build.ROOT / "keys" / "ffmpeg-devel.asc"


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


def verify_ffmpeg(tarball: Path, url: str) -> None:
    signature = tarball.with_name(tarball.name + ".asc")
    signature.write_bytes(get(url + ".asc"))
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, GNUPGHOME=home)
        subprocess.run(["gpg", "--batch", "--quiet", "--import", str(FFMPEG_KEYRING)], env=env, check=True,
                       capture_output=True)
        result = subprocess.run(["gpg", "--batch", "--status-fd", "1", "--verify", str(signature), str(tarball)],
                                env=env, capture_output=True, text=True)
    # VALIDSIG <signing key fingerprint> ... <primary key fingerprint>
    valid = [line.split() for line in result.stdout.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
    if result.returncode != 0 or not valid or valid[0][-1] != FFMPEG_KEY:
        sys.exit(f"{url}: no good signature by {FFMPEG_KEY}:\n{result.stdout}{result.stderr}")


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
    if name == "ffmpeg":
        verify_ffmpeg(tarball, url)
    elif digest != published_sha256(name, version, url):
        sys.exit(f"{url} has SHA256 {digest}, which upstream does not publish for it")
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
    if newer:
        (build.ROOT / "sources.json").write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
