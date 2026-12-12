"""Local, non-Draft crash cache. Never participates in model inputs or canon."""

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from threading import RLock
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from storygraph.core.agent_config import AgentPermissionLevel
from storygraph.core.errors import ContractError, GraphStoreError


class RecoveryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str
    base_draft_id: str | None = None
    base_version: int | None = None
    text: str = Field(max_length=2_000_000)
    summary: str = Field(max_length=100_000)
    clear: bool = False


def register_editor_recovery_routes(app, *, settings, graph_query, require_permission):
    path = settings.workspace_dir / "editor_recovery.sqlite" if settings else None
    workspace_id = (
        hashlib.sha256(str(settings.workspace_dir.resolve()).encode()).hexdigest()
        if settings
        else uuid4().hex
    )
    memory = {}
    lock = RLock()

    @contextmanager
    def connect():
        settings.ensure_workspace()
        db = sqlite3.connect(path)
        db.execute(
            "CREATE TABLE IF NOT EXISTS recovery (project TEXT, scene TEXT, payload TEXT, PRIMARY KEY(project,scene))"
        )
        try:
            with db:
                yield db
        finally:
            db.close()

    def validate(project_id, scene_id):
        require_permission(AgentPermissionLevel.READ_ONLY)
        try:
            graph_query.scene_node(project_id=project_id, scene_id=scene_id)
        except (ContractError, GraphStoreError) as exc:
            raise HTTPException(404, "Scene unavailable") from exc

    @app.get("/projects/{project_id}/scenes/{scene_id}/editor-recovery")
    def read_recovery(project_id: str, scene_id: str):
        validate(project_id, scene_id)
        if path is None:
            with lock:
                return {
                    "workspace_id": workspace_id,
                    "recovery": memory.get((project_id, scene_id)),
                }
        with lock, connect() as db:
            row = db.execute(
                "SELECT payload FROM recovery WHERE project=? AND scene=?", (project_id, scene_id)
            ).fetchone()
        return {"workspace_id": workspace_id, "recovery": json.loads(row[0]) if row else None}

    @app.post("/projects/{project_id}/scenes/{scene_id}/editor-recovery")
    def write_recovery(project_id: str, scene_id: str, request: RecoveryWrite):
        validate(project_id, scene_id)
        require_permission(AgentPermissionLevel.READ_GENERATE)
        if request.workspace_id != workspace_id:
            raise HTTPException(409, "Workspace changed")
        if path is None:
            with lock:
                if request.clear:
                    memory.pop((project_id, scene_id), None)
                else:
                    memory[(project_id, scene_id)] = request.model_dump(
                        exclude={"clear", "workspace_id"}
                    )
            return {"ok": True}
        with lock, connect() as db:
            if request.clear:
                db.execute(
                    "DELETE FROM recovery WHERE project=? AND scene=?", (project_id, scene_id)
                )
            else:
                db.execute(
                    "INSERT OR REPLACE INTO recovery VALUES (?,?,?)",
                    (
                        project_id,
                        scene_id,
                        json.dumps(
                            request.model_dump(exclude={"clear", "workspace_id"}),
                            ensure_ascii=False,
                        ),
                    ),
                )
        return {"ok": True}
