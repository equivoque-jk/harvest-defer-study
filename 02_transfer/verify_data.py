"""Read-only verification of Git files and selected experiment data."""
from release_tools import main

if __name__ == "__main__":
    raise SystemExit(main(restore=False))
