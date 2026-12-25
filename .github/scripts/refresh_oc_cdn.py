#!/usr/bin/env python3
"""Refresh changed OpenClash templates and providers published on main."""
import gzip
import json
import re
import subprocess
import sys
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException

# The running OpenClash profile uses this host instead of GitHub Raw. A generic
# jsDelivr purge can leave this hostname's gzip variant cached.
CDN = "https://fastly.jsdelivr.net/gh/lqqk7/Tutu_GW@main/"
RULES = "OC_Rules/"
ASSET = re.compile(r"OC_Rules/(?:rule/[A-Za-z0-9_-]+\.yaml|Custom_Clash_(?:Lite|Client|Friend)\.ini)")


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args])


def changed_assets(before: str) -> list[str]:
    if not re.fullmatch(r"[0-9a-f]{40}", before):
        raise ValueError("Expected the full pre-push commit SHA")
    if before == "0" * 40:  # New branch
        files = git("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", RULES)
    else:
        files = git("diff", "--no-renames", "--diff-filter=AM", "--name-only", "-z",
                    before, "HEAD", "--", RULES)
    return [path for path in files.decode().split("\0") if ASSET.fullmatch(path)]


def request(url: str, method: str = "GET", encoding: str = "identity") -> bytes:
    req = urllib.request.Request(url, method=method, headers={"Accept-Encoding": encoding})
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


def refresh(path: str, expected: bytes) -> bool:
    url = CDN + path
    # Even a Fastly MISS can return the previous @main snapshot just after
    # a push. Cached branches have stayed stale for over eight minutes.
    for delay in (0, 30, 300, 600):
        if delay:
            print(f"Retrying {path} in {delay}s", flush=True)
            time.sleep(delay)
        try:
            reply = json.loads(request(url, method="PURGE"))
            if not isinstance(reply, dict) or reply.get("status") != "ok":
                raise ValueError(f"Fastly did not confirm purge: {reply!r}")
            verify(url, expected)
            print(f"Verified {path} (identity + gzip, {len(expected)} bytes)", flush=True)
            return True
        except (OSError, HTTPException, EOFError, ValueError, zlib.error) as exc:
            print(f"{path}: {exc}", file=sys.stderr, flush=True)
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
    # One stale object must not delay purging the other changed files.
    with ThreadPoolExecutor(max_workers=7) as pool:
        results = pool.map(refresh, pending, pending.values())
        failed = [path for path, ok in zip(pending, results) if not ok]
    if failed:
        print(f"::error::CDN refresh failed: {', '.join(failed)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
