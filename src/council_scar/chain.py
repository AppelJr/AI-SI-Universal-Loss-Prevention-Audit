from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

COMPANIES = frozenset({"OpenAI", "Anthropic", "SpaceXSI", "owner"})
MODEL_LANES = frozenset({"router", "council", "judge", "dream", "patch4", "maint"})
EVENT_TYPES = frozenset({
    "CYCLE_STARTED", "LANE_SPAWNED", "PROPOSAL_SEALED", "COUNCIL_AGGREGATED",
    "JUDGE_VERDICT", "ENVELOPE_EMITTED", "REWORK_REQUESTED", "YANK_QUARANTINE",
    "ESCALATION_OPENED", "HALT", "WATCHER_CLEAR", "WATCHER_DRIFT", "WATCHER_BREAK",
    "MAINT_DETECT", "MAINT_REPAIR", "MAINT_QUARANTINE", "MAINT_RESTORE",
    "DREAM_CANDIDATE", "DREAM_REJECT", "POLICY_TRANSITION", "RETRIEVAL_VERIFIED",
    "RETRIEVAL_QUARANTINED", "COUNCIL_CONTRADICTION",
})
MODEL_LANE_SET = frozenset({"council", "judge", "router"})


class ChainError(Exception):
    """Base exception for the council sub-record chain."""


class ValidationError(ChainError):
    """Raised when a record does not meet the emit contract."""


class IntegrityError(ChainError):
    """Raised when persisted chain data fails verification."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha3_512_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return "sha3-512:" + hashlib.sha3_512(data).hexdigest()


@dataclass(frozen=True)
class Tags:
    company: str
    model: str
    lane: str
    capability: str
    event_type: str
    timestamp_utc: str
    timestamp_local: str
    repo: str = "playground"
    branch: str = "n/a"
    file: str = "n/a"

    def validate(self) -> None:
        missing = [
            name for name in (
                "company", "model", "lane", "capability", "event_type",
                "timestamp_utc", "timestamp_local",
            ) if not isinstance(getattr(self, name), str) or not getattr(self, name).strip()
        ]
        if missing:
            raise ValidationError(f"missing mandatory tags: {missing}")
        if self.company not in COMPANIES:
            raise ValidationError(f"unknown company: {self.company}")
        if self.lane not in MODEL_LANES:
            raise ValidationError(f"unknown lane: {self.lane}")
        if self.event_type not in EVENT_TYPES:
            raise ValidationError(f"unknown event_type: {self.event_type}")
        try:
            parsed = datetime.fromisoformat(self.timestamp_utc.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError
        except ValueError:
            raise ValidationError("timestamp_utc must be ISO-8601 with an explicit timezone") from None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SubRecord:
    sub_id: str
    cycle_id: str
    sequence: int
    prev_sub_hash: Optional[str]
    who: str
    what: str
    where: str
    why: str
    result: str
    tags: Tags
    how_det: str = ""
    how_rep: str = ""
    reasoning_output: str = ""
    reasoning_truncated: bool = False
    sub_hash: str = ""

    def body_for_hash(self) -> dict:
        return {
            "sub_id": self.sub_id, "cycle_id": self.cycle_id,
            "sequence": self.sequence, "prev_sub_hash": self.prev_sub_hash,
            "who": self.who, "what": self.what, "where": self.where,
            "why": self.why, "result": self.result, "how_det": self.how_det,
            "how_rep": self.how_rep, "reasoning_output": self.reasoning_output,
            "reasoning_truncated": self.reasoning_truncated, "tags": self.tags.to_dict(),
        }

    def seal(self) -> "SubRecord":
        self.tags.validate()
        for name in ("sub_id", "cycle_id", "who", "what", "where", "why", "result"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ValidationError(f"{name} is mandatory")
        if self.sequence < 0:
            raise ValidationError("sequence must be non-negative")
        if self.tags.lane in MODEL_LANE_SET and not self.reasoning_output and not self.reasoning_truncated:
            raise ValidationError(
                "model-lane sub-record requires reasoning_output (or explicit reasoning_truncated=True)"
            )
        if self.reasoning_truncated and self.reasoning_output:
            raise ValidationError("reasoning_output and reasoning_truncated cannot both be set")
        self.sub_hash = sha3_512_hex(canonical_json(self.body_for_hash()))
        return self

    def to_dict(self) -> dict:
        data = self.body_for_hash()
        data["sub_hash"] = self.sub_hash
        return data


@dataclass
class Cycle:
    cycle_id: str
    started_at: str
    task_id: str
    lanes_invoked: list[str]
    terminal_verdict: Optional[str] = None
    parent_hash: str = ""

    def seal_header(self) -> "Cycle":
        if not self.cycle_id or not self.task_id or not self.started_at:
            raise ValidationError("cycle_id, started_at, and task_id are mandatory")
        body = {
            "cycle_id": self.cycle_id, "started_at": self.started_at,
            "task_id": self.task_id, "lanes_invoked": list(self.lanes_invoked),
            "terminal_verdict": self.terminal_verdict,
        }
        self.parent_hash = sha3_512_hex(canonical_json(body))
        return self

    def to_dict(self) -> dict:
        return {
            "cycle_id": self.cycle_id, "started_at": self.started_at,
            "task_id": self.task_id, "lanes_invoked": list(self.lanes_invoked),
            "terminal_verdict": self.terminal_verdict, "parent_hash": self.parent_hash,
        }


class CouncilChainStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    def _init(self) -> None:
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS cycles (
                    cycle_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS subs (
                    sub_id TEXT PRIMARY KEY,
                    cycle_id TEXT NOT NULL REFERENCES cycles(cycle_id),
                    sequence INTEGER NOT NULL CHECK(sequence >= 0),
                    prev_sub_hash TEXT,
                    sub_hash TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    UNIQUE(cycle_id, sequence)
                )
            """)

    def start_cycle(self, cycle_id: str, task_id: str, lanes: Sequence[str]) -> Cycle:
        cy = Cycle(cycle_id, _utc_now(), task_id, list(lanes)).seal_header()
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO cycles (cycle_id, payload) VALUES (?, ?)",
                (cy.cycle_id, canonical_json(cy.to_dict())),
            )
            conn.commit()
        return cy

    def last_sub_hash(self, cycle_id: str) -> Optional[str]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT sub_hash FROM subs WHERE cycle_id=? ORDER BY sequence DESC LIMIT 1",
                (cycle_id,),
            ).fetchone()
        return row["sub_hash"] if row else None

    def next_sequence(self, cycle_id: str) -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(sequence), -1) AS m FROM subs WHERE cycle_id=?",
                (cycle_id,),
            ).fetchone()
        return int(row["m"]) + 1

    def append_sub(self, sub: SubRecord) -> SubRecord:
        # Serialize read/compute/insert so concurrent emitters cannot fork the chain.
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cycle = conn.execute("SELECT 1 FROM cycles WHERE cycle_id=?", (sub.cycle_id,)).fetchone()
            if not cycle:
                conn.rollback()
                raise ChainError(f"cycle not found: {sub.cycle_id}")
            row = conn.execute(
                "SELECT sequence, sub_hash FROM subs WHERE cycle_id=? ORDER BY sequence DESC LIMIT 1",
                (sub.cycle_id,),
            ).fetchone()
            sub.sequence = int(row["sequence"]) + 1 if row else 0
            sub.prev_sub_hash = row["sub_hash"] if row else None
            sub.seal()
            conn.execute("""
                INSERT INTO subs (sub_id, cycle_id, sequence, prev_sub_hash, sub_hash, payload)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                sub.sub_id, sub.cycle_id, sub.sequence, sub.prev_sub_hash,
                sub.sub_hash, canonical_json(sub.to_dict()),
            ))
            conn.commit()
        return sub

    def list_subs(self, cycle_id: str) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT payload FROM subs WHERE cycle_id=? ORDER BY sequence ASC",
                (cycle_id,),
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def verify_chain(self, cycle_id: str) -> tuple[bool, str]:
        with self._conn() as conn:
            cycle = conn.execute("SELECT payload FROM cycles WHERE cycle_id=?", (cycle_id,)).fetchone()
        if not cycle:
            return False, "cycle not found"
        subs = self.list_subs(cycle_id)
        if not subs:
            return True, "empty chain"
        prev: Optional[str] = None
        for index, raw in enumerate(subs):
            try:
                if raw.get("cycle_id") != cycle_id or raw.get("sequence") != index:
                    return False, f"seq {index}: cycle/sequence mismatch"
                tags = Tags(**raw["tags"])
                tags.validate()
                rebuilt = SubRecord(
                    sub_id=raw["sub_id"], cycle_id=raw["cycle_id"],
                    sequence=raw["sequence"], prev_sub_hash=raw.get("prev_sub_hash"),
                    who=raw["who"], what=raw["what"], where=raw["where"],
                    why=raw["why"], result=raw["result"], tags=tags,
                    how_det=raw.get("how_det", ""), how_rep=raw.get("how_rep", ""),
                    reasoning_output=raw.get("reasoning_output", ""),
                    reasoning_truncated=bool(raw.get("reasoning_truncated", False)),
                )
                rebuilt.seal()
            except (KeyError, TypeError, ValidationError) as exc:
                return False, f"seq {index}: invalid record: {exc}"
            if raw.get("prev_sub_hash") != prev:
                return False, f"seq {index}: prev_sub_hash link broken"
            if raw.get("sub_hash") != rebuilt.sub_hash:
                return False, f"seq {index}: sub_hash mismatch"
            prev = raw["sub_hash"]
        return True, "ok"

    def set_terminal(self, cycle_id: str, verdict: str) -> Cycle:
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT payload FROM cycles WHERE cycle_id=?", (cycle_id,)).fetchone()
            if not row:
                conn.rollback()
                raise ChainError(f"cycle not found: {cycle_id}")
            data = json.loads(row["payload"])
            cy = Cycle(
                cycle_id=data["cycle_id"], started_at=data["started_at"],
                task_id=data["task_id"], lanes_invoked=data["lanes_invoked"],
                terminal_verdict=verdict,
            ).seal_header()
            conn.execute(
                "UPDATE cycles SET payload=? WHERE cycle_id=?",
                (canonical_json(cy.to_dict()), cycle_id),
            )
            conn.commit()
        return cy
