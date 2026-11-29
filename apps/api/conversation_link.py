"""Explicitly associate an entire standalone journal with one chosen book."""
import json
from fastapi import HTTPException
from pydantic import Field

from storygraph.core.agent_config import AgentPermissionLevel
from storygraph.core.errors import ContractError, GraphStoreError
from storygraph.core.time import utc_now
from storygraph.models.common import ContractModel


class LinkConversation(ContractModel):
    project_id: str = Field(min_length=1, max_length=200)
    expected_version: int = Field(ge=1, strict=True)


def register_conversation_link(app, *, store, standalone_scope, require_permission, project_language):
    @app.post("/conversations/{session_id}/link")
    def link_conversation(session_id: str, request: LinkConversation):
        require_permission(AgentPermissionLevel.READ_GENERATE)
        target = request.project_id
        try:
            language = project_language(target)
        except (ContractError, GraphStoreError, KeyError):
            raise HTTPException(404, detail={"category": "authoring_project_unavailable"}) from None
        db = store._connection
        prior = (standalone_scope, session_id)
        with store._lock, db:
            db.execute("BEGIN IMMEDIATE")
            linked = db.execute("SELECT project_id FROM authoring_conversation_links WHERE session_id=?",
                                (session_id,)).fetchone()
            if linked:
                if linked[0] != target:
                    raise HTTPException(409, detail={"category": "authoring_conversation_linked"})
                version = db.execute("SELECT MAX(version) FROM authoring_sessions WHERE project_id=? AND id=?",
                                     (target, session_id)).fetchone()[0]
                return {"project_id": target, "session_id": session_id, "version": version}
            latest = db.execute("SELECT version,payload FROM authoring_sessions WHERE project_id=? AND id=? "
                                "ORDER BY version DESC LIMIT 1", prior).fetchone()
            if not latest:
                raise HTTPException(404, detail={"category": "authoring_session_not_found"})
            version, raw = latest
            session = json.loads(raw)
            if version != request.expected_version:
                raise HTTPException(409, detail={"category": "authoring_stale_version"})
            if prior in store._active_turns or session["turn_status"] == "running":
                raise HTTPException(409, detail={"category": "authoring_turn_running"})
            if db.execute("SELECT 1 FROM authoring_sessions WHERE project_id=? AND id=? LIMIT 1",
                          (target, session_id)).fetchone():
                raise HTTPException(409, detail={"category": "authoring_session_id_conflict"})

            # Content-addressed messages retain their exact bytes, IDs, timestamps and positions.
            db.execute("UPDATE authoring_sessions SET project_id=?,payload=json_set(payload,'$.project_id',?) "
                       "WHERE project_id=? AND id=?", (target, target, *prior))
            db.execute("UPDATE author_message_index SET project_id=? WHERE project_id=? AND session_id=?",
                       (target, *prior))
            db.execute("UPDATE author_titles SET project_id=?, state=CASE WHEN state IN ('pending','started') "
                       "THEN 'failed' ELSE state END WHERE project_id=? AND session_id=?", (target, *prior))
            session.update(project_id=target, version=version + 1, content_language=language, updated_at=utc_now())
            db.execute("INSERT INTO authoring_sessions(project_id,id,version,payload) VALUES (?,?,?,?)",
                       (target, session_id, version + 1, json.dumps(session, ensure_ascii=False)))
            db.execute("INSERT INTO authoring_conversation_links VALUES (?,?,?)", (session_id, standalone_scope, target))
        return {"project_id": target, "session_id": session_id, "version": version + 1}
