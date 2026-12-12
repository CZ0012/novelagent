"""Automatic, bounded selection of original passages. Only an author can send a preview."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import math
import re
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from storygraph.core.errors import ContractError
from storygraph.core.ids import slug_id
from storygraph.models.proposal import ProposalRef
from storygraph.services.canon_snapshot import content_hash
from storygraph.services.manuscript_index import scan_manuscript
from storygraph.services.narrative_index import concept_ids
from storygraph.services.project_language import resolve_project_output_language
from storygraph.services.project_style import resolve_project_style
from storygraph.services.reference_parser import (
    actor_moments,
    moment_signals,
    parse_references,
    reaction_signals,
)
from storygraph.services.reference_relationships import find_relation_leads
from storygraph.services.text_span import utf16_span

MAX_TARGET = 24000
STYLE_WINDOW = 680
ACTOR_EXAMPLES = 5


class ReferenceWritingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    host: Literal["configured", "codex_trial"] = "configured"
    instruction: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    style_scene_ids: list[str] = Field(default_factory=list, max_length=40)
    character_ids: list[str] = Field(default_factory=list, max_length=4)
    expected_current_draft_id: str | None = Field(..., max_length=500)
    source_document_id: str | None = Field(default=None, min_length=1, max_length=200)
    mode: Literal["create", "rewrite"]
    separate_actors: bool = True

    @model_validator(mode="after")
    def ids(self):
        for group in (self.style_scene_ids, self.character_ids):
            if len(group) != len(set(group)) or any(not v.strip() or len(v) > 500 for v in group):
                raise ValueError("Duplicate or malformed reference")
        if self.source_document_id and self.mode != "rewrite":
            raise ValueError("Source requires rewrite")
        return self


class ReferenceGenerate(ReferenceWritingInput):
    resume_run_id: str | None = Field(default=None, min_length=1, max_length=200)
    authorize_retry: bool = False
    expected_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirm: bool


def _pin(draft):
    return {
        "draft_id": draft.id,
        "version": draft.version,
        "scene_id": draft.scene_id,
        "text_sha256": content_hash(draft.text),
    }


def relationship_evidence(text, snapshot, lookup, language):
    """Compare only a target's predecessors, rechecking pins and both spans."""
    if not snapshot.get("before_scene_id") or snapshot["status"]["state"] != "ready":
        raise ContractError("reference_index_not_ready")
    evidence = []
    seen = set()
    for lead in find_relation_leads(text, snapshot["relations"]):
        source, target = lead["source"], lead["target"]
        key = (source["draft_id"], source["start"], target["term"])
        if key in seen:
            continue
        seen.add(key)
        draft = lookup(source["scene_id"])
        if (
            not draft
            or draft.discarded
            or draft.project_id != snapshot["project_id"]
            or (
                draft.content_language != language
                or any(source[k] != v for k, v in _pin(draft).items())
            )
        ):
            raise ContractError("reference_evidence_stale")
        utf16_span(draft.text, source["start"], source["end"], source["quote"])
        utf16_span(text, target["start"], target["end"], target["quote"])
        evidence.append(
            {
                **_pin(draft),
                "title": source["chapter_title"],
                "start": source["start"],
                "end": source["end"],
                "quote": source["quote"],
                "purpose": "relationship",
                "confidence": "possible",
                "source_term": source["term"],
                "possible_subject": source["anchor"],
                "possible_counterpart": source.get("counterpart", ""),
                "target": target,
                "reason": lead["reason"]
                if language == "zh-CN"
                else (
                    "Possible relationship mismatch. Check identity, form of address and context."
                ),
            }
        )
        if len(evidence) == 4:
            break
    return evidence


def _excerpt(draft, title, start, end):
    return {
        **_pin(draft),
        "title": title,
        "start": len(draft.text[:start].encode("utf-16-le")) // 2,
        "end": len(draft.text[:end].encode("utf-16-le")) // 2,
        "quote": draft.text[start:end],
    }


def _writing_source(source, project, scene, chapter, proposals, language):
    """Only a single chapter in the previously reviewed, unchanged full-book mapping."""
    if source.project_id != project or source.language != language:
        raise ContractError("reference_source_scope")
    index = scan_manuscript(source)
    proposal_id = "proposal_book_" + index.fingerprint[:32]
    proposal = proposals.get(proposal_id)
    number = chapter["chapter_index"]
    if (
        proposal.project_id != project
        or proposal.status != "accepted"
        or proposal.review_decision.status != "accepted"
        or proposal.content_language != language
        or proposal.artifact_type != "project_structure_draft"
        or proposal.body_format != "structured_json"
        or len(proposal.source_refs) != 1
        or proposal.source_refs[0].kind != "source_document"
        or proposal.source_refs[0].ref != source.id
        or proposal.source_refs[0].source_span != {"manuscript_index": index.fingerprint}
        or not 1 <= number <= len(index.chapters)
        or proposal.body != json.dumps(index.outline(source), ensure_ascii=False, indent=2)
    ):
        raise ContractError("reference_intake_changed")
    refs = {r.ref for r in proposal.derived_refs if r.kind == "graph_node"}
    item = index.chapters[number - 1]
    scene_title = index.outline(source)["chapters"][number - 1]["scenes"][0]["title"]
    if (
        chapter["id"] != slug_id("chapter", f"{project}_{number}_{item.title}")
        or scene["id"] != slug_id("scene", f"{project}_{number}_1_{scene_title}")
        or scene["title"] != scene_title
        or chapter["title"] != item.title
        or scene["scene_index"] != 1
        or item.empty
        or any(
            n["id"] not in refs
            or n["properties"].get("source_structure_proposal_id") != proposal_id
            for n in (scene, chapter)
        )
    ):
        raise ContractError("reference_intake_target")
    text = source.extracted_text.encode("utf-16-le")[item.start * 2 : item.end * 2].decode(
        "utf-16-le"
    )
    return {
        "kind": "source_document",
        "text": text,
        "title": item.title,
        "source_document_id": source.id,
        "checksum_sha256": source.checksum_sha256,
        "updated_at": source.updated_at,
        "text_sha256": index.source_hash,
        "start": item.start,
        "end": item.end,
        "excerpt_sha256": content_hash(text),
        "proposal_id": proposal_id,
        "proposal_version": proposal.version,
    }


_SINGLE_SPEECH = re.compile(r'“[^“”]+”|「[^「」]+」|『[^『』]+』|"[^"]+"|‘[^‘’]+’')


def passage_rhythm(texts):
    """Descriptive paragraph cues, with neither a quota nor a quality score."""
    sizes = []
    single = mixed = 0
    for text in texts:
        for line in text.splitlines():
            para = line.strip()
            if not para or not para.strip("—-*~ 　"):
                continue
            sizes.append(len(para))
            if _SINGLE_SPEECH.fullmatch(para):
                single += 1
            elif _SINGLE_SPEECH.search(para):
                mixed += 1
    n = len(sizes)
    if not n:
        return None
    return {
        "paragraphs": n,
        "median_paragraph_characters": median(sizes),
        "single_quoted_line_pct": round(100 * single / n, 1),
        "quotes_with_other_text_pct": round(100 * mixed / n, 1),
        "at_most_fifteen_characters_pct": round(100 * sum(i <= 15 for i in sizes) / n, 1),
    }


def _style_window(draft, title):
    """Use an intact contiguous passage containing interior narration and spoken turns."""
    parts = list(re.finditer(r"[^\r\n]+", draft.text))
    if not parts:
        raise ContractError("reference_style_empty")
    ranked = []
    for pos in range(len(parts)):
        start = parts[pos].start()
        end = start
        for part in parts[pos : pos + 26]:
            if part.end() - start > STYLE_WINDOW:
                break
            end = part.end()
        if end == start:
            end = min(len(draft.text), start + STYLE_WINDOW)
        text = draft.text[start:end]
        mixed = sum(
            1
            for line in text.splitlines()
            if re.search(r'“|「|"', line) and re.search(r'^[^“「"]{5,}“|”[^“]{6,}', line.strip())
        )
        quoted = text.count("“") + text.count("「") + text.count('"') / 2
        score = min(mixed, 3) * 20 + min(quoted, 4) * 5 + len(text) / 20
        ranked.append((score, -start, end))
    _, neg_start, end = max(ranked)
    return _excerpt(draft, title, -neg_start, end)


def _scattered(values, limit):
    if len(values) <= limit:
        return values
    return [values[round(i * (len(values) - 1) / (limit - 1))] for i in range(limit)]


def _cast(snapshot, focus, selection, present, instruction):
    roster = {c["id"]: c for c in snapshot["characters"]}
    if selection:
        if not all(i in roster for i in selection):
            raise ContractError("reference_actor_scope")
        return [roster[i] for i in selection]
    counts = Counter(
        u["character_id"] for u in snapshot["usages"] if u["kind"] == "speech" and u["character_id"]
    )
    ranked = []
    for c in roster.values():
        if (
            not c.get("trusted_candidate", True)
            or not counts[c["id"]]
            and c["origin"] == "manuscript"
        ):
            continue
        surfaces = [c["name"], *c["aliases"]]
        mentions = sum(
            len(re.findall(re.escape(s) + r"(?!(?:女王|国王|公主)?号|舰)", focus, re.I))
            for s in surfaces
            if len(s.strip()) >= 2
        )
        if not mentions and c["id"] not in present:
            continue
        weight = 10 if c["id"] in present else 0
        # Prefer a named performer over a title inferred only in a quoted line.
        weight += 2 * math.log2(1 + mentions) + min(4, counts[c["id"]] / 5)
        if any(s and s.casefold() in instruction.casefold() for s in surfaces):
            weight += 12
        weight += 3 if c["origin"] in ("graph", "author") else 0
        ranked.append((weight, c))
    ranked.sort(key=lambda pair: (-pair[0], -len(pair[1]["name"]), pair[1]["name"]))
    result = []
    for _, c in ranked:
        if any(c["name"] in chosen["name"] or chosen["name"] in c["name"] for chosen in result):
            continue
        result.append(c)
        if len(result) == 4:
            break
    return result


def _examples(character, usages, cast, signals, order, lookup):
    rows = []
    for u in usages:
        if u.get("character_id") != character["id"] or u["kind"] not in ("speech", "action"):
            continue
        if u["confidence"] == "ambiguous" or not u["quote"].strip():
            continue
        if u["kind"] == "speech" and len(u["quote"]) < 5:
            continue
        if u["kind"] == "action" and (len(u["quote"]) < 8 or u["quote"].endswith((":", "："))):
            continue
        score = 4 if u["confidence"] == "explicit" else 2
        score += 4 if u.get("addressee_id") in cast else 0
        score += 3 if u["kind"] == "speech" else 0
        if u["kind"] == "speech":
            score += 3 if re.search(r"[！!？?…~～]|[,，]我|我[也还才]", u["quote"]) else 0
            score += 2 if len(u["quote"]) >= 14 else 0
            score += (
                4
                if re.search(
                    r"你|您|咱|我们|本[人姑娘少小王]|[先小]生|阁下|\byou\b", u["quote"], re.I
                )
                else 0
            )
            score += 2 if re.search(r"[！!……~～]", u["quote"]) else 0
        elif len(u["quote"]) < 9:
            score -= 4
        situation = set(u.get("signals", [])) | set(
            moment_signals(u.get("context_quote", u["quote"]))
        )
        score += min(12, len((signals & situation) - {"question"}) * 5)
        score += min(2, len(u["quote"]) / 16)
        score += 1.5 * order.get(u["scene_id"], 0) / max(len(order), 1)
        rows.append((score, u))
    rows.sort(key=lambda pair: (-pair[0], pair[1]["scene_id"], pair[1]["start"]))
    # One recent interaction, an action and high-scoring dialogue. Remainder
    # can come from the same scene. No untagged adjacent prose in a role call.
    action = next((r for r in rows if r[1]["kind"] == "action" and len(r[1]["quote"]) >= 9), None)
    recent = max(
        (r for r in rows if r[1]["kind"] == "speech" and len(r[1]["quote"]) >= 8),
        key=lambda r: (order.get(r[1]["scene_id"], 0), r[0]),
        default=None,
    )
    result = []
    seen = set()
    for pair in [*rows[:2], action, recent, *rows]:
        if pair is None:
            continue
        u = pair[1]
        if u["quote"] in seen:
            continue
        draft = lookup(u["scene_id"])
        if draft is None or any(_pin(draft)[k] != u[k] for k in _pin(draft)):
            raise ContractError("reference_actor_stale")
        utf16_span(draft.text, u["start"], u["end"], u["quote"])
        seen.add(u["quote"])
        result.append(
            {
                "title": u["chapter_title"],
                **{
                    k: u[k]
                    for k in (
                        "id",
                        "kind",
                        "scene_id",
                        "draft_id",
                        "version",
                        "text_sha256",
                        "start",
                        "end",
                        "quote",
                        "confidence",
                        "signals",
                    )
                },
            }
        )
        if len(result) == ACTOR_EXAMPLES:
            break
    return result


def _interaction_windows(actors, usages, lookup, prior, signals):
    """Give the editor an actual exchange, independently of speaker attribution.

    An action following dialogue, a silence or an interrupted reply can be more
    informative than an isolated catchphrase. This data never goes to actors.
    """
    grouped = {}
    for u in usages:
        if u["kind"] == "mention" and u.get("character_id"):
            grouped.setdefault(u["character_id"], []).append(u)
    documents = {}
    windows = []
    used = set()
    for actor in actors:
        candidates = []
        for u in grouped.get(actor["character_id"], []):
            sid = u["scene_id"]
            if sid not in documents:
                draft = lookup(sid)
                documents[sid] = draft.text.encode("utf-16-le")
            raw = documents[sid]
            # UTF-16 half-open offsets from the index; split only on newlines.
            a = max(0, u["start"] - 100) * 2
            b = (u["end"] + 260) * 2
            left = raw[a : u["start"] * 2].decode("utf-16-le", "ignore")
            right = raw[u["end"] * 2 : b].decode("utf-16-le", "ignore")
            head = left.split("\n", 1)[-1]
            tail = right.rsplit("\n", 1)[0]
            quote = head + u["quote"] + tail
            if not re.search(r'[“「"]', quote):
                continue
            context_signals = set(reaction_signals(quote))
            topics = signals.intersection(context_signals | concept_ids(quote))
            # Favor a reaction in a comparable situation with another cast member.
            peers = sum(a["name"] in quote for a in actors if a is not actor)
            dialogue = min(4, len(re.findall(r'[“「"]', quote)))
            relational = bool(
                re.search(
                    r"担心|关心|为什么|紧张|不放心|别怕|嘴硬|心里|忍不住|偷偷|舍不得|悄悄|脸红|掩饰|撒谎|难得|worr|afraid|hesitat",
                    quote,
                    re.I,
                )
            )
            score = (
                len(topics) * 3
                + peers * 2
                + dialogue
                + relational * 3
                + min(3, len(context_signals))
            )
            start = u["start"] - len(head.encode("utf-16-le")) // 2
            candidates.append((score, sid, start, quote))
        for _, sid, start, quote in sorted(candidates, key=lambda row: -row[0]):
            if sid in used:
                continue
            draft = lookup(sid)
            end = start + len(quote.encode("utf-16-le")) // 2
            utf16_span(draft.text, start, end, quote)
            windows.append(
                {
                    **_pin(draft),
                    "title": prior[sid],
                    "start": start,
                    "end": end,
                    "quote": quote,
                    "purpose": "interaction",
                    "focus": actor["name"],
                }
            )
            used.add(sid)
            break
    return windows


def _context_clip(pack):
    view = pack.model_dump(
        mode="json",
        exclude={"writer_visibility", "provenance", "budget", "retrieved_style_samples"},
    )
    # Explicit reference scenes are the sole additional prose used as style samples.
    return view


@dataclass
class Prepared:
    project: str
    scene: str
    language: str
    target: dict
    previous: dict | None
    styles: list
    style_rhythm: dict | None
    rhythm_sources: list
    actors: list
    references: list
    context: dict
    revision: str
    baseline: dict | None
    warnings: list[str]
    hooks: list

    def proposal_refs(self, fingerprint, run_id):
        if self.target["kind"] == "draft":
            result = [
                ProposalRef(
                    kind="draft",
                    ref=self.target["draft_id"],
                    source_span={k: self.target[k] for k in ("version", "text_sha256")},
                )
            ]
        else:
            result = [
                ProposalRef(
                    kind="scene_draft_baseline",
                    ref=self.scene,
                    source_span={
                        "empty": True,
                        "draft_id": self.baseline["draft_id"] if self.baseline else None,
                    },
                )
            ]
            if self.target["kind"] == "source_document":
                result.append(
                    ProposalRef(
                        kind="source_document",
                        ref=self.target["source_document_id"],
                        source_span={
                            k: v
                            for k, v in self.target.items()
                            if k not in ("text", "title", "kind")
                        },
                    )
                )
        result.append(
            ProposalRef(
                kind="reference_writing",
                ref=run_id,
                source_span={"fingerprint": fingerprint, "reference_revision": self.revision},
            )
        )
        for source in self.rhythm_sources:
            result.append(
                ProposalRef(
                    kind="style_statistics",
                    ref=source["draft_id"],
                    source_span={k: source[k] for k in ("scene_id", "version", "text_sha256")},
                )
            )
        for kind, rows in (
            ("style_excerpt", self.styles),
            ("preceding_evidence", self.references),
            ("character_usage", [e for actor in self.actors for e in actor["examples"]]),
            ("previous_scene_excerpt", [self.previous] if self.previous else []),
        ):
            for row in rows:
                meta = {k: row[k] for k in ("scene_id", "version", "text_sha256", "start", "end")}
                meta["quote_sha256"] = content_hash(row["quote"])
                if kind == "character_usage":
                    meta.update(usage_id=row["id"], confidence=row["confidence"])
                result.append(ProposalRef(kind=kind, ref=row["draft_id"], source_span=meta))
        return result


def prepare(
    *,
    graph,
    drafts,
    sources,
    proposals,
    query_service,
    memory,
    references,
    context_builder,
    project_id,
    scene_id,
    request,
    guarded,
):
    if guarded(project_id, scene_id):
        raise ContractError("reference_protected_writer")
    snapshot = references.snapshot(project_id, scene_id)
    if snapshot["status"]["state"] != "ready":
        raise ContractError("reference_index_not_ready")
    language = resolve_project_output_language(graph, project_id)
    outline = query_service.project_outline(project_id=project_id)
    pairs = [(c, s) for c in outline["chapters"] for s in c["scenes"]]
    order = {s["id"]: i for i, (_, s) in enumerate(pairs)}
    if scene_id not in order:
        raise ContractError("reference_scene_scope")
    position = order[scene_id]
    chapter, scene = pairs[position]
    prior = {s["id"]: c["title"] for c, s in pairs[:position]}
    draft_cache = {}
    language_excluded = set()

    def lookup(sid):
        if sid not in prior and sid != scene_id:
            raise ContractError("reference_scene_scope")
        if sid not in draft_cache:
            d = drafts.latest_for_scene(project_id, sid)
            if d and (d.project_id != project_id or d.scene_id != sid or d.discarded):
                raise ContractError("reference_draft_scope")
            if d and (d.content_language != language or d.language_inferred):
                if sid == scene_id:
                    raise ContractError("reference_draft_scope")
                language_excluded.add(sid)
                d = None
            draft_cache[sid] = d
        return draft_cache[sid]

    current = lookup(scene_id)
    if (current.id if current else None) != request.expected_current_draft_id:
        raise ContractError("reference_draft_stale")
    if request.source_document_id:
        if current and current.text.strip():
            raise ContractError("reference_existing_draft")
        document = sources.get(project_id=project_id, source_id=request.source_document_id)
        target = _writing_source(document, project_id, scene, chapter, proposals, language)
    elif request.mode == "rewrite":
        if current is None or not current.text.strip():
            raise ContractError("reference_missing_base")
        target = {"kind": "draft", **_pin(current), "title": chapter["title"], "text": current.text}
    else:
        if current and current.text.strip():
            raise ContractError("reference_existing_draft")
        target = {"kind": "empty", "title": chapter["title"], "text": ""}
    if len(target["text"]) > MAX_TARGET:
        raise ContractError("reference_target_too_large")
    if any(sid not in prior for sid in request.style_scene_ids):
        raise ContractError("reference_style_scope")
    style_ids = sorted(request.style_scene_ids, key=lambda sid: order[sid])
    for sid in style_ids:
        d = lookup(sid)
        if not d or not d.text.strip():
            raise ContractError("reference_missing_style")
    styles = [_style_window(lookup(sid), prior[sid]) for sid in _scattered(style_ids, 6)]
    previous_id = scene["properties"].get("previous_scene_id")
    if previous_id and previous_id not in prior:
        raise ContractError("reference_previous_scope")
    previous = lookup(previous_id) if previous_id else None
    excerpt = (
        _excerpt(
            previous, prior[previous_id], max(0, len(previous.text) - 1500), len(previous.text)
        )
        if previous and previous.text.strip()
        else None
    )
    pack = context_builder.build(project_id=project_id, scene_id=scene_id)
    if pack.writer_visibility_required or pack.writer_visibility:
        raise ContractError("reference_protected_writer")
    # A manuscript rewrite already has an exact language-checked text target.
    # Imported outlines may not yet have bound POV and location nodes. Leave
    # those two gaps visible. Never waive them for writing a new blank scene.
    if any(
        gap.severity == "critical"
        and not (
            request.mode == "rewrite"
            and target["text"].strip()
            and gap.kind == "missing_scene_field"
            and gap.ref in {"pov_character_id", "location_id"}
        )
        for gap in pack.missing_context
    ):
        raise ContractError("reference_critical_context")
    present = {r for r in pack.required_characters if isinstance(r, str)}
    present.add(pack.pov_character_id)
    focus = "\n".join(
        [
            request.instruction,
            scene["title"],
            chapter["title"],
            pack.scene_goal,
            pack.conflict,
            target["text"],
        ]
    )
    selected = _cast(snapshot, focus, request.character_ids, present, request.instruction)
    actors = []
    signals = set(reaction_signals(focus)) | concept_ids(focus)
    appearances = parse_references(target["text"], selected) if selected else []
    for c in selected:
        moments = actor_moments(target["text"], appearances, c["id"])
        local_cues = {cue for moment in moments for cue in moment["cues"]}
        examples = _examples(
            c, snapshot["usages"], {r["id"] for r in selected}, local_cues or signals, order, lookup
        )
        actors.append(
            {
                "character_id": c["id"],
                "name": c["name"],
                "moments": moments,
                "reason": ("作者指定" if request.character_ids else "本场人物与前文用例")
                if language == "zh-CN"
                else (
                    "Author selection" if request.character_ids else "Scene cast and earlier usage"
                ),
                "examples": examples,
            }
        )
    query_text = request.instruction if not target["text"] else target["text"]
    if len(query_text) > 4000:
        query_text = "\n".join(
            query_text[p : p + 450]
            for p in _scattered(list(range(0, len(query_text) - 450, 100)), 8)
        )
    recalled = memory.recall(
        project_id, scene_id, query_text[:4000], limit=8, terms=[r["name"] for r in actors]
    )
    evidence = _interaction_windows(actors, snapshot["usages"], lookup, prior, signals)
    relationships = relationship_evidence(target["text"], snapshot, lookup, language)
    evidence.extend(relationships)
    for row in recalled["evidence"]:
        d = lookup(row["id"])
        if row["id"] in language_excluded:
            continue
        if not d or _pin(d) != row["source_pin"]:
            raise ContractError("reference_evidence_stale")
        utf16_span(d.text, row["start"], row["end"], row["quote"])
        evidence.append(
            {
                "title": prior[row["id"]],
                **_pin(d),
                "start": row["start"],
                "end": row["end"],
                "quote": row["quote"],
            }
        )
    hooks = [
        {"title": h["title"], "author_intent": h["description"][:500]}
        for h in recalled["hooks"]
        if not h["source_stale"]
    ]
    if len(hooks) > 20:
        raise ContractError("reference_too_many_hooks")
    warnings = []
    if language_excluded:
        warnings.append(
            "已略过语言不同或未确认的早期正文。"
            if language == "zh-CN"
            else "Earlier text with a different or unconfirmed language was omitted."
        )
    if relationships:
        warnings.append(
            "底稿中的称呼可能与前文不符，请对照人物关系原文。"
            if language == "zh-CN"
            else "A form of address may conflict with earlier prose. Review the excerpts."
        )
    if len(styles) < len(style_ids):
        warnings.append(
            "文风范围已均匀采样，最多六段。"
            if language == "zh-CN"
            else "At most six distributed style samples."
        )
    if pack.missing_context:
        warnings.append(
            "场景资料不完整，请检查输入。" if language == "zh-CN" else "The scene has context gaps."
        )
    if any(u["confidence"] == "inferred" for a in actors for u in a["examples"]):
        warnings.append(
            "存在推测归属的用例，请核对说话人。"
            if language == "zh-CN"
            else "Some attributions are inferred."
        )
    return Prepared(
        project_id,
        scene_id,
        language,
        target,
        excerpt,
        styles,
        passage_rhythm(lookup(sid).text for sid in style_ids),
        [_pin(lookup(sid)) for sid in style_ids],
        actors,
        evidence,
        {"scene": _context_clip(pack), "style": resolve_project_style(graph, project_id)},
        snapshot["revision"],
        _pin(current) if current else None,
        warnings,
        hooks,
    )
