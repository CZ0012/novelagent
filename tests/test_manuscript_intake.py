"""Synthetic, zero-provider regressions for reviewed assembled-manuscript intake."""

from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from storygraph.core.config import StoryGraphSettings
from storygraph.services.llm_provider import (
    AnthropicMessagesProvider,
    OpenAICompatibleProvider,
    ResponsesProvider,
)
from storygraph.services.manuscript_index import initial_drafts, scan_manuscript
from storygraph.stores.draft_store import SQLiteDraftStore
from storygraph.stores.source_store import SQLiteSourceDocumentStore


@pytest.fixture
def intake(tmp_path, monkeypatch):
    def no_provider(*args, **kwargs):
        pytest.fail("Local manuscript intake must not invoke a provider")

    for provider in (OpenAICompatibleProvider, ResponsesProvider, AnthropicMessagesProvider):
        monkeypatch.setattr(provider, "generate", no_provider)
    settings = StoryGraphSettings(tmp_path)
    settings.graph_backend = "json"
    settings.graph_backend_explicit = True
    settings.ensure_workspace()
    client = TestClient(create_app(settings))
    project = client.post("/projects", json={"title": "合订稿测试", "language": "zh-CN"})
    assert project.status_code == 200
    yield client, project.json()["project_id"], settings


def source_payload(text, language="zh-CN"):
    data = text.encode("utf-8")
    return {
        "title": "合订稿",
        "relative_path": "synthetic/book.txt",
        "media_type": "text/plain",
        "language": language,
        "byte_size": len(data),
        "checksum_sha256": sha256(data).hexdigest(),
        "extraction_status": "ready",
        "extracted_text": text,
        "provenance": {"imported_by": "author", "imported_via": "local_file"},
    }


def import_book(client, project_id, text, language="zh-CN"):
    response = client.post(f"/projects/{project_id}/sources", json=source_payload(text, language))
    assert response.status_code == 200, response.text
    return response.json()["document"]["id"]


def base(project, source):
    return f"/projects/{project}/sources/{source}/manuscript"


def review(client, url, preview):
    response = client.post(
        url + "/structure",
        json={
            "fingerprint": preview["fingerprint"],
            "reviewer": "author",
            "confirm_structure": True,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def adopt(client, url, approved, written, confirmed=True):
    return client.post(
        url + "/drafts",
        json={
            "fingerprint": approved["fingerprint"],
            "expected_version": approved["applied_version"],
            "written_chapters": written,
            "confirm_verbatim": confirmed,
        },
    )


def test_full_hundred_chapter_index_and_reviewed_exact_initial_batch(intake):
    client, project, settings = intake
    bodies = [
        f"阿竹走过第{i}座城门。🌠é\r\n" + "钟声越过高墙。" * 75 + "\r\n" for i in range(1, 101)
    ]
    text = "合订稿前言🌙\r\n" + "".join(
        f"第{i}章 城门\r\n{body}" for i, body in enumerate(bodies, 1)
    )
    assert len(text) > 40000
    source = import_book(client, project, text)
    url = base(project, source)
    before = client.get(f"/projects/{project}/graph/preview").json()
    preview = client.get(url).json()
    assert len(preview["chapters"]) == 100
    assert preview["suggested_written"] == 100
    assert preview["applied_version"] is None
    assert preview["scene_ids"] == []
    assert client.get(f"/projects/{project}/graph/preview").json() == before
    assert client.get(f"/projects/{project}/outline").json()["chapters"] == []
    # No initial prose can be written before independently reviewed structure.
    premature = dict(preview, applied_version=1)
    assert adopt(client, url, premature, 100).status_code == 409
    approved = review(client, url, preview)
    store = SQLiteDraftStore(settings.draft_store_path)
    assert len(approved["scene_ids"]) == 100
    assert all(store.list_versions(project, scene) == [] for scene in approved["scene_ids"])
    assert adopt(client, url, approved, 100, confirmed=False).status_code == 409
    result = adopt(client, url, approved, 100)
    assert result.status_code == 200, result.text
    for i, scene in enumerate(approved["scene_ids"]):
        versions = store.list_versions(project, scene)
        assert len(versions) == 1
        assert versions[0].text == bodies[i]
        provenance = versions[0].provenance
        assert provenance["offset_unit"] == "utf16"
        encoded = text.encode("utf-16-le")
        assert (
            encoded[provenance["start"] * 2 : provenance["end"] * 2].decode("utf-16-le")
            == bodies[i]
        )
    assert client.get(url).json()["written_chapters"] == 100


def test_marked_nonempty_tail_stays_out_until_author_confirms_range(intake):
    client, project, settings = intake
    text = "第一章 起点\n已写成的正文🌙。\n第二章 回声（待写）\n非空的未来章节提纲，不应当作正文。\n第三章 尾声\n"
    source = import_book(client, project, text)
    url = base(project, source)
    preview = client.get(url).json()
    assert preview["suggested_written"] == 1
    assert preview["chapters"][1]["marked"] and not preview["chapters"][1]["empty"]
    approved = review(client, url, preview)
    assert adopt(client, url, approved, 1).status_code == 200
    store = SQLiteDraftStore(settings.draft_store_path)
    assert store.latest_for_scene(project, approved["scene_ids"][0]).text == "已写成的正文🌙。\n"
    assert all(
        store.latest_for_scene(project, scene) is None for scene in approved["scene_ids"][1:]
    )


def test_retry_preserves_edited_initial_prose_and_later_unrelated_draft(intake):
    client, project, settings = intake
    source = import_book(client, project, "第一章 起点\n原始正文。\n第二章 回声\n第二段原始正文。")
    url = base(project, source)
    approved = review(client, url, client.get(url).json())
    assert adopt(client, url, approved, 2).status_code == 200
    store = SQLiteDraftStore(settings.draft_store_path)
    first = store.latest_for_scene(project, approved["scene_ids"][0])
    store.update_draft(first.id, text="作者保存的修改🌠。")
    later = store.create_draft(
        project_id=project,
        scene_id=first.scene_id,
        content_language="zh-CN",
        text="作者稍后另存的稿件。",
    )
    assert adopt(client, url, approved, 2).status_code == 200
    assert store.get_draft(first.id).text == "作者保存的修改🌠。"
    assert store.latest_for_scene(project, first.scene_id).id == later.id
    assert len(store.list_versions(project, first.scene_id)) == 2
    # A different range is a different batch identity, not permission to replace.
    assert adopt(client, url, approved, 1).status_code == 409


def test_unrelated_preexisting_scene_draft_blocks_entire_initial_batch(intake):
    client, project, settings = intake
    source = import_book(client, project, "第一章 起点\n第一段正文。\n第二章 回声\n第二段正文。")
    url = base(project, source)
    approved = review(client, url, client.get(url).json())
    store = SQLiteDraftStore(settings.draft_store_path)
    later = store.create_draft(
        project_id=project,
        scene_id=approved["scene_ids"][1],
        content_language="zh-CN",
        text="已有作者稿件。",
    )
    assert adopt(client, url, approved, 2).status_code == 409
    assert store.latest_for_scene(project, approved["scene_ids"][0]) is None
    assert store.latest_for_scene(project, approved["scene_ids"][1]).id == later.id


def test_stale_source_revision_and_stale_proposal_version_block(intake):
    client, project, settings = intake
    text = "第一章 起点\n原始正文。"
    source = import_book(client, project, text)
    url = base(project, source)
    approved = review(client, url, client.get(url).json())
    wrong_version = dict(approved, applied_version=approved["applied_version"] + 1)
    assert adopt(client, url, wrong_version, 1).status_code == 409
    source_url = f"/projects/{project}/sources/{source}"
    changed = client.patch(
        source_url, json={"language": "en-US", "expected_updated_at": approved["updated_at"]}
    )
    assert changed.status_code == 200
    restored = client.patch(
        source_url, json={"language": "zh-CN", "expected_updated_at": changed.json()["updated_at"]}
    )
    assert restored.status_code == 200
    stale = adopt(client, url, approved, 1)
    assert stale.status_code == 409
    assert stale.json()["detail"]["category"] == "source_stale"
    store = SQLiteDraftStore(settings.draft_store_path)
    assert store.latest_for_scene(project, approved["scene_ids"][0]) is None
    document = SQLiteSourceDocumentStore(settings.source_store_path).get(
        project_id=project, source_id=source
    )
    assert scan_manuscript(document).fingerprint != approved["fingerprint"]


def test_foreign_language_wrong_project_and_existing_outline_rejected(intake):
    client, project, _ = intake
    source = import_book(client, project, "第一章 起点\n合成正文。")
    url = base(project, source)
    preview = client.get(url).json()
    other = client.post("/projects", json={"title": "另一本书", "language": "zh-CN"}).json()[
        "project_id"
    ]
    assert client.get(base(other, source)).status_code == 409
    foreign = import_book(client, project, "Chapter 1 Arrival\nSynthetic prose.", "en-US")
    assert (
        client.get(base(project, foreign)).json()["detail"]["category"]
        == "source_language_mismatch"
    )
    chapter = client.post(
        f"/projects/{project}/chapters",
        json={
            "title": "已有章节",
            "reviewer": "author",
            "rationale": "合成测试",
            "source_ref": "author_seed:test",
        },
    )
    assert chapter.status_code == 200
    before = client.get(f"/projects/{project}/graph/preview").json()
    blocked = client.post(
        url + "/structure",
        json={
            "fingerprint": preview["fingerprint"],
            "reviewer": "author",
            "confirm_structure": True,
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["category"] == "manuscript_existing_outline"
    assert client.get(f"/projects/{project}/graph/preview").json() == before


@pytest.mark.parametrize("permission", ["read_only", "read_generate"])
def test_manuscript_mutations_require_full_permission(intake, permission):
    client, project, _ = intake
    source = import_book(client, project, "第一章 起点\n合成正文。")
    url = base(project, source)
    preview = client.get(url).json()
    changed = client.put(
        "/settings/agent", json={"scene_writer": "rule_based", "permission_level": permission}
    )
    assert changed.status_code == 200
    assert client.get(url).status_code == 200
    assert (
        client.post(
            url + "/structure",
            json={
                "fingerprint": preview["fingerprint"],
                "reviewer": "author",
                "confirm_structure": True,
            },
        ).status_code
        == 403
    )
    assert adopt(client, url, dict(preview, applied_version=1), 1).status_code == 403


def test_initial_draft_builder_does_not_reinterpret_emoji_offsets(intake):
    client, project, settings = intake
    text = "第一章 起点\r\n🌠前文é。\r\n第二章 回声\r\n𠀀后文。"
    source = import_book(client, project, text)
    document = SQLiteSourceDocumentStore(settings.source_store_path).get(
        project_id=project, source_id=source
    )
    index = scan_manuscript(document)
    drafts = initial_drafts(document, index, ["scene_a", "scene_b"], 2, "synthetic_proposal")
    assert [draft.text for draft in drafts] == ["🌠前文é。\r\n", "𠀀后文。"]
    assert index.chapters[1].start != text.index("𠀀")
