"""Resolve the local Stockfish executable without relying on any experiment archive."""

import os
import shutil
import sys
from hashlib import file_digest
from pathlib import Path

if sys.version_info < (3, 11) or not __debug__:
    raise SystemExit("Use Python 3.11 or later with assertions enabled.")
location = os.environ.get("MOVELAB_ENGINE") or shutil.which("stockfish")
if not location:
    raise SystemExit(
        "Set MOVELAB_ENGINE to the Stockfish 17.1 executable or add stockfish to PATH."
    )
binary = Path(location).expanduser().resolve()
if not binary.is_file() or not os.access(binary, os.X_OK):
    raise SystemExit("MOVELAB_ENGINE must point to an executable file.")
with binary.open("rb") as stream:
    engine_sha256 = file_digest(stream, "sha256").hexdigest()
verified_build = engine_sha256 in {
    "9345c44970093cabed9757be86a9ca86809a5b6ca1bdc654cf51a5eed7568858",
    "7fecbc0b26454b62be5e3b237b58dc5666401b56e520aeb1b0bf8f53fa8f2ef3",
}
if not verified_build:
    print(
        "Stockfish executable differs from the recorded builds. Results may differ.",
        file=sys.stderr,
    )
