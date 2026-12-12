import pytest

from storygraph.services.reference_relationships import extract_relations, find_relation_leads


def exact(text, row):
    assert (
        text.encode("utf-16-le")[row["start"] * 2 : row["end"] * 2].decode("utf-16-le")
        == row["quote"]
    )
    assert len(row["quote"].encode("utf-16-le")) // 2 <= 360


def test_explicit_chinese_participant_pair():
    text = "林川是林夏的弟弟。"
    rows = extract_relations(text)
    assert len(rows) == 1
    assert rows[0]["anchor"] == "林川"
    assert rows[0]["counterpart"] == "林夏"
    assert rows[0]["role"] == "younger_sibling"
    exact(text, rows[0])


def test_title_pronoun_and_omitted_possessive_particle():
    before = "梅霜认出站在门外的人。\n大王的长子。\n他比她晚生二十年，是她的弟弟，却称她为殿下。"
    later = "大王长子的船停在海上。\n海浪拍打船舷。\n梅霜看向那艘船：“哥哥，你听清楚了。”"
    rows = extract_relations(before)
    assert rows
    assert rows[0]["anchor"] == "大王的长子"
    assert rows[0]["counterpart"] == "梅霜"
    rows[0].update(scene_id="earlier", scene_title="Earlier title")
    leads = find_relation_leads(later, rows)
    assert leads
    assert leads[0]["confidence"] == "possible"
    assert leads[0]["source"] is rows[0]
    assert leads[0]["source"]["scene_title"] == "Earlier title"
    exact(before, leads[0]["source"])
    exact(later, leads[0]["target"])


def test_direct_chinese_conflict_and_same_relation():
    rows = extract_relations("林川是林夏的妹妹。")
    assert find_relation_leads("林川是林夏的姐姐。", rows)
    assert not find_relation_leads("林川是林夏的妹妹。", rows)


def test_distinct_counterpart_does_not_conflict():
    rows = extract_relations("林川是林夏的弟弟。")
    assert not find_relation_leads("林川是林秋的哥哥。", rows)


def test_distinct_anchor_does_not_conflict():
    rows = extract_relations("林川是林夏的弟弟。")
    assert not find_relation_leads("林秋是林夏的哥哥。", rows)
    assert not find_relation_leads("林夏喊道：“哥哥，回来。”", rows)


@pytest.mark.parametrize(
    "sentence",
    [
        "林川不是林夏的哥哥。",
        "林川也许是林夏的哥哥。",
        "林川是林夏的哥哥吗？",
        "如果林川是林夏的哥哥。",
        "林川并非林夏的哥哥。",
        "据说林川是林夏的哥哥。",
    ],
)
def test_uncertain_source_and_target_excluded(sentence):
    assert not extract_relations(sentence)
    assert not find_relation_leads(sentence, extract_relations("林川是林夏的弟弟。"))


def test_english_and_word_boundaries():
    source = extract_relations("Rowan is Mira's younger brother.")
    assert len(source) == 1
    assert source[0]["anchor"] == "Rowan"
    assert source[0]["counterpart"] == "Mira"
    assert find_relation_leads("Rowan was Mira's older brother.", source)
    assert not find_relation_leads("Rowanwood was Mira's older brother.", source)
    assert not extract_relations("Rowan is Mira's motherboard.")


def test_utf16_astral_prefix():
    text = "🌙夜深了。林川是林夏的弟弟。"
    rows = extract_relations(text)
    exact(text, rows[0])
    later = "🌙林川是林夏的哥哥。"
    leads = find_relation_leads(later, rows)
    assert leads
    exact(later, leads[0]["target"])


def test_parent_child_comparison():
    rows = extract_relations("林川是林夏的父亲。")
    assert find_relation_leads("林川是林夏的儿子。", rows)


def test_unattributed_or_non_vocative_mentions_do_not_conflict():
    rows = extract_relations("林川是林夏的弟弟。")
    assert not find_relation_leads("林川走进房间。林夏的哥哥也到了。", rows)
    assert not find_relation_leads("“哥哥，过来。”林川随后抵达。", rows)
    assert not extract_relations("他是她的弟弟。")


def test_bounded_link_distance():
    rows = extract_relations("林川是林夏的弟弟。")
    assert not find_relation_leads(
        "林川站在岸边。" + "海浪翻涌。" * 150 + "林夏说道：“哥哥，回来。”", rows
    )


def test_no_mutations_and_empty_inputs():
    rows = extract_relations("林川是林夏的弟弟。")
    copy = [dict(r) for r in rows]
    assert not find_relation_leads("", rows)
    assert rows == copy
    assert not extract_relations("")
    assert not find_relation_leads("林川是林夏的哥哥。", [])


def test_age_only_source_can_surface_inconsistent_address():
    source = "梅霜认出门外的人。\n守城人的长女。\n她比她晚生二十年。"
    rows = extract_relations(source)
    assert len(rows) == 1
    assert rows[0]["term"] == "晚生"
    assert rows[0]["role"] == "younger_relative"
    later = "守城人长女站在门口。\n梅霜抬头：“姐姐，请进。”"
    assert find_relation_leads(later, rows)


def test_age_comparison_pair_matches_direct_sibling_claim():
    rows = extract_relations("林川比林夏年幼十岁。")
    assert find_relation_leads("林川是林夏的哥哥。", rows)
    assert not find_relation_leads("林川是林秋的哥哥。", rows)
    assert not extract_relations("林川可能比林夏年幼十岁。")
    assert find_relation_leads("林川比林夏年长十岁。", rows)


def test_english_negative_and_question():
    assert not extract_relations("Rowan is not Mira's younger brother.")
    assert not extract_relations("Rowan is Mira's younger brother?")


def test_all_matches_in_10k_target_are_bounded_and_exact():
    source = extract_relations("林川是林夏的弟弟。")
    text = ("林川是林夏的哥哥。" + "海风吹过。" * 100) * 20
    assert len(text) > 10_000
    leads = find_relation_leads(text, source)
    assert 1 <= len(leads) <= 200
    for lead in leads:
        exact(text, lead["target"])


def test_english_age_only_evidence_and_comparison():
    rows = extract_relations("Rowan is younger than Mira.")
    assert rows[0]["role"] == "younger_relative"
    assert find_relation_leads("Rowan is Mira's older brother.", rows)
    assert find_relation_leads("Rowan is older than Mira.", rows)
    assert not find_relation_leads("Rowan is older than Iris.", rows)
    assert not extract_relations("Perhaps Rowan is younger than Mira.")


def test_adverb_does_not_become_part_of_identity():
    rows = extract_relations("林川其实是林夏的弟弟。")
    assert rows[0]["anchor"] == "林川"
    assert find_relation_leads("林川是林夏的哥哥。", rows)


@pytest.mark.parametrize(
    "text",
    [
        "谜语里林川是林夏的弟弟。",
        "假设林川是林夏的弟弟。",
        "In the riddle Rowan is Mira's younger brother.",
    ],
)
def test_riddles_and_hypotheses_are_not_resolved(text):
    assert not extract_relations(text)


def test_indented_pronoun_with_intervening_narration_keeps_subject_and_title():
    source = "　　梅霜被带到门外。\n　　她抬起头，远远望见一个身影。\n　　城主的长女。\n　　她比她早生十年，是她的姐姐。"
    target = (
        "城主长女刚下车。\n"
        + "　　街上的行人四散奔逃。\n" * 30
        + "　　梅霜望着车子：“妹妹，你总算来了。”"
    )
    rows = extract_relations(source)
    assert len(rows) == 1
    assert rows[0]["term"] == "姐姐"
    assert rows[0]["counterpart"] == "梅霜"
    assert "城主的长女" in rows[0]["quote"]
    (result,) = find_relation_leads(target, rows)
    exact(source, result["source"])
    exact(target, result["target"])
