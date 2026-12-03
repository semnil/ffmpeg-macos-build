"""Compare the versions sources.json pins with the newest releases upstream; exit 1 when one is newer.

    python check_upstream.py

A newer release is built by updating its entry in sources.json (version, url, sha256) in a pull request.
"""

import re
import sys
import urllib.request

import build

LISTINGS = {
    "ffmpeg": ("https://ffmpeg.org/releases/", r"ffmpeg-([0-9]+(?:\.[0-9]+)+)\.tar\.xz\b"),
    "opus": ("https://downloads.xiph.org/releases/opus/", r"opus-([0-9]+(?:\.[0-9]+)+)\.tar\.gz\b"),
    "dav1d": ("https://downloads.videolan.org/pub/videolan/dav1d/", r'href="([0-9]+(?:\.[0-9]+)+)/"'),
}


def key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def newest(url: str, pattern: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "ffmpeg-macos-build"})
    with urllib.request.urlopen(request, timeout=60) as response:
        page = response.read().decode("utf-8", errors="replace")
    versions = set(re.findall(pattern, page))
    if not versions:
        sys.exit(f"{url} lists no release")
    return max(versions, key=key)


def main() -> None:
    pinned = build.sources()
    behind = []
    for name, (url, pattern) in LISTINGS.items():
        latest = newest(url, pattern)
        current = pinned[name]["version"]
        print(f"{name}: pinned {current}, newest {latest} ({url})")
        if key(latest) > key(current):
            behind.append(f"{name} {latest}")
    if behind:
        sys.exit("newer than sources.json: " + ", ".join(behind))


if __name__ == "__main__":
    main()
