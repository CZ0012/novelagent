"""Persistent, disposable manuscript references. Never canon or Writer authority.

Only current saved Drafts under approved project structure are indexed. Queries
revalidate revision pins and apply the target's strict earlier narrative boundary.
The background worker makes no model or network calls.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path
from threading import Event, Lock, RLock, Thread

from storygraph.core.errors import ContractError
from storygraph.core.time import utc_now
from storygraph.services.graph_query import GraphQueryService
from storygraph.services.project_language import resolve_project_output_language
from storygraph.services.reference_parser import (
    PARSER_GENERATION,
    discover_names,
    parse_references,
    trusted_candidate,
)
from storygraph.services.reference_relationships import extract_relations
from storygraph.services.text_span import utf16_span


def _hash(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class ReferenceStoreService:
    def __init__(self, graph, drafts, path=":memory:"):
        self.graph, self.drafts = graph, drafts
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()
        self._refresh_lock = Lock()
        self._queue_lock = Lock()
        self._wake, self._stop = Event(), Event()
        self._pending, self._epochs = set(), {}
        self._worker = None
        self._closed = False
        self.db = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS reference_projects (
                project TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reference_scenes (
                project TEXT NOT NULL, scene TEXT NOT NULL, fingerprint TEXT NOT NULL,
                payload TEXT NOT NULL, PRIMARY KEY(project,scene));
            CREATE TABLE IF NOT EXISTS reference_aliases (
                project TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(project,id));
            CREATE TABLE IF NOT EXISTS reference_corrections (
                project TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(project,id));
            CREATE TABLE IF NOT EXISTS reference_characters (
                project TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(project,id));
        """)
        self.db.commit()
        self._unsubscribe = drafts.subscribe(self.enqueue)

    def enqueue(self, project_id):
        # Called inside the Draft Store's commit lock: never read either store.
        with self._queue_lock:
            self._epochs[project_id] = self._epochs.get(project_id, 0) + 1
            self._pending.add(project_id)
        self._wake.set()

    def start(self):
        if self._worker is not None or self._closed:
            return
        query = GraphQueryService(self.graph)
        for project in query.list_projects():
            self.enqueue(project["id"])
        self._worker = Thread(target=self._run, name="storygraph-references", daemon=True)
        self._worker.start()

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(1)
            self._wake.clear()
            with self._queue_lock:
                pending = list(self._pending)
            for project in pending:
                if self._stop.is_set():
                    break
                with self._queue_lock:
                    started_epoch = self._epochs.get(project, 0)
                try:
                    self.refresh(project)
                except Exception:
                    # No prose or exception contents enter public diagnostics.
                    with self.lock, self.db:
                        try:
                            failed_revision = self._revision(project)
                        except (ContractError, KeyError):
                            failed_revision = ""
                        with self._queue_lock:
                            if self._epochs.get(project, 0) == started_epoch:
                                self._pending.discard(project)
                        self._put(
                            "reference_projects",
                            project,
                            {
                                "state": "error",
                                "revision": failed_revision,
                                "indexed_scenes": 0,
                                "total_scenes": 0,
                                "canon": False,
                            },
                        )

    def close(self):
        if self._closed:
            return
        self._unsubscribe()
        self._stop.set()
        self._wake.set()
        if self._worker is not None:
            self._worker.join()
        with self._refresh_lock, self.lock:
            self.db.close()
            self._closed = True

    def _put(self, table, project, payload, identity=None):
        encoded = json.dumps(payload, ensure_ascii=False)
        if identity is None:
            self.db.execute(f"INSERT OR REPLACE INTO {table} VALUES (?,?)", (project, encoded))
        else:
            self.db.execute(
                f"INSERT OR REPLACE INTO {table} VALUES (?,?,?)", (project, identity, encoded)
            )

    def _rows(self, table, project):
        return [
            json.loads(r[0])
            for r in self.db.execute(
                f"SELECT payload FROM {table} WHERE project=? ORDER BY rowid", (project,)
            )
        ]

    def _structure(self, project):
        query = GraphQueryService(self.graph)
        outline = query.project_outline(project_id=project)
        scenes = [
            {
                "scene_id": s["id"],
                "scene_title": s["title"],
                "chapter_id": c["id"],
                "chapter_title": c["title"],
                "structure_sha256": _hash(s.get("properties", {})),
            }
            for c in outline["chapters"]
            for s in c["scenes"]
        ]
        if len({s["scene_id"] for s in scenes}) != len(scenes):
            raise ContractError("reference_ambiguous_narrative_order")
        language = resolve_project_output_language(self.graph, project)
        characters = []
        for n in query.list_project_nodes(project_id=project, node_type="Character"):
            props = n["properties"]
            name = props.get("name") or props.get("title")
            if isinstance(name, str) and name.strip():
                aliases = props.get("aliases", [])
                characters.append(
                    {
                        "id": n["id"],
                        "name": name,
                        "aliases": [a for a in aliases if isinstance(a, str)]
                        if isinstance(aliases, list)
                        else [],
                        "origin": "graph",
                        "version": 0,
                        "structure_sha256": _hash(props),
                    }
                )
        return scenes, language, characters

    def _documents(self, project, scenes, language):
        documents = []
        for scene in scenes:
            draft = self.drafts.latest_for_scene(project, scene["scene_id"])
            if not draft or draft.discarded or not draft.text.strip():
                continue
            if draft.project_id != project or draft.scene_id != scene["scene_id"]:
                raise ContractError("reference_draft_scope")
            if draft.content_language != language or draft.language_inferred:
                continue
            documents.append(
                {
                    **scene,
                    "project_id": project,
                    "draft_id": draft.id,
                    "version": draft.version,
                    "text_sha256": _hash(draft.text),
                    "text": draft.text,
                }
            )
        return documents

    @staticmethod
    def _pin(document):
        return {k: v for k, v in document.items() if k != "text"}

    def _source_state(self, project):
        scenes, language, characters = self._structure(project)
        draft_revision = self.drafts.project_revision(project)
        docs = self._documents(project, scenes, language)
        aliases = self._rows("reference_aliases", project)
        revision = _hash(
            [5, PARSER_GENERATION, scenes, language, characters, draft_revision, aliases]
        )
        return scenes, docs, characters, aliases, revision, draft_revision

    def _revision(self, project):
        # No manuscript text read on queries. SQL triggers cover even writes
        # through another Draft Store connection and survive process restarts.
        scenes, language, characters = self._structure(project)
        return _hash(
            [
                5,
                PARSER_GENERATION,
                scenes,
                language,
                characters,
                self.drafts.project_revision(project),
                self._rows("reference_aliases", project),
            ]
        )

    def refresh(self, project_id):
        with self._refresh_lock:
            with self._queue_lock:
                epoch = self._epochs.get(project_id, 0)
            with self.lock:
                scenes, documents, canon, aliases, revision, draft_revision = self._source_state(
                    project_id
                )
                old = {
                    r["scene"]: r
                    for r in self.db.execute(
                        "SELECT scene,fingerprint,payload FROM reference_scenes WHERE project=?",
                        (project_id,),
                    )
                }
                progress = {
                    "project_id": project_id,
                    "state": "indexing",
                    "revision": revision,
                    "indexed_scenes": 0,
                    "total_scenes": len(documents),
                    "canon": False,
                }
                with self.db:
                    self._put("reference_projects", project_id, progress)
            roster = {r["id"]: r for r in canon}
            # Explicit author groups override auto-discovered matching spellings.
            for alias in aliases:
                roster[alias["id"]] = alias
            known_names = {name for r in roster.values() for name in [r["name"], *r["aliases"]]}
            indexed = []
            for doc in documents:
                if self._stop.is_set():
                    # Graceful backend shutdown need not finish a backfill. The
                    # persisted indexing state is stale on the next process start.
                    return {**progress, "state": "pending"}
                cached = old.get(doc["scene_id"])
                cached_payload = json.loads(cached["payload"]) if cached else None
                discovery = (
                    cached_payload.get("discovery")
                    if cached_payload
                    and cached_payload["pin"] == self._pin(doc)
                    and cached_payload.get("parser_generation") == PARSER_GENERATION
                    else None
                )
                if discovery is None:
                    discovery = discover_names(doc["text"])
                for name, score in discovery.items():
                    if score > 0 and name not in known_names:
                        identity = "refchar_" + _hash([project_id, name])[:24]
                        roster[identity] = {
                            "id": identity,
                            "name": name,
                            "aliases": [],
                            "origin": "manuscript",
                            "version": 0,
                        }
                        known_names.add(name)
                # Alias order is explicit-first; remove the corresponding inferred
                # identities rather than assigning an alias to both characters.
                explicit_names = {a for r in aliases for a in [r["name"], *r["aliases"]]}
                available = [
                    {
                        **r,
                        "aliases": [
                            a
                            for a in r["aliases"]
                            if r["origin"] == "author" or a not in explicit_names
                        ],
                    }
                    for r in roster.values()
                    if r["origin"] == "author" or r["name"] not in explicit_names
                ]
                folded = doc["text"].casefold()
                available = [
                    r
                    for r in available
                    if any(name.casefold() in folded for name in [r["name"], *r["aliases"]])
                ]
                available.sort(key=lambda r: (r["origin"] != "author", r["id"]))
                fingerprint = _hash([PARSER_GENERATION, self._pin(doc), available])
                if cached and cached["fingerprint"] == fingerprint:
                    payload = cached_payload
                else:
                    usages = []
                    for item in parse_references(doc["text"], available):
                        utf16_span(doc["text"], item["start"], item["end"], item["quote"])
                        if "context_quote" in item:
                            utf16_span(
                                doc["text"],
                                item["context_start"],
                                item["context_end"],
                                item["context_quote"],
                            )
                        if "attribution_quote" in item:
                            utf16_span(
                                doc["text"],
                                item["attribution_start"],
                                item["attribution_end"],
                                item["attribution_quote"],
                            )
                        usage_id = "refuse_" + _hash([self._pin(doc), item])[:32]
                        character = roster.get(item.get("character_id"), {})
                        usages.append(
                            {
                                **item,
                                "id": usage_id,
                                "name": character.get("name"),
                                "correction_version": 0,
                                "canon": False,
                            }
                        )
                    # Character metadata is normalized once per project. Scene rows
                    # retain only exact evidence, discovery and revision pins.
                    relations = extract_relations(doc["text"])
                    for relation in relations:
                        utf16_span(
                            doc["text"], relation["start"], relation["end"], relation["quote"]
                        )
                    payload = {
                        "pin": self._pin(doc),
                        "parser_generation": PARSER_GENERATION,
                        "usages": usages,
                        "relations": relations,
                        "discovery": discovery,
                    }
                indexed.append((doc["scene_id"], fingerprint, payload))
                with self.lock, self.db:
                    self._put(
                        "reference_projects",
                        project_id,
                        {**progress, "indexed_scenes": len(indexed)},
                    )
            # A save during parsing invalidates the whole result before publication.
            current_draft_revision = self.drafts.project_revision(project_id)
            with self._queue_lock:
                unchanged = (
                    self._epochs.get(project_id, 0) == epoch
                    and current_draft_revision == draft_revision
                )
                if unchanged:
                    self._pending.discard(project_id)
            status = {
                "project_id": project_id,
                "state": "ready" if unchanged else "stale",
                "revision": revision,
                "indexed_scenes": len(indexed),
                "total_scenes": len(documents),
                "canon": False,
            }
            with self.lock, self.db:
                if self._revision(project_id) != revision:
                    status["state"] = "stale"
                    self.enqueue(project_id)
                present = {scene for scene, _, _ in indexed}
                for removed in old.keys() - present:
                    self.db.execute(
                        "DELETE FROM reference_scenes WHERE project=? AND scene=?",
                        (project_id, removed),
                    )
                for scene, fingerprint, payload in indexed:
                    if scene not in old or old[scene]["fingerprint"] != fingerprint:
                        self.db.execute(
                            "INSERT OR REPLACE INTO reference_scenes VALUES (?,?,?,?)",
                            (
                                project_id,
                                scene,
                                fingerprint,
                                json.dumps(payload, ensure_ascii=False),
                            ),
                        )
                previous_characters = {
                    r["id"]: r for r in self._rows("reference_characters", project_id)
                }
                for identity in previous_characters.keys() - roster.keys():
                    self.db.execute(
                        "DELETE FROM reference_characters WHERE project=? AND id=?",
                        (project_id, identity),
                    )
                for identity, character in roster.items():
                    if previous_characters.get(identity) != character:
                        self._put("reference_characters", project_id, character, identity)
                self._put("reference_projects", project_id, status)
            return status

    def status(self, project_id):
        with self.lock:
            revision = self._revision(project_id)
            rows = self._rows("reference_projects", project_id)
            status = dict(rows[0]) if rows else {"state": "pending", "indexed_scenes": 0}
            with self._queue_lock:
                dirty = project_id in self._pending
            indexing = status["state"] == "indexing" and self._refresh_lock.locked()
            if rows and (
                status.get("revision") != revision
                or dirty
                and not indexing
                or status["state"] == "indexing"
                and not indexing
            ):
                status["state"] = "stale"
            status.update(project_id=project_id, canon=False)
            status.setdefault("total_scenes", 0)
            status.setdefault("revision", "")
            if status["state"] in {"pending", "stale"}:
                # Safe even outside lifespan: a future start/explicit refresh backfills.
                self.enqueue(project_id)
            return status

    def snapshot(self, project_id, before_scene_id=None):
        with self.lock:
            scenes, _, _ = self._structure(project_id)
            ids = [s["scene_id"] for s in scenes]
            if before_scene_id is not None and before_scene_id not in ids:
                raise ContractError("reference_target_scope")
            allowed = set(ids if before_scene_id is None else ids[: ids.index(before_scene_id)])
            status = self.status(project_id)
            result = {
                "project_id": project_id,
                "before_scene_id": before_scene_id,
                "status": status,
                "revision": status.get("revision", ""),
                "characters": [],
                "usages": [],
                "relations": [],
                "canon": False,
            }
            if status["state"] != "ready":
                return result
            rows = [
                json.loads(r[0])
                for r in self.db.execute(
                    "SELECT payload FROM reference_scenes WHERE project=? "
                    "AND scene IN (SELECT value FROM json_each(?)) ORDER BY rowid",
                    (project_id, json.dumps(sorted(allowed))),
                )
            ]
            corrections = {r["id"]: r for r in self._rows("reference_corrections", project_id)}
            roster = {r["id"]: r for r in self._rows("reference_characters", project_id)}
            usages = []
            for row in rows:
                if row["pin"]["scene_id"] not in allowed:
                    continue
                result["relations"].extend(
                    {**relation, **row["pin"], "canon": False} for relation in row["relations"]
                )
                for stored in row["usages"]:
                    item = {**stored, **row["pin"]}
                    correction = corrections.get(item["id"])
                    if correction:
                        item.update(
                            character_id=correction["character_id"],
                            addressee_id=correction["addressee_id"],
                            confidence="explicit",
                            correction_version=correction["version"],
                            attribution_origin="author",
                        )
                        item["name"] = roster.get(item["character_id"], {}).get("name")
                    usages.append(item)
            used = {
                identity
                for r in usages
                for identity in [
                    r.get("character_id"),
                    r.get("addressee_id"),
                    *r.get("candidate_ids", []),
                ]
                if identity
            }
            counts = Counter(r.get("character_id") for r in usages)
            occurrences = Counter(r.get("character_id") for r in usages if r["kind"] == "mention")
            attributions = Counter(
                r.get("character_id")
                for r in usages
                if r["kind"] == "speech" and r["confidence"] == "explicit"
            )
            author_attributions = {
                r.get("character_id") for r in usages if r.get("attribution_origin") == "author"
            }
            result["characters"] = [
                {
                    **r,
                    "usage_count": counts[identity],
                    "canon": False,
                    "occurrence_count": occurrences[identity],
                    "attribution_count": attributions[identity],
                    "trusted_candidate": r["origin"] in {"graph", "author"}
                    or identity in author_attributions
                    or trusted_candidate(r["name"], occurrences[identity], attributions[identity]),
                }
                for identity, r in roster.items()
                if identity in used
            ]
            result["characters"].sort(
                key=lambda r: (not r["trusted_candidate"], -r["usage_count"], r["name"])
            )
            result["usages"] = usages
            # Corrections carry their independent CAS revision in preview fingerprints.
            result["revision"] = _hash([result["revision"], corrections])
            if self._revision(project_id) != status["revision"]:
                result["characters"], result["usages"], result["relations"] = [], [], []
                result["status"] = {**status, "state": "stale"}
            return result

    def characters(self, project_id, before_scene_id=None):
        return self.snapshot(project_id, before_scene_id)["characters"]

    def usages(
        self,
        project_id,
        before_scene_id=None,
        character_id=None,
        kind=None,
        query="",
        offset=0,
        limit=None,
    ):
        rows = self.snapshot(project_id, before_scene_id)["usages"]
        rows = [
            r
            for r in rows
            if (
                not character_id
                or character_id
                in [r.get("character_id"), r.get("addressee_id"), *r.get("candidate_ids", [])]
            )
            and (
                not kind
                or r["kind"] == kind
                or kind == "recipient"
                and r.get("addressee_id")
                and (not character_id or r["addressee_id"] == character_id)
            )
            and (not query or query.casefold() in r["quote"].casefold())
        ]
        return rows[offset:] if limit is None else rows[offset : offset + limit]

    def save_alias(self, project_id, *, expected_version, name, character_id, aliases):
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 100
            or len(aliases) > 30
            or any(not isinstance(a, str) or not a.strip() or len(a) > 100 for a in aliases)
        ):
            raise ContractError("reference_alias_bounds")
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._structure(project_id)
            existing = {r["id"]: r for r in self._rows("reference_aliases", project_id)}
            previous = existing.get(character_id)
            if (previous["version"] if previous else 0) != expected_version:
                raise ContractError("reference_alias_version_conflict")
            # IDs may be a graph identity or an existing local candidate, never an
            # invented foreign graph identity.
            known = {r["id"] for r in self._structure(project_id)[2]}
            known.update(r["id"] for r in self._rows("reference_characters", project_id))
            if character_id not in known:
                raise ContractError("reference_character_scope")
            row = {
                "id": character_id,
                "name": name.strip(),
                "aliases": list(dict.fromkeys(aliases)),
                "origin": "author",
                "version": expected_version + 1,
                "updated_at": utc_now(),
                "canon": False,
            }
            names = {row["name"], *row["aliases"]}
            if any(
                identity != character_id and names & {r["name"], *r["aliases"]}
                for identity, r in existing.items()
            ):
                raise ContractError("reference_alias_collision")
            with self.db:
                self._put("reference_aliases", project_id, row, character_id)
            self.enqueue(project_id)
            return row

    def correct_attribution(
        self,
        project_id,
        usage_id,
        *,
        before_scene_id=None,
        expected_version,
        character_id,
        addressee_id=None,
    ):
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            snapshot = self.snapshot(project_id, before_scene_id)
            if snapshot["status"]["state"] != "ready":
                raise ContractError("reference_index_stale")
            usage = next((r for r in snapshot["usages"] if r["id"] == usage_id), None)
            if usage is None:
                raise ContractError("reference_usage_scope")
            if usage["correction_version"] != expected_version:
                raise ContractError("reference_attribution_version_conflict")
            known = {r["id"] for r in snapshot["characters"]}
            if any(c is not None and c not in known for c in [character_id, addressee_id]):
                raise ContractError("reference_character_scope")
            row = {
                "id": usage_id,
                "version": expected_version + 1,
                "character_id": character_id,
                "addressee_id": addressee_id,
                "source_pin": {
                    k: usage[k] for k in ["scene_id", "draft_id", "version", "text_sha256"]
                },
                "origin": "author",
                "updated_at": utc_now(),
                "canon": False,
            }
            with self.db:
                self._put("reference_corrections", project_id, row, usage_id)
            return row
