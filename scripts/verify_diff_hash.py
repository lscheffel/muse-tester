#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys


def compute_diff_sha256(base: str, commit: str) -> str:
    """Compute the deterministic SHA-256 digest of the diff between base and commit."""
    cmd = [
        "git",
        "-c",
        "core.quotepath=false",
        "diff",
        "--no-color",
        "--no-ext-diff",
        "--full-index",
        "--binary",
        f"{base}..{commit}",
    ]
    result = subprocess.run(cmd, check=True, capture_output=True)
    return hashlib.sha256(result.stdout).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify deterministic diff_sha256 between two Git commits."
    )
    parser.add_argument("base", help="Base commit SHA")
    parser.add_argument("commit", help="Target commit SHA")
    parser.add_argument(
        "--expected",
        help="Expected 64-char lowercase hex SHA-256 digest",
        default=None,
    )
    args = parser.parse_args()

    digest = compute_diff_sha256(args.base, args.commit)
    print(f"diff_sha256={digest}")

    if args.expected is not None:
        if digest == args.expected:
            print("STATUS=MATCH")
            return 0
        print(f"STATUS=MISMATCH expected={args.expected}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
