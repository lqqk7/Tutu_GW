#!/usr/bin/env python3
"""Verify published OpenClash templates and rule providers on GitHub Raw."""
import gzip
import re
import subprocess
import sys
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException

RAW = "https://raw.githubusercontent.com/lqqk7/Tutu_GW/main/"
FETCH_ERRORS = (OSError, HTTPException, EOFError, ValueError, zlib.error)
RULES = "OC_Rules/"
ASSET = re.compile(r"OC_Rules/(?:rule/[A-Za-z0-9_-]+\.yaml|Custom_Clash_(?:Lite|Client|Friend)\.ini)")


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args])


def changed_assets(before: str) -> list[str]:
    if not re.fullmatch(r"[0-9a-f]{40}", before):
        raise ValueError("Expected the full pre-push commit SHA")
    if before == "0" * 40:  # New branch or a manual full verification
        files = git("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", RULES)
    else:
        files = git("diff", "--no-renames", "--diff-filter=AM", "--name-only", "-z",
                    before, "HEAD", "--", RULES)
    return [path for path in files.decode().split("\0") if ASSET.fullmatch(path)]


def request(url: str, encoding: str) -> bytes:
    req = urllib.request.Request(url, headers={"Accept-Encoding": encoding})
    with urllib.request.urlopen(req, timeout=12) as response:
        data = response.read()
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            return gzip.decompress(data)
        return data


def verify(url: str, expected: bytes) -> None:
    # No query parameters: a cache-busted URL would not test OpenClash's entry.
    for encoding in ("identity", "gzip"):
        data = request(url, encoding=encoding)
        if data != expected:
            raise ValueError(f"{encoding} differs from published file "
                             f"({len(data)} bytes, expected {len(expected)})")


def verify_asset(path: str, expected: bytes) -> bool:
    url = RAW + path
    # Allow GitHub Raw's five-minute cache to expire before the last retry.
    for delay in (0, 30, 90, 210):
        if delay:
            print(f"Retrying {path} in {delay}s", flush=True)
            time.sleep(delay)
        try:
            verify(url, expected)
        except FETCH_ERRORS as exc:
            print(f"{url}: {exc}", file=sys.stderr, flush=True)
            continue
        print(f"Verified {url} (identity + gzip, {len(expected)} bytes)", flush=True)
        return True
    return False


def main(before: str) -> int:
    paths = changed_assets(before)
    if not paths:
        print("No published OpenClash templates or providers changed.")
        return 0

    # A newer push may already have published another version of a provider.
    newer = git("diff", "--no-renames", "--name-only", "-z", "HEAD", "origin/main", "--", RULES)
    superseded = set(newer.decode().split("\0"))
    pending = {}
    for path in paths:
        if path in superseded:
            print(f"Skipping {path}: main has moved on")
            continue
        pending[path] = git("show", f"HEAD:{path}")
    # Retry stale files independently.
    with ThreadPoolExecutor(max_workers=7) as pool:
        results = pool.map(verify_asset, pending, pending.values())
        failed = [path for path, ok in zip(pending, results) if not ok]
    if failed:
        print(f"::error::GitHub Raw verification failed: {', '.join(failed)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
