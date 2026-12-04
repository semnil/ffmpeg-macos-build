"""Build ffmpeg and ffprobe for macOS on Apple Silicon from the sources sources.json pins.

The build links libopus (the Opus encoder yt-dlp asks for) and dav1d (AV1 decoding) statically, and the zlib and
libxml2 (the DASH demuxer) macOS ships dynamically, detects nothing else (--disable-autodetect), and comes out as LGPL
version 2.1 or later. The binaries link only libraries macOS ships, and are built for macOS 11.0 and later
(MACOSX_DEPLOYMENT_TARGET).

    python build.py          # build into work/ and write the release files into dist/

FFmpeg and dav1d are built from their release tarballs. libopus is built from the commit of its signed release tag
(`git archive` of that commit) with meson, together with the DNN model data its meson build needs to find, which the
release commit names by SHA256; its release tarball carries files that no signature covers (configure and the rest of
the autotools output, written when the tarball was made). The DNN features stay off, so none of the files the build
compiles reads the model data, and the release leaves it out: BUILD-INFO.txt names its URL and SHA256.

dist/ then holds ffmpeg.zip and ffprobe.zip (each with one binary), the source trees (the FFmpeg and dav1d tarballs
and the libopus tarball made from its commit), BUILD-INFO.txt, and NOTICES.txt (the copyright notices and licences of
the libopus and dav1d code in the binaries, from notices.py), with a .sha256 file in the sha256sum format next to each
zip and to NOTICES.txt. check.py checks the binaries.
"""

import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
DIST = ROOT / "dist"
DEPLOYMENT_TARGET = "11.0"
TOOLS = ("ffmpeg", "ffprobe")
# ninja comes from requirements.txt, next to the Python that runs this script.
NINJA = str(Path(sys.executable).parent / "ninja")
FFMPEG_CONFIGURE = [
    "--pkg-config-flags=--static",
    "--disable-autodetect",
    "--enable-zlib",
    "--enable-libxml2",
    "--enable-libopus",
    "--enable-libdav1d",
    "--disable-doc",
    "--disable-ffplay",
]


def sources() -> dict:
    return json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(name: str, source: dict) -> Path:
    """Download one file of a source (a tarball, the libopus model data) into work/dl/ and check it against the pinned
    SHA256."""
    path = WORK / "dl" / source["url"].rsplit("/", 1)[1]
    if not path.exists() or sha256(path) != source["sha256"]:
        path.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(source["url"], headers={"User-Agent": "ffmpeg-macos-build"})
        with urllib.request.urlopen(request, timeout=60) as response, path.open("wb") as f:
            shutil.copyfileobj(response, f)
    actual = sha256(path)
    if actual != source["sha256"]:
        sys.exit(f"{name}: {source['url']} has SHA256 {actual}, sources.json pins {source['sha256']}")
    return path


def git(args: list[str], repo: Path) -> str:
    return subprocess.run(["git", "--git-dir", str(repo), *args], capture_output=True, text=True,
                          check=True).stdout.strip()


def tag_objects(repo: Path, ref: str) -> tuple[str, ...]:
    """(tag object, commit) of a tag in a repository, or () when the repository does not have it."""
    result = subprocess.run(["git", "--git-dir", str(repo), "rev-parse", ref, f"{ref}^{{commit}}"],
                            capture_output=True, text=True)
    return tuple(result.stdout.split()) if result.returncode == 0 else ()


def fetch_tag(name: str, source: dict) -> Path:
    """Fetch the pinned tag of a git source into a bare repository in work/dl/ (unless it already holds the pinned
    tag object and commit), check that the tag and its commit are the pinned objects, and write
    work/dl/<name>-<version>-<commit>.tar.gz from the commit (`git archive`, with the top directory <name>-<version>/)."""
    repo = WORK / "dl" / f"{name}.git"
    if not repo.exists():
        subprocess.run(["git", "init", "--quiet", "--bare", str(repo)], check=True)
    ref = f"refs/tags/{source['tag']}"
    pinned = (source["tag_object"], source["commit"])
    if tag_objects(repo, ref) != pinned:
        subprocess.run(["git", "--git-dir", str(repo), "fetch", "--quiet", "--depth", "1", "--no-tags", source["git"],
                        f"+{ref}:{ref}"], check=True)
    tag_object, commit = tag_objects(repo, ref) or ("none", "none")
    if (tag_object, commit) != pinned:
        sys.exit(f"{name}: {source['git']} {source['tag']} is the tag object {tag_object} of the commit {commit}, "
                 f"sources.json pins {source['tag_object']} of {source['commit']}")
    path = WORK / "dl" / tree_name(name, source)
    archive = subprocess.run(["git", "--git-dir", str(repo), "archive", "--format=tar",
                              f"--prefix={name}-{source['version']}/", commit], capture_output=True, check=True).stdout
    # mtime=0 in the gzip header, so the same commit makes the same file.
    path.write_bytes(gzip.compress(archive, mtime=0))
    return path


def tree_name(name: str, source: dict) -> str:
    """The name of the file in dist/ that holds the source tree of one source: its tarball, or for a git source the
    tarball fetch_tag makes from the pinned commit."""
    if "git" in source:
        return f"{name}-{source['version']}-{source['commit'][:12]}.tar.gz"
    return source["url"].rsplit("/", 1)[1]


def source_files(name: str, source: dict) -> list[Path]:
    """The files of one source in work/dl/, fetched and checked. The first is the source tree, which dist/ holds."""
    if "git" in source:
        return [fetch_tag(name, source), fetch(f"{name} model", source["model"])]
    return [fetch(name, source)]


def release_names(pinned: dict) -> list[str]:
    """Every file a release holds: the source trees and the files package() writes."""
    trees = [tree_name(name, source) for name, source in pinned.items()]
    return sorted(trees + ["BUILD-INFO.txt", "NOTICES.txt", "NOTICES.txt.sha256", "ffmpeg.zip",
                                          "ffmpeg.zip.sha256", "ffprobe.zip", "ffprobe.zip.sha256"])


def extract(tarball: Path) -> Path:
    """Unpack a tarball into a fresh work/src/<top directory> and return that directory."""
    with tarfile.open(tarball) as tar:
        (top,) = {member.name.split("/", 1)[0] for member in tar.getmembers()}
        target = WORK / "src" / top
        shutil.rmtree(target, ignore_errors=True)
        tar.extractall(WORK / "src", filter="data")
    return target


def write_libxml2_pc(prefix: Path) -> None:
    """Write a pkg-config file for the libxml2 of the macOS SDK, which ships none, so that FFmpeg's configure finds
    it (--enable-libxml2 asks pkg-config for libxml-2.0). The binaries then link /usr/lib/libxml2.2.dylib."""
    sdk = Path(subprocess.run(["xcrun", "--show-sdk-path"], capture_output=True, text=True, check=True).stdout.strip())
    include = sdk / "usr" / "include" / "libxml2"
    header = (include / "libxml" / "xmlversion.h").read_text(encoding="utf-8")
    version = re.search(r'#define LIBXML_DOTTED_VERSION "([^"]+)"', header).group(1)
    pc = prefix / "lib" / "pkgconfig" / "libxml-2.0.pc"
    pc.parent.mkdir(parents=True, exist_ok=True)
    pc.write_text(f"Name: libxml-2.0\nDescription: libxml2 of the macOS SDK\nVersion: {version}\n"
                  f"Cflags: -I{include}\nLibs: -lxml2\n", encoding="utf-8")


def run(cmd: list[str], cwd: Path, env: dict, log: Path) -> None:
    with log.open("a", encoding="utf-8") as out:
        out.write(f"$ {' '.join(cmd)}\n")
        out.flush()
        result = subprocess.run(cmd, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT)
    if result.returncode != 0:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
        sys.exit(f"{' '.join(cmd)} exited with {result.returncode} in {cwd}; the end of {log}:\n" + "\n".join(tail))


def build(pinned: dict) -> dict:
    prefix = WORK / "prefix"
    shutil.rmtree(prefix, ignore_errors=True)
    logs = WORK / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    jobs = str(os.cpu_count() or 4)
    env = dict(os.environ, MACOSX_DEPLOYMENT_TARGET=DEPLOYMENT_TARGET,
               PKG_CONFIG_PATH=str(prefix / "lib" / "pkgconfig"))
    # meson, ninja and pkg-config come from requirements.txt, next to the Python that runs this script.
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    seconds = {}

    start = time.monotonic()
    files = {name: source_files(name, source) for name, source in pinned.items()}
    tarballs = {name: paths[0] for name, paths in files.items()}
    seconds["download"] = time.monotonic() - start

    start = time.monotonic()
    src = extract(tarballs["opus"])
    # The model data: meson.build names its files (dnn/*_data.c, .h) and fails without them, but with the DNN features
    # off, nothing compiled reads them.
    with tarfile.open(files["opus"][1]) as tar:
        tar.extractall(src, filter="data")
    # What `make dist` writes into a release tarball: meson reads the version from it outside a git checkout.
    (src / "package_version").write_text(f'PACKAGE_VERSION="{pinned["opus"]["version"]}"\n', encoding="utf-8")
    log = logs / "opus.log"
    # float-approx: the autotools build turns FLOAT_APPROX on for aarch64 by default (configure.ac) and meson does
    # not; with it, the Opus that ffmpeg encodes and decodes is the same as with the autotools build.
    run(["meson", "setup", "build", f"--prefix={prefix}", "--libdir=lib", "--default-library=static",
         "--buildtype=release", "-Dfloat-approx=true", "-Dtests=disabled", "-Ddocs=disabled",
         "-Dextra-programs=disabled"], src, env, log)
    run(["ninja", "-C", "build", f"-j{jobs}"], src, env, log)
    run(["ninja", "-C", "build", "install"], src, env, log)
    seconds["opus"] = time.monotonic() - start

    start = time.monotonic()
    src = extract(tarballs["dav1d"])
    log = logs / "dav1d.log"
    run(["meson", "setup", "build", f"--prefix={prefix}", "--libdir=lib", "--default-library=static",
         "--buildtype=release", "-Denable_tools=false", "-Denable_tests=false"], src, env, log)
    run(["ninja", "-C", "build", f"-j{jobs}"], src, env, log)
    run(["ninja", "-C", "build", "install"], src, env, log)
    seconds["dav1d"] = time.monotonic() - start

    start = time.monotonic()
    write_libxml2_pc(prefix)
    src = extract(tarballs["ffmpeg"])
    log = logs / "ffmpeg.log"
    run(["./configure", f"--prefix={prefix}", *FFMPEG_CONFIGURE], src, env, log)
    run(["make", f"-j{jobs}"], src, env, log)
    run(["make", "install"], src, env, log)
    seconds["ffmpeg"] = time.monotonic() - start
    return seconds


def write_with_digest(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` and its SHA256 in the sha256sum format to ``path`` + ".sha256"."""
    path.write_bytes(data)
    path.with_name(path.name + ".sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  {path.name}\n",
                                                     encoding="utf-8")


def package(pinned: dict) -> None:
    import notices  # imports this module

    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    for tool in TOOLS:
        binary = WORK / "prefix" / "bin" / tool
        archive = DIST / f"{tool}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            info = zipfile.ZipInfo(tool, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o100755 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, binary.read_bytes())
        (DIST / f"{tool}.zip.sha256").write_text(f"{sha256(archive)}  {archive.name}\n", encoding="utf-8")
    for name, source in pinned.items():
        shutil.copy2(WORK / "dl" / tree_name(name, source), DIST)
    write_with_digest(DIST / "NOTICES.txt", notices.render(pinned, NINJA).encode("utf-8"))
    ffmpeg = WORK / "prefix" / "bin" / "ffmpeg"
    version = subprocess.run([str(ffmpeg), "-hide_banner", "-version"], capture_output=True, text=True,
                             check=True).stdout
    clang = subprocess.run(["clang", "--version"], capture_output=True, text=True, check=True).stdout
    lines = ["Built by build.py of ffmpeg-macos-build from these sources (their source trees are next to this file):",
             ""]
    for name, s in pinned.items():
        if "git" in s:
            lines.append(f"{name} {s['version']}  {s['git']} tag {s['tag']} (tag object {s['tag_object']}, commit "
                         f"{s['commit']}), as {tree_name(name, s)}  sha256 {sha256(DIST / tree_name(name, s))}; model data, "
                         f"which nothing compiled reads (not in the release): "
                         f"{s['model']['url']}  sha256 {s['model']['sha256']}")
        else:
            lines.append(f"{name} {s['version']}  {s['url']}  sha256 {s['sha256']}")
    lines += ["", f"MACOSX_DEPLOYMENT_TARGET={DEPLOYMENT_TARGET}", "", clang.strip(), "", version.strip()]
    lines += ["", "SHA256 of the binaries:"]
    lines += [f"{sha256(WORK / 'prefix' / 'bin' / tool)}  {tool}" for tool in TOOLS]
    (DIST / "BUILD-INFO.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    if sys.version_info < (3, 12):
        sys.exit(f"build.py needs Python 3.12 or later (the build tools of requirements.txt and tarfile's filter), "
                 f"not {sys.version.split()[0]}")
    pinned = sources()
    seconds = build(pinned)
    package(pinned)
    for name, value in seconds.items():
        print(f"{name}: {value:.0f} s")
    for path in sorted(DIST.iterdir()):
        print(f"{path.name}: {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
