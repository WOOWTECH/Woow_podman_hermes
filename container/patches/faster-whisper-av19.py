#!/usr/bin/env python3
"""faster-whisper 1.2.1 on PyAV 19 (0.1.25).

The image replaces the base's PyAV 18.1.1 (bundled FFmpeg 8.1.3) with PyAV 19.1.0 (bundled FFmpeg
9.1): 8.1.3 has 15 Critical/High FFmpeg vulnerabilities fixed in 9.1 (the Store upgrade check,
0.1.24 -> 0.1.25). Upstream Hermes pins av==18.1.1 only because faster-whisper 1.2.1 calls
av.open(..., metadata_errors="ignore") and PyAV 19 removed that argument, so local speech-to-text
(stt provider `local`, the default when not signed in to Nous) would fail with a TypeError.

This applies the fix faster-whisper merged upstream (SYSTRAN/faster-whisper#1495, commit
2ce7f9d7a9fbe315a5804a33bf7224d42e101174, not in a release yet): on PyAV 19 the argument is not
passed. Only faster_whisper/audio.py changes, one call. Drop this script, and deps/av.txt, when
the Hermes base ships a faster-whisper release with #1495 and PyAV >= 19.1.

Exits 1 when faster-whisper is not 1.2.1 or the anchor is not there exactly once, so a base bump
fails the build. --check: exit 0 only when the file is patched.
"""
import importlib.metadata
import pathlib
import sys

VERSION = "1.2.1"
OLD = '    with av.open(input_file, mode="r", metadata_errors="ignore") as container:\n'
NEW = ('    # woow: faster-whisper#1495, PyAV 19 has no metadata_errors\n'
       '    with av.open(input_file, mode="r") as container:\n')

dist = importlib.metadata.distribution("faster-whisper")
if dist.version != VERSION:
    sys.exit(f"  [FAIL] faster-whisper {dist.version}, this patch is for {VERSION}: check whether it still needs it")
path = pathlib.Path(dist.locate_file("faster_whisper/audio.py"))
src = path.read_text(encoding="utf-8")

if "--check" in sys.argv[1:]:
    ok = src.count(NEW) == 1 and OLD not in src
    print(f"  [{'ok' if ok else 'FAIL'}] {path} {'patched' if ok else 'not patched'}")
    sys.exit(0 if ok else 1)
if src.count(NEW) == 1 and OLD not in src:
    print(f"  [skip] {path} (already patched)")
    sys.exit(0)
if src.count(OLD) != 1:
    sys.exit(f"  [FAIL] {path}: anchor found {src.count(OLD)} times, expected 1")
path.write_text(src.replace(OLD, NEW, 1), encoding="utf-8")
# The cached bytecode is for the old source; the venv is read-only at run time, so remove it here.
for pyc in (path.parent / "__pycache__").glob("audio.*.pyc"):
    pyc.unlink()
print(f"  [ok] {path}")
