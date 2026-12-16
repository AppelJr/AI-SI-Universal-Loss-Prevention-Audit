from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from council_scar import CouncilChainStore, SubRecord, Tags, ValidationError


def tags(lane: str = "council") -> Tags:
    return Tags(
        company="OpenAI",
        model="model-id-as-returned",
        lane=lane,
        capability="code_review",
        event_type="PROPOSAL_SEALED",
        timestamp_utc="2026-12-16T00:00:00Z",
        timestamp_local="2026-12-15T19:00:00-05:00",
    )


def record(cycle_id: str, sub_id: str, lane: str = "council") -> SubRecord:
    return SubRecord(
        sub_id=sub_id,
        cycle_id=cycle_id,
        sequence=-1,
        prev_sub_hash=None,
        who="provider:model",
        what="review_action",
        where="playground",
        why="test_contract",
        result="review_emitted",
        tags=tags(lane),
        how_det="deterministic adapter invocation",
        how_rep="provider response metadata",
        reasoning_output="bounded review output" if lane in {"council", "judge", "router"} else "",
    )


class CouncilChainTests(unittest.TestCase):
    def test_append_creates_sha3_512_linked_subrecords(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CouncilChainStore(Path(tmp) / "council.sqlite3")
            store.start_cycle("cycle-1", "task-1", ["council"])
            first = store.append_sub(record("cycle-1", "sub-1"))
            second = store.append_sub(record("cycle-1", "sub-2"))
            self.assertEqual(first.sequence, 0)
            self.assertIsNone(first.prev_sub_hash)
            self.assertTrue(first.sub_hash.startswith("sha3-512:"))
            self.assertEqual(second.sequence, 1)
            self.assertEqual(second.prev_sub_hash, first.sub_hash)
            self.assertEqual(store.verify_chain("cycle-1"), (True, "ok"))

    def test_model_lane_requires_reasoning_or_explicit_truncation(self):
        sub = record("cycle-1", "sub-1")
        sub.sequence = 0
        sub.reasoning_output = ""
        with self.assertRaises(ValidationError):
            sub.seal()
        sub.reasoning_truncated = True
        self.assertTrue(sub.seal().sub_hash.startswith("sha3-512:"))

    def test_emit_requires_mandatory_tags_and_fields(self):
        sub = record("cycle-1", "sub-1")
        sub.tags = tags()
        sub.tags = Tags(
            company="OpenAI", model="", lane="council", capability="x",
            event_type="PROPOSAL_SEALED", timestamp_utc="2026-12-16T00:00:00Z",
            timestamp_local="2026-12-15T19:00:00-05:00",
        )
        with self.assertRaises(ValidationError):
            sub.seal()

    def test_chain_detects_payload_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "council.sqlite3"
            store = CouncilChainStore(db)
            store.start_cycle("cycle-1", "task-1", ["council"])
            store.append_sub(record("cycle-1", "sub-1"))
            with store._conn() as conn:
                row = conn.execute("SELECT payload FROM subs WHERE sub_id='sub-1'").fetchone()
                payload = json.loads(row["payload"])
                payload["result"] = "tampered"
                conn.execute("UPDATE subs SET payload=? WHERE sub_id='sub-1'", (json.dumps(payload),))
            ok, reason = store.verify_chain("cycle-1")
            self.assertFalse(ok)
            self.assertIn("sub_hash mismatch", reason)

    def test_unknown_cycle_is_not_an_empty_valid_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CouncilChainStore(Path(tmp) / "council.sqlite3")
            self.assertEqual(store.verify_chain("missing"), (False, "cycle not found"))


if __name__ == "__main__":
    unittest.main()
