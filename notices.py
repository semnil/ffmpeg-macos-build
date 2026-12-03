"""Collect the copyright notices and licence texts of the libopus and dav1d code built into ffmpeg and ffprobe.

Their BSD licences ask a binary redistribution to reproduce each copyright notice, and many source files carry notices
of their own besides the ones in the libraries' COPYING files, so each library's section holds its COPYING and then
the notices of its files. The files are the ones the build compiled, sources and
the headers they include, as the compilers recorded them: the dependency files of libopus's make (`.deps/*.Plo`) and
the dependency log of dav1d's ninja (`ninja -t deps`). From each file the comments before its first line of code are
read; a file whose comments name no copyright (a generated table, config.h) adds nothing.

    render(pinned, ninja) -> the text build.py writes to dist/NOTICES.txt
"""

import re
import subprocess
from pathlib import Path

import build

# Where a BSD licence text starts in a file's comments; the lines before it are the notice (copyright, authors).
LICENCE_START = re.compile(r"^(Redistribution and use|Permission (is hereby granted|to use))")
COMMENT_LINE = re.compile(r"^\s*(//+|;+|#(?!\s*(include|define|if|ifdef|ifndef|else|endif|undef|pragma)\b))")


def opus_inputs(src: Path) -> set[Path]:
    """The files of libopus's source tree that make compiled, from the dependency files it wrote."""
    files = set()
    for record in src.rglob("*.Plo"):
        text = record.read_text(encoding="utf-8", errors="replace").replace("\\\n", " ")
        for line in text.splitlines():
            _, colon, deps = line.partition(":")
            if colon:
                files.update((src / name).resolve() for name in deps.split())
    return _inside(src, files)


def dav1d_inputs(src: Path, ninja: str) -> set[Path]:
    """The files of dav1d's source tree that ninja compiled, from its dependency log."""
    out = subprocess.run([ninja, "-C", str(src / "build"), "-t", "deps"], capture_output=True, text=True,
                         check=True).stdout
    files = {(src / "build" / line.strip()).resolve() for line in out.splitlines() if line.startswith("    ")}
    return _inside(src, files)


def _inside(src: Path, files: set[Path]) -> set[Path]:
    root = src.resolve()
    return {f for f in files if f.is_relative_to(root) and f.is_file()}


def leading_comments(path: Path) -> list[str]:
    """The lines of the comments before the first line of code, without the comment markers."""
    lines, block = [], False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if block:
            end = stripped.find("*/")
            lines.append(stripped[:end] if end >= 0 else stripped)
            block = end < 0
        elif stripped.startswith("/*"):
            body = stripped[2:]
            end = body.find("*/")
            lines.append(body[:end] if end >= 0 else body)
            block = end < 0
        elif COMMENT_LINE.match(line):
            lines.append(COMMENT_LINE.sub("", line, count=1))
        elif stripped:
            break
    cleaned = [re.sub(r"^[*\s]+", "", line).rstrip(" *") for line in lines]
    return [line for line in cleaned if not re.fullmatch(r"[-=*/#;\s]*", line)]


def split(lines: list[str]) -> tuple[tuple[str, ...], str]:
    """(notice lines, licence text) of one file's comments; ((), "") when they name no copyright."""
    if not any("copyright" in line.lower() for line in lines):
        return (), ""
    start = next((i for i, line in enumerate(lines) if LICENCE_START.match(line)), len(lines))
    notice = tuple(line for line in lines[:start] if line)
    return notice, " ".join(" ".join(lines[start:]).split())


def library_notices(files: set[Path]) -> dict[str, list[tuple[str, ...]]]:
    """For each licence text, the distinct notices that come with it, in file order. Licence texts that differ only
    in list markers, punctuation or case are one licence, printed as the first file has it."""
    texts: dict[str, str] = {}
    grouped: dict[str, list[tuple[str, ...]]] = {}
    for path in sorted(files):
        notice, licence = split(leading_comments(path))
        if not notice:
            continue
        key = re.sub(r"[^a-z]+", "", re.sub(r"(^|\s)(-|\d+\.)(?=\s)", " ", licence.lower()))
        texts.setdefault(key, licence)
        if notice not in grouped.setdefault(key, []):
            grouped[key].append(notice)
    return {texts[key]: notices for key, notices in grouped.items()}


def render(pinned: dict, ninja: str) -> str:
    src = build.WORK / "src"
    opus, dav1d = src / f"opus-{pinned['opus']['version']}", src / f"dav1d-{pinned['dav1d']['version']}"
    sections = [
        (f"libopus {pinned['opus']['version']}", opus, opus_inputs(opus)),
        (f"dav1d {pinned['dav1d']['version']}", dav1d, dav1d_inputs(dav1d, ninja)),
    ]
    out = ["The copyright notices and licences of the libopus and dav1d code in ffmpeg and ffprobe: for each library,",
           "its COPYING, then the notices in the comments of the source files the build compiled (written by",
           "notices.py of ffmpeg-macos-build; the source tarballs are in the release)."]
    for title, root, files in sections:
        out += ["", "=" * 78, f"{title} ({len(files)} files compiled)", "=" * 78, "", "COPYING:", "",
                *(root / "COPYING").read_text(encoding="utf-8").rstrip("\n").splitlines(), "", "-" * 78]
        for licence, notices in library_notices(files).items():
            for notice in notices:
                out += ["", *notice]
            if licence:
                out += ["", *_wrap(licence)]
            out += ["", "-" * 78]
    return "\n".join(out) + "\n"


def _wrap(text: str, width: int = 78) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    return lines + ([line] if line else [])
