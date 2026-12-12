"""Explicit bounded preceding Draft evidence; never Graph truth or Writer permission."""

from pydantic import BaseModel, ConfigDict, Field
from storygraph.core.errors import ContractError
from storygraph.services.canon_snapshot import content_hash
from storygraph.services.graph_query import GraphQueryService


class PreviousScenePin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene_id: str
    draft_id: str
    version: int = Field(ge=1)
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


PREVIOUS_SCENE_EXCERPT_CHARS = 1500


def previous_scene_evidence(
    *, graph, draft_store, project_id, scene_id, output_language=None, included=False
):
    """Return (exact latest pins with inclusion flag, limited actual text).

    Callers enforce permissions and explicit disclosure consent separately. The
    full-text hash detects edits anywhere, including outside the shown excerpt.
    Missing predecessor returns (None, None); missing Draft retains scene pins.
    """
    query = GraphQueryService(graph)
    scene = query.scene_node(project_id=project_id, scene_id=scene_id)
    previous_id = scene["properties"].get("previous_scene_id")
    if not previous_id:
        return None, None
    query.scene_node(project_id=project_id, scene_id=previous_id)
    draft = draft_store.latest_for_scene(project_id, previous_id)
    pin = {"scene_id": previous_id, "draft_id": None, "version": None, "text_sha256": None}
    excerpt = None
    if draft:
        if draft.project_id != project_id or draft.scene_id != previous_id:
            raise ContractError("Preceding Draft scope mismatch.")
        pin.update(draft_id=draft.id, version=draft.version, text_sha256=content_hash(draft.text))
        # A future-output language change leaves historical Drafts in place.
        # Keep their pins for freshness without disclosing incompatible text.
        if output_language is not None and (
            draft.content_language != output_language or draft.language_inferred
        ):
            if included:
                raise ContractError("Preceding Draft has a different or unconfirmed language.")
        else:
            excerpt = draft.text[-PREVIOUS_SCENE_EXCERPT_CHARS:] or None
    return {**pin, "included": included}, excerpt


def verify_previous_scene_pin(evidence, excerpt, pin):
    """Reject stale/absent client pins before provider disclosure."""
    actual = {key: value for key, value in (evidence or {}).items() if key != "included"}
    if pin != actual or not excerpt:
        raise ContractError("Preceding text changed; preview and select its exact current version.")
