import hashlib
import time
from concurrent.futures import ThreadPoolExecutor

from storygraph.services.narrative_index import NarrativeIndex, concept_ids


def doc(identity="scene", text="他答应保管那枚铜钥匙。", **changes):
    return (
        dict(id=identity, title="第一章", draft_id="draft-" + identity, version=1, text=text)
        | changes
    )


def test_incremental_replacement_deletion_and_exact_utf16(tmp_path):
    index = NarrativeIndex(tmp_path / "index.sqlite")
    text = "😀\r\n" + "风吹过街道。" * 100 + "她承诺保守秘密。"
    source = doc(text=text)
    assert index.sync("p", [source])["indexed"] == 1
    assert index.sync("p", [source])["unchanged"] == 1
    hits = index.search("p", "保密", allowed_ids=["scene"])
    assert hits
    for hit in hits:
        assert (
            text.encode("utf-16-le")[hit["start"] * 2 : hit["end"] * 2].decode("utf-16-le")
            == hit["quote"]
        )
        assert hit["text_sha256"] == hashlib.sha256(text.encode()).hexdigest()
        assert len(hit["quote"]) <= 360
    index.sync("p", [doc(text="午后下雨。", draft_id="new", version=2)])
    assert not index.search("p", "保密", allowed_ids=["scene"])
    assert index.sync("p", [])["removed"] == 1
    index.close()


def test_project_scene_scope_empty_and_title_only():
    index = NarrativeIndex()
    index.sync("p", [doc("old"), doc("future", "绝不能说出的秘密。")])
    index.sync("other", [doc("old", "绝不能说出的秘密。")])
    assert index.search("p", "秘密", allowed_ids=[]) == []
    assert index.search("p", "秘密", allowed_ids=["old"]) == []
    assert index.search("p", "第一章", allowed_ids=["old"]) == []
    hits = index.search("p", "秘密", allowed_ids=["future"])
    assert hits and all(h["id"] == "future" for h in hits)


def test_bilingual_concepts_dormant_hooks_and_hints():
    index = NarrativeIndex()
    index.sync(
        "p",
        [
            doc("a", "她将铜钥匙交给了守门人。"),
            doc("b", "He pledged he would come back."),
            doc("c", "窗外的天气很好。"),
        ],
    )
    hit = index.search("p", "物件归还", allowed_ids=["a"])[0]
    assert "ownership" in hit["motifs"]
    assert "offline_concept" in hit["reasons"]
    hit = index.search("p", "兑现承诺", allowed_ids=["b"])[0]
    assert "commitment" in hit["motifs"]
    assert index.search("p", "继续", allowed_ids=["a"], terms=["铜钥匙"])[0]["id"] == "a"


def test_long_book_warm_queries_and_concurrent_connection(tmp_path):
    path = tmp_path / "index.sqlite"
    index = NarrativeIndex(path)
    documents = [
        doc(
            str(chapter),
            "".join(
                f"第{chapter}日的清晨，街道上的行人匆忙走过。阿宁整理第{paragraph}封信，远处的钟声响起，商人打开木门。"
                for paragraph in range(120)
            ),
        )
        for chapter in range(100)
    ]
    documents[42]["text"] += "他发誓归还银色怀表。"
    assert sum(len(d["text"]) for d in documents) >= 500_000
    index.sync("p", documents)
    second = NarrativeIndex(path)
    started = time.monotonic()
    for _ in range(5):
        assert second.search("p", "怀表", allowed_ids=["42"], limit=4)
    assert time.monotonic() - started < 4
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(
            pool.map(lambda _: bool(index.search("p", "怀表", allowed_ids=["42"])), range(12))
        )
    second.close()
    index.close()


def test_concurrent_full_snapshots_are_not_merged(tmp_path):
    path = tmp_path / "index.sqlite"
    first, second = NarrativeIndex(path), NarrativeIndex(path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(
            pool.map(lambda pair: pair[0].sync("p", [doc(pair[1])]), [(first, "a"), (second, "b")])
        )
    hits = first.search("p", "钥匙", allowed_ids=["a", "b"])
    assert len({hit["id"] for hit in hits}) == 1
    first.close()
    second.close()


def test_long_query_rare_tail_mixed_languages_and_hints():
    index = NarrativeIndex()
    index.sync(
        "p",
        [
            doc("tail", "暮色里，铜铃内侧刻着倒转的星图。"),
            doc("latin", "The archivist checked the violet watermark."),
            doc("generic", " ".join(f"common{i}" for i in range(240))),
        ],
    )
    query = " ".join(f"common{i}" for i in range(240)) + "。" + "风吹过长街。" * 200
    query += "铜铃内侧刻着倒转的星图。violet watermark"
    hits = index.search("p", query, allowed_ids=["tail", "latin"], limit=5)
    assert {h["id"] for h in hits} == {"tail", "latin"}
    hits = index.search("p", "继续下一幕", allowed_ids=["tail"], terms=["水流", "守卫", "铜铃内侧"])
    assert hits and hits[0]["id"] == "tail"


def test_related_full_chapter_late_evidence_specificity_and_scope():
    index = NarrativeIndex()
    index.sync(
        "p",
        [
            doc("early", "她把蓝色丝线系在门栓上。"),
            doc("late", "铁盒底部留着三角形烙印。"),
            doc("name", "阿宁站在门外，望着远处。"),
            doc("forbidden", "白色封蜡里藏着一根金针。"),
        ],
    )
    index.sync("other", [doc("foreign", "铁盒底部留着三角形烙印。")])
    text = "蓝色丝线系在门栓上。" + "阿宁低头走过巷口。" * 10000
    text += "他发现铁盒底部留着三角形烙印。白色封蜡里藏着一根金针。"
    hits = index.related("p", text, allowed_ids=["early", "late", "name"], limit=12)
    assert {h["id"] for h in hits} == {"early", "late"}
    for hit in hits:
        assert hit["matched_terms"]
        assert all(term in text and term in hit["quote"] for term in hit["matched_terms"])
    assert index.related("p", text, allowed_ids=[]) == []


def test_public_generic_intent_aliases():
    assert "identity" in concept_ids("验明正身") & concept_ids("identity verification")
    assert "signal" in concept_ids("检查接头暗号") & concept_ids("check the countersign")
    assert "deception" in concept_ids("伪造身份") & concept_ids("forged papers")
