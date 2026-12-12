"""Offline exact preceding-manuscript disclosure and freshness checks."""

import json
import pytest
from fastapi.testclient import TestClient
from apps.api import main
from storygraph.core.config import StoryGraphSettings
from storygraph.models.generation_review import REVIEW_DIMENSIONS
from storygraph.services.llm_provider import LLMResponse
from storygraph.stores.draft_store import SQLiteDraftStore


@pytest.fixture
def setup(tmp_path, monkeypatch):
    settings = StoryGraphSettings(tmp_path)
    settings.graph_backend, settings.graph_backend_explicit = "json", True
    settings.llm_base_url, settings.llm_api_key, settings.llm_model = (
        "https://fixture.invalid",
        "synthetic",
        "fixture",
    )
    graphs = []
    factory = main.open_configured_graph_store

    def open_graph(*args, **kwargs):
        result = factory(*args, **kwargs)
        graphs.append(result.graph)
        return result

    monkeypatch.setattr(main, "open_configured_graph_store", open_graph)

    class Provider:
        def __init__(self):
            self.requests = []
            self.callback = None

        def generate(self, request):
            self.requests.append(json.loads(request.messages[-1].content))
            if self.callback:
                self.callback()
            return LLMResponse(
                json.dumps(
                    {
                        "status": "pass",
                        "summary": "已检查所选范围。",
                        "dimensions_checked": list(REVIEW_DIMENSIONS),
                        "issues": [],
                    },
                    ensure_ascii=False,
                )
            )

    provider = Provider()
    monkeypatch.setattr(main, "create_llm_provider", lambda _: provider)
    client = TestClient(main.create_app(settings))
    project = client.post("/projects", json={"title": "续写测试", "language": "zh-CN"}).json()[
        "project_id"
    ]
    graph = graphs[0]
    for ident, kind in [("ch", "Chapter"), ("hero", "Character"), ("place", "Location")]:
        graph.seed_canon_node(
            node_id=ident, node_type=kind, properties={"project_id": project, "name": "测试"}
        )
    fields = {
        "chapter_id": "ch",
        "pov_character_id": "hero",
        "location_id": "place",
        "timeline_position": "第一天",
        "goal": "前行",
        "conflict": "阻碍",
    }
    graph.seed_canon_node(
        node_id="prior", node_type="Scene", properties={"project_id": project, "title": "先前"}
    )
    graph.seed_canon_node(
        node_id="next",
        node_type="Scene",
        properties={**fields, "project_id": project, "title": "后来", "previous_scene_id": "prior"},
    )
    store = SQLiteDraftStore(settings.draft_store_path)
    prior = store.create_draft(
        project_id=project, scene_id="prior", content_language="zh-CN", text="前" * 1800, summary=""
    )
    current = store.create_draft(
        project_id=project, scene_id="next", content_language="zh-CN", text="他继续沿路前行。"
    )
    request = {"target_type": "draft", "target_id": current.id, "expected_version": current.version}
    return client, provider, store, prior, current, project, request


def test_opt_in_pin_and_default_no_disclosure(setup):
    client, provider, store, prior, current, project, request = setup
    base = f"/projects/{project}/generation-reviews"
    preview = client.get(f"/projects/{project}/generation-review-context", params=request)
    assert preview.status_code == 200, preview.text
    assert preview.json()["excerpt"] == "前" * 1500
    result = client.post(base, json=request)
    assert result.status_code == 200, result.text
    assert result.json()["current"], result.json()
    assert "manuscript_sources" not in provider.requests[-1]

    def allowed_kinds():
        return provider.requests[-1]["output_schema"]["$defs"]["GenerationReviewEvidence"][
            "properties"
        ]["kind"]["enum"]

    assert "manuscript" not in allowed_kinds()
    pin = preview.json()["previous_scene_evidence"]
    pin.pop("included")
    result = client.post(
        base, json={**request, "include_previous_scene": True, "previous_scene_pin": pin}
    )
    assert result.status_code == 200, result.text
    assert provider.requests[-1]["manuscript_sources"] == {prior.id: "前" * 1500}
    assert "manuscript" in allowed_kinds()
    assert any(
        s["kind"] == "manuscript" for s in provider.requests[-1]["evidence_sources"].values()
    )
    store.update_draft(prior.id, text="改" * 1800)
    assert all(
        not r["current"]
        for r in client.get(base, params={"target_type": "draft", "target_id": current.id}).json()[
            "reports"
        ]
    )
    count = len(provider.requests)
    assert (
        client.post(
            base, json={**request, "include_previous_scene": True, "previous_scene_pin": pin}
        ).status_code
        == 409
    )
    assert len(provider.requests) == count


def test_midflight_previous_edit_marks_report_stale(setup):
    client, provider, store, prior, current, project, request = setup
    provider.callback = lambda: store.update_draft(prior.id, text="不同的结尾。")
    result = client.post(f"/projects/{project}/generation-reviews", json=request)
    assert result.status_code == 200, result.text
    assert not result.json()["current"]


def test_predecessor_disappearance_and_appearance(setup):
    client, provider, store, prior, current, project, request = setup
    base = f"/projects/{project}/generation-reviews"
    result = client.post(base, json=request)
    assert result.json()["current"], result.json()
    store.mark_discarded(prior.id)
    assert not client.get(base, params={"target_type": "draft", "target_id": current.id}).json()[
        "reports"
    ][0]["current"]
    result = client.post(base, json=request)
    assert result.json()["current"], result.json()
    store.create_draft(
        project_id=project, scene_id="prior", content_language="zh-CN", text="新的前文。"
    )
    assert not client.get(base, params={"target_type": "draft", "target_id": current.id}).json()[
        "reports"
    ][0]["current"]


def test_manuscript_grounding_is_exact_and_optional():
    from storygraph.models.generation_review import (
        GenerationReviewTarget,
        SemanticReviewOutput,
        CanonSnapshot,
    )
    from storygraph.services.semantic_review import _validate_output

    target = GenerationReviewTarget(
        project_id="p",
        target_type="draft",
        target_id="d",
        target_version=1,
        text="他仍然持剑。",
        output_language="zh-CN",
        scene_id="s",
    )
    canon = CanonSnapshot(
        project_id="p", scene_id="s", scope="scene", fingerprint="x", complete=True, total_facts=0
    )
    output = SemanticReviewOutput.model_validate(
        {
            "status": "needs_revision",
            "summary": "衔接有冲突。",
            "dimensions_checked": ["location_state"],
            "issues": [
                {
                    "id": "i",
                    "dimension": "location_state",
                    "severity": "medium",
                    "description": "剑的状态不符。",
                    "suggestion": "核对状态。",
                    "evidence": [
                        {"kind": "target", "ref": "d", "quote": "仍然持剑"},
                        {"kind": "manuscript", "ref": "prior", "quote": "剑已断裂"},
                    ],
                }
            ],
        }
    )
    _validate_output(
        output,
        target=target,
        canon=canon,
        style_sources={},
        manuscript_sources={"prior": "他的剑已断裂。"},
    )
    with pytest.raises(ValueError, match="ungrounded"):
        _validate_output(output, target=target, canon=canon, style_sources={})
    with pytest.raises(ValueError, match="ungrounded"):
        _validate_output(
            output,
            target=target,
            canon=canon,
            style_sources={},
            manuscript_sources={"other": "他的剑已断裂。"},
        )


def test_explicit_empty_scene_creation_previous_excerpt(setup):
    client, provider, store, prior, current, project, request = setup
    store.mark_discarded(current.id)
    path = f"/projects/{project}/scenes/next"
    preview = client.get(path + "/previous-excerpt")
    assert preview.status_code == 200, preview.text
    pin = preview.json()["previous_scene_evidence"]
    pin.pop("included")
    payload = {
        "mode": "create_scene",
        "instruction": "按前文衔接写下一章。",
        "include_context_pack": True,
        "include_latest_draft": False,
        "previous_scene_pin": pin,
    }
    view = client.post(path + "/agent-discussion/preview", json=payload)
    assert view.status_code == 200, view.text
    assert view.json()["previous_scene_input"]["excerpt"] == "前" * 1500
    calls = []

    def generate(req):
        calls.append(json.loads(req.messages[-1].content))
        return LLMResponse(
            json.dumps(
                {
                    "reply": "已拟好下一章。",
                    "proposal_title": "下一章",
                    "proposal_body": "他继续向前走去。",
                },
                ensure_ascii=False,
            )
        )

    provider.generate = generate
    result = client.post(path + "/agent-discussion", json=payload)
    assert result.status_code == 200, result.text
    assert calls[-1]["previous_scene_manuscript"]["excerpt"] == "前" * 1500
    refs = result.json()["proposal"]["source_refs"]
    assert any(ref["kind"] == "previous_scene_excerpt" and ref["ref"] == prior.id for ref in refs)
    assert not any(ref["kind"] == "draft" and ref["ref"] == prior.id for ref in refs)
    store.update_draft(prior.id, text="发生变化。")
    count = len(calls)
    assert client.post(path + "/agent-discussion", json=payload).status_code == 409
    assert len(calls) == count
    assert (
        client.post(path + "/agent-discussion", json={**payload, "mode": "discuss"}).status_code
        == 422
    )


def test_imported_blank_scene_without_pov_retains_legacy_path_and_protected_refusal(setup):
    client, provider, store, prior, current, project, request = setup
    graph = client.app.state.writer_visibility_context_builder.graph_store
    graph.seed_canon_node(
        node_id="imported-blank",
        node_type="Scene",
        properties={"project_id": project, "title": "待续章", "previous_scene_id": "prior"},
    )
    path = f"/projects/{project}/scenes/imported-blank"
    preview = client.get(path + "/previous-excerpt")
    assert preview.status_code == 200, preview.text
    pin = preview.json()["previous_scene_evidence"]
    pin.pop("included")
    payload = {
        "mode": "create_scene",
        "instruction": "继续故事。",
        "include_latest_draft": False,
        "previous_scene_pin": pin,
    }
    provider.generate = lambda req: LLMResponse(
        json.dumps(
            {
                "reply": "已拟好正文。",
                "proposal_title": "下一章",
                "proposal_body": "他再次向前走去。",
            },
            ensure_ascii=False,
        )
    )
    result = client.post(path + "/agent-discussion", json=payload)
    assert result.status_code == 200, result.text
    graph.update_node(
        "imported-blank",
        {"require_semantic_review": True},
        reviewer="test",
        rationale="Protect fixture",
        source_ref="test:protection",
    )
    assert client.get(path + "/previous-excerpt").status_code == 409
    assert client.post(path + "/agent-discussion", json=payload).status_code == 409
    assert client.post(path + "/agent-discussion/preview", json=payload).status_code == 409


def test_create_scene_rechecks_preceding_pin_after_model_call(setup):
    client, provider, store, prior, current, project, request = setup
    store.mark_discarded(current.id)
    path = f"/projects/{project}/scenes/next"
    pin = client.get(path + "/previous-excerpt").json()["previous_scene_evidence"]
    pin.pop("included")

    def generate(req):
        store.update_draft(prior.id, text="模型调用时前文变了。")
        return LLMResponse(
            json.dumps(
                {
                    "reply": "已拟好正文。",
                    "proposal_title": "下一章",
                    "proposal_body": "他再次向前走去。",
                },
                ensure_ascii=False,
            )
        )

    provider.generate = generate
    result = client.post(
        path + "/agent-discussion",
        json={
            "mode": "create_scene",
            "instruction": "继续。",
            "include_latest_draft": False,
            "previous_scene_pin": pin,
        },
    )
    assert result.status_code == 409, result.text
    assert store.latest_for_scene(project, "next") is None


def test_previous_language_change_keeps_freshness_without_disclosure(setup):
    client, provider, store, _, current, project, request = setup
    older = store.create_draft(
        project_id=project,
        scene_id="prior",
        content_language="en-US",
        text="Private passage before changing the project's future output language.",
    )
    base = f"/projects/{project}/generation-reviews"
    preview = client.get(f"/projects/{project}/generation-review-context", params=request)
    assert preview.status_code == 200, preview.text
    assert preview.json()["excerpt"] is None
    pin = preview.json()["previous_scene_evidence"]
    assert pin["draft_id"] == older.id and pin.pop("included") is False
    result = client.post(base, json=request)
    assert result.status_code == 200, result.text
    assert result.json()["current"] and older.text not in str(provider.requests)
    assert result.json()["report"]["status"] == "inconclusive"
    assert "draft_language_mismatch:prior" in result.json()["report"]["coverage"]["missing_context"]
    refused = client.post(
        base, json={**request, "include_previous_scene": True, "previous_scene_pin": pin}
    )
    assert refused.status_code == 409 and len(provider.requests) == 1
    store.update_draft(older.id, text="Edited historical passage.")
    fresh = client.get(base, params={"target_type": "draft", "target_id": current.id})
    assert fresh.status_code == 200 and not fresh.json()["reports"][0]["current"]
