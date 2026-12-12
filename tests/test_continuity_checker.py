from storygraph.demo import PROJECT_ID, SCENE_ID, SECRET_ID, build_fantasy_demo_graph
from storygraph.services.context_pack_builder import ContextPackBuilder
from storygraph.services.continuity_checker import RuleBasedContinuityChecker
from storygraph.stores.draft_store import SQLiteDraftStore


def test_knowledge_boundary_violation_is_reported():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language=pack.output_language,
        text=f"bell rings early. half black wax seal. Lin Jin suddenly knows {SECRET_ID}.",
        summary="Bad draft.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)

    assert report.status == "needs_revision"
    assert any(issue.issue_type == "knowledge_boundary_violation" for issue in report.issues)


def test_missing_required_element_is_reported():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language=pack.output_language,
        text="bell rings early, but the physical clue is absent.",
        summary="Incomplete draft.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)

    assert report.status == "needs_revision"
    assert any(issue.issue_type == "missing_required_element" for issue in report.issues)


def test_must_not_violate_blocks_report():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language=pack.output_language,
        text="bell rings early. half black wax seal. Lin Jin learns secret_lineage.",
        summary="Blocked draft.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)

    assert report.status == "blocked"
    assert any(
        issue.issue_type == "unsupported_new_fact" and issue.severity == "critical"
        for issue in report.issues
    )


def test_banned_style_pattern_is_reported_as_style_drift():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language=pack.output_language,
        text=(
            "bell rings early. half black wax seal. "
            "An omniscient explanation tells the reader everything."
        ),
        summary="Style drift draft.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)

    assert report.status == "needs_revision"
    assert "style_constraint" in report.checked_dimensions
    assert any(issue.issue_type == "style_drift" for issue in report.issues)


def test_clean_draft_passes_continuity_check():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language=pack.output_language,
        text="bell rings early. half black wax seal. Lin Jin keeps the truth out of reach.",
        summary="Clean draft.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)

    assert report.status == "pass"
    assert report.issues == []
    assert {
        "knowledge_boundary",
        "timeline",
        "location_state",
        "world_rule",
        "foreshadowing",
    }.issubset(set(report.checked_dimensions))


def test_continuity_report_uses_frozen_zh_language_for_user_facing_text():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
    ).model_copy(
        update={
            "output_language": "zh-CN",
            "must_include": ["required clue"],
            "unresolved_foreshadowing": [],
        }
    )
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language="zh-CN",
        text="没有该线索。",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)

    assert report.output_language == "zh-CN"
    assert report.summary == "发现 1 个问题。"
    assert report.issues[0].description.startswith("缺少必需的场景元素")
    assert report.issues[0].evidence[0].note == "该项列于 must_include。"
    assert "language_consistency" in report.checked_dimensions


def test_continuity_report_blocks_mismatched_draft_language_snapshot():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language="zh-CN",
        text="bell rings early. half black wax seal.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)

    assert report.output_language == "en-US"
    assert report.status == "blocked"
    assert any(issue.issue_type == "wrong_output_language" for issue in report.issues)


def test_phase5_timeline_location_relationship_and_world_rule_conflicts_are_reported():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language=pack.output_language,
        text=(
            "At one day after the capital coup, the scene records location_far_city. "
            "character_linj LOVES character_helianya strength=0.9. "
            "worldrule_secret_reveals does not apply. "
            "Royal lineage secrets unfold without explicit scene-level reveal events. "
            "bell rings early. half black wax seal."
        ),
        summary="State conflicts draft.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)
    issue_types = {issue.issue_type for issue in report.issues}

    assert report.status == "needs_revision"
    assert {
        "timeline_conflict",
        "location_conflict",
        "relationship_conflict",
        "world_rule_conflict",
    }.issubset(issue_types)
    assert {"timeline", "location_state", "relationship_state", "world_rule"}.issubset(
        set(report.checked_dimensions)
    )


def test_phase5_foreshadowing_causality_and_pov_issues_are_reported():
    graph = build_fantasy_demo_graph()
    draft_store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, draft_store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    pack = pack.model_copy(
        update={
            "must_include": ["half black wax seal"],
            "previous_scene_summary": "Lin Jin escaped the tower guard.",
            "unresolved_foreshadowing": [
                "foreshadowing_blue_lantern: blue lantern flickers under the gate"
            ],
        }
    )
    draft = draft_store.create_draft(
        project_id=PROJECT_ID,
        scene_id=SCENE_ID,
        content_language=pack.output_language,
        text=(
            "half black wax seal. The rescue works for no reason. "
            "Unbeknownst to character_linj, Helian Ya has resolved foreshadowing_blue_lantern."
        ),
        summary="Narrative continuity gaps.",
    )

    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)
    issue_types = {issue.issue_type for issue in report.issues}

    assert report.status == "needs_revision"
    assert {"foreshadowing_mismatch", "causal_gap", "pov_leak"}.issubset(issue_types)
    assert {"foreshadowing", "causality", "pov"}.issubset(set(report.checked_dimensions))


def _zh_rule_report(text):
    graph = build_fantasy_demo_graph("zh-CN")
    store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    draft = store.create_draft(project_id=PROJECT_ID, scene_id=SCENE_ID,
                               content_language="zh-CN", text=text)
    return RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)


def test_chinese_explicit_knowledge_uses_exact_canon_predicate_and_actor():
    for claim in ("林瑾得知自己身负王室血脉", "林瑾终于确信，自己身负王室血脉",
                  "林瑾知道 secret_lineage"):
        report = _zh_rule_report("钟声提前响起。半枚黑蜡封。" + claim + "。")
        issues = [issue for issue in report.issues if issue.issue_type == "knowledge_boundary_violation"]
        assert len(issues) == 1
        assert issues[0].violated_nodes == ["character_linj", SECRET_ID]
        assert issues[0].evidence[0].quote == claim


def test_negation_belief_uncertainty_and_bare_secret_are_not_explicit_knowledge():
    for claim in ("林瑾不知道 secret_lineage", "林瑾尚未得知自己身负王室血脉",
                  "林瑾以为自己身负王室血脉", "林瑾怀疑自己身负王室血脉",
                  "如果林瑾知道 secret_lineage", "林瑾可能知道 secret_lineage",
                  "纸条上写着 secret_lineage", "林瑾知道 secret_lineage 吗", "林瑾知道 secret_lineage？",
                  "赫连雅不知道 secret_lineage，林瑾也不知道"):
        report = _zh_rule_report("钟声提前响起。半枚黑蜡封。" + claim + "。")
        assert not [issue for issue in report.issues if issue.issue_type == "knowledge_boundary_violation"]


def test_clean_rules_summary_explicitly_limits_coverage():
    report = _zh_rule_report("钟声提前响起。半枚黑蜡封。林瑾凝视着窗外。")
    assert report.status == "pass"
    assert "本地规则" in report.summary and "仅覆盖" in report.summary
    assert "未调用模型" in report.summary


def test_knowledge_predicate_is_derived_from_snapshot_not_demo_phrase():
    graph = build_fantasy_demo_graph("zh-CN")
    store = SQLiteDraftStore()
    pack = ContextPackBuilder(graph, store).build(project_id=PROJECT_ID, scene_id=SCENE_ID)
    entities = [dict(entity, properties=dict(entity["properties"])) for entity in pack.canon_entities]
    for entity in entities:
        if entity["id"] == "character_linj":
            entity["properties"]["name"] = "阿竹"
        if entity["id"] == SECRET_ID:
            entity["properties"]["content"] = "阿竹持有北门钥匙。"
    pack = pack.model_copy(update={"canon_entities": entities})
    text = "钟声提前响起。半枚黑蜡封。阿竹终于确认，自己持有北门钥匙。"
    draft = store.create_draft(project_id=PROJECT_ID, scene_id=SCENE_ID,
                               content_language="zh-CN", text=text)
    report = RuleBasedContinuityChecker().check(context_pack=pack, draft=draft)
    issue = next(issue for issue in report.issues if issue.issue_type == "knowledge_boundary_violation")
    assert issue.evidence[0].quote == "阿竹终于确认，自己持有北门钥匙"
