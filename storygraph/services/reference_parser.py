"""Conservative local manuscript references; every result is noncanon text evidence.

Offsets use UTF-16, matching the workbench. Explicit attribution is clause-local;
adjacent-paragraph pronoun links stay inferred. A quoted name is never evidence
that this person said the quotation.
"""

from __future__ import annotations

import re
from collections import Counter
from bisect import bisect_right

PARSER_GENERATION = 6
_SAY_ZH = r"(?:说道|问道|答道|喊道|叫道|笑道|怒道|低声说|轻声说|冷冷地说|说|问|答|喊|叫|回应|回答|嘀咕|喃喃|吩咐|请求|反驳|劝道|提醒)"
_SAY_EN = r"(?:said|says|asked|asks|replied|replies|answered|shouted|whispered|muttered|warned|told|begged)"
_ACTION = r"(?:走|看|望|扶|抱|握|抓|拉|推|扑|堵|跑|瞥|眯|抬手|指|摇|点|低头|抬头|转身|苦笑|笑|哭|皱眉|包扎|递|挡|躲|藏|擦|按住|检查|冲|站|坐|退|叹|停|挣扎|捂|沉默|追|挥|拍|伸|蹲|跪|醒|昏倒|担心|walked|looked|held|helped|bandaged|turned|smiled|cried|nodded|shook|grabbed|hid|stepped|stood|sat|trembled|grinned|smirked|sighed|blocked|rushed|folded|raised)"
_ADVERB = r"(?:\s|轻轻|缓缓|低声|轻声|冷冷地?|淡淡地?|傲娇地?|认真地?|愤怒地?|温柔地?|平静地?|忽然|突然|立刻|连忙|微微|一边|一把|一手|急忙|紧紧|苦苦|便|又|却|则|也|才|正|还|先|不禁|忍不住)*"
_PRONOUN = r"(?:她|他|它|他们|她们|he|she|they|it)"
_GESTURE = r"(?:(?:的)?(?:头顶|双手|嘴角|眼神|眼睛|眉头|脸上|目光|语气|声音)|(?:'s\s+)?(?:eyes|lips|voice|expression|face)\b)"
_QUOTES = re.compile(
    r'“[^“”\n]*”|「[^「」\n]*」|『[^『』\n]*』|"[^"\n]*"'
    r"|(?<!\w)'(?:[^'\n]|(?<=\w)'(?=\w))*'(?!\w)"
)
_NONPEOPLE = re.compile(r"(?:号|舰|船|公司|计划|系统|号舰|号船)(?:\b|[，。！？、：；\s]|$)")
_GENERIC = {
    "有人",
    "众人",
    "那人",
    "男人",
    "女人",
    "少年",
    "少女",
    "老人",
    "对方",
    "自己",
    "他",
    "她",
    "它",
    "他们",
    "她们",
    "大家",
    "旁白",
    " narrator",
    "The",
    "He",
    "She",
    "They",
    "It",
}
_GENERIC.update(
    "只是 低声 轻声 没有 短暂 转身 仿佛 双手 单手 声音 身体 目光 眼神 脸上 面前 身后 眼前 终于 依然 仍然 一阵 一声 一边 此时 随后 然后 接着 突然 忽然 似乎 显然 好像 原来 毕竟 但是 可是 然而 不过 因为 所以 如果 虽然 尽管 已经 正在 这个 那个 什么 为什么 怎么 这里 那里 我们 你们 一个 一名 一位 所有人 一个人 另一人 对面 手指 手掌 嘴角 伤口 房间 空气 心里 口中 这句话 这时候 笑容 沉默 想到 听到 看到".split()
)
_GENERIC.update(
    "缓缓 轻轻 瞬间 微微 而是 重新 立刻 像是 脚步 点头 继续 风声 静静 在他 在她 在它 还有 就是 忍不住 逐渐 手中 最后 最终 慢慢 渐渐 紧紧 连忙 急忙 默默 悄悄 呆呆 深深 重重 轻声 低头 抬头 一直 再次 完全 似的 一时间 不由 不禁 不断 不再 不曾 未曾 难道 只见 只听 甚至 其实 仍旧 还是 只有 只要 直到 每当 本来 当然 果然 果真 此刻 于是 几乎 几个 身上 头顶 头发 眼睛 脑海 眉头 肩膀 胳膊 指尖 衣服 衣角 胸口 耳边 心头 风中 空中 地上 地面 空间 时间 世界 整个 所有 许多 一切 东西 事情 人们 人群 看来 看上去 看起来 听起来 听上去 说着 说完 说道 笑道 心想 暗想 不远处 不知道 不清楚 不明白 感觉 觉得 知道 明白 发现 意识到 似乎是 似乎在 仿佛是 仿佛在 实际上 事实上 反而 格外 多少 多么 十分 非常 更加 越来越 稍微 有些 有点 这时 那时 当时 今日 今天 昨天 明天 男孩 女孩 青年 中年 老者 陛下 殿下 女王 国王 公主 船长 船员 水手 国王号 女王号 公主号 Captain Queen King Princess Narrator Someone Nobody Everybody".split()
)
_BAD_NAME = re.compile(
    r"^(?:他|她|它|我|你|这|那|其|一|两|几|当|随着|没有|只是|仿佛|短暂)|[的地得着了过]$|(?:女王|国王|公主)?号$|(?:舰|船|系统|公司|计划)$"
)
_DISCOVER_ZH = re.compile(
    r"(?:^|[\n。！？；，：、\s])([\u3400-\u9fff·]{2,12}?)"
    + _ADVERB
    + "(?:"
    + _SAY_ZH
    + "|"
    + _ACTION
    + ")"
)
_GENERIC_FOLDED = {value.casefold() for value in _GENERIC}
_GENERIC_FOLDED.update(
    "一副 抬手 淡淡 还有 不知 火光 空气中 其实 眯着眼 在他 红着 闪烁 跑过来 半眯 半眯着 嘴角带笑 双手叉腰 主位 花朵 小花 头顶 闪闪发亮 傲娇 傲娇地 嗓音 语气 话语 一脸 满脸 嘴里 身旁 难以 不得不 不由得 正好 恰好 好不容易 竟然 居然 早已 早就 一下 一下子 这么 那么 如此 这样 那样 对于 关于 随着 经过 接下来 渐渐地 慢慢地 静静地 轻轻地 缓缓地".split()
)
_NAME_FRAGMENT = re.compile(
    r"(?:没有|不是|不知|不得|不由|忍不住|继续|重新|还有|就是|而是|"
    r"眼睛|目光|嘴角|头顶|胳膊|双手|手指|空气|火光|风声|脚步|"
    r"的|地|着|了|在|把|被|一副|半眯|闪烁|跑过来)"
)


def trusted_candidate(name: str, occurrence_count: int, attribution_count: int) -> bool:
    """Eligibility for a local roster, never a claim that this is a person.

    A single unambiguous attribution is sufficient. Mere one-off action-shaped
    noun chunks are withheld until supported by repeated literal occurrences.
    Grammar and object/title exclusions apply regardless of repetition.
    """
    if not isinstance(name, str) or not 2 <= len(name) <= 80:
        return False
    if (
        name.casefold() in _GENERIC_FOLDED
        or _BAD_NAME.search(name)
        or _NONPEOPLE.search(name)
        or _NAME_FRAGMENT.search(name)
        or re.fullmatch(_ACTION, name)
        or re.fullmatch(_ADVERB, name)
    ):
        return False
    if not (
        re.fullmatch(r"[\u3400-\u9fff·]{2,12}", name)
        or re.fullmatch(r"[A-Z][A-Za-z'’-]+(?: [A-Z][A-Za-z'’-]+){0,3}", name)
    ):
        return False
    return occurrence_count >= 2 or attribution_count >= 1


def direct_attribution_counts(text: str, names) -> dict[str, int]:
    """Count conservative named attribution without a second complete parse."""
    names = sorted(set(names), key=len, reverse=True)
    if not names:
        return {}
    pattern = re.compile(
        "|".join(
            r"(?<!\w)" + re.escape(name) + r"(?!\w)" if name.isascii() else re.escape(name)
            for name in names
        )
    )
    unquoted = _QUOTES.sub(lambda m: " " * len(m[0]), text)
    counts = Counter()
    direct = re.compile(_ADVERB + "(?:" + _SAY_ZH + "|" + _SAY_EN + ")", re.I)
    for match in pattern.finditer(unquoted):
        tail = unquoted[match.end() : match.end() + 100]
        head = unquoted[max(0, match.start() - 24) : match.start()]
        if re.match(r"(?:女王|国王|公主)?号|舰|船", tail) or re.search(
            r"\b(?:ship|vessel|starship|spaceship)\s+$", head, re.I
        ):
            continue
        if direct.match(tail) or re.search(_SAY_EN + r"\s+$", head, re.I):
            counts[match[0]] += 1
        elif re.match(_ADVERB + _ACTION, tail) and re.search(r"[：:]\s+", tail):
            counts[match[0]] += 1
    return dict(counts)


def _u16_offsets(text):
    result = [0]
    for char in text:
        result.append(result[-1] + (2 if ord(char) > 0xFFFF else 1))
    return result


_SIGNAL_PATTERNS = {
    "injury": r"受伤|伤口|流血|负伤|疼痛|昏倒|昏迷|濒死|\b(?:wound\w*|injur\w*|bleeding|hurt|pain|unconscious|dying)\b",
    "care": r"包扎|照顾|搀扶|扶住|检查伤|止血|别动|休息|担心|醒了|醒来|\b(?:bandag\w*|tend\w*|comfort\w*|rest|careful|worried|woke|awake)\b",
    "crisis": r"危险|救命|小心|快跑|逃命|爆炸|坍塌|濒死|昏倒|\b(?:danger|help|run|explosion|collapse|emergency|dying)\b",
    "concealment": r"隐瞒|保密|秘密|别告诉|不要告诉|瞒着|掩饰|藏起|\b(?:secret|conceal\w*|hid\w*|withheld|don't tell|do not tell)\b",
    "argument": r"争吵|反驳|吵架|怒道|怒吼|胡说|凭什么|\b(?:argu\w*|retorted|nonsense|yelled|disagree\w*)\b",
    "request": r"请求|求你|拜托|请你|能不能|帮我|\b(?:please|begged|request\w*|could you|would you|help me)\b",
    "reassurance": r"别怕|放心|没事|别担心|\b(?:don't worry|do not worry|it's okay|reassur\w*)\b",
    "refusal": r"拒绝|不行|不能答应|不愿|\b(?:refus\w*|won't|will not|no way)\b",
    "grief": r"悲伤|悲痛|哀伤|哀悼|失去|离世|去世|死讯|泪水|流泪|\b(?:grief|griev\w*|mourn\w*|bereav\w*|loss|tears|died)\b",
    "letter": r"信件|信封|书信|遗书|来信|密信|\b(?:letter|envelope|farewell note)\b",
    "rescue": r"救出|获救|救了|救我|救你|救他|救她|救命|营救|\b(?:rescu\w*|saved|save me|save you)\b",
    "gratitude": r"谢谢|多谢|感谢|感激|恩情|\b(?:thanks|thank you|grateful|gratitude|owe you)\b",
    "teasing": r"调侃|打趣|揶揄|取笑|逗你|开玩笑|挑时候|坏笑|\b(?:teas\w*|banter\w*|jok\w*|kidding|smirk\w*)\b",
    "concern": r"担心|担忧|挂念|牵挂|放心不下|\b(?:worri\w*|worry|concern\w*|anxious)\b",
    "question": r"[？?]|怎么|为何|为什么|是否|怕不怕|\b(?:why|how|whether|what happened)\b",
    "deception": r"欺骗|骗我|骗你|撒谎|谎言|假装|装作|蒙骗|\b(?:deceiv\w*|deception|lying|lied|pretend\w*|trick\w*)\b",
}
_SIGNAL_PATTERNS = {key: re.compile(pattern) for key, pattern in _SIGNAL_PATTERNS.items()}

# These labels describe the setting of an appearance, not the actor's beliefs.
# Only allowlisted keys may reach an isolated performance request.
_MOMENTS = {
    "leaving": r"离开|出发|启程|动身|告别|远行|\b(?:depart\w*|leaving|farewell)\b",
    "return_or_reunion": r"回来了|回到|重逢|再见到|久违|回家|该回去|终于到了|\b(?:back home|reunited|returned)\b",
    "operating_controls": r"操纵|操控|调整角度|仪表|驾驶|掌舵|面板|操作台|\b(?:piloting|console|helm|controls)\b",
    "looking_out": r"监视|屏幕|舷窗|窗外|远眺|眺望|看向远|望着远|\b(?:screen|out the window|horizon)\b",
    "noticing_change": r"以前|之前|上次|居然|怎么会|没想到|不同|第一次|\b(?:before|never used to|first time|changed)\b",
    "alarm_or_surprise": r"居然|惊讶|愣住|发愣|吃惊|吓人|可怕|瞪大|忘了呼吸|半张着嘴|\b(?:gasped|shocked|frightened|startled)\b",
    "physical_discomfort": r"温度|太冷|好冷|冷得|太热|好热|热得|发抖|发颤|喘息|疲惫|累了|\b(?:cold|heat|freezing|exhaust\w*)\b",
    "imminent_danger": r"要打吗|打起来|危险|小心|逃命|来不及|要冲|撑不住|开战|交战|\b(?:danger|urgent|look out|hold on)\b",
    "waiting_for_decision": r"要不要|要.{1,5}吗|怎么办|可以吗|行不行|等你|下令|\b(?:shall we|should we|what now|your call)\b",
    "complaint_or_aside": r"嘀咕|抱怨|吐槽|埋怨|冷哼|挖苦|倒是说得|说得真轻松|\b(?:grumbled|muttered|complained)\b",
    "relief": r"松了口气|松了一口气|安心|好在|幸亏|还好|谢天谢地|\b(?:relieved|relief|thank goodness)\b",
    "close_contact": r"握住|抓住|揪住|牵着|抱住|拽住|搂住|扑进|扑到|\b(?:hugged|clung|grasped|embraced)\b",
    "checking_on_someone": r"醒了|没事吧|还好吗|还好吧|检查伤|放心不下|\b(?:are you okay|all right|checking on)\b",
    "realizing_or_learning": r"明白|原来|发现|终于懂|恍然|意识到|弄清楚|找到|\b(?:realized|found|learned|discovered)\b",
    "disagreement": r"质问|反驳|驳斥|威胁|不答应|反对|不同意|\b(?:protested|argued|disagreed|threatened)\b",
    "considering_risk": r"风险|代价|把握|犹豫|有危险吗|不敢确定|做得到吗|\b(?:risk|hesitated|unsure|consequences)\b",
    "restrained_response": r"略微沉默|垂下目光|神色平静|声音平静|淡淡瞥|轻轻点头|没有笑|没否认|欲言又止|避开.{0,3}目光|\b(?:composed|held back|went quiet|looked away)\b",
    "fondness_or_nostalgia": r"怅然|想念|思念|怀念|记得我|还记得|想起.{0,4}从前|\b(?:nostalgia|missed them|remember me|wistful)\b",
    "amusement": r"唇角.{0,5}弯|嘴角.{0,5}扬|笑道|开起玩笑|忍不住笑|也笑|抿嘴一笑|\b(?:chuckled|amused|grinned)\b",
    "public_address": r"诸位|各位|大家听|所有人听|宣布|宣告|面向众人|\b(?:everyone listen|announced|addressed the crowd)\b",
    "seeking_truce": r"停战|休战|停手|收手|和谈|谈判|休兵|罢手|到此为止|\b(?:truce|ceasefire|peace talks|stand down)\b",
    "supporting_someone": r"站在.{0,4}身后|守着|陪着|托住|扶住|安慰|接住|护在|\b(?:stood behind|backed up|comforted|supported)\b",
}
_MOMENTS = {key: re.compile(value, re.I) for key, value in _MOMENTS.items()}


def moment_signals(fragment: str) -> list[str]:
    return [key for key, pattern in _MOMENTS.items() if pattern.search(fragment)]


def actor_moments(text, usages, identity):
    """Keep action order and local cues without sharing source dialogue or plans."""
    raw = text.encode("utf-16-le")
    moments = []
    for row in usages:
        if row.get("character_id") != identity or row["confidence"] == "ambiguous":
            continue
        if row["kind"] == "mention":
            if row.get("inside_quote"):
                continue
            # Keep the named paragraph separate from the next person's reaction.
            right = raw[row["end"] * 2 : (row["end"] + 120) * 2].decode("utf-16-le", "ignore")
            fragment = re.split(r"[\r\n]", right, 1)[0]
            if not fragment.strip() or re.match(r'[”」"、，,。！？!?]', fragment):
                continue
        else:
            fragment = row["quote"]
        cues = moment_signals(fragment) + reaction_signals(fragment)
        if not cues or cues == ["question"]:
            continue
        phase = min(2, 6 * row["start"] // max(1, len(raw)))
        moment = {"phase": ("early", "middle", "late")[phase], "cues": cues[:6]}
        if moment not in moments:
            moments.append(moment)
    if len(moments) <= 7:
        return moments
    return [moments[round(i * (len(moments) - 1) / 6)] for i in range(7)]


def reaction_signals(text: str) -> list[str]:
    """Bounded bilingual situation cues, never a factual/emotional diagnosis."""
    low = text.casefold()
    result = [key for key, pattern in _SIGNAL_PATTERNS.items() if pattern.search(low)]
    if "care" in result and "injury" in result:
        result.append("care_after_injury")
    return result


def discover_names(text: str) -> dict[str, int]:
    """Find candidate surface names from grammatical attribution, not all nouns.

    Scores count independent explicit subject/vocative shapes. Callers must keep
    these as local candidates, never canonical Character nodes.
    """
    counts = Counter()
    unquoted = _QUOTES.sub(lambda m: " " * len(m[0]), text)
    zh = re.compile(
        r"(?:^|[\n。！？；，：、”\s])([\u3400-\u9fff·]{2,9}?)(?:向|对|朝)([\u3400-\u9fff·]{2,9}?)"
        + _ADVERB
        + _SAY_ZH
    )
    directed = set()
    for match in zh.finditer(unquoted):
        counts.update(match.groups())
        directed.add(match.start(1))
    # Names at the beginning of an attribution clause; a ship suffix is excluded.
    for match in _DISCOVER_ZH.finditer(unquoted):
        # The same clause cannot also introduce a person named "A对B".
        if match.start(1) in directed:
            continue
        counts[match[1]] += 1
    for match in re.finditer(
        r"\b([A-Z][a-z]+(?: [A-Z][a-z]+)?)\s+(?:(?:quietly|softly|angrily)\s+)?(?:"
        + _SAY_EN
        + "|"
        + _ACTION
        + r")\b",
        unquoted,
    ):
        counts[match[1]] += 1
    for match in re.finditer(r"\b" + _SAY_EN + r"\s+([A-Z][a-z]+(?: [A-Z][a-z]+)?)\b", unquoted):
        counts[match[1]] += 1
    return {name: count for name, count in sorted(counts.items()) if trusted_candidate(name, 2, 0)}


def parse_references(text: str, characters: list[dict]) -> list[dict]:
    """Extract exact local references, retaining competing aliases and unknowns."""
    offsets = _u16_offsets(text)
    surfaces: dict[str, set[str]] = {}
    established = {row["name"] for row in characters if row.get("origin") in {"author", "graph"}}
    established.update(discover_names(text))
    for character in characters:
        # Explicit author/Graph identities remain authoritative labels. Local
        # extraction artifacts must not compete with them or swallow a valid
        # shorter name through longest-match alternation.
        if character.get("origin") not in {"author", "graph"} and not trusted_candidate(
            character["name"], 2, 0
        ):
            continue
        if character.get("origin") not in {"author", "graph"}:
            name = character["name"]
            contaminated = False
            # Only grammar/action residue permits suppression. A shared name
            # prefix alone never merges two independent people.
            for begin in range(len(name)):
                for stop in range(begin + 2, len(name) + 1):
                    if stop - begin == len(name) or name[begin:stop] not in established:
                        continue
                    residue = name[:begin] + name[stop:]
                    if residue and (
                        residue in {"苦", "点", "追", "当", "抬", "低"}
                        or _NAME_FRAGMENT.search(residue)
                        or re.fullmatch(_ADVERB, residue)
                        or re.match(_ACTION, residue, re.I)
                    ):
                        contaminated = True
                        break
                if contaminated:
                    break
            if contaminated:
                continue
        for value in [character["name"], *character.get("aliases", [])]:
            if value and value.strip():
                surfaces.setdefault(value.casefold(), set()).add(character["id"])
    if not surfaces:
        name_pattern = None
    else:
        alternatives = []
        for name in sorted(surfaces, key=len, reverse=True):
            escaped = re.escape(name)
            alternatives.append(r"(?<!\w)" + escaped + r"(?!\w)" if name.isascii() else escaped)
        name_pattern = re.compile("|".join(alternatives), re.I)

    def mentions(start, end):
        if name_pattern is None:
            return []
        result = []
        for match in name_pattern.finditer(text, start, end):
            # A human name immediately used as a vessel/object name is ambiguous.
            suffix = text[match.end() : min(end, match.end() + 4)]
            ids = sorted(surfaces[match[0].casefold()])
            vessel = bool(re.match(r"(?:(?:女王|国王|公主)?号|舰|船)", suffix)) or bool(
                re.search(
                    r"(?:\b(?:ship|vessel|spaceship|starship)\s+|(?:飞船|战舰|舰船)[‘'“\"]?)$",
                    text[max(start, match.start() - 24) : match.start()],
                    re.I,
                )
            )
            result.append((match.start(), match.end(), ids, vessel))
        return result

    records = []

    def emit(kind, start, end, ids=(), addressee=None, inferred=False, vessel=False):
        if end - start > 500:
            # Keep exact literal evidence bounded, never synthesize an ellipsis.
            end = start + 500
        ids = sorted(set(ids))
        explicit = len(ids) == 1 and not vessel
        records.append(
            {
                "character_id": ids[0] if explicit else None,
                "addressee_id": addressee,
                "kind": kind,
                "start": offsets[start],
                "end": offsets[end],
                "quote": text[start:end],
                "confidence": (
                    "inferred" if inferred and explicit else "explicit" if explicit else "ambiguous"
                ),
                "candidate_ids": ids,
                "signals": reaction_signals(text[start:end]),
            }
        )

    quotes = list(_QUOTES.finditer(text))
    quote_ranges = [(q.start(), q.end()) for q in quotes]
    quote_starts = [q.start() for q in quotes]

    def inside_quote(position):
        index = bisect_right(quote_starts, position) - 1
        return index >= 0 and position < quote_ranges[index][1]

    for start, end, ids, vessel in mentions(0, len(text)):
        emit("mention", start, end, ids, vessel=vessel)
        if inside_quote(start):
            records[-1]["inside_quote"] = True

    # Attributions are considered only outside quoted text and inside a clause.
    def attribution(start, end, before):
        found = []
        for ns, ne, ids, vessel in mentions(start, end):
            tail = text[ne:end]
            head = text[start:ns]
            if before:
                matched = re.match(
                    r"(?:\s|地|轻轻|低声|轻声|冷冷|忽然|又|便|则|也){0,8}(?:(?:向|对|朝)[^，。！？：；“”]{1,20})?"
                    + _SAY_ZH
                    + r"[：:，,\s]*$",
                    tail,
                )
                matched = matched or re.match(
                    r"\s+(?:" + _SAY_EN + r")(?:\s+to\s+[^:,.!?]+)?[：:,\s]*$", tail, re.I
                )
            else:
                matched = re.match(r"\s*(?:" + _SAY_ZH + ")", tail)
                matched = matched or re.match(r"\s+(?:" + _SAY_EN + r")\b", tail, re.I)
                matched = matched or re.search(r"(?:" + _SAY_EN + r")\s+$", head, re.I)
            # Gesture-attributed dialogue is evidence of a likely speaker,
            # distinct from an explicit speech verb. Require punctuation next
            # to the quotation rather than treating every narrative mention
            # as a speaker.
            if not matched:
                action_tail = re.match(_ADVERB + "(?:" + _ACTION + "|" + _GESTURE + ")", tail, re.I)
                if action_tail and (
                    (before and re.search(r"[：:，,]\s*$", tail))
                    or (not before and re.match(r"^[，,\s]*$", head))
                ):
                    matched = True
            if matched and not vessel:
                # In 'A 对 B 说', B is the addressee, not the speaker.
                if re.search(r"(?:对|向|朝)\s*$|\bto\s*$", head, re.I):
                    continue
                found.append((ns, ne, ids))
        return found

    for quote_index, quote in enumerate(quotes):
        left = max([text.rfind(char, 0, quote.start()) for char in '\n。！？；”"'] + [-1]) + 1
        left = max(left, quotes[quote_index - 1].end() if quote_index else 0, quote.start() - 500)
        right_candidates = [text.find(char, quote.end()) for char in '\n。！？；“"']
        right = min([x for x in right_candidates if x >= 0] + [len(text)])
        right = min(
            right,
            quotes[quote_index + 1].start() if quote_index + 1 < len(quotes) else len(text),
            quote.end() + 500,
        )
        before = attribution(left, quote.start(), True)
        after = attribution(quote.end(), right, False)
        speakers = before or after
        prior_evidence = None
        ids = sorted({cid for _, _, candidates in speakers for cid in candidates})
        inferred = bool(speakers) and any(
            re.match(
                _ADVERB + "(?:" + _ACTION + "|" + _GESTURE + ")",
                text[ne : quote.start()] if before else text[ne:right],
                re.I,
            )
            for _, ne, _ in speakers
        )
        if not ids:
            # Elliptical/third-person attribution can link only within this
            # sentence and with exactly one named referent. Never carry a
            # speaker across a paragraph or resolve from grammatical gender.
            fragment = text[left : quote.start()]
            local_mentions = [m for m in mentions(left, quote.start()) if not m[3]]
            local_ids = {cid for _, _, candidates, _ in local_mentions for cid in candidates}
            if re.search(r"(?:" + _SAY_ZH + r"|" + _SAY_EN + r")[：:,，\s]*$", fragment, re.I):
                if local_mentions and (
                    re.search(_PRONOUN, fragment, re.I) or re.search(_ACTION, fragment, re.I)
                ):
                    ids = sorted(local_ids)
                    inferred = len(ids) == 1
            if not ids:
                # Resolve an explicitly attributed pronoun from only the
                # immediately adjacent paragraph, retaining all alternatives.
                # No gender or book-wide nearest-name resolution is used.
                after_fragment = text[quote.end() : right]
                pronoun_attribution = re.search(
                    _PRONOUN
                    + _ADVERB
                    + "(?:"
                    + _SAY_ZH
                    + "|"
                    + _SAY_EN
                    + "|"
                    + _ACTION
                    + "|"
                    + _GESTURE
                    + ")",
                    fragment + " " + after_fragment,
                    re.I,
                )
                fresh_quote_paragraph = not text[
                    text.rfind("\n", 0, quote.start()) + 1 : quote.start()
                ].strip()
                if pronoun_attribution or fresh_quote_paragraph:
                    paragraph_start = text.rfind("\n", 0, left)
                    prior_end = paragraph_start
                    if prior_end >= 0:
                        while prior_end > 0 and text[prior_end - 1] in "\r\n":
                            prior_end -= 1
                        prior_start = max(text.rfind("\n", 0, prior_end) + 1, prior_end - 500)
                        prior = [
                            m
                            for m in mentions(prior_start, prior_end)
                            if not m[3] and not inside_quote(m[0])
                        ]
                        if not pronoun_attribution:
                            # A fresh dialogue paragraph may continue a named
                            # gesture, but a previous dialogue turn cannot
                            # silently establish the next turn's speaker.
                            if _QUOTES.search(text[prior_start:prior_end]):
                                prior = []
                            actors = [
                                m
                                for m in prior
                                if re.match(_ADVERB + _ACTION, text[m[1] : prior_end], re.I)
                            ]
                            if not actors:
                                prior = []
                        ids = sorted({cid for _, _, candidates, _ in prior for cid in candidates})
                        inferred = len(ids) == 1
                        if ids:
                            prior_evidence = (prior_start, prior_end)
        addressee = None
        if len(speakers) == 1:
            ns, ne, _ = speakers[0]
            context_end = quote.start() if before else right
            for ts, te, target_ids, vessel in mentions(ne, context_end):
                if (
                    not vessel
                    and len(target_ids) == 1
                    and re.search(r"(?:对|向|朝|\bto)\s*$", text[ne:ts], re.I)
                ):
                    addressee = target_ids[0]
                    break
        # A direct vocative can establish a target, but never a speaker.
        if addressee is None:
            for ns, ne, target_ids, vessel in mentions(quote.start() + 1, quote.end() - 1):
                if (
                    ns == quote.start() + 1
                    and re.match(r"[，,!！]", text[ne:])
                    and len(target_ids) == 1
                    and not vessel
                ):
                    addressee = target_ids[0]
                    break
        emit("speech", quote.start(), quote.end(), ids, addressee, inferred=inferred)
        if prior_evidence:
            ps, pe = prior_evidence
            records[-1].update(
                attribution_start=offsets[ps],
                attribution_end=offsets[pe],
                attribution_quote=text[ps:pe],
            )
        # Voice examples retain exact surrounding situation/attribution, with
        # separate coordinates. It is context, never a synthetic paraphrase.
        context_start = max(left, quote.start() - 160)
        context_end = min(right, quote.end() + 160, context_start + 500)
        if context_end < quote.start():
            context_end = min(quote.end(), context_start + 500)
        records[-1].update(
            context_start=offsets[context_start],
            context_end=offsets[context_end],
            context_quote=text[context_start:context_end],
        )
        signal_context = text[context_start:context_end]
        if prior_evidence:
            signal_context = text[prior_evidence[0] : prior_evidence[1]] + "\n" + signal_context
        records[-1]["signals"] = reaction_signals(signal_context)

    # Named actions and restricted same-clause pronouns. No cross-paragraph or
    # global gender/nearest-name guess is permitted.
    for sentence in re.finditer(r"[^。！？.!?\n]+[。！？.!?]?", text):
        start, end = sentence.span()
        outside = [
            (a, b, ids, vessel) for a, b, ids, vessel in mentions(start, end) if not inside_quote(a)
        ]
        for ns, ne, ids, vessel in outside:
            tail = text[ne:end]
            if re.match(_ADVERB + _ACTION, tail, re.I):
                stop = min(
                    [p for p in (text.find(c, ne, end) for c in '，,；;“"') if p >= 0] + [end]
                )
                emit("action", ns, stop, ids, vessel=vessel)
        for pronoun in re.finditer(
            r"(?<![A-Za-z])" + _PRONOUN + _ADVERB + _ACTION, sentence[0], re.I
        ):
            ps = start + pronoun.start()
            if inside_quote(ps):
                continue
            # Restrict anaphora to one named subject before the pronoun in this
            # same sentence; competing characters retain an ambiguous record.
            candidates = {
                cid for ns, ne, ids, vessel in outside if ne <= ps and not vessel for cid in ids
            }
            stop = min([p for p in (text.find(c, ps, end) for c in '，,；;“"') if p >= 0] + [end])
            emit("action", ps, stop, candidates, inferred=True)
    return sorted(records, key=lambda row: (row["start"], row["end"], row["kind"]))
