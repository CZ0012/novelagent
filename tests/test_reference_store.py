"""Synthetic offline checks of durable local manuscript reference isolation."""

import time
from threading import Event, Thread
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.reference_routes import register_reference_routes
from storygraph.core.errors import ContractError
from storygraph.services.reference_store import ReferenceStoreService
from storygraph.services.text_span import utf16_span
from storygraph.stores.draft_store import SQLiteDraftStore
from storygraph.stores.memory_graph import InMemoryGraphStore


def setup(tmp_path):
    graph = InMemoryGraphStore()
    drafts = SQLiteDraftStore(tmp_path / "drafts.sqlite")
    for project in ("p", "q"):
        graph.seed_canon_node(
            node_id=project, node_type="Project", properties={"title": project, "language": "zh-CN"}
        )
        graph.seed_canon_node(
            node_id=project + "c",
            node_type="Chapter",
            properties={"project_id": project, "chapter_index": 1, "title": "Synthetic chapter"},
        )
        graph.seed_canon_relation(
            relation_id=str(uuid4()),
            source_id=project,
            target_id=project + "c",
            relation_type="HAS_CHAPTER",
            properties={"project_id": project},
        )
        for n in range(1, 4):
            scene = project + str(n)
            graph.seed_canon_node(
                node_id=scene,
                node_type="Scene",
                properties={"project_id": project, "scene_index": n, "title": scene},
            )
            graph.seed_canon_relation(
                relation_id=str(uuid4()),
                source_id=project + "c",
                target_id=scene,
                relation_type="HAS_SCENE",
                properties={"project_id": project},
            )
    graph.seed_canon_node(
        node_id="lin",
        node_type="Character",
        properties={"project_id": "p", "name": "林舟", "aliases": ["小林"]},
    )
    graph.seed_canon_node(
        node_id="su", node_type="Character", properties={"project_id": "p", "name": "苏晴"}
    )
    for project, scene, text in [
        ("p", "p1", "😀林舟对苏晴说：“别动，伤口还在流血。”苏晴扶住林舟。"),
        ("p", "p2", "小林说：“请你帮我保密。”苏晴摇头。"),
        ("p", "p3", "未来客说：“未来内容绝不能进入先前人物证据。”"),
        ("q", "q1", "异书客说：“跨书私有证据。”"),
    ]:
        drafts.create_draft(project_id=project, scene_id=scene, content_language="zh-CN", text=text)
    service = ReferenceStoreService(graph, drafts, tmp_path / "refs.sqlite")
    return graph, drafts, service


def test_exact_preceding_scope_and_utf16(tmp_path):
    graph, drafts, service = setup(tmp_path)
    assert service.status("p")["state"] == "pending"
    assert service.refresh("p")["state"] == "ready"
    first = service.snapshot("p", "p1")
    assert first["characters"] == first["usages"] == []
    result = service.snapshot("p", "p3")
    assert result["status"]["state"] == "ready"
    assert {r["scene_id"] for r in result["usages"]} == {"p1", "p2"}
    assert {r["id"] for r in result["characters"]} == {"lin", "su"}
    assert not any("未来" in r["quote"] or "跨书" in r["quote"] for r in result["usages"])
    for row in result["usages"]:
        draft = drafts.get_draft(row["draft_id"])
        utf16_span(draft.text, row["start"], row["end"], row["quote"])
        assert row["canon"] is False
        assert row["text_sha256"]
    with pytest.raises(ContractError, match="target_scope"):
        service.snapshot("p", "q2")
    service.close()
    drafts.close()


def test_no_parse_or_full_manuscript_read_on_queries(tmp_path, monkeypatch):
    _, drafts, service = setup(tmp_path)
    service.refresh("p")

    def forbidden(*args, **kwargs):
        raise AssertionError("Query must not parse or scan the whole manuscript")

    monkeypatch.setattr(service, "_documents", forbidden)
    monkeypatch.setattr("storygraph.services.reference_store.parse_references", forbidden)
    assert service.characters("p", "p3")
    assert service.usages("p", "p3", "lin", kind="speech")
    assert service.status("p")["state"] == "ready"
    service.close()
    drafts.close()


def test_save_update_discard_and_rollback_delete_invalidate(tmp_path):
    _, drafts, service = setup(tmp_path)
    service.refresh("p")
    draft = drafts.latest_for_scene("p", "p1")
    revision = drafts.project_revision("p")
    drafts.update_draft(draft.id, text="林舟说：“新版内容。”")
    assert drafts.project_revision("p") > revision
    assert service.status("p")["state"] == "stale"
    assert service.usages("p", "p3") == []
    service.refresh("p")
    assert any("新版" in r["quote"] for r in service.usages("p", "p3"))
    created = drafts.create_draft(
        project_id="p", scene_id="p1", content_language="zh-CN", text="苏晴说：“替代版本。”"
    )
    assert service.snapshot("p", "p3")["usages"] == []
    service.refresh("p")
    assert drafts.delete_if_unchanged(created)
    assert service.status("p")["state"] == "stale"
    service.refresh("p")
    drafts.mark_discarded(draft.id)
    assert service.usages("p", "p3") == []
    service.refresh("p")
    assert {r["scene_id"] for r in service.usages("p", "p3")} == {"p2"}
    service.close()
    drafts.close()


def test_other_connection_changes_are_durable_and_never_served(tmp_path):
    graph, drafts, service = setup(tmp_path)
    service.refresh("p")
    service.close()
    another = SQLiteDraftStore(tmp_path / "drafts.sqlite")
    draft = another.latest_for_scene("p", "p1")
    another.update_draft(draft.id, text="林舟说：“另一个连接的更新。”")
    service = ReferenceStoreService(graph, drafts, tmp_path / "refs.sqlite")
    assert service.status("p")["state"] == "stale"
    assert service.usages("p", "p3") == []
    service.refresh("p")
    assert any("另一个" in r["quote"] for r in service.usages("p", "p3"))
    service.close()
    another.close()
    drafts.close()


def test_alias_and_attribution_are_noncanon_versioned_durable_and_pinned(tmp_path):
    graph, drafts, service = setup(tmp_path)
    service.refresh("p")
    initial_nodes = {k: n.model_dump() for k, n in graph.nodes.items()}
    initial_revision = service.snapshot("p", "p3")["revision"]
    usage = next(r for r in service.usages("p", "p3", kind="speech") if r["character_id"] == "lin")
    correction = service.correct_attribution(
        "p", usage["id"], before_scene_id="p3", expected_version=0, character_id="su"
    )
    assert correction["canon"] is False
    corrected = next(r for r in service.usages("p", "p3") if r["id"] == usage["id"])
    assert corrected["character_id"] == "su" and corrected["correction_version"] == 1
    assert service.snapshot("p", "p3")["revision"] != initial_revision
    with pytest.raises(ContractError, match="version_conflict"):
        service.correct_attribution(
            "p", usage["id"], before_scene_id="p3", expected_version=0, character_id="lin"
        )
    service.refresh("q")
    with pytest.raises(ContractError, match="usage_scope"):
        service.correct_attribution(
            "q", usage["id"], before_scene_id="q3", expected_version=0, character_id="lin"
        )
    alias = service.save_alias(
        "p", expected_version=0, name="林舟", character_id="lin", aliases=["小林", "林队"]
    )
    assert alias["version"] == 1
    assert service.status("p")["state"] == "stale"
    service.refresh("p")
    assert service.characters("p", "p3")[0]["canon"] is False
    service.close()
    service = ReferenceStoreService(graph, drafts, tmp_path / "refs.sqlite")
    assert any(r["correction_version"] == 1 for r in service.usages("p", "p3"))
    assert any("林队" in r["aliases"] for r in service.characters("p", "p3"))
    assert initial_nodes == {k: n.model_dump() for k, n in graph.nodes.items()}
    drafts.update_draft(usage["draft_id"], text="林舟说：“完全修改后的内容。”")
    service.refresh("p")
    assert all(r["correction_version"] == 0 for r in service.usages("p", "p3"))
    service.close()
    drafts.close()


def test_incremental_cache_only_reparses_changed_draft(tmp_path, monkeypatch):
    _, drafts, service = setup(tmp_path)
    service.refresh("p")
    from storygraph.services.reference_parser import parse_references

    calls = []

    def record(text, characters):
        calls.append(text)
        return parse_references(text, characters)

    monkeypatch.setattr("storygraph.services.reference_store.parse_references", record)
    service.refresh("p")
    assert not calls
    draft = drafts.latest_for_scene("p", "p1")
    drafts.update_draft(draft.id, text="林舟说：“只有这一段修改。”")
    service.refresh("p")
    assert calls == ["林舟说：“只有这一段修改。”"]
    service.close()
    drafts.close()


def test_background_start_backfill_and_incremental_save(tmp_path):
    _, drafts, service = setup(tmp_path)
    service.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and service.status("p")["state"] != "ready":
        time.sleep(0.01)
    assert service.status("p")["state"] == "ready"
    draft = drafts.latest_for_scene("p", "p2")
    drafts.update_draft(draft.id, text="苏晴说：“保存后的自动更新。”")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and service.status("p")["state"] != "ready":
        time.sleep(0.01)
    assert any("自动更新" in r["quote"] for r in service.usages("p", "p3"))
    service.close()
    drafts.close()


def test_language_and_unapproved_scenes_are_excluded(tmp_path):
    graph, drafts, service = setup(tmp_path)
    drafts.create_draft(
        project_id="p", scene_id="p2", content_language="en-US", text='Lin said: "wrong language"'
    )
    drafts.create_draft(
        project_id="p",
        scene_id="unapproved",
        content_language="zh-CN",
        text="陌生客说：“未审阅的结构。”",
    )
    service.refresh("p")
    assert {r["scene_id"] for r in service.usages("p", "p3")} == {"p1"}
    service.close()
    drafts.close()


def test_api_pages_and_correction_permissions(tmp_path):
    graph, drafts, old = setup(tmp_path)
    old.close()
    app = FastAPI()
    permissions = []
    service = register_reference_routes(
        app,
        graph=graph,
        drafts=drafts,
        require_permission=permissions.append,
        path=tmp_path / "api.sqlite",
    )
    client = TestClient(app)
    assert client.post("/projects/p/references/refresh").json()["state"] == "ready"
    chars = client.get("/projects/p/references/characters", params={"before_scene_id": "p3"})
    assert chars.status_code == 200 and chars.json()["characters"]
    page = client.get(
        "/projects/p/references/usages", params={"before_scene_id": "p3", "limit": 1}
    ).json()
    assert len(page["usages"]) == 1 and page["more"] and page["next_offset"] == 1
    all_chars = client.get("/projects/p/references/characters").json()["characters"]
    assert any(r["name"] == "未来客" for r in all_chars)
    recipients = client.get(
        "/projects/p/references/usages",
        params={"before_scene_id": "p3", "kind": "recipient", "character_id": "su"},
    ).json()
    assert recipients["usages"] and all(r["addressee_id"] == "su" for r in recipients["usages"])
    assert (
        client.get("/projects/p/references/usages", params={"before_scene_id": "q3"}).status_code
        == 409
    )
    assert (
        client.put(
            "/projects/p/references/aliases",
            json={
                "expected_version": 0,
                "name": "林舟",
                "character_id": "lin",
                "aliases": ["小林"],
            },
        ).status_code
        == 200
    )
    assert str(permissions[-1]) == "full"
    assert (
        client.get(
            "/projects/p/references/usages", params={"before_scene_id": "p3", "limit": 0}
        ).status_code
        == 422
    )
    service.close()
    drafts.close()


def test_batch_and_adoption_commit_notifications_are_idempotent(tmp_path):
    graph, drafts, service = setup(tmp_path)
    events = []
    unsubscribe = drafts.subscribe(events.append)
    service.refresh("p")
    source = drafts.latest_for_scene("p", "p2")
    initial = source.model_copy(
        update={"id": "batch4", "scene_id": "p4", "version": 1, "text": "林舟说：“批量导入证据。”"}
    )
    drafts.create_initial_batch([initial])
    assert events == ["p"] and service.status("p")["state"] == "stale"
    revision = drafts.project_revision("p")
    drafts.create_initial_batch([initial])
    assert events == ["p"] and drafts.project_revision("p") == revision
    adopted = source.model_copy(update={"id": "adopted", "text": "林舟说：“审阅后的来源正文。”"})
    drafts.adopt_source_if_current(adopted, source.id)
    assert events == ["p", "p"]
    service.refresh("p")
    assert any("来源正文" in r["quote"] for r in service.usages("p", "p3"))
    changed = adopted.model_copy(update={"text": "wrong rollback identity"})
    revision = drafts.project_revision("p")
    assert not drafts.delete_if_unchanged(changed)
    assert events == ["p", "p"] and drafts.project_revision("p") == revision
    unsubscribe()
    service.close()
    drafts.close()


def test_save_during_parse_never_publishes_ready_stale_evidence(tmp_path, monkeypatch):
    _, drafts, service = setup(tmp_path)
    from storygraph.services.reference_parser import parse_references

    changed = []

    def save_during_parse(text, characters):
        if not changed:
            changed.append(True)
            draft = drafts.latest_for_scene("p", "p1")
            drafts.update_draft(draft.id, text="林舟说：“竞争保存的新内容。”")
        return parse_references(text, characters)

    monkeypatch.setattr("storygraph.services.reference_store.parse_references", save_during_parse)
    assert service.refresh("p")["state"] == "stale"
    assert service.usages("p", "p3") == []
    assert service.refresh("p")["state"] == "ready"
    assert any("竞争保存" in r["quote"] for r in service.usages("p", "p3"))
    service.close()
    drafts.close()


def test_explicit_alias_overrides_duplicate_discovered_identity(tmp_path):
    _, drafts, service = setup(tmp_path)
    draft = drafts.latest_for_scene("p", "p1")
    drafts.update_draft(draft.id, text="阿梅莉亚说：“不要动。”小阿梅莉亚扶住林舟。")
    service.refresh("p")
    chars = service.characters("p", "p3")
    identity = next(r["id"] for r in chars if r["name"] == "阿梅莉亚")
    service.save_alias(
        "p", expected_version=0, name="阿梅莉亚", character_id=identity, aliases=["小阿梅莉亚"]
    )
    service.refresh("p")
    chars = service.characters("p", "p3")
    assert sum(r["name"] in {"阿梅莉亚", "小阿梅莉亚"} for r in chars) == 1
    uses = [r for r in service.usages("p", "p3") if "小阿梅莉亚" in r["quote"]]
    assert uses and all(r["character_id"] == identity for r in uses)
    service.close()
    drafts.close()


def test_progress_queries_do_not_block_on_parser_or_expose_partial_evidence(tmp_path, monkeypatch):
    _, drafts, service = setup(tmp_path)
    from storygraph.services.reference_parser import parse_references

    entered, release = Event(), Event()

    def blocked(text, characters):
        entered.set()
        assert release.wait(5)
        return parse_references(text, characters)

    monkeypatch.setattr("storygraph.services.reference_store.parse_references", blocked)
    worker = Thread(target=lambda: service.refresh("p"))
    worker.start()
    assert entered.wait(5)
    try:
        started = time.monotonic()
        status = service.status("p")
        assert status["state"] == "indexing" and status["total_scenes"] == 3
        snapshot = service.snapshot("p", "p3")
        assert snapshot["usages"] == [] and snapshot["characters"] == []
        assert time.monotonic() - started < 1
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert service.status("p")["state"] == "ready"
    service.close()
    drafts.close()


def test_trust_uses_only_prior_evidence_and_keeps_one_off_explicit_speakers(tmp_path):
    _, drafts, service = setup(tmp_path)
    first = drafts.latest_for_scene("p", "p1")
    second = drafts.latest_for_scene("p", "p2")
    drafts.update_draft(first.id, text="林舟说：“请进。”阿遥说：“我只说这一次。”远客走过庭院。")
    drafts.update_draft(second.id, text="远客走向门边。")
    service.refresh("p")
    prior = {r["name"]: r for r in service.characters("p", "p2")}
    assert prior["阿遥"]["trusted_candidate"] is True
    assert prior["远客"]["trusted_candidate"] is False
    assert list(prior)[-1] == "远客"
    later = {r["name"]: r for r in service.characters("p", "p3")}
    assert later["远客"]["trusted_candidate"] is True
    assert "未来客" not in later
    service.close()
    drafts.close()


def test_normalized_roster_and_no_rewrites_for_unchanged_scenes(tmp_path):
    _, drafts, service = setup(tmp_path)
    service.refresh("p")
    payloads = service._rows("reference_scenes", "p")
    assert payloads and all("characters" not in row for row in payloads)
    assert all("draft_id" not in usage for row in payloads for usage in row["usages"])
    statements = []
    service.db.set_trace_callback(statements.append)
    service.refresh("p")
    assert not any(
        (sql.startswith("INSERT") or sql.startswith("DELETE")) and "reference_scenes" in sql
        for sql in statements
    )
    statements.clear()
    draft = drafts.latest_for_scene("p", "p1")
    drafts.update_draft(draft.id, text="林舟说：“只变更一场。”")
    service.refresh("p")
    writes = [sql for sql in statements if sql.startswith("INSERT") and "reference_scenes" in sql]
    assert len(writes) == 1 and "p1" in writes[0]
    service.db.set_trace_callback(None)
    service.close()
    drafts.close()


def test_graph_only_changes_and_parser_upgrade_invalidate_and_rebuild(tmp_path, monkeypatch):
    graph, drafts, service = setup(tmp_path)
    service.refresh("p")
    old = service.snapshot("p", "p3")["revision"]
    node = graph.nodes["p1"]
    graph.nodes["p1"] = node.model_copy(update={"properties": {**node.properties, "cast": ["su"]}})
    assert service.status("p")["state"] == "stale"
    assert service.snapshot("p", "p3")["usages"] == []
    service.refresh("p")
    assert service.snapshot("p", "p3")["revision"] != old
    import storygraph.services.reference_store as module

    monkeypatch.setattr(module, "PARSER_GENERATION", module.PARSER_GENERATION + 1)
    assert service.status("p")["state"] == "stale"
    service.refresh("p")
    assert all(
        r["parser_generation"] == module.PARSER_GENERATION
        for r in service._rows("reference_scenes", "p")
    )
    service.close()
    drafts.close()


def test_background_permanent_error_does_not_retry_on_status_poll(tmp_path, monkeypatch):
    _, drafts, service = setup(tmp_path)
    calls = []

    def broken(text, characters):
        calls.append(True)
        raise ValueError("synthetic permanent parser failure")

    monkeypatch.setattr("storygraph.services.reference_store.parse_references", broken)
    service.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and service.status("p")["state"] != "error":
        time.sleep(0.01)
    assert service.status("p")["state"] == "error"
    time.sleep(0.05)
    failures = len(calls)
    for _ in range(20):
        assert service.status("p")["state"] == "error"
    time.sleep(0.05)
    assert len(calls) == failures
    assert service.snapshot("p", "p3")["usages"] == []
    service.close()
    drafts.close()


def test_shutdown_cancels_remaining_scenes_and_unsubscribes(tmp_path, monkeypatch):
    graph, drafts, service = setup(tmp_path)
    from storygraph.services.reference_parser import parse_references

    entered, release = Event(), Event()

    def blocked(text, characters):
        entered.set()
        assert release.wait(5)
        return parse_references(text, characters)

    monkeypatch.setattr("storygraph.services.reference_store.parse_references", blocked)
    indexing = Thread(target=lambda: service.refresh("p"))
    indexing.start()
    assert entered.wait(5)
    closing = Thread(target=service.close)
    closing.start()
    assert service._stop.wait(5)
    release.set()
    indexing.join(5)
    closing.join(5)
    assert not indexing.is_alive() and not closing.is_alive()
    assert not drafts._listeners
    reopened = ReferenceStoreService(graph, drafts, tmp_path / "refs.sqlite")
    assert reopened.status("p")["state"] == "stale"
    reopened.close()
    drafts.close()
