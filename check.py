"""Check the ffmpeg and ffprobe that build.py put in work/prefix/bin, and the release files in dist/.

    python check.py

Each check prints one line; the script exits non-zero after the first that fails.
"""

import math
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

import build

BIN = build.WORK / "prefix" / "bin"
SAMPLES = build.ROOT / "tests"
SYSTEM_LIBRARIES = ("/usr/lib/", "/System/Library/")
# The opening of `ffmpeg -L` for an LGPL build (a GPL build says "GNU General Public License" here).
LICENSE = "under the terms of the GNU Lesser General Public\nLicense as published by the Free Software Foundation; either\nversion 2.1 of the License"


def ok(message: str) -> None:
    print(f"ok: {message}")


def fail(message: str) -> None:
    sys.exit(f"FAILED: {message}")


def output(cmd: list, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if check and result.returncode != 0:
        fail(f"{' '.join(map(str, cmd))} exited with {result.returncode}:\n{result.stderr[-2000:]}")
    return result


def check_linkage(tool: str) -> None:
    lines = output(["otool", "-L", BIN / tool]).stdout.splitlines()[1:]
    libraries = [line.split(" (", 1)[0].strip() for line in lines]
    outside = [lib for lib in libraries if not lib.startswith(SYSTEM_LIBRARIES)]
    if outside:
        fail(f"{tool} links libraries macOS does not ship: {outside}")
    ok(f"{tool} links only libraries macOS ships ({len(libraries)})")


def check_minimum_os(tool: str) -> None:
    text = output(["vtool", "-show-build", BIN / tool]).stdout
    minos = re.search(r"minos (\S+)", text)
    if not minos or minos.group(1) != build.DEPLOYMENT_TARGET:
        fail(f"{tool} has minos {minos and minos.group(1)}, not {build.DEPLOYMENT_TARGET}")
    ok(f"{tool} is built for macOS {build.DEPLOYMENT_TARGET} and later (minos)")


def check_version_and_license(pinned: dict) -> None:
    version = output([BIN / "ffmpeg", "-hide_banner", "-version"]).stdout.splitlines()[0]
    if not version.startswith(f"ffmpeg version {pinned['ffmpeg']['version']} "):
        fail(f"ffmpeg reports {version!r}, sources.json pins {pinned['ffmpeg']['version']}")
    license_text = output([BIN / "ffmpeg", "-hide_banner", "-L"]).stdout
    if LICENSE not in license_text:
        fail(f"ffmpeg -L does not state the LGPL version 2.1 or later:\n{license_text[:500]}")
    ok(f"{version}, LGPL version 2.1 or later")


def check_loudness(tmp: Path) -> None:
    """ebur128 on a 1 kHz sine of peak 0.125 (the sine source's default) in both channels.

    BS.1770 gives 10*log10(2 * 0.125**2 / 2) = -18.1 LUFS integrated and 20*log10(0.125) = -18.1 dBTP true peak.
    """
    tone = tmp / "tone.wav"
    output([BIN / "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
            "sine=frequency=1000:sample_rate=48000:duration=10", "-af", "pan=stereo|c0=c0|c1=c0",
            "-c:a", "pcm_s16le", tone])
    stderr = output([BIN / "ffmpeg", "-hide_banner", "-nostats", "-i", tone, "-af", "ebur128=peak=true", "-f",
                     "null", "-"]).stderr
    summary = stderr[stderr.rfind("Summary"):]
    integrated = float(re.search(r"I:\s*(-?[\d.]+)\s*LUFS", summary).group(1))
    peak = float(re.search(r"Peak:\s*(-?[\d.]+)\s*dBFS", summary).group(1))
    expected_integrated = 10 * math.log10(2 * 0.125 ** 2 / 2)
    expected_peak = 20 * math.log10(0.125)
    if abs(integrated - expected_integrated) > 0.15 or abs(peak - expected_peak) > 0.15:
        fail(f"ebur128 gives {integrated} LUFS and {peak} dBTP, expected {expected_integrated:.1f} and "
             f"{expected_peak:.1f}")
    ok(f"ebur128: {integrated} LUFS, true peak {peak} dBTP")


def check_opus_encoder(tmp: Path) -> None:
    out = tmp / "tone.opus"
    output([BIN / "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", tmp / "tone.wav", "-vn", "-acodec",
            "libopus", out])
    codec = output([BIN / "ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                    out]).stdout.strip()
    if codec != "opus":
        fail(f"ffprobe reads the libopus output as {codec!r}")
    ok("libopus encodes, ffprobe reads it back")


def check_dash(tmp: Path) -> None:
    """The analyze apps take a local path the user types, and a DASH manifest (.mpd) with its segments next to it is
    read through the DASH demuxer, which needs libxml2: ffprobe reads its duration and ebur128 measures its audio."""
    mpd = tmp / "dash" / "tone.mpd"
    mpd.parent.mkdir()
    output([BIN / "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", tmp / "tone.wav", "-c:a", "aac", "-f",
            "dash", "-seg_duration", "1", mpd])
    duration = float(output([BIN / "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                             mpd]).stdout.strip())
    if abs(duration - 10) > 0.1:
        fail(f"ffprobe reads the DASH manifest as {duration} s long, not 10 s")
    stderr = output([BIN / "ffmpeg", "-hide_banner", "-nostats", "-i", mpd, "-af", "ebur128", "-f", "null",
                     "-"]).stderr
    summary = stderr[stderr.rfind("Summary"):]
    integrated = float(re.search(r"I:\s*(-?[\d.]+)\s*LUFS", summary).group(1))
    expected = 10 * math.log10(2 * 0.125 ** 2 / 2)
    if abs(integrated - expected) > 0.3:
        fail(f"ebur128 gives {integrated} LUFS for the DASH manifest, expected {expected:.1f}")
    ok(f"a DASH manifest reads: {duration:.3f} s, {integrated} LUFS")


def check_av1_video() -> None:
    """The loudness command of analyze-loudness keeps the video stream, so an AV1 video must decode."""
    output([BIN / "ffmpeg", "-hide_banner", "-nostats", "-loglevel", "error", "-i", SAMPLES / "av1.mp4", "-af",
            "ebur128=peak=true", "-f", "null", "-"])
    ok("an AV1 video decodes with its audio")


def check_dist(pinned: dict) -> None:
    names = sorted(path.name for path in build.DIST.iterdir())
    if names != build.release_names(pinned):
        fail(f"dist/ holds {names}, a release holds {build.release_names(pinned)}")
    for tool in build.TOOLS:
        archive = build.DIST / f"{tool}.zip"
        with zipfile.ZipFile(archive) as z:
            if z.namelist() != [tool] or z.read(tool) != (BIN / tool).read_bytes():
                fail(f"{archive.name} does not hold exactly the built {tool}")
        digest, name = (build.DIST / f"{tool}.zip.sha256").read_text(encoding="utf-8").split()
        if name != archive.name or digest != build.sha256(archive):
            fail(f"{archive.name}.sha256 does not match {archive.name}")
    info = (build.DIST / "BUILD-INFO.txt").read_text(encoding="utf-8").splitlines()
    for name, source in pinned.items():
        tree = build.tree_name(name, source)
        line = next((line for line in info if line.startswith(f"{name} {source['version']} ")), "")
        # A tarball's URL ends with its name, and the libopus tree is named before its SHA256.
        if f"{tree}  sha256 {build.sha256(build.DIST / tree)}" not in line:
            fail(f"BUILD-INFO.txt does not give the SHA256 of {tree} on the line of {name}")
    ok("dist/ holds the release files, and the zips and source trees match their SHA256")


def check_notices(pinned: dict) -> None:
    """NOTICES.txt is what notices.py collects from this build, with its SHA256 file, and names the libraries."""
    import notices

    path = build.DIST / "NOTICES.txt"
    text = path.read_text(encoding="utf-8")
    if text != notices.render(pinned, build.NINJA):
        fail("dist/NOTICES.txt is not what notices.py collects from work/")
    digest, name = (build.DIST / "NOTICES.txt.sha256").read_text(encoding="utf-8").split()
    if name != path.name or digest != build.sha256(path):
        fail("NOTICES.txt.sha256 does not match NOTICES.txt")
    sections = re.split(r"\n={78}\n(?=libopus |dav1d )", text)
    for name, library in (("opus", "libopus"), ("dav1d", "dav1d")):
        title = f"{library} {pinned[name]['version']} ("
        section = next((s for s in sections if s.startswith(title)), None)
        if section is None:
            fail(f"NOTICES.txt has no section for {library} {pinned[name]['version']}")
        # The COPYING of the source tree in dist/, read here and not by notices.py.
        with tarfile.open(build.DIST / build.tree_name(name, pinned[name])) as tar:
            (member,) = [m for m in tar.getmembers() if m.name.count("/") == 1 and m.name.endswith("/COPYING")]
            copying = tar.extractfile(member).read().decode("utf-8").rstrip("\n")
        if copying not in section:
            fail(f"the {library} section of NOTICES.txt does not hold the COPYING of its source tree")
    ok(f"NOTICES.txt: {len(text.splitlines())} lines, with its SHA256 file")


def main() -> None:
    pinned = build.sources()
    for tool in build.TOOLS:
        check_linkage(tool)
        check_minimum_os(tool)
    check_version_and_license(pinned)
    with tempfile.TemporaryDirectory() as tmp:
        check_loudness(Path(tmp))
        check_opus_encoder(Path(tmp))
        check_dash(Path(tmp))
    check_av1_video()
    check_dist(pinned)
    check_notices(pinned)


if __name__ == "__main__":
    main()
