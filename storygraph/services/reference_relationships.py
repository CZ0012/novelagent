"""Bounded, offline editorial relationship clues, never graph/canon facts.

Offsets are half-open UTF-16 units. Optional ``counterpart`` helps keep two
relationships involving the same character separate. Pronoun/title resolution
is deliberately local and every comparison is only a possible review lead.
"""

from __future__ import annotations

import re

_MAX_TEXT = 100_000
_WINDOW = 600
_LIMIT = 200
_ROLES = {
    "哥哥": "older_sibling",
    "姐姐": "older_sibling",
    "兄长": "older_sibling",
    "姊姊": "older_sibling",
    "兄": "older_sibling",
    "弟弟": "younger_sibling",
    "妹妹": "younger_sibling",
    "弟": "younger_sibling",
    "父亲": "parent",
    "母亲": "parent",
    "爸爸": "parent",
    "妈妈": "parent",
    "儿子": "child",
    "女儿": "child",
    "older brother": "older_sibling",
    "elder brother": "older_sibling",
    "older sister": "older_sibling",
    "elder sister": "older_sibling",
    "younger brother": "younger_sibling",
    "younger sister": "younger_sibling",
    "father": "parent",
    "mother": "parent",
    "son": "child",
    "daughter": "child",
}
_TERMS = re.compile("|".join(re.escape(t) for t in sorted(_ROLES, key=len, reverse=True)), re.I)
_UNCERTAIN = re.compile(
    r"不是|并非|并不是|不算|没有|未曾|假如|如果|若是|也许|或许|可能|难道|是否|莫非|据说|传言|听说|假设|谜语|猜测|似乎|好像|究竟谁|[?？]|"
    r"\b(?:not|never|if|perhaps|maybe|might|rumou?r|whether|riddle|hypothetical|suppose)\b",
    re.I,
)
_PRONOUN = re.compile(r"^(?:他|她|它|我|你|此人|那人|he|she|they|I|you)$", re.I)
_NOUN = r"[\u4e00-\u9fff]{1,16}"
_EN_NAME = r"[A-Z][a-zA-Z-]*(?: [A-Z][a-zA-Z-]*){0,2}"
_TITLE = re.compile(
    r"(?:^|[。！？\n])\s*("
    + _NOUN
    + r"的(?:长子|长女|次子|次女|幼子|幼女|独子|独女|继子|继女|儿子|女儿))(?=[。！？\n，,]|$)"
)
_SUBJECT = re.compile(
    r"(?:^|[。！？\n])\s*([\u4e00-\u9fff]{2,6}?)(?:认出|看见|发现|望见|走进|看向|说道|问道|说|问|抬起头|睁开眼|被押|被带|走下)"
)
_OPPOSITES = {
    ("older_sibling", "younger_sibling"),
    ("younger_sibling", "older_sibling"),
    ("parent", "child"),
    ("child", "parent"),
}
_AGE_ROLES = {
    "晚生": "younger_relative",
    "早生": "older_relative",
    "年长": "older_relative",
    "年幼": "younger_relative",
    "年少": "younger_relative",
    "年轻": "younger_relative",
    "older": "older_relative",
    "younger": "younger_relative",
}
_AGE_ZH = re.compile(
    r"("
    + _NOUN
    + r")比("
    + _NOUN
    + r")("
    + "|".join(t for t in _AGE_ROLES if not t.isascii())
    + r")"
)
_AGE_EN = re.compile(
    r"(" + _EN_NAME + r")\s+(?:is|was)\s+(older|younger)\s+than\s+(" + _EN_NAME + r")"
)
for _older in ("older_sibling", "older_relative"):
    for _younger in ("younger_sibling", "younger_relative"):
        _OPPOSITES.update({(_older, _younger), (_younger, _older)})
_COMPARE_TERMS = re.compile(
    "|".join(re.escape(t) for t in sorted({**_ROLES, **_AGE_ROLES}, key=len, reverse=True)), re.I
)


def _norm(value: str) -> str:
    return re.sub(r"[的\s]", "", value).casefold()


def _span(text: str, start: int, end: int) -> dict:
    return {
        "start": len(text[:start].encode("utf-16-le")) // 2,
        "end": len(text[:end].encode("utf-16-le")) // 2,
        "quote": text[start:end],
    }


def _resolve(subject: str, before: str) -> str:
    subject = re.sub(r"(?:确实|原来|其实|仍然|一直|也)$", "", subject)
    if not subject:
        return ""
    if not _PRONOUN.fullmatch(subject):
        return subject
    titles = list(_TITLE.finditer(before))
    if titles:
        return titles[-1].group(1)
    return ""


def _counterpart(value: str, before: str) -> str:
    if not _PRONOUN.fullmatch(value):
        return value
    names = [
        m
        for m in _SUBJECT.finditer(before)
        if not m.group(1).startswith(("他", "她", "那人", "此人", "自己"))
    ]
    return names[-1].group(1) if names else ""


def _source_span(text, start, end, anchor, counterpart):
    """Preserve the earlier title and subject when a pronoun is resolved locally."""
    lo = max(0, start - 360)
    for spelling in (anchor, counterpart):
        if not spelling or spelling in text[start:end]:
            continue
        pos = text.rfind(spelling, lo, start)
        if pos >= 0 and len(text[pos:end].encode("utf-16-le")) <= 720:
            start = pos
    return _span(text, start, end)


def extract_relations(text: str) -> list[dict]:
    """Extract explicit local claims; unrecognized or uncertain prose is skipped."""
    text = text[:_MAX_TEXT]
    rows: list[dict] = []
    for term in _TERMS.finditer(text):
        if len(rows) >= _LIMIT:
            break
        # Latin terms must be complete words, not parts of e.g. 'motherboard'.
        if term.group().isascii() and (
            (term.start() and text[term.start() - 1].isalpha())
            or (term.end() < len(text) and text[term.end()].isalpha())
        ):
            continue
        start = max(text.rfind(c, 0, term.start()) for c in "。！？\n.!?") + 1
        end_candidates = [p for c in "。！？\n.!?" if (p := text.find(c, term.end())) >= 0]
        end = min(end_candidates, default=len(text))
        clause = text[start:end]
        if len(clause.encode("utf-16-le")) // 2 > 360 or _UNCERTAIN.search(
            text[start : min(len(text), end + 1)]
        ):
            continue
        prefix = text[start : term.start()].lstrip()
        match = re.search(r"(" + _NOUN + r")(?:确实|原来|其实)?是(" + _NOUN + r")的$", prefix)
        english = False
        if not match:
            # A continuing clause may omit its already explicit pronoun:
            # '他比她晚生二十年，是她的弟弟'. Keep this strictly same sentence.
            omitted = re.search(r"^[他她][^。！？\n]{0,100}[，,]是(" + _NOUN + r")的$", prefix)
            if omitted:
                match = re.match(r"(他|她)", prefix)
                subject, owner = match.group(1), omitted.group(1)
                before = text[max(0, start - _WINDOW) : start]
                anchor = _resolve(subject, before)
                if anchor:
                    counterpart = _counterpart(owner, before)
                    rows.append(
                        {
                            **_source_span(text, start, end, anchor, counterpart),
                            "term": term.group(),
                            "anchor": anchor,
                            "role": _ROLES[term.group().lower()],
                            "counterpart": counterpart,
                        }
                    )
                continue
        if not match:
            match = re.search(
                r"("
                + _EN_NAME
                + r"|he|she)\s+(?:is|was)\s+("
                + _EN_NAME
                + r"|his|her)(?:'s|’s)?\s+$",
                prefix,
            )
            english = True
        if not match:
            continue
        subject, owner = match.group(1), match.group(2)
        # Chinese commas separate narrative clauses and are excluded by _NOUN.
        before = text[max(0, start - _WINDOW) : start]
        anchor = _resolve(subject, before)
        counterpart = _counterpart(owner, before)
        if not anchor or _PRONOUN.fullmatch(anchor):
            continue
        if english and owner.lower() in {"his", "her"}:
            counterpart = ""
        row = {
            **_source_span(text, start, end, anchor, counterpart),
            "term": term.group(),
            "anchor": anchor,
            "role": _ROLES[term.group().lower()],
            "counterpart": counterpart,
        }
        rows.append(row)
        if len(rows) >= _LIMIT:
            break
    age_matches = [(m, m.group(1), m.group(2), m.group(3)) for m in _AGE_ZH.finditer(text)]
    age_matches.extend((m, m.group(1), m.group(3), m.group(2)) for m in _AGE_EN.finditer(text))
    for age, subject, owner, term in sorted(age_matches, key=lambda item: item[0].start()):
        if len(rows) >= _LIMIT:
            break
        start = max(text.rfind(c, 0, age.start()) for c in "。！？\n.!?") + 1
        ends = [p for c in "。！？\n.!?" if (p := text.find(c, age.end())) >= 0]
        end = min(ends, default=len(text))
        if len(text[start:end].encode("utf-16-le")) // 2 > 360 or _UNCERTAIN.search(
            text[start : end + 1]
        ):
            continue
        before = text[max(0, start - _WINDOW) : start]
        anchor = _resolve(subject, before)
        counterpart = _counterpart(owner, before)
        if anchor and not any(
            r["anchor"] == anchor and r["end"] == len(text[:end].encode("utf-16-le")) // 2
            for r in rows
        ):
            rows.append(
                {
                    **_source_span(text, start, end, anchor, counterpart),
                    "term": term,
                    "anchor": anchor,
                    "role": _AGE_ROLES[term],
                    "counterpart": counterpart,
                }
            )
    return rows


def _anchor_matches(text: str, anchor: str) -> list[re.Match]:
    if not anchor or len(anchor) > 80:
        return []
    # Possessive particle omission is common in Chinese titles. No fuzzy names.
    variants = sorted({anchor, anchor.replace("的", "")}, key=len, reverse=True)
    pattern = "(?:" + "|".join(re.escape(v) for v in variants) + ")"
    if anchor.isascii():
        pattern = r"(?<![\w-])" + pattern + r"(?![\w-])"
    return list(re.finditer(pattern, text, re.I))[:_LIMIT]


def find_relation_leads(text: str, previous: list[dict]) -> list[dict]:
    """Find source-backed possible conflicts, without modifying either input.

    Literal claims compare participant pairs. Local speech address comparisons
    require the shared anchor and, where known, the source counterpart nearby.
    This is editorial retrieval, not a claim that speech expresses actual kinship.
    """
    text = text[:_MAX_TEXT]
    explicit = extract_relations(text)
    leads: list[dict] = []
    seen: set[tuple] = set()
    comparisons = 0
    for source in previous[:2_000]:
        anchor, role = source.get("anchor", ""), source.get("role", "")
        if not isinstance(anchor, str) or not isinstance(role, str):
            continue
        for occurrence in _anchor_matches(text, anchor):
            comparisons += 1
            if comparisons > 4_000:
                return leads
            # Compare only forward local context: unrelated earlier dialogue must
            # not become attributed to a person merely mentioned afterwards.
            lo, hi = occurrence.start(), min(len(text), occurrence.end() + _WINDOW)
            local = text[lo:hi]
            counterpart = source.get("counterpart", "")
            for term in _COMPARE_TERMS.finditer(local):
                target_role = {**_ROLES, **_AGE_ROLES}[term.group().lower()]
                if (role, target_role) not in _OPPOSITES:
                    continue
                absolute = lo + term.start()
                clause_start = max(text.rfind(c, lo, absolute) for c in "。！？\n.!?")
                clause_start = max(lo, clause_start + 1)
                ends = [p for c in "。！？\n.!?" if (p := text.find(c, absolute)) >= 0]
                clause_end = min(ends, default=hi)
                clause_end = min(clause_end, hi)
                # "Brother, are you home?" addresses someone directly. Its question
                # mark does not ask about kinship, unlike "Is he your brother?".
                vocative = bool(
                    re.search(r'["“「]\s*$', text[clause_start:absolute])
                    and re.match(r"[，,！!：:]", text[absolute + len(term.group()) :])
                )
                check_end = absolute if vocative else min(len(text), clause_end + 1)
                if _UNCERTAIN.search(text[clause_start:check_end]):
                    continue
                direct = any(
                    _norm(r["anchor"]) == _norm(anchor)
                    and r["role"] == target_role
                    and (not counterpart or _norm(r.get("counterpart", "")) == _norm(counterpart))
                    and r["start"] <= len(text[:absolute].encode("utf-16-le")) // 2 < r["end"]
                    for r in explicit
                )
                # Vocatives have greeting/name punctuation directly after them.
                # Narration like 'his older brother arrived' is not an address.
                if not direct and not (
                    vocative
                    and counterpart
                    and _anchor_matches(local[: term.start()], counterpart)
                ):
                    continue
                key = (source.get("scene_id"), source.get("start"), anchor, absolute, term.group())
                if key in seen:
                    continue
                seen.add(key)
                target = {
                    **_span(text, absolute, absolute + len(term.group())),
                    "term": term.group(),
                }
                leads.append(
                    {
                        "source": source,
                        "target": target,
                        "confidence": "possible",
                        "reason": "前后称呼可能不一致。请核对说话人、称呼对象，以及是否为昵称或转述。",
                    }
                )
                if len(leads) >= _LIMIT:
                    return leads
    return leads
