#!/usr/bin/env python3
"""DuckDuckGo web-research lane. Sends metadata/search terms, never PR source code."""
from __future__ import annotations
from html.parser import HTMLParser
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

MAX_DIFF_BYTES = 180_000
MAX_QUERIES = 5
MAX_RESULTS_PER_QUERY = 5
USER_AGENT = "Sovereignty-Provider-Council/1.0 (+read-only security research)"

class ResultParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self.current = None
        self.capture = None
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "a" and "result__a" in classes:
            self.current = {"url": attrs.get("href", ""), "title": ""}
            self.capture = "title"
        elif tag in ("a", "div") and "result__snippet" in classes and self.results:
            self.current = self.results[-1]
            self.capture = "snippet"
    def handle_data(self, data):
        if self.current is not None and self.capture:
            key = "title" if self.capture == "title" else "snippet"
            self.current[key] = (self.current.get(key, "") + data).strip()
    def handle_endtag(self, tag):
        if self.current is not None and tag == "a" and self.capture == "title":
            self.capture = None
            if self.current.get("title"):
                self.results.append(self.current)
                self.current = None
        elif self.current is not None and tag == "div" and self.capture == "snippet":
            self.capture = None
            self.current = None

def unwrap_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname and parsed.hostname.endswith("duckduckgo.com"):
        target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
        if target:
            url = target
    parsed = urllib.parse.urlparse(url)
    if not parsed.scheme in ("http", "https") or not parsed.hostname:
        return ""
    if parsed.hostname == "duckduckgo.com" or parsed.hostname.endswith(".duckduckgo.com"):
        return ""
    return url

def queries_from_diff(diff: str) -> list[str]:
    paths = [line[6:].strip() for line in diff.splitlines() if line.startswith("+++ b/")]
    queries = []
    dependency_names = set()
    current_path = ""
    dep_files = ("requirements", "package.json", "pyproject.toml", "go.mod", "cargo.toml", "pom.xml", "build.gradle")
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current_path = line[6:].lower()
        elif line.startswith("+") and not line.startswith("+++"):
            if any(Path(current_path).name.startswith(name) or Path(current_path).name.lower() == name for name in dep_files):
                raw = line[1:].strip()
                match = re.match(r'["\']?([A-Za-z0-9_.@/-]+)["\']?\s*(?:[=<>~!^]|:|\s)', raw)
                if match:
                    name = match.group(1).strip("/").split("/")[-1]
                    if name and name.lower() not in ("name", "version", "dependencies", "devdependencies"):
                        dependency_names.add(name)
    for name in sorted(dependency_names)[:3]:
        queries.append(f'"{name}" security advisory vulnerability CVE official')
    lowered = diff.lower()
    if any(word in lowered for word in ("subprocess", "shell=true", "os.system", "child_process")):
        queries.append("OWASP command injection prevention secure subprocess guidance")
    if any(word in lowered for word in ("yaml", "workflow", "github actions", "pull_request_target")) or any(p.endswith((".yml", ".yaml")) for p in paths):
        queries.append("GitHub Actions pull_request_target security hardening official documentation")
    if any(word in lowered for word in ("jwt", "oauth", "authorization", "bearer")):
        queries.append("OWASP API authentication authorization security guidance")
    if not queries:
        suffixes = sorted({Path(p).suffix for p in paths if Path(p).suffix})[:2]
        topic = " ".join(suffixes) if suffixes else "software"
        queries.append(f"{topic} secure coding official security guidance")
    return list(dict.fromkeys(q[:180] for q in queries))[:MAX_QUERIES]

def search(query: str) -> list[dict]:
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query, "kl": "us-en"})
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.8",
        "Cache-Control": "no-store",
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError(f"DuckDuckGo returned HTTP {response.status}")
        raw = response.read(1_500_000).decode("utf-8", "replace")
    parser = ResultParser()
    parser.feed(raw)
    cleaned = []
    seen = set()
    for item in parser.results:
        target = unwrap_url(item.get("url", ""))
        title = re.sub(r"\s+", " ", item.get("title", "")).strip()
        snippet = re.sub(r"\s+", " ", item.get("snippet", "")).strip()
        if target and title and target not in seen:
            seen.add(target)
            cleaned.append({"title": title[:240], "url": target, "snippet": snippet[:500]})
        if len(cleaned) >= MAX_RESULTS_PER_QUERY:
            break
    return cleaned

def main() -> int:
    out = Path(os.environ.get("GITHUB_OUTPUT", "/dev/null"))
    summary = Path(os.environ.get("GITHUB_STEP_SUMMARY", "/dev/null"))
    def finish(status: str, message: str, code: int) -> int:
        with out.open("a", encoding="utf-8") as f:
            f.write(f"status={status}\n")
        with summary.open("a", encoding="utf-8") as f:
            f.write(f"## DuckDuckGo web research: **{status}**\n\n{message}\n")
        print(f"{status}: {message}")
        return code
    diff_path = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "ulpa-pr-review.diff"
    if not diff_path.is_file():
        return finish("FAIL", "Prepared diff is missing.", 1)
    diff = diff_path.read_text(encoding="utf-8", errors="strict")
    if not diff or len(diff.encode()) > MAX_DIFF_BYTES:
        return finish("BLOCKED", "Diff is empty or exceeds the configured ceiling.", 78)
    queries = queries_from_diff(diff)
    all_results = []
    request_count = 0
    try:
        for query in queries:
            request_count += 1
            results = search(query)
            all_results.append((query, results))
    except Exception as exc:
        return finish("FAIL", f"DuckDuckGo search request failed: {type(exc).__name__}; requests attempted: {request_count}.", 1)
    total = sum(len(results) for _, results in all_results)
    if total == 0:
        return finish("PASS", f"DuckDuckGo search completed; queries: {request_count}; results: 0. Zero results is not represented as an AI review or a security clearance.", 0)
    lines = [
        f"Search evidence: {request_count} DuckDuckGo HTML searches; {total} unique result links; "
        "tokens: NOT_APPLICABLE (search lane, not an LLM); billed cost: NOT_RETURNED."
    ]
    for query, results in all_results:
        lines.extend(["", f"### Query: \`{query}\`"])
        if not results:
            lines.append("- No results returned.")
        for item in results:
            lines.append(f"- [{item['title']}]({item['url']})")
            if item["snippet"]:
                lines.append(f"  - {item['snippet']}")
    lines.extend(["", "This lane supplies external research leads only. It does not claim to have semantically reviewed the diff, verified a vulnerability, or cleared the change. Each source must be independently inspected by the reviewer."])
    return finish("PASS", "\n".join(lines), 0)

if __name__ == "__main__":
    raise SystemExit(main())
