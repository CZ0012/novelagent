"""Author-reviewed file decisions. The API never receives a native directory handle."""
from __future__ import annotations

import unicodedata
from typing import Annotated, Literal

from fastapi import HTTPException, Path
from pydantic import Field, field_validator, model_validator

from storygraph.core.agent_config import AgentPermissionLevel
from storygraph.core.errors import GraphStoreError
from storygraph.models.common import ContractModel
from storygraph.stores.source_store import normalize_source_path


BindingId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{8,128}$")]


class FolderDecision(ContractModel):
    relative_path: str = Field(min_length=1, max_length=2048)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    category: Literal["manuscript", "setting", "old_draft", "uncertain"]
    included: bool = Field(strict=True)

    @field_validator("relative_path")
    @classmethod
    def local_relative_path(cls, value: str) -> str:
        parts = value.split("/")
        if (any(part in {"", ".", ".."} for part in parts)
                or any(ch in value for ch in ":\\") or any(ord(ch) < 32 for ch in value)):
            raise ValueError("Expected a relative document path")
        return value

    def path_key(self):
        return unicodedata.normalize("NFC", self.relative_path).casefold()


class FolderReview(ContractModel):
    expected_version: int = Field(ge=0, strict=True)
    entries: list[FolderDecision] = Field(min_length=1, max_length=4096)

    @model_validator(mode="after")
    def unique_paths(self):
        if len({entry.path_key() for entry in self.entries}) != len(self.entries):
            raise ValueError("Duplicate reviewed path")
        return self


def register_work_folder_routes(app, source_store, ensure_project, require_permission):
    connection, lock = source_store._connection, source_store._lock
    with lock, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS work_folder_reviews (project_id TEXT NOT NULL, "
            "binding_id TEXT NOT NULL, version INTEGER NOT NULL, "
            "PRIMARY KEY(project_id, binding_id))"
        )

    def read_review(project_id, binding_id):
        records = connection.execute(
            "SELECT r.version, e.relative_path, e.sha256, e.category, e.included "
            "FROM work_folder_reviews r LEFT JOIN work_folder_entries e USING(project_id,binding_id) "
            "WHERE r.project_id=? AND r.binding_id=? ORDER BY e.rowid",
            (project_id, binding_id),
        ).fetchall()
        entries = [dict(relative_path=r[1], sha256=r[2], category=r[3], included=bool(r[4]))
                   for r in records if r[1] is not None]
        return {"version": records[0][0] if records else 0, "entries": entries}

    route = "/projects/{project_id}/work-folder/{binding_id}"

    def require_project(project_id):
        try:
            ensure_project(project_id)
        except GraphStoreError as exc:
            if exc.category != "not_found":
                raise
            raise HTTPException(status_code=404, detail="project_not_found") from exc

    @app.get(route)
    def folder_review(project_id: str, binding_id: BindingId):
        require_permission(AgentPermissionLevel.READ_ONLY)
        require_project(project_id)
        with lock:
            return read_review(project_id, binding_id)

    @app.put(route)
    def save_folder_review(project_id: str, binding_id: BindingId, review: FolderReview):
        require_permission(AgentPermissionLevel.READ_GENERATE)
        require_project(project_id)
        with lock, connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT version FROM work_folder_reviews WHERE project_id=? AND binding_id=?", (project_id, binding_id)
            ).fetchone()
            if (current[0] if current else 0) != review.expected_version:
                raise HTTPException(status_code=409, detail="work_folder_review_changed")
            connection.executemany(
                "INSERT INTO work_folder_entries VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id,normalized_path) "
                "DO UPDATE SET relative_path=excluded.relative_path,sha256=excluded.sha256,category=excluded.category,"
                "included=excluded.included",
                [(project_id, binding_id, normalize_source_path(f"work-folder/{binding_id}/{e.relative_path}"),
                  e.relative_path, e.sha256, e.category, int(e.included)) for e in review.entries],
            )
            connection.execute(
                "INSERT INTO work_folder_reviews VALUES (?,?,?) ON CONFLICT(project_id,binding_id) "
                "DO UPDATE SET version=excluded.version", (project_id, binding_id, review.expected_version + 1),
            )
            return read_review(project_id, binding_id)
