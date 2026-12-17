"""Restore upstream Git metadata for legacy runners in a disposable replica.

The operation never checks out files and never replaces an existing .git.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import hashlib
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HARVEST = ROOT/"conference"/"B"/"harvest"
BUNDLE = ROOT/"02_transfer"/"harvest-upstream.bundle"
COMMIT = "05b260e08f0199a8159219f9678ebd8fb0d55a39"
PATCHED = {"src/harvest/layout/engine.py","src/harvest/routing/processor.py",
           "src/harvest/routing/scheduler.py","src/harvest/routing/criticality.py"}


def git(directory, *args):
    return subprocess.check_output(["git","-C",str(directory),*args],text=True).strip()


def main():
    if (HARVEST/".git").exists() or (HARVEST/".git").is_symlink():
        raise SystemExit("An inner .git already exists. Leaving it unchanged.")
    if not (HARVEST/"src/harvest/routing/criticality.py").is_file():
        raise SystemExit("Modified Harvest source not found. Use a clean release copy.")
    # Verify the upstream tree and patch in isolation. Move only Git metadata.
    with TemporaryDirectory(prefix=".upstream-",dir=ROOT) as d:
        base=Path(d)
        subprocess.run(["git","clone","--quiet","--no-checkout",str(BUNDLE),str(base)],check=True)
        if git(base,"rev-parse","HEAD")!=COMMIT:
            raise SystemExit("Unexpected upstream commit.")
        git(base,"config","core.autocrlf","false")
        git(base,"config","core.filemode","false")
        git(base,"checkout","--quiet","--detach",COMMIT)
        git(base,"remote","remove","origin")
        git(base,"apply","--whitespace=nowarn",str(HARVEST.parent/"harvest-defer.patch"))
        for rel in set(git(base,"ls-files").splitlines())|PATCHED:
            ref, live = base/rel, HARVEST/rel
            if not live.is_file() or hashlib.sha256(ref.read_bytes()).digest()!=hashlib.sha256(live.read_bytes()).digest():
                raise SystemExit("Source differs from pinned patch: "+rel)
        if os.path.lexists(HARVEST/".git"):
            raise SystemExit("Unexpected existing repository. No changes made.")
        os.rename(base/".git",HARVEST/".git")
    print("Restored upstream HEAD",git(HARVEST,"rev-parse","HEAD"))
    print("Modified sources were preserved. No upstream remote is configured.")


if __name__ == "__main__":
    main()
