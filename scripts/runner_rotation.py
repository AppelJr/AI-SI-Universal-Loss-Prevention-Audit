#!/usr/bin/env python3
"""Evidence-conscious GitHub Actions runner-pool selection for ULPA CI."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

THRESHOLD = 0.80
API = "https://api.github.com"


@dataclass(frozen=True)
class Pool:
    name: str
    labels: tuple[str, ...]
    kind: str


def parse_pools(raw: str | None) -> list[Pool]:
    if not raw:
        raw = '[{"name":"ubuntu-latest","labels":["ubuntu-latest"],"kind":"hosted"}]'
    try:
        values = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("ULPA_RUNNER_POOLS must be valid JSON") from exc
    if not isinstance(values, list) or not values:
        raise ValueError("ULPA_RUNNER_POOLS must be a non-empty JSON array")
    pools: list[Pool] = []
    names: set[str] = set()
    for item in values:
        if not isinstance(item, dict):
            raise ValueError("each runner pool must be an object")
        name, labels, kind = item.get("name"), item.get("labels"), item.get("kind")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", name):
            raise ValueError("runner pool name is invalid")
        if name in names:
            raise ValueError("runner pool names must be unique")
        if not isinstance(labels, list) or not labels or any(
            not isinstance(label, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", label)
            for label in labels
        ):
            raise ValueError(f"runner pool {name} has invalid labels")
        if kind not in ("self-hosted", "hosted"):
            raise ValueError(f"runner pool {name} kind must be self-hosted or hosted")
        names.add(name)
        pools.append(Pool(name, tuple(labels), kind))
    return sorted(pools, key=lambda pool: 0 if pool.kind == "self-hosted" else 1)


def parse_actions_minutes(payload: dict[str, Any]) -> float | None:
    """Sum only explicitly minute-denominated Actions usage; never infer units."""
    items = payload.get("usageItems")
    if not isinstance(items, list):
        return None
    total = 0.0
    found = False
    for item in items:
        if not isinstance(item, dict):
            continue
        product = str(item.get("product", "")).strip().casefold()
        unit = str(item.get("unitType", "")).strip().casefold()
        if product not in {"actions", "github actions"} or unit not in {"minute", "minutes"}:
            continue
        quantity = item.get("grossQuantity", item.get("quantity"))
        if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or quantity < 0:
            return None
        total += float(quantity)
        found = True
    return total if found else None


def choose_pool(
    pools: list[Pool],
    online_self_hosted: set[str],
    *,
    minutes_used: float | None,
    minute_limit: float | None,
    usage_limit_reached: bool = False,
    source_pool: str | None = None,
    forced_pool: str | None = None,
) -> tuple[Pool | None, str]:
    available = [p for p in pools if p.kind == "hosted" or p.name in online_self_hosted]
    if forced_pool and forced_pool != "auto":
        selected = next((p for p in available if p.name == forced_pool), None)
        return (selected, "manual_pool_override" if selected else "requested_pool_unavailable")
    if not available:
        return None, "no_available_runner_pool"

    if usage_limit_reached:
        if source_pool:
            self_hosted = next((p for p in available if p.kind == "self-hosted" and p.name != source_pool), None)
            if self_hosted:
                return self_hosted, "usage_limit_reached"
            source_index = next((i for i, p in enumerate(available) if p.name == source_pool), -1)
            start = source_index + 1 if source_index >= 0 else 0
            fallback = next((p for p in available[start:] if p.name != source_pool), None)
        else:
            fallback = available[1] if len(available) > 1 else None
        return (fallback, "usage_limit_reached" if fallback else "no_fallback_pool_available")

    high_usage = (
        minutes_used is not None
        and minute_limit is not None
        and minute_limit > 0
        and minutes_used >= minute_limit * THRESHOLD
    )
    if high_usage:
        self_hosted = next((p for p in available if p.kind == "self-hosted"), None)
        if self_hosted:
            return self_hosted, "self_hosted_priority"
        fallback = available[1] if len(available) > 1 else None
        return (fallback, "threshold_80_percent" if fallback else "threshold_reached_no_fallback")

    return available[0], "below_threshold_primary"


def _request_json(url: str, token: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ULPA-runner-rotation/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not isinstance(result, dict):
        raise ValueError("GitHub API response was not an object")
    return result


def get_online_self_hosted(repo: str, pools: list[Pool], token: str | None) -> set[str]:
    self_hosted = [p for p in pools if p.kind == "self-hosted"]
    if not token or not self_hosted:
        return set()
    try:
        payload = _request_json(f"{API}/repos/{repo}/actions/runners?per_page=100", token)
        runners = payload.get("runners", [])
        online = []
        for runner in runners if isinstance(runners, list) else []:
            if not isinstance(runner, dict) or runner.get("status") != "online" or runner.get("busy") is True:
                continue
            labels = {label.get("name") for label in runner.get("labels", []) if isinstance(label, dict)}
            online.append(labels)
        return {
            pool.name for pool in self_hosted
            if any(set(pool.labels).issubset(labels) for labels in online)
        }
    except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
        return set()


def get_billing_minutes(account: str, scope: str, token: str | None, now: datetime) -> tuple[float | None, str]:
    if not token or not account or scope not in {"user", "org"}:
        return None, "billing_usage_unconfigured"
    endpoint = "users" if scope == "user" else "organizations"
    encoded_account = urllib.parse.quote(account, safe="")
    url = f"{API}/{endpoint}/{encoded_account}/settings/billing/usage?year={now.year}&month={now.month}"
    try:
        payload = _request_json(url, token)
        minutes = parse_actions_minutes(payload)
        return minutes, "verified" if minutes is not None else "billing_minutes_not_returned"
    except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
        return None, "billing_usage_unavailable"


def build_event(
    *, now: datetime, account: str, cycle: str, reason: str,
    source_pool: str | None, selected: Pool | None,
    minutes_used: float | None, minute_limit: float | None, billing_status: str,
) -> dict[str, Any]:
    utilization = (minutes_used / minute_limit) if minutes_used is not None and minute_limit else None
    return {
        "schema": "ulpa.runner-rotation/1.0",
        "timestamp": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "account": account or None,
        "billing_cycle": cycle,
        "trigger_reason": reason,
        "source_pool": source_pool,
        "destination_pool": selected.name if selected else None,
        "minutes_used": minutes_used,
        "minute_limit": minute_limit,
        "utilization_percent": round(utilization * 100, 2) if utilization is not None else None,
        "billing_evidence_status": billing_status,
        "status": "ROUTED" if selected else "NO_FALLBACK",
    }


def main() -> int:
    try:
        pools = parse_pools(os.environ.get("ULPA_RUNNER_POOLS"))
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        now = datetime.now(timezone.utc)
        cycle = now.strftime("%Y-%m")
        account = os.environ.get("ULPA_BILLING_ACCOUNT", "")
        scope = os.environ.get("ULPA_BILLING_SCOPE", "user")
        limit_raw = os.environ.get("ACTIONS_MINUTE_LIMIT", "")
        minute_limit = float(limit_raw) if limit_raw else None
        if minute_limit is not None and minute_limit <= 0:
            raise ValueError("ACTIONS_MINUTE_LIMIT must be positive")
        minutes_used, billing_status = get_billing_minutes(
            account, scope, os.environ.get("ULPA_BILLING_TOKEN"), now
        )
        online = get_online_self_hosted(repo, pools, os.environ.get("ULPA_RUNNER_TOKEN"))
        usage_limit_reached = os.environ.get("USAGE_LIMIT_REACHED", "false").casefold() == "true"
        source_pool = os.environ.get("SOURCE_POOL") or None
        selected, reason = choose_pool(
            pools, online, minutes_used=minutes_used, minute_limit=minute_limit,
            usage_limit_reached=usage_limit_reached, source_pool=source_pool,
            forced_pool=os.environ.get("RUNNER_POOL", "auto"),
        )
        available = [p for p in pools if p.kind == "hosted" or p.name in online]
        event = build_event(
            now=now, account=account, cycle=cycle, reason=reason,
            source_pool=source_pool or (available[0].name if available else None),
            selected=selected, minutes_used=minutes_used,
            minute_limit=minute_limit, billing_status=billing_status,
        )
        event_path = Path(os.environ.get("RUNNER_ROTATION_EVENT_PATH", "runner-rotation-event.json"))
        event_path.write_text(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
        if selected is None:
            print("Runner rotation could not select an available pool; refusing to claim a reroute.", file=sys.stderr)
            return 2
        output = os.environ.get("GITHUB_OUTPUT")
        if output:
            with open(output, "a", encoding="utf-8") as stream:
                stream.write(f"runs_on={json.dumps(list(selected.labels), separators=(',', ':'))}\n")
                stream.write(f"pool_name={selected.name}\n")
                stream.write(f"trigger_reason={reason}\n")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as stream:
                stream.write(f"### Runner pool selection: {event['status']}\n")
                stream.write(f"- Destination: `{selected.name}`\n- Reason: `{reason}`\n")
                stream.write(f"- Billing evidence: `{billing_status}`\n- Cycle: `{cycle}`\n")
        print(json.dumps(event, sort_keys=True))
        return 0
    except (ValueError, OSError) as exc:
        print(f"Runner rotation configuration error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
