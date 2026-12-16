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

def finish(status: str, message: str, code: int) -> int:
    output = Path(os.environ.get("GITHUB_OUTPUT", "/dev/null"))
    summary = Path(os.environ.get("GITHUB_STEP_SUMMARY", "/dev/null"))
    with output.open("a", encoding="utf-8") as f:
        f.write(f"status={status}\n")
    with summary.open("a", encoding="utf-8") as f:
        f.write(f"## Diff preparation: **{status}**\n\n{message}\n")
    print(f"{status}: {message}")
    return code

def prepare() -> tuple[int, str]:
    base = os.environ["PR_BASE_SHA"]
    pr = os.environ["PR_NUMBER"]
    if not re.fullmatch(r"[0-9a-f]{40,64}", base):
        raise SystemExit("FAIL: invalid base SHA")
    if not pr.isdigit():
        raise SystemExit("FAIL: invalid PR number")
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
    return len(diff), head

def main() -> int:
    try:
        size, head = prepare()
        return finish("PASS", f"Bounded text diff prepared: {size} bytes; head SHA {head}.", 0)
    except SystemExit as exc:
        message = str(exc)
        if message.startswith("BLOCKED:"):
            return finish("BLOCKED", message, 78)
        return finish("FAIL", message or "diff preparation failed", 1)
    except subprocess.CalledProcessError:
        return finish("FAIL", "Git diff preparation failed; command output suppressed.", 1)
    except (OSError, UnicodeError, KeyError, ValueError) as exc:
        return finish("FAIL", f"Diff preparation error: {type(exc).__name__}.", 1)

if __name__ == "__main__":
    raise SystemExit(main())
