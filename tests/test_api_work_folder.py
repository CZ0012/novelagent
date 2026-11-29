from fastapi.testclient import TestClient

from apps.api.main import create_app
from storygraph.core.config import StoryGraphSettings
from storygraph.stores.source_store import SQLiteSourceDocumentStore
from tests.test_api_sources import _source_payload


def test_folder_review_is_project_scoped_durable_and_keeps_pending_changes(tmp_path):
    settings = StoryGraphSettings(tmp_path)
    settings.graph_backend = "json"
    client = TestClient(create_app(settings))
    project_ids = [
        client.post("/projects", json={"title": name, "language": "zh-CN"}).json()["project_id"]
        for name in ("海岸", "群山")
    ]
    url, other = [f"/projects/{pid}/work-folder/local-binding-01" for pid in project_ids]
    assert client.get(url).json() == {"version": 0, "entries": []}
    chapter = dict(
        relative_path="章节/序章.docx", category="manuscript", sha256="1" * 64, included=True
    )
    note = dict(
        relative_path="旧稿/旧开头.txt", category="old_draft", sha256="2" * 64, included=False
    )
    assert (
        client.put(url, json={"expected_version": 0, "entries": [chapter, note]}).json()["version"]
        == 1
    )
    client.close()
    client = TestClient(create_app(settings))
    assert client.get(url).json()["entries"] == [chapter, note]
    assert client.get(other).json()["entries"] == []
    assert client.get(url.replace("local-binding-01", "local-binding-02")).json()["entries"] == []
    changed = {**chapter, "sha256": "3" * 64}
    assert client.put(url, json={"expected_version": 0, "entries": [changed]}).status_code == 409
    assert client.put(url, json={"expected_version": 1, "entries": [changed]}).json()[
        "entries"
    ] == [changed, note]
    for path in ("C:/Users/Books/a.docx", "../a.txt", "//network/a.docx"):
        assert (
            client.put(
                url, json={"expected_version": 2, "entries": [{**note, "relative_path": path}]}
            ).status_code
            == 422
        )
    assert client.get("/projects/missing/work-folder/local-binding-01").status_code == 404
    assert client.get(f"/projects/{project_ids[0]}/sources").json()["sources"] == []

    # The Agent may identify an exact approved reference and distinguish a previous version.
    pid = project_ids[0]
    source = _source_payload(
        text="合成资料",
        relative_path="work-folder/local-binding-01/章节/序章.txt",
        media_type="text/plain",
    )
    assert client.post(f"/projects/{pid}/sources", json=source).status_code == 200
    row = {**chapter, "relative_path": "章节/序章.txt", "sha256": source["checksum_sha256"]}
    assert client.put(url, json={"expected_version": 2, "entries": [row]}).status_code == 200
    store = SQLiteSourceDocumentStore(settings.source_store_path)
    entry = store.authoring_metadata_page(project_id=pid)["entries"][0]
    assert entry["work_folder_category"] == "manuscript"
    assert (
        client.put(
            url, json={"expected_version": 3, "entries": [{**row, "sha256": "f" * 64}]}
        ).status_code
        == 200
    )
    assert (
        store.authoring_metadata_page(project_id=pid)["entries"][0]["work_folder_state"]
        == "superseded"
    )
