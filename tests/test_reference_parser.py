from storygraph.services.reference_parser import discover_names, parse_references, reaction_signals

CAST = [
    {"id": "a", "name": "岑遥", "aliases": ["小岑"]},
    {"id": "b", "name": "洛霁", "aliases": []},
    {"id": "c", "name": "Mara", "aliases": ["Red"]},
    {"id": "d", "name": "Tovin", "aliases": []},
]


def speeches(text, cast=CAST):
    return [r for r in parse_references(text, cast) if r["kind"] == "speech"]


def test_chinese_speaker_target_and_action():
    text = "岑遥对洛霁说：“请你帮我。”\n洛霁扶住岑遥。"
    speech = speeches(text)[0]
    assert speech["character_id"] == "a"
    assert speech["addressee_id"] == "b"
    assert speech["confidence"] == "explicit"
    assert "request" in speech["signals"]
    assert any(
        r["kind"] == "action" and r["character_id"] == "b" for r in parse_references(text, CAST)
    )


def test_discovery_does_not_confuse_a_speaker_and_their_listener_with_one_name():
    for connector in ("对", "朝", "向"):
        text = f"林舟{connector}苏晴轻声说：“木牌交给你，请替我保管。”"
        names = discover_names(text)
        assert set(names) == {"林舟", "苏晴"}
        actor = speeches(text, [{"id": name, "name": name} for name in names])[0]
        assert actor["character_id"] == "林舟"
        assert actor["addressee_id"] == "苏晴"


def test_english_before_after_vocative_and_word_boundaries():
    rows = speeches('Mara said to Tovin, "Please rest."\n"Mara, run!" Tovin shouted.')
    assert [(r["character_id"], r["addressee_id"]) for r in rows] == [("c", "d"), ("d", "c")]
    assert parse_references("Redwood stood still.", CAST) == []


def test_narrator_quote_and_named_ship_are_not_character_speech():
    rows = speeches("旁白记下了“岑遥是英雄”这句话。\n岑遥号说：“航行开始。”")
    assert all(r["character_id"] is None for r in rows)
    ship = [r for r in parse_references("岑遥号驶离港口。", CAST) if r["kind"] == "mention"][0]
    assert ship["confidence"] == "ambiguous"
    assert ship["candidate_ids"] == ["a"]


def test_ambiguous_alias_does_not_choose_character():
    cast = [
        {"id": "a", "name": "Mara", "aliases": ["Captain"]},
        {"id": "b", "name": "Tovin", "aliases": ["Captain"]},
    ]
    row = speeches('Captain said, "Wait."', cast)[0]
    assert row["character_id"] is None
    assert row["candidate_ids"] == ["a", "b"]
    assert row["confidence"] == "ambiguous"


def test_pronouns_local_and_competing_names_remain_uncertain():
    rows = parse_references("岑遥走进屋，她低头。\n她转身离开。\n岑遥看着洛霁，她低头。", CAST)
    pronouns = [r for r in rows if r["kind"] == "action" and r["quote"].startswith("她")]
    assert [r["confidence"] for r in pronouns] == ["inferred", "ambiguous", "ambiguous"]
    assert pronouns[0]["character_id"] == "a"
    assert pronouns[-1]["candidate_ids"] == ["a", "b"]


def test_exact_utf16_and_bounded_literal_quotes():
    text = "🌟小岑说：“" + "等" * 600 + "。”"
    rows = parse_references(text, CAST)
    for row in rows:
        raw = text.encode("utf-16-le")[row["start"] * 2 : row["end"] * 2].decode("utf-16-le")
        assert raw == row["quote"]
        assert len(row["quote"]) <= 500
    assert speeches(text)[0]["character_id"] == "a"


def test_discovery_with_no_canonical_cast_and_no_fiction_constants():
    found = discover_names(
        '岑遥说：“等等。”\n洛霁扶住栏杆。\nMara said, "Wait."\n"No," Tovin replied.\n岑遥号说：“抵达。”'
    )
    assert {"岑遥", "洛霁", "Mara", "Tovin"} <= found.keys()
    assert "岑遥号" not in found
    inferred = [{"id": "local:" + name, "name": name, "aliases": []} for name in found]
    assert speeches("岑遥说：“等等。”", inferred)[0]["character_id"] == "local:岑遥"


def test_reaction_signals_are_bilingual_noncanon_hypotheses():
    assert "care_after_injury" in reaction_signals("伤口流血，她替他包扎，轻声说别怕。")
    assert {"crisis", "concealment", "request", "argument"} <= set(
        reaction_signals("Please run! Keep it secret. I disagree.")
    )


def test_inferred_speech_and_exact_situation_context():
    text = "岑遥包扎流血的伤口，她轻声说：“别怕。”"
    row = speeches(text)[0]
    assert row["character_id"] == "a"
    assert row["confidence"] == "inferred"
    assert "care_after_injury" in row["signals"]
    assert (
        text.encode("utf-16-le")[row["context_start"] * 2 : row["context_end"] * 2].decode(
            "utf-16-le"
        )
        == row["context_quote"]
    )


def test_english_single_quotes_and_vessel_context():
    assert speeches("Mara said, 'Don't worry.'")[0]["character_id"] == "c"
    assert speeches('The starship Mara said, "Arrived."')[0]["character_id"] is None


def test_discovery_suppresses_grammatical_noise_and_partial_names():
    text = (
        "只是说了一句。低声说着。他低声说。没有回答。他抬头。短暂的沉默。"
        "转身走了。仿佛在说。双手握紧。\n"
        "顾云岚点了点头。顾云岚苦笑。顾云岚追了上去。\n"
        "小诺艾莉娅一把抓着栏杆。\n伊莎贝拉女王号说：“抵达。”"
    )
    names = discover_names(text)
    assert "顾云岚" in names
    assert "小诺艾莉娅" in names
    assert not set(names) & {
        "只是",
        "低声",
        "他低声",
        "没有",
        "他抬头",
        "短暂的",
        "转身",
        "仿佛在",
        "双手",
        "顾云岚点",
        "顾云岚苦",
        "顾云岚追",
        "伊莎贝拉女王号",
    }


def test_gestures_connect_adjacent_dialogue_but_not_vessel():
    cast = [
        {"id": "local-f", "name": "小诺艾莉娅", "aliases": []},
        {"id": "local-g", "name": "伊莎贝拉", "aliases": []},
    ]
    text = "小诺艾莉娅笑了笑：“醒了就好。”\n“别乱动。”小诺艾莉娅一把拉住他的手，“我很担心。”\n伊莎贝拉女王号说：“抵达。”"
    rows = speeches(text, cast)
    assert [r["character_id"] for r in rows] == ["local-f", "local-f", "local-f", None]
    assert all(r["confidence"] == "inferred" for r in rows[:3])
    assert "care" in rows[2]["signals"]


def test_adjacent_paragraph_pronoun_speech_remains_uncertain():
    assert speeches("岑遥站在门边。\n她低声说：“等等。”")[0]["confidence"] == "inferred"
    row = speeches("岑遥看着洛霁。\n她低声说：“等等。”")[0]
    assert row["character_id"] is None
    assert row["candidate_ids"] == ["a", "b"]
    assert speeches("岑遥站在门边。\n门外没有人。\n她说：“等等。”")[0]["character_id"] is None


def test_extended_reaction_signals():
    assert "care_after_injury" in reaction_signals("她担心他昏倒，如今终于醒了。")
    assert "crisis" in reaction_signals("他已经濒死。")


def test_many_quotes_keep_all_exact_records():
    text = 'Mara said, "Wait."\n' * 1500
    rows = speeches(text)
    assert len(rows) == 1500
    assert all(row["character_id"] == "c" for row in rows)


def test_trusted_candidates_require_evidence_but_keep_single_speakers():
    from storygraph.services.reference_parser import trusted_candidate, direct_attribution_counts

    noise = "缓缓 轻轻 瞬间 微微 而是 重新 立刻 像是 脚步 点头 继续 风声 静静 在他 还有 就是 忍不住 逐渐 手中 最后 Queen 公主 女王号".split()
    assert not any(trusted_candidate(name, 200, 20) for name in noise)
    assert trusted_candidate("尤安", 1, 1)
    assert trusted_candidate("Leora", 1, 1)
    assert trusted_candidate("小玛格丽特", 2, 0)
    assert not trusted_candidate("尤安", 1, 0)
    text = '尤安说：“等等。”\nLeora whispered, "Wait."'
    assert direct_attribution_counts(text, ["尤安", "Leora"]) == {"尤安": 1, "Leora": 1}
    assert not set(discover_names("。".join(name + "看着远方" for name in noise))) & set(noise)


def test_gesture_voice_continuation_and_adjacent_reaction():
    cast = [
        {"id": "f", "name": "小玛格丽特", "aliases": []},
        {"id": "g", "name": "阿槐", "aliases": []},
    ]
    text = "“怕不怕？”阿槐抱着胳膊，眯起眼睛笑道，“那就算了。”\n小玛格丽特扑了过来。\n“你终于醒了！我很担心。”"
    rows = speeches(text, cast)
    assert [r["character_id"] for r in rows] == ["g", "g", "f"]
    assert rows[-1]["confidence"] == "inferred"
    assert rows[-1]["attribution_quote"] == "小玛格丽特扑了过来。"
    assert "care" in rows[-1]["signals"]
    assert any(
        r["kind"] == "action" and r["character_id"] == "f" for r in parse_references(text, cast)
    )


def test_previous_dialogue_never_guesses_next_turn_actor():
    rows = speeches("岑遥说：“等等。”\n“为什么？”")
    assert rows[1]["character_id"] is None
    assert rows[1]["candidate_ids"] == []


def test_noisy_overlapping_roster_does_not_swallow_named_gesture():
    cast = [{"id": "real", "name": "蒲星河", "aliases": []}]
    fragments = [
        "蒲星河没有",
        "蒲星河的眼睛",
        "蒲星河苦",
        "半眯着眼",
        "嘴角带笑",
        "眯着眼",
        "火光",
        "空气中",
        "一副",
        "淡淡",
        "还有",
        "不知",
        "红着",
        "闪烁",
        "跑过来",
    ]
    cast.extend(
        {"id": f"bad-{n}", "name": name, "aliases": [], "origin": "manuscript"}
        for n, name in enumerate(fragments)
    )
    row = speeches("蒲星河抱着胳膊，半眯着眼，嘴角带笑：“你真会挑时候。”", cast)[0]
    assert row["character_id"] == "real"
    assert row["candidate_ids"] == ["real"]
    assert row["confidence"] == "inferred"
    assert "teasing" in row["signals"]
    assert not any(
        r["character_id"] and r["character_id"].startswith("bad-")
        for r in parse_references("蒲星河没有回答。蒲星河苦笑。", cast)
    )


def test_pronoun_facial_action_between_quotes_keeps_unique_prior_actor():
    cast = [{"id": "young", "name": "小维奥蕾塔", "aliases": []}]
    text = "小维奥蕾塔堵在了门口。\n“姐姐！”她头顶的小花闪闪发亮，双手叉腰，“陪我去玩！”"
    rows = speeches(text, cast)
    assert [r["character_id"] for r in rows] == ["young", "young"]
    assert all(r["confidence"] == "inferred" for r in rows)
    assert all(r["attribution_quote"] == "小维奥蕾塔堵在了门口。" for r in rows)


def test_author_explicit_nonstandard_name_survives_candidate_filters():
    row = speeches(
        "火光说：“等等。”", [{"id": "auth", "name": "火光", "aliases": [], "origin": "author"}]
    )[0]
    assert row["character_id"] == "auth"


def test_english_facial_voice_and_explicit_vocative():
    cast = [
        {"id": "l", "name": "Leora", "aliases": []},
        {"id": "v", "name": "Veyran", "aliases": []},
    ]
    row = speeches('Leora\'s eyes softened: "Veyran, I owe you. Thank you."', cast)[0]
    assert row["character_id"] == "l"
    assert row["confidence"] == "inferred"
    assert row["addressee_id"] == "v"
    assert "gratitude" in row["signals"]


def test_extended_situations_grounded_without_name_bag():
    signals = reaction_signals("来信写着死讯，她流泪了。谢谢你救了我。别撒谎，为什么隐瞒秘密？")
    assert {
        "letter",
        "grief",
        "gratitude",
        "rescue",
        "question",
        "concealment",
        "deception",
    } <= set(signals)


def test_actor_moments_hold_order_no_quoted_name_or_neighbor_spill():
    from storygraph.services.reference_parser import actor_moments, parse_references

    raw = "　　梅霜握住她的手。\n李桐说：“梅霜刚刚开战，那是秘密。”\n李桐站在操控台。\n梅霜终于回来了。"
    cast = [{"id": "a", "name": "梅霜"}, {"id": "b", "name": "李桐"}]
    uses = parse_references(raw, cast)
    first = actor_moments(raw, uses, "a")
    assert first[0] == {"phase": "early", "cues": ["close_contact"]}
    assert "return_or_reunion" in first[-1]["cues"]
    assert first[-1]["phase"] == "late"
    assert "operating_controls" not in str(first) and "imminent_danger" not in str(first)
    assert "operating_controls" in str(actor_moments(raw, uses, "b"))
    assert not any(name in str(first) for name in ("梅霜", "李桐", "秘密"))
