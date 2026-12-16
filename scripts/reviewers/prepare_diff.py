#!/usr/bin/env python3
"""Prepare a bounded, text-only PR diff from trusted base-branch code."""
from __future__ import annotations
import base64
import os
import re
import subprocess
import sys
from pathlib import Path

MAX_DIFF_BYTES = 180_000
SECRET_PATTERNS = [
    re.compile(rb"-----BEGIN (?:OPENSSH|RSA|EC|PRIVATE) PRIVATE KEY-----"),
    re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(rb"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(rb"\bxai-[A-Za-z0-9_-]{20,}\b"),
    re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
]

def run(*args: str) -> bytes:
    return subprocess.check_output(args, stderr=subprocess.STDOUT)

def main() -> int:
    base = os.environ["PR_BASE_SHA"]
    pr = os.environ["PR_NUMBER"]
    if not re.fullmatch(r"[0-9a-f]{40,64}", base):
        raise SystemExit("FAIL: invalid base SHA")
    if not pr.isdigit():
        raise SystemExit("FAIL: invalid PR number")
    if os.environ.get("PR_IS_FORK", "").lower() == "true":
        raise SystemExit("BLOCKED: fork PR provider review is disabled by policy")
    token = os.environ.get("GH_TOKEN", "")
    if not token:
        raise SystemExit("BLOCKED: read-only GitHub token unavailable")
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    fetch = lambda ref: run("git", "-c", f"http.extraheader=AUTHORIZATION: basic {auth}", "fetch", "--no-tags", "--depth=1", "origin", ref)
    try:
        run("git", "cat-file", "-e", f"{base}^{{commit}}")
    except subprocess.CalledProcessError:
        fetch(base)
    target = f"refs/remotes/pull/{pr}/head"
    fetch(f"refs/pull/{pr}/head:{target}")
    head = run("git", "rev-parse", target).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", head):
        raise SystemExit("FAIL: fetched head SHA invalid")
    numstat = run("git", "diff", "--numstat", base, head, "--")
    if any(line.startswith(b"-\t-\t") for line in numstat.splitlines()):
        raise SystemExit("BLOCKED: binary file changes are not sent to external reviewers")
    diff = run("git", "diff", "--no-ext-diff", "--no-renames", "--unified=5", base, head, "--")
    if not diff:
        raise SystemExit("BLOCKED: empty PR diff")
    if len(diff) > MAX_DIFF_BYTES:
        raise SystemExit(f"BLOCKED: PR diff is {len(diff)} bytes; limit is {MAX_DIFF_BYTES}")
    for pattern in SECRET_PATTERNS:
        if pattern.search(diff):
            raise SystemExit("BLOCKED: probable credential/private-key material detected in diff")
    out = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "ulpa-pr-review.diff"
    out.write_bytes(diff)
    print(f"DIFF_READY bytes={len(diff)} head_sha={head}")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError:
        print("FAIL: git diff preparation failed", file=sys.stderr)
        raise SystemExit(1)
