"""Local one-dispatch ledger. Checkpoints contain only validated public model results."""

from __future__ import annotations

import json
import sqlite3

from storygraph.core.errors import ContractError
from storygraph.services.canon_snapshot import content_hash, canonical_json


class ReferenceRuns:
    def __init__(self, store):
        self.store = store
        with store._lock, store._connection:
            store._connection.executescript("""
            CREATE TABLE IF NOT EXISTS reference_writing_runs(
              id TEXT NOT NULL PRIMARY KEY,fingerprint TEXT NOT NULL UNIQUE,
              project_id TEXT NOT NULL,scene_id TEXT NOT NULL,status TEXT NOT NULL,
              receipt TEXT NOT NULL,proposal_id TEXT);
            CREATE TABLE IF NOT EXISTS reference_attempts(
              id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, prior_run_id TEXT,
              planned_calls INTEGER NOT NULL, status TEXT NOT NULL, receipt TEXT NOT NULL,
              partial_text TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS reference_checkpoints(
              fingerprint TEXT NOT NULL,stage TEXT NOT NULL,input_hash TEXT NOT NULL,
              output_hash TEXT NOT NULL,output_text TEXT NOT NULL,run_id TEXT NOT NULL,
              PRIMARY KEY(fingerprint,stage));
            CREATE TABLE IF NOT EXISTS reference_display(
              fingerprint TEXT PRIMARY KEY, names TEXT NOT NULL, rhythm TEXT NOT NULL);
            """)

    def begin(self, plan, run_id, resume_run_id=None):
        db = self.store._connection
        with self.store._lock, db:
            try:
                if resume_run_id:
                    row = db.execute(
                        """UPDATE reference_writing_runs SET id=?,status='reserved',receipt='[]'
                        WHERE fingerprint=? AND project_id=? AND scene_id=? AND id=?
                        AND status IN ('failed','unknown') AND proposal_id IS NULL""",
                        (
                            run_id,
                            plan.fingerprint,
                            plan.pack.project,
                            plan.pack.scene,
                            resume_run_id,
                        ),
                    )
                    if not row.rowcount:
                        raise ContractError("reference_resume_conflict")
                else:
                    db.execute(
                        "INSERT INTO reference_writing_runs VALUES (?,?,?,?,?,?,NULL)",
                        (
                            run_id,
                            plan.fingerprint,
                            plan.pack.project,
                            plan.pack.scene,
                            "reserved",
                            "[]",
                        ),
                    )
                db.execute(
                    "INSERT INTO reference_attempts VALUES (?,?,?,?,?,?,?)",
                    (run_id, plan.fingerprint, resume_run_id, plan.calls, "reserved", "[]", ""),
                )
                db.execute(
                    "INSERT OR IGNORE INTO reference_display VALUES (?,?,?)",
                    (
                        plan.fingerprint,
                        canonical_json(
                            [actor["name"] for actor in plan.pack.actors][: plan.calls - 2]
                        ),
                        canonical_json(plan.pack.style_rhythm),
                    ),
                )
            except sqlite3.IntegrityError:
                raise ContractError("reference_request_already_started") from None

    def update(self, run_id, status, receipts, proposal_id=None):
        db = self.store._connection
        payload = canonical_json(receipts)
        with self.store._lock, db:
            row = db.execute(
                """UPDATE reference_writing_runs SET status=?,receipt=?,proposal_id=?
                        WHERE id=? AND status IN ('reserved','running')""",
                (status, payload, proposal_id, run_id),
            )
            if not row.rowcount:
                raise ContractError("reference_resume_conflict")
            db.execute(
                "UPDATE reference_attempts SET status=?,receipt=? WHERE id=?",
                (status, payload, run_id),
            )
            if status == "completed":
                db.execute("UPDATE reference_attempts SET partial_text='' WHERE id=?", (run_id,))

    def partial(self, run_id, text):
        if not text or len(text) > 80000:
            return
        with self.store._lock, self.store._connection as db:
            db.execute(
                "UPDATE reference_attempts SET partial_text=? WHERE id=? AND status='running'",
                (text, run_id),
            )

    def save(self, plan, stage, input_hash, output, run_id):
        with self.store._lock, self.store._connection as db:
            db.execute(
                "INSERT INTO reference_checkpoints VALUES(?,?,?,?,?,?)",
                (plan.fingerprint, stage, input_hash, content_hash(output), output, run_id),
            )

    def load(self, plan, stage, input_hash):
        with self.store._lock:
            row = self.store._connection.execute(
                "SELECT input_hash,output_hash,output_text,run_id FROM reference_checkpoints WHERE fingerprint=? AND stage=?",
                (plan.fingerprint, stage),
            ).fetchone()
        if row and (row[0] != input_hash or content_hash(row[2]) != row[1]):
            raise ContractError("reference_checkpoint_mismatch")
        return row

    def performance_texts(self, project, scene, fingerprint, proposal_id):
        """Public actor replies only, bound to the exact completed proposal and receipt."""
        with self.store._lock:
            db = self.store._connection
            row = db.execute(
                """SELECT receipt FROM reference_writing_runs
                WHERE project_id=? AND scene_id=? AND fingerprint=? AND proposal_id=?
                AND status='completed'""",
                (project, scene, fingerprint, proposal_id),
            ).fetchone()
            if not row:
                raise ContractError("reference_proposal_scope")
            replies = []
            for receipt in json.loads(row[0]):
                stage = receipt["stage"]
                if stage not in ("actor_1", "actor_2", "actor_3", "actor_4"):
                    continue
                item = db.execute(
                    """SELECT input_hash,output_hash,output_text FROM reference_checkpoints
                    WHERE fingerprint=? AND stage=?""",
                    (fingerprint, stage),
                ).fetchone()
                if (
                    not item
                    or item[0] != receipt["input_hash"]
                    or item[1] != receipt["output_hash"]
                    or content_hash(item[2]) != item[1]
                    or stage != f"actor_{len(replies) + 1}"
                ):
                    raise ContractError("reference_checkpoint_mismatch")
                replies.append(item[2])
            return replies

    def recent(self, project, scene):
        """Return a small, read-only history. Never reconstruct a prompt or retry grant."""
        with self.store._lock:
            rows = self.store._connection.execute(
                """SELECT r.fingerprint, r.status, r.receipt, d.names, d.rhythm
                   FROM reference_writing_runs r
                   LEFT JOIN reference_attempts a ON a.id=r.id
                   LEFT JOIN reference_display d ON d.fingerprint=r.fingerprint
                   WHERE r.project_id=? AND r.scene_id=?
                   ORDER BY COALESCE(a.rowid,0) DESC, r.rowid DESC LIMIT 10""",
                (project, scene),
            ).fetchall()
        result = []
        for fingerprint, state, receipt, names, rhythm in rows:
            stages = json.loads(receipt)
            result.append(
                {
                    "fingerprint": fingerprint,
                    "state": state,
                    "started_at": stages[0].get("started_at") if stages else None,
                    "names": json.loads(names) if names else [],
                    "rhythm": json.loads(rhythm) if rhythm else None,
                    "receipts": [{k: r[k] for k in ("stage", "model", "status")} for r in stages],
                }
            )
        return result

    def status(self, project, scene, fingerprint):
        with self.store._lock:
            db = self.store._connection
            row = db.execute(
                """SELECT r.id,r.status,r.proposal_id,a.planned_calls,r.receipt,
                           length(a.partial_text) FROM reference_writing_runs r
                           LEFT JOIN reference_attempts a ON a.id=r.id
                           WHERE r.fingerprint=? AND r.project_id=? AND r.scene_id=?""",
                (fingerprint, project, scene),
            ).fetchone()
            completed = (
                [
                    r[0]
                    for r in db.execute(
                        "SELECT stage FROM reference_checkpoints WHERE fingerprint=? ORDER BY rowid",
                        (fingerprint,),
                    )
                ]
                if row
                else []
            )
        receipts = json.loads(row[4]) if row else []
        planned = (row[3] or 0) if row else 0
        return {
            "state": row[1] if row else "new",
            "run_id": row[0] if row else None,
            "proposal_id": row[2] if row else None,
            "planned_calls": planned,
            "completed_stages": completed,
            "remaining_calls": max(0, planned - len(completed)),
            "partial_characters": (row[5] or 0) if row else 0,
            "active_stage": receipts[-1]["stage"] if receipts and row[1] == "running" else None,
        }
