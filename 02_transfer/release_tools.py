"""Portable, manifest-based restoration. Uses only the Python standard library."""
import argparse
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = "equivoque-jk/harvest-defer-study"
TAG = "v1.0.0-g2c"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def parse_args(restore, argv):
    p = argparse.ArgumentParser(description="Restore data" if restore else "Verify data")
    sel = p.add_mutually_exclusive_group(required=True)
    sel.add_argument("--all", action="store_true", help="Select every experiment data ZIP.")
    sel.add_argument("--experiment", action="append", help="Experiment ID, e.g. G2d. Repeatable.")
    sel.add_argument("--asset", action="append", help="Exact ZIP filename. Repeatable.")
    if not restore:
        sel.add_argument("--git-only", action="store_true", help="Check the Git portion only.")
    p.add_argument("--from-dir", type=Path, metavar="DIR",
                   help=("Use local ZIPs instead of GitHub." if restore else
                         "Also verify local ZIPs in this directory."))
    return p.parse_args(argv)


def safe_name(name):
    """Require canonical POSIX paths that also remain safe on Windows."""
    parts = name.split("/")
    require(parts[:2] == ["conference", "B"] and len(parts) > 2,
            f"Outside the experiment directory: {name!r}")
    for part in parts:
        require(part and not part.endswith((".", " ")) and
                not re.search(r'[\x00-\x1f\\:*?"<>|]', part) and
                part.lower() != ".git" and not PureWindowsPath(part).is_reserved(),
                f"Unsafe filename: {name!r}")
    return unicodedata.normalize("NFC", name).casefold()


def regular(path, *, directory=False):
    """A missing path is allowed. Never follow a symlink or Windows reparse point."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400),
            f"Unsafe path or wrong file type: {path}")
    return True


def target(root, name, create=False):
    # 'name' must have passed safe_name() in the inventory reader.
    parts = name.split("/")
    parent = root
    for part in parts[:-1]:
        parent /= part
        if not regular(parent, directory=True):
            if not create:
                return root / name
            parent.mkdir()
    return parent / parts[-1]


def fingerprint(item):
    size, digest = int(item["bytes"]), item["sha256"]
    require(size >= 0 and re.fullmatch("[0-9a-f]{64}", digest), "Invalid size or SHA-256")
    return size, digest


def inventory(root, args):
    base = root / "02_transfer"
    for name in ("datasets.json", "inventory.tsv.gz"):
        require(regular(base / name), f"Missing metadata: {name}")
    data = json.loads((base / "datasets.json").read_text(encoding="utf-8-sig"))
    require(data["repo"] == REPO and data["tag"] == TAG, "Unexpected release identity")
    assets = {}
    for item in data["assets"]:
        name = item["name"]
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.zip", name) and name not in assets,
                f"Unsafe or repeated archive name: {name!r}")
        fingerprint(item)
        assets[name] = item
    require(assets, "Empty release catalog")
    selected = set(assets) if args.all else set()
    for experiment in args.experiment or []:
        matching = {name for name, item in assets.items()
                    if experiment.casefold() in {x.casefold() for x in item["experiments"]}}
        require(matching, f"Unknown experiment: {experiment}")
        selected.update(matching)
    for name in args.asset or []:
        require(name in assets, f"Unknown ZIP: {name}")
        selected.add(name)

    groups = {key: {} for key in ["git", *assets]}
    seen = set()
    with gzip.open(base / "inventory.tsv.gz", "rt", newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            path = row["path"]
            normalized = safe_name(path)
            require(normalized not in seen, f"Duplicate path: {path}")
            seen.add(normalized)
            groups[row["asset"]][path] = fingerprint(row)
    require(groups["git"], "Missing Git inventory")
    for name, item in assets.items():
        require(len(groups[name]) == int(item["files"]) > 0, f"Inventory count mismatch: {name}")
    return {n: assets[n] for n in assets if n in selected}, groups


def verify_file(path, expected):
    require(regular(path), f"Missing file: {path}")
    require(path.stat().st_size == expected[0], f"Size mismatch: {path}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    require(digest == expected[1], f"SHA-256 mismatch: {path}")


def check_targets(root, files, allow_missing):
    missing = set()
    for name, expected in files.items():
        path = target(root, name)
        if allow_missing and not regular(path):
            missing.add(name)
        else:
            verify_file(path, expected)
    return missing


def install(stream, path, expected):
    """Publish only complete, verified files and never replace an existing name."""
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".restore-", delete=False)
    try:
        with tmp:
            total = 0
            digest = hashlib.sha256()
            while block := stream.read(1024 * 1024):
                total += len(block)
                require(total <= expected[0], f"Too much data: {path}")
                tmp.write(block)
                digest.update(block)
        require((total, digest.hexdigest()) == expected, f"Content mismatch: {path}")
        # Hard link creation is atomic and fails if the destination already exists.
        os.link(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def process_archive(root, archive, item, files, missing):
    verify_file(archive, fingerprint(item))
    with zipfile.ZipFile(archive) as z:
        members = {}
        for entry in z.infolist():
            name = entry.orig_filename
            require(name == entry.filename and name in files and name not in members,
                    f"Unexpected or repeated ZIP member: {name!r}")
            mode = stat.S_IFMT(entry.external_attr >> 16)
            require(mode in (0, stat.S_IFREG) and not (entry.external_attr & 0x410) and
                    not entry.is_dir() and entry.file_size == files[name][0],
                    f"Invalid ZIP member: {name!r}")
            members[name] = entry
        require(members.keys() == files.keys(), f"Incomplete ZIP: {archive.name}")
        for i, name in enumerate(sorted(missing), 1):
            path = target(root, name, create=True)
            with z.open(members[name]) as stream:
                install(stream, path, files[name])
            if i % 10000 == 0:
                print(f"  {archive.name} {i:,}/{len(missing):,}", flush=True)


def run(root, restore, args):
    assets, groups = inventory(root, args)
    print(f"Checking {len(groups['git']):,} tracked experiment files", flush=True)
    check_targets(root, groups["git"], False)
    pending = {}
    # Check for conflicts in every selected group before publishing any file.
    for name in assets:
        print(f"Checking {name} ({len(groups[name]):,} files)", flush=True)
        pending[name] = check_targets(root, groups[name], restore)
    for name, item in assets.items():
        missing = pending[name]
        if args.from_dir:
            process_archive(root, args.from_dir / name, item, groups[name], missing)
        elif missing:
            print(f"Downloading {name} ({int(item['bytes']) / 2**20:.1f} MiB)", flush=True)
            with tempfile.TemporaryDirectory(prefix="harvest-data-") as d:
                subprocess.run(["gh", "release", "download", TAG, "--repo", REPO,
                                "--pattern", name, "--dir", d], check=True)
                process_archive(root, Path(d) / name, item, groups[name], missing)
        print(f"OK {name} ({len(missing):,} added)", flush=True)
    total = len(groups["git"]) + sum(len(groups[n]) for n in assets)
    print(f"OK {TAG} | {total:,} experiment files verified. Other files are unchanged.")


def main(restore, argv=None):
    args = parse_args(restore, argv)
    try:
        run(ROOT, restore, args)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, EOFError, csv.Error,
            subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0
