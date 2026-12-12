"""Local author memory orchestration. Retrieval never confers canon or Writer permission."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import deque
from threading import RLock

from storygraph.core.errors import ContractError
from storygraph.core.ids import new_id
from storygraph.core.time import utc_now
from storygraph.services.graph_query import GraphQueryService
from storygraph.services.narrative_index import concept_ids
from storygraph.services.text_span import utf16_span


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bounded_strings(value, maximum=30):
    if value is not None and (
        not isinstance(value, list)
        or len(value) > maximum
        or any(not isinstance(item, str) or not item.strip() or len(item) > 200 for item in value)
    ):
        raise ContractError("narrative_memory_selection_bounds")


class NarrativeMemoryService:
    def __init__(self, graph, drafts, path=":memory:", index=None, sources=None):
        from storygraph.services.narrative_index import NarrativeIndex

        self.graph, self.drafts = graph, drafts
        self.sources = sources
        self.index = index or NarrativeIndex(path)
        self.lock = RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS narrative_memory_records (id TEXT PRIMARY KEY, kind TEXT NOT NULL, project_id TEXT NOT NULL, payload TEXT NOT NULL)"
        )
        self.db.commit()

    def _query(self, project_id):
        query = GraphQueryService(self.graph)
        query.get_node(project_id=project_id, node_id=project_id)
        return query

    def _rows(self, kind):
        return [
            json.loads(row[0])
            for row in self.db.execute(
                "SELECT payload FROM narrative_memory_records WHERE kind=? ORDER BY id", (kind,)
            )
        ]

    def _put(self, kind, project_id, row):
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO narrative_memory_records VALUES (?,?,?,?)",
                (row["id"], kind, project_id, json.dumps(row, ensure_ascii=False)),
            )
        return row

    def overview(self, project_id):
        self._query(project_id)
        grants = self._rows("grant")
        return {
            "project_id": project_id,
            "hooks": [r for r in self._rows("hook") if r["project_id"] == project_id],
            "grants": [r for r in grants if r["source_project_id"] == project_id],
            "incoming_grants": [
                r for r in grants if r["target_project_id"] == project_id and not r["revoked"]
            ],
        }

    def _scenes(self, project_id):
        outline = self._query(project_id).project_outline(project_id=project_id)
        return [
            {
                **scene,
                "chapter_id": chapter["id"],
                "title": (chapter.get("title") or chapter["id"])
                + " / "
                + (scene.get("title") or scene["id"]),
            }
            for chapter in outline["chapters"]
            for scene in chapter["scenes"]
        ]

    def _visible(self, project_id, scene_id):
        self._query(project_id).scene_node(project_id=project_id, scene_id=scene_id)
        scenes = self._scenes(project_id)
        ids = [s["id"] for s in scenes]
        if scene_id not in ids:
            raise ContractError("narrative_memory_scene_has_no_narrative_order")
        # Reader presentation order is distinct from world-time/character knowledge.
        return scenes[: ids.index(scene_id)]

    def _draft(self, project_id, scene_id):
        self._query(project_id).scene_node(project_id=project_id, scene_id=scene_id)
        draft = self.drafts.latest_for_scene(project_id, scene_id)
        if draft and (
            draft.project_id != project_id or draft.scene_id != scene_id or draft.discarded
        ):
            raise ContractError("narrative_memory_draft_scope")
        return draft

    @staticmethod
    def _pin(draft):
        return {
            "scene_id": draft.scene_id,
            "draft_id": draft.id,
            "version": draft.version,
            "text_sha256": digest(draft.text),
        }

    def _source(self, project_id, source_id):
        if self.sources is None:
            raise ContractError("narrative_memory_source_store_unavailable")
        source = self.sources.get(project_id=project_id, source_id=source_id)
        project = self._query(project_id).get_node(project_id=project_id, node_id=project_id)
        if (
            source.project_id != project_id
            or source.extraction_status != "ready"
            or not source.extracted_text
        ):
            raise ContractError("narrative_memory_source_unavailable")
        if source.language not in {"zh-CN", "en-US"} or source.language != project.properties.get(
            "language"
        ):
            raise ContractError("narrative_memory_source_language_mismatch")
        return source

    @staticmethod
    def _source_pin(source):
        return {
            "kind": "source_document",
            "source_document_id": source.id,
            "updated_at": source.updated_at,
            "checksum_sha256": source.checksum_sha256,
            "text_sha256": digest(source.extracted_text),
        }

    def _source_search(self, project_id, ids, query, terms, limit, grant_id=None):
        rows = []
        # Each explicit document gets an isolated namespace. Unselected documents
        # are never read, indexed or searched by this flow.
        for source_id in dict.fromkeys(ids):
            source = self._source(project_id, source_id)
            pin = self._source_pin(source)
            namespace = "source_document:" + project_id + ":" + source_id
            self.index.sync(
                namespace,
                [
                    {
                        "id": source_id,
                        "title": source.title,
                        "draft_id": pin["text_sha256"],
                        "version": 1,
                        "text": source.extracted_text,
                    }
                ],
            )
            for hit in self.index.search(
                namespace, query, allowed_ids=[source_id], terms=terms or [], limit=limit
            ):
                rows.append(
                    {k: v for k, v in hit.items() if k not in {"draft_id", "version"}}
                    | {
                        "id": source_id,
                        "source_document_id": source_id,
                        "project_id": project_id,
                        "kind": "source_document",
                        "source_pin": pin,
                        **({"grant_id": grant_id} if grant_id else {}),
                    }
                )
        return rows

    def _documents(self, project_id, scenes):
        docs = []
        for scene in scenes:
            draft = self._draft(project_id, scene["id"])
            if draft and draft.text.strip():
                docs.append(
                    {
                        "id": scene["id"],
                        "title": scene.get("title") or scene["id"],
                        "draft_id": draft.id,
                        "version": draft.version,
                        "text": draft.text,
                    }
                )
        return docs

    def save_hook(self, project_id, data, *, _persist=True):
        query = self._query(project_id)
        if data.get("scene_id"):
            query.scene_node(project_id=project_id, scene_id=data["scene_id"])
        for ref in data.get("entity_ids", []):
            query.get_node(project_id=project_id, node_id=ref)
        # Explicit source references must resolve even though the hook remains a hypothesis.
        for ref in data.get("evidence_refs", []):
            draft = self._draft(project_id, ref["scene_id"])
            if not draft or self._pin(draft) != ref:
                raise ContractError("narrative_memory_hook_source_stale")
        row = {
            **data,
            "version": 1,
            "id": new_id("hook"),
            "project_id": project_id,
            "kind": "author_hook",
            "canon": False,
            "created_at": utc_now(),
        }
        return self._put("hook", project_id, row) if _persist else row

    def update_hook(self, project_id, hook_id, expected_version, data):
        with self.lock:
            current = next(
                (h for h in self.overview(project_id)["hooks"] if h["id"] == hook_id), None
            )
            if not current or current["version"] != expected_version:
                raise ContractError("narrative_memory_hook_version_conflict")
            # Validate a complete replacement through the same scope and evidence checks.
            replacement = self.save_hook(project_id, data, _persist=False)
            row = {
                **replacement,
                "id": hook_id,
                "version": expected_version + 1,
                "created_at": current["created_at"],
                "updated_at": utc_now(),
            }
            with self.db:
                changed = self.db.execute(
                    "UPDATE narrative_memory_records SET payload=? WHERE id=? AND project_id=? AND kind=? AND payload=?",
                    (
                        json.dumps(row, ensure_ascii=False),
                        hook_id,
                        project_id,
                        "hook",
                        json.dumps(current, ensure_ascii=False),
                    ),
                )
                if not changed.rowcount:
                    raise ContractError("narrative_memory_hook_version_conflict")
            return row

    def delete_hook(self, project_id, hook_id):
        self._query(project_id)
        with self.lock, self.db:
            result = self.db.execute(
                "DELETE FROM narrative_memory_records WHERE id=? AND project_id=? AND kind=?",
                (hook_id, project_id, "hook"),
            )
            if not result.rowcount:
                raise ContractError("narrative_memory_hook_not_found")
        return {"deleted": True}

    def grant(self, project_id, data):
        bounded_strings(data.get("scene_ids"))
        bounded_strings(data.get("source_document_ids"))
        source = self._query(project_id).get_node(project_id=project_id, node_id=project_id)
        target = self._query(data["target_project_id"]).get_node(
            project_id=data["target_project_id"], node_id=data["target_project_id"]
        )
        if source.properties.get("language") not in {"zh-CN", "en-US"} or source.properties.get(
            "language"
        ) != target.properties.get("language"):
            raise ContractError("narrative_memory_shared_language_mismatch")
        if data.get("confirm") is not True or project_id == data["target_project_id"]:
            raise ContractError("narrative_memory_explicit_sharing_required")
        pins = []
        for scene_id in dict.fromkeys(data.get("scene_ids", [])):
            draft = self._draft(project_id, scene_id)
            if not draft:
                raise ContractError("narrative_memory_shared_draft_missing")
            if draft.content_language != source.properties["language"] or draft.language_inferred:
                raise ContractError("narrative_memory_shared_draft_language")
            pins.append(self._pin(draft))
        source_pins = [
            self._source_pin(self._source(project_id, ref))
            for ref in dict.fromkeys(data.get("source_document_ids", []))
        ]
        if not pins and not source_pins:
            raise ContractError("narrative_memory_empty_grant")
        return self._put(
            "grant",
            project_id,
            {
                "id": new_id("grant"),
                "version": 1,
                "language": source.properties["language"],
                "source_project_id": project_id,
                "target_project_id": data["target_project_id"],
                "scene_ids": [p["scene_id"] for p in pins],
                "pins": pins,
                "source_document_ids": [p["source_document_id"] for p in source_pins],
                "source_pins": source_pins,
                "rationale": data["rationale"],
                "created_at": utc_now(),
                "revoked": False,
            },
        )

    def revoke(self, project_id, grant_id):
        self._query(project_id)
        row = next(
            (
                r
                for r in self._rows("grant")
                if r["id"] == grant_id and r["source_project_id"] == project_id
            ),
            None,
        )
        if not row:
            raise ContractError("narrative_memory_grant_not_found")
        return self._put(
            "grant",
            project_id,
            {**row, "version": row["version"] + 1, "revoked": True, "revoked_at": utc_now()},
        )

    def _grant_documents(self, project_id, ids):
        selected = set(ids or [])
        grants = {r["id"]: r for r in self._rows("grant")}
        result = []
        for ref in sorted(selected):
            row = grants.get(ref)
            if not row or row["revoked"] or row["target_project_id"] != project_id:
                raise ContractError("narrative_memory_grant_denied")
            for scope in (project_id, row["source_project_id"]):
                node = self._query(scope).get_node(project_id=scope, node_id=scope)
                if node.properties.get("language") != row["language"]:
                    raise ContractError("narrative_memory_shared_language_stale")
            for pin in row["pins"]:
                draft = self._draft(row["source_project_id"], pin["scene_id"])
                if not draft or self._pin(draft) != pin:
                    raise ContractError("narrative_memory_grant_stale")
                if draft.content_language != row["language"] or draft.language_inferred:
                    raise ContractError("narrative_memory_shared_draft_language")
            for pin in row.get("source_pins", []):
                current = self._source(row["source_project_id"], pin["source_document_id"])
                if self._source_pin(current) != pin:
                    raise ContractError("narrative_memory_grant_source_stale")
            result.append(row)
        return result

    def recall(
        self,
        project_id,
        scene_id,
        query,
        limit=12,
        terms=None,
        shared_grant_ids=None,
        source_document_ids=None,
        saved_draft=None,
        other_limit=0,
    ):
        bounded_strings(terms)
        bounded_strings(source_document_ids)
        bounded_strings(shared_grant_ids, 20)
        if (
            type(limit) is not int
            or not 1 <= limit <= 30
            or type(other_limit) is not int
            or not 0 <= other_limit <= 3
            or not isinstance(query, str)
            or len(query) > 4000
        ):
            raise ContractError("narrative_memory_query_bounds")
        with self.lock:
            scenes = self._visible(project_id, scene_id)
            if saved_draft:
                current = self._draft(project_id, scene_id)
                if not current or self._pin(current) != saved_draft or query.strip():
                    raise ContractError("narrative_memory_target_changed")
                query = current.text
            pins, actions = self._graph_context(project_id, scene_id)
            # Use names of explicitly referenced participants as local search hints.
            # Never copy a hidden payoff, character dossier or raw authority into a prompt.
            names = []
            for node in pins:
                if node["type"] in {"Character", "Location", "Item", "Organization"}:
                    value = node["properties"].get("name")
                    if isinstance(value, str) and value.strip():
                        names.append(value[:100])
            search_terms = list(terms or []) + names[:16]
            docs = self._documents(project_id, self._scenes(project_id))
            self.index.sync(project_id, docs)
            evidence = self.index.search(
                project_id,
                query,
                allowed_ids=[s["id"] for s in scenes],
                terms=search_terms,
                limit=min(50, limit + 24) if other_limit else limit,
            )
            evidence = [self._decorate(project_id, r) for r in evidence]
            evidence.extend(
                self._source_search(project_id, source_document_ids or [], query, terms, limit)
            )
            for grant in self._grant_documents(project_id, shared_grant_ids):
                source = grant["source_project_id"]
                # Isolated grant namespace prevents partial shared indexing from replacing own index.
                namespace = source + ":grant:" + grant["id"]
                docs = self._documents(source, [{"id": s} for s in grant["scene_ids"]])
                self.index.sync(namespace, docs)
                rows = self.index.search(
                    namespace, query, allowed_ids=grant["scene_ids"], terms=terms or [], limit=limit
                )
                evidence.extend(self._decorate(source, r, grant["id"]) for r in rows)
                evidence.extend(
                    self._source_search(
                        source,
                        grant.get("source_document_ids", []),
                        query,
                        terms,
                        limit,
                        grant["id"],
                    )
                )
            evidence.sort(key=lambda r: (-r.get("score", 0), r["project_id"], r["id"], r["start"]))
            primary = evidence[:limit]
            others = []
            if other_limit and primary:
                # An optional, separate local shelf. Never evict a stronger match
                # to enforce chapter diversity, or fill it with very weak matches.
                chapters = {s["id"]: s["chapter_id"] for s in scenes}
                represented = {
                    chapters.get(row["id"]) for row in primary if row["kind"] == "draft_evidence"
                }
                for row in evidence[limit:]:
                    if row["score"] < primary[-1]["score"] * 0.8:
                        break
                    chapter = chapters.get(row["id"])
                    if row["kind"] != "draft_evidence" or not chapter or chapter in represented:
                        continue
                    represented.add(chapter)
                    others.append(row)
                    if len(others) == other_limit:
                        break
            evidence = primary
            self.validate_evidence(
                project_id, scene_id, evidence, shared_grant_ids, source_document_ids
            )
            if others:
                self.validate_evidence(project_id, scene_id, others)
            mandatory_hooks, suggestions = [], []
            needle = (query + " " + " ".join(search_terms)).casefold()
            intent = concept_ids(needle)
            target_props = self._query(project_id).scene_node(
                project_id=project_id, scene_id=scene_id
            )["properties"]
            target_refs = set(GraphQueryService._scene_references(target_props))
            for hook in self.overview(project_id)["hooks"]:
                if hook.get("status") != "open":
                    continue
                reasons = []
                if hook.get("scene_id") == scene_id:
                    reasons.append("target_scene_obligation")
                if set(hook.get("entity_ids", [])) & target_refs:
                    reasons.append("target_entity")
                if any(
                    term.strip() and term.casefold() in needle
                    for term in hook.get("trigger_terms", [])
                ):
                    reasons.append("explicit_trigger")
                elif intent & concept_ids(" ".join(hook.get("trigger_terms", []))):
                    reasons.append("related_intent")
                if reasons:
                    refs = hook.get("evidence_refs", [])
                    prior = {s["id"] for s in scenes}
                    if any(p["scene_id"] not in prior | {scene_id} for p in refs):
                        continue
                    stale = any(
                        not (d := self._draft(project_id, p["scene_id"])) or self._pin(d) != p
                        for p in refs
                    )
                    group = mandatory_hooks if "target_scene_obligation" in reasons else suggestions
                    group.append({**hook, "activation_reasons": reasons, "source_stale": stale})
            suggestions.sort(
                key=lambda h: (
                    h["source_stale"],
                    "explicit_trigger" not in h["activation_reasons"],
                    h["id"],
                )
            )
            if saved_draft:
                current = self._draft(project_id, scene_id)
                if not current or self._pin(current) != saved_draft:
                    raise ContractError("narrative_memory_target_changed")
            return {
                "project_id": project_id,
                "scene_id": scene_id,
                "evidence": evidence,
                "other_evidence": others,
                "hooks": mandatory_hooks + suggestions[:limit],
                "omitted_hook_count": max(0, len(suggestions) - limit),
                "checked_draft": saved_draft,
                "graph_pins": pins,
                "mandatory_actions": actions,
                "warnings": [
                    "author_memory_not_character_knowledge",
                    "planning_is_not_realized_evidence",
                ],
                "visibility": "preceding_narrative_scenes_only",
            }

    @staticmethod
    def _decorate(project_id, row, grant_id=None):
        pin = {k: row[k] for k in ("draft_id", "version", "text_sha256")}
        pin["scene_id"] = row["id"]
        return {
            **row,
            "project_id": project_id,
            "kind": "shared_reference" if grant_id else "draft_evidence",
            "source_pin": pin,
            **({"grant_id": grant_id} if grant_id else {}),
        }

    def validate_evidence(
        self, project_id, scene_id, evidence, shared_grant_ids=None, source_document_ids=None
    ):
        bounded_strings(source_document_ids)
        bounded_strings(shared_grant_ids, 20)
        if not isinstance(evidence, list) or len(evidence) > 30:
            raise ContractError("narrative_memory_evidence_bounds")
        visible = {s["id"] for s in self._visible(project_id, scene_id)}
        grants = {g["id"]: g for g in self._grant_documents(project_id, shared_grant_ids)}
        sanitized = []
        for item in evidence:
            if not isinstance(item, dict) or not all(
                k in item for k in ("project_id", "id", "start", "end", "quote", "source_pin")
            ):
                raise ContractError("narrative_memory_evidence_invalid")
            if (
                not isinstance(item["quote"], str)
                or len(item["quote"]) > 1000
                or not isinstance(item["start"], int)
                or not isinstance(item["end"], int)
                or isinstance(item["start"], bool)
                or isinstance(item["end"], bool)
                or not isinstance(item["id"], str)
                or not isinstance(item["project_id"], str)
            ):
                raise ContractError("narrative_memory_evidence_invalid")
            source = item["project_id"]
            if item.get("kind") == "source_document":
                if source == project_id:
                    if item["id"] not in (source_document_ids or []) or item.get("grant_id"):
                        raise ContractError("narrative_memory_source_not_selected")
                else:
                    grant = grants.get(item.get("grant_id"))
                    if (
                        not grant
                        or grant["source_project_id"] != source
                        or item["id"] not in grant.get("source_document_ids", [])
                    ):
                        raise ContractError("narrative_memory_cross_project_source_denied")
                document = self._source(source, item["id"])
                pin = self._source_pin(document)
                if (
                    item.get("source_document_id") != document.id
                    or item.get("source_pin") != pin
                    or item.get("text_sha256") != pin["text_sha256"]
                ):
                    raise ContractError("narrative_memory_source_stale")
                utf16_span(document.extracted_text, item["start"], item["end"], item["quote"])
                sanitized.append(
                    {
                        "id": document.id,
                        "source_document_id": document.id,
                        "project_id": source,
                        "kind": "source_document",
                        "source_pin": pin,
                        "text_sha256": pin["text_sha256"],
                        "start": item["start"],
                        "end": item["end"],
                        "quote": item["quote"],
                        **({"grant_id": item["grant_id"]} if source != project_id else {}),
                    }
                )
                continue
            if source == project_id:
                if item["id"] not in visible or item.get("grant_id"):
                    raise ContractError("narrative_memory_future_or_invalid_evidence")
            else:
                grant = grants.get(item.get("grant_id"))
                if (
                    not grant
                    or source != grant["source_project_id"]
                    or item["id"] not in grant["scene_ids"]
                ):
                    raise ContractError("narrative_memory_cross_project_denied")
            draft = self._draft(source, item["id"])
            pin = self._pin(draft) if draft else None
            if (
                not pin
                or pin != item.get("source_pin")
                or any(item.get(k) != pin[k] for k in ("draft_id", "version", "text_sha256"))
            ):
                raise ContractError("narrative_memory_evidence_stale")
            utf16_span(draft.text, item["start"], item["end"], item["quote"])
            # Provider callers receive only fresh server-grounded identity and exact
            # excerpt, never arbitrary client metadata, titles, reasons or instructions.
            sanitized.append(
                {
                    "id": item["id"],
                    "project_id": source,
                    "draft_id": draft.id,
                    "version": draft.version,
                    "text_sha256": pin["text_sha256"],
                    "source_pin": pin,
                    "start": item["start"],
                    "end": item["end"],
                    "quote": item["quote"],
                    "kind": "draft_evidence" if source == project_id else "shared_reference",
                    **({"grant_id": item["grant_id"]} if source != project_id else {}),
                }
            )
        return sanitized

    def _graph_context(self, project_id, scene_id):
        query = self._query(project_id)
        snap = query._snapshot()
        pins, actions = [], []
        scene = query.get_node(project_id=project_id, node_id=scene_id)
        refs = set(query._scene_references(scene.properties)) | {scene_id}
        for edge in snap.relationships.values():
            if edge.status != "CANON" or edge.properties.get("project_id") != project_id:
                continue
            if scene_id not in (edge.source_id, edge.target_id):
                continue
            for node_id in (edge.source_id, edge.target_id):
                query.get_node(project_id=project_id, node_id=node_id)
                refs.add(node_id)
            if edge.type in {"SEEDED_IN", "PAID_OFF_IN", "CAUSES", "CONSEQUENCE_OF", "POINTS_TO"}:
                actions.append(
                    {
                        "relationship_id": edge.id,
                        "title": edge.type,
                        "action": "Check approved setup/payoff or causal obligation against exact Draft evidence.",
                        "type": edge.type,
                        "source_id": edge.source_id,
                        "target_id": edge.target_id,
                        "kind": "planning_constraint",
                        "realized": False,
                    }
                )
        for ref in sorted(refs):
            node = query.get_node(project_id=project_id, node_id=ref)
            payload = node.model_dump(mode="json")
            pins.append(
                {
                    "id": ref,
                    "type": node.type,
                    "updated_at": node.updated_at,
                    "sha256": digest(json.dumps(payload, sort_keys=True, ensure_ascii=False)),
                    "properties": node.properties,
                    "authority": "graph_canon",
                }
            )
        return pins, actions

    def impact(self, project_id, scene_id, max_hops=4, *, include_text=True):
        if not 1 <= max_hops <= 8:
            raise ContractError("narrative_memory_impact_bounds")
        query = self._query(project_id)
        query.scene_node(project_id=project_id, scene_id=scene_id)
        snap = query._snapshot()
        nodes = {
            n.id: n
            for n in snap.nodes.values()
            if n.status == "CANON" and n.properties.get("project_id") == project_id
        }
        adjacency = {}
        # Causal and setup/payoff dependencies, never NEXT_SCENE/suffix reachability.
        for e in snap.relationships.values():
            if (
                e.status != "CANON"
                or e.properties.get("project_id") != project_id
                or e.source_id not in nodes
                or e.target_id not in nodes
            ):
                continue
            if e.type in {"CAUSES", "POINTS_TO", "PAID_OFF_IN", "OCCURRED_IN_SCENE"}:
                a, b = e.source_id, e.target_id
            elif e.type in {"CONSEQUENCE_OF", "SEEDED_IN"}:
                a, b = e.target_id, e.source_id
            else:
                continue
            adjacency.setdefault(a, []).append((b, e.id, e.type))
            if e.type == "OCCURRED_IN_SCENE" and e.target_id == scene_id:
                # Origin Scene -> its Event is the inverse incidence traversal;
                # causal propagation then keeps the exact forward edge direction.
                adjacency.setdefault(scene_id, []).append(
                    (e.source_id, e.id, "OCCURRED_IN_SCENE:inverse")
                )
        # Explicit planned callbacks are review dependencies, never graph facts.
        for hook in self.overview(project_id)["hooks"]:
            target = hook.get("scene_id")
            if (
                target in nodes
                and hook.get("status") != "abandoned"
                and any(p["scene_id"] == scene_id for p in hook.get("evidence_refs", []))
            ):
                adjacency.setdefault(scene_id, []).append((target, hook["id"], "author_hook"))
        seen, queue, hits = {scene_id}, deque([(scene_id, [])]), []
        truncated = False
        while queue:
            node, path = queue.popleft()
            if len(path) >= max_hops:
                truncated |= bool(adjacency.get(node))
                continue
            for target, edge_id, kind in sorted(adjacency.get(node, [])):
                if target in seen:
                    continue
                seen.add(target)
                trail = path + [
                    {
                        "relationship_id": edge_id,
                        "type": kind,
                        "source_id": node,
                        "target_id": target,
                    }
                ]
                queue.append((target, trail))
                if nodes[target].type == "Scene":
                    hits.append(
                        {
                            "scene_id": target,
                            "depth": len(trail),
                            "path": trail,
                            "reason": "structured_dependency_requires_recheck",
                        }
                    )
        # A bounded, separately labelled possible-reference scan. Shared motifs are
        # useful review leads, never causal proof or a request to invalidate a suffix.
        source_draft = self._draft(project_id, scene_id)
        inferred = []
        if include_text and source_draft:
            docs = self._documents(project_id, self._scenes(project_id))
            self.index.sync(project_id, docs)
            later = (
                {s["id"] for s in self._scenes(project_id)}
                - {s["id"] for s in self._visible(project_id, scene_id)}
                - {scene_id}
            )
            # A deletion can remove the very word we are looking for. Check the last
            # two active versions, keeping the originating version of every hit.
            versions = [
                v for v in self.drafts.list_versions(project_id, scene_id) if not v.discarded
            ]
            rows = []
            for origin in reversed(versions[-2:]):
                for item in self.index.related(
                    project_id, origin.text, allowed_ids=sorted(later), limit=24
                ):
                    rows.append({**item, "origin_draft_id": origin.id})
            structured_ids = {h["scene_id"] for h in hits}
            for row in sorted(rows, key=lambda item: -item["score"]):
                if row["id"] not in structured_ids:
                    structured_ids.add(row["id"])
                    inferred.append(
                        {
                            "scene_id": row["id"],
                            "title": row["title"],
                            "origin_draft_id": row["origin_draft_id"],
                            "reason": "possible_textual_reference_requires_review",
                            "matched_terms": row["matched_terms"],
                            "start": row["start"],
                            "end": row["end"],
                            "quote": row["quote"],
                            "certainty": "possible",
                            "source_pin": self._decorate(project_id, row)["source_pin"],
                        }
                    )
        return {
            "project_id": project_id,
            "scene_id": scene_id,
            "structured": hits,
            "inferred": inferred[:12],
            "omitted_candidate_count": max(0, len(inferred) - 12),
            "warnings": ["dependency_is_not_proof_of_contradiction"]
            + (["impact_depth_limit"] if truncated else []),
        }

    def close(self):
        self.index.close()
        self.db.close()
