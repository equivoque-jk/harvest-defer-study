"""Fetch the unmodified HARVEST source this study used into ./harvest and check every file hash.

    python setup_harvest.py

HARVEST is not redistributed here: its repository does not state a license.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
URL = "https://github.com/jannikpflieger/harvest_magic_state.git"
COMMIT = "05b260e08f0199a8159219f9678ebd8fb0d55a39"

target = ROOT / "harvest"
if not target.exists():
    subprocess.run(["git", "clone", "-q", "--no-checkout", URL, str(target)], check=True)
    subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(target), "checkout", "-q", COMMIT], check=True)
wanted = json.loads((ROOT / "experiment" / "manifest_v2_56.json").read_text())["harvest_src_sha256"]
bad = [f for f, h in wanted.items() if not (ROOT / f).exists() or hashlib.sha256((ROOT / f).read_bytes()).hexdigest() != h]
print(f"HARVEST {COMMIT[:8]}: {len(wanted) - len(bad)}/{len(wanted)} files match")
sys.exit(bool(bad))
