"""Disposable, local exact-Draft retrieval. Suggestions are never canon facts.

The caller supplies the complete current snapshot and the authorized scene IDs.
No ordering, visibility or story-time permission is inferred by this index.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import threading
from pathlib import Path


# Offline conceptual retrieval deliberately reports its heuristic provenance.
CONCEPTS = {
    "commitment": "承诺 答应 约定 誓言 发誓 保证 失约 守约 promise promised vow vowed oath pledge pledged commitment repay debt owe owed",
    "anomaly": "异常 反常 奇怪 不对劲 莫名 蹊跷 破绽 不寻常 strange unusual anomaly odd suspicious inexplicable",
    "ownership": "交给 递给 送给 拿走 偷走 归还 还给 遗失 丢失 捡起 保管 持有 钥匙 信物 transfer gave give handed stolen stole lost return returned ownership key token",
    "secrecy": "秘密 隐瞒 隐藏 瞒着 保密 不告诉 不能说 密信 secret conceal hidden hide withheld secrecy confidential",
    "habit": "习惯 总是 每次 从不 照例 惯常 下意识 habit always never usually customary instinctively",
    "injury": "伤口 受伤 疤痕 负伤 流血 疼痛 旧伤 wound wounded injury scar bleeding pain",
    "recognition": "认出 熟悉 似曾相识 眼熟 记得 忘记 失忆 recognize recognised familiar remember forgotten memory",
    "unresolved": "伏笔 线索 回收 揭晓 尚未 迟早 总有一天 等待 未解 clue foreshadow payoff unresolved someday eventually waiting mystery",
    "absence": "不见 消失 缺席 失踪 空无 missing disappeared absent vanished empty",
    "identity": "身份 验证 核验 冒充 假冒 伪装 替身 真伪 验明 正身 identity verification impostor imposture impersonation disguise disguised authenticate authentication",
    "signal": "暗号 接头 口令 密语 信号 手势 密码 对暗号 暗语 signal password countersign codeword cipher gesture coded",
    "deception": "欺骗 谎言 撒谎 蒙骗 诈称 伪造 假装 掩饰 deception deceive lie lied lying forged forgery pretending",
}
_ALIASES = {key: value.casefold().split() for key, value in CONCEPTS.items()}
_WORDS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+", re.I)


def _tokens(text: str, *, include_single: bool = True) -> set[str]:
    result = set()
    for word in _WORDS.findall(text.casefold()):
        if "\u3400" <= word[0] <= "\u9fff":
            if include_single or len(word) == 1:
                result.update(word)
            result.update(word[i : i + 2] for i in range(len(word) - 1))
        else:
            result.add(word)
    return result


def _motifs(text: str) -> list[str]:
    lower = text.casefold()
    english = set(re.findall(r"[a-z]+", lower))
    return [
        name
        for name, aliases in _ALIASES.items()
        if any((a in english if a.isascii() else a in lower) for a in aliases)
    ]


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def concept_ids(text: str) -> set[str]:
    """Public offline intent aliases; labels are hypotheses, never assertions."""
    return set(_motifs(text))


def distinct_sources(rows, limit):
    """Give each matching scene/document one place before filling remaining slots."""
    seen, first, later = set(), [], []
    for row in rows:
        source = (row.get("project_id"), row["id"])
        (later if source in seen else first).append(row)
        seen.add(source)
        if len(first) == limit:
            break
    return (first + later)[:limit]


def _phrases(text: str) -> set[str]:
    """Specific exact Chinese phrases / adjacent English words for impact recall."""
    result = set()
    for run in re.findall(r"[\u3400-\u9fff]{4,}", text):
        result.update(run[i : i + 4] for i in range(len(run) - 3))
    words = list(re.finditer(r"[a-zA-Z]{2,}", text))
    for left, right in zip(words, words[1:]):
        gap = text[left.end() : right.start()]
        if gap.isspace():
            result.add(text[left.start() : right.end()])
    return result


def _chunks(text: str):
    """Overlapping exact ranges; linear UTF-16 accounting, no quadratic prefixes."""
    start = offset = 0
    while start < len(text):
        stop = min(start + 340, len(text))
        if stop < len(text):
            # Keep sentence ends where practical without swallowing a long paragraph.
            boundaries = [text.rfind(c, start + 180, stop) for c in "。！？\n.!?"]
            boundary = max(boundaries)
            if boundary >= 0:
                stop = boundary + 1
        quote = text[start:stop]
        end = offset + len(quote.encode("utf-16-le")) // 2
        if quote.strip():
            yield offset, end, quote
        if stop == len(text):
            break
        # Keywords, names and short clauses may straddle a fixed-size boundary.
        next_start = max(start + 1, stop - 40)
        offset = end - len(text[next_start:stop].encode("utf-16-le")) // 2
        start = next_start


class NarrativeIndex:
    def __init__(self, path=":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA busy_timeout=30000")
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS narrative_documents (
                project TEXT NOT NULL, id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                title TEXT NOT NULL, draft_id TEXT NOT NULL, version INTEGER NOT NULL,
                text_sha256 TEXT NOT NULL, PRIMARY KEY(project,id));
            CREATE TABLE IF NOT EXISTS narrative_chunks (
                rowid INTEGER PRIMARY KEY, project TEXT NOT NULL, id TEXT NOT NULL,
                start INTEGER NOT NULL, end INTEGER NOT NULL, quote TEXT NOT NULL,
                motifs TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS narrative_scope ON narrative_chunks(project,id);
            CREATE VIRTUAL TABLE IF NOT EXISTS narrative_fts USING fts5(tokens);
            CREATE VIRTUAL TABLE IF NOT EXISTS narrative_terms USING fts5vocab(narrative_fts, instance);
        """)

    def sync(self, project_id: str, documents: list[dict]) -> dict:
        prepared = {}
        for document in documents:
            identity = document["id"]
            if identity in prepared:
                raise ValueError("Duplicate narrative document ID")
            text = document["text"]
            digest = _hash(text)
            metadata = [
                2,
                document.get("title", ""),
                document["draft_id"],
                document["version"],
                digest,
            ]
            prepared[identity] = (document, digest, _hash(json.dumps(metadata, ensure_ascii=False)))
        counts = {"indexed": 0, "unchanged": 0, "removed": 0, "chunks": 0}
        with self._lock, self._db:
            # Serialize the read/replace snapshot across separate index instances,
            # not only threads sharing this Python object.
            self._db.execute("BEGIN IMMEDIATE")
            old = {
                r["id"]: r["fingerprint"]
                for r in self._db.execute(
                    "SELECT id,fingerprint FROM narrative_documents WHERE project=?", (project_id,)
                )
            }
            for identity in old.keys() - prepared.keys():
                self._remove(project_id, identity)
                counts["removed"] += 1
            for identity, (document, digest, fingerprint) in prepared.items():
                if old.get(identity) == fingerprint:
                    counts["unchanged"] += 1
                    continue
                self._remove(project_id, identity)
                self._db.execute(
                    "INSERT INTO narrative_documents VALUES(?,?,?,?,?,?,?)",
                    (
                        project_id,
                        identity,
                        fingerprint,
                        document.get("title", ""),
                        document["draft_id"],
                        document["version"],
                        digest,
                    ),
                )
                for start, end, quote in _chunks(document["text"]):
                    motifs = _motifs(quote)
                    row = self._db.execute(
                        "INSERT INTO narrative_chunks(project,id,start,end,quote,motifs) VALUES(?,?,?,?,?,?)",
                        (project_id, identity, start, end, quote, json.dumps(motifs)),
                    )
                    tokens = _tokens(quote) | {"concept" + m for m in motifs}
                    self._db.execute(
                        "INSERT INTO narrative_fts(rowid,tokens) VALUES(?,?)",
                        (row.lastrowid, " ".join(sorted(tokens))),
                    )
                    counts["chunks"] += 1
                counts["indexed"] += 1
        return counts

    def _remove(self, project_id, identity):
        self._db.execute(
            "DELETE FROM narrative_fts WHERE rowid IN (SELECT rowid FROM narrative_chunks WHERE project=? AND id=?)",
            (project_id, identity),
        )
        self._db.execute(
            "DELETE FROM narrative_chunks WHERE project=? AND id=?", (project_id, identity)
        )
        self._db.execute(
            "DELETE FROM narrative_documents WHERE project=? AND id=?", (project_id, identity)
        )

    def _select_tokens(self, project_id, text, hints, allowed_ids):
        lexical = _tokens(text, include_single=False) | _tokens(hints, include_single=False)
        if not lexical:
            return [], {}
        with self._lock:
            frequencies = dict(
                self._db.execute(
                    """SELECT v.term,COUNT(DISTINCT v.doc)
                FROM narrative_terms v JOIN narrative_chunks c ON c.rowid=v.doc
                WHERE v.term IN (SELECT value FROM json_each(?)) AND c.project=?
                AND c.id IN (SELECT value FROM json_each(?)) GROUP BY v.term""",
                    (json.dumps(sorted(lexical)), project_id, json.dumps(allowed_ids)),
                ).fetchall()
            )
        # Every segment gets a quota. Rare tail evidence cannot disappear behind
        # alphabetically earlier tokens, nor can Latin text displace Chinese.
        segments = max(1, min(128, math.ceil(len(text) / 400)))
        width = max(1, math.ceil(len(text) / segments))
        selected = []
        hint_tokens = _tokens(hints, include_single=False)
        pools = [hint_tokens] if hints else []
        pools.extend(
            _tokens(text[i : i + width + 8], include_single=False)
            for i in range(0, len(text), width)
        )
        quota = max(2, 192 // max(1, len(pools)))
        for pool in pools:
            for latin in (False, True):
                candidates = [t for t in pool if t in frequencies and t.isascii() == latin]
                candidates.sort(key=lambda t: (frequencies[t], -len(t), t))
                selected.extend(candidates[:quota])
        return list(dict.fromkeys(selected)), frequencies

    def search(
        self,
        project_id: str,
        query: str,
        *,
        allowed_ids: list[str],
        terms: list[str] | None = None,
        limit: int = 12,
    ) -> list[dict]:
        return self._search(project_id, query, allowed_ids=allowed_ids, terms=terms, limit=limit)

    def related(
        self, project_id: str, text: str, *, allowed_ids: list[str], limit: int = 12
    ) -> list[dict]:
        """Find specific shared wording throughout a chapter, with exact hints."""
        return self._search(project_id, text, allowed_ids=allowed_ids, limit=limit, impact=True)

    def _search(
        self,
        project_id: str,
        query: str,
        *,
        allowed_ids: list[str],
        terms=None,
        limit=12,
        impact=False,
    ):
        if not allowed_ids or limit <= 0:
            return []
        limit = min(int(limit), 50)
        hints = " ".join(str(term) for term in (terms or [])[:64])
        lexical = _tokens(query, include_single=False) | _tokens(hints, include_single=False)
        concepts = set(_motifs(query + " " + hints))
        selected, frequencies = self._select_tokens(project_id, query, hints, allowed_ids)
        tokens = selected + ([] if impact else ["concept" + name for name in sorted(concepts)])
        if not tokens:
            return []
        match = " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)
        # json_each avoids SQLite variable limits for very long novels. Scope is
        # applied before LIMIT, so another project's matches cannot starve recall.
        with self._lock:
            rows = self._db.execute(
                """SELECT c.*,d.title,d.draft_id,d.version,d.text_sha256,
                    bm25(narrative_fts) AS rank
                FROM narrative_fts JOIN narrative_chunks c ON c.rowid=narrative_fts.rowid
                JOIN narrative_documents d ON d.project=c.project AND d.id=c.id
                WHERE narrative_fts MATCH ? AND c.project=?
                AND c.id IN (SELECT value FROM json_each(?))
                ORDER BY rank,c.id,c.start LIMIT ?""",
                (match, project_id, json.dumps(list(set(allowed_ids))), max(400, limit * 20)),
            ).fetchall()
        results = []
        phrases = _phrases(query)
        for row in rows:
            motifs = json.loads(row["motifs"])
            overlap = lexical & _tokens(row["quote"])
            semantic = concepts & set(motifs)
            if not overlap and not semantic:
                continue
            reasons = []
            if overlap:
                reasons.append("keyword")
            if semantic:
                reasons.append("offline_concept")
            if hints and (
                _tokens(hints, include_single=False) & _tokens(row["quote"])
                or set(_motifs(hints)) & set(motifs)
            ):
                reasons.append("trigger_or_graph_hint")
            matched = sorted(
                (p for p in _phrases(row["quote"]) if p in phrases), key=lambda p: (-len(p), p)
            )
            if impact and not matched:
                continue
            specificity = sum(1 / math.sqrt(frequencies.get(t, 1)) for t in overlap)
            phrase_weights = sorted(
                (
                    1
                    / math.sqrt(
                        min(
                            (frequencies.get(t, 1) for t in _tokens(p, include_single=False)),
                            default=1,
                        )
                    )
                    for p in matched
                ),
                reverse=True,
            )
            score = (
                specificity
                + 2.5 * len(semantic)
                + min(1.0, abs(row["rank"]))
                + 3 * sum(phrase_weights[:8])
            )
            results.append(
                {
                    key: row[key]
                    for key in ("id", "title", "draft_id", "version", "text_sha256", "start", "end")
                }
                | {
                    "quote": row["quote"],
                    "score": score,
                    "reasons": reasons,
                    "motifs": motifs,
                    **({"matched_terms": matched[:12]} if impact else {}),
                }
            )
        results.sort(key=lambda result: (-result["score"], result["id"], result["start"]))
        unique = []
        for result in results:
            if impact and any(old["quote"] == result["quote"] for old in unique):
                continue
            if any(
                old["id"] == result["id"]
                and min(old["end"], result["end"]) > max(old["start"], result["start"])
                for old in unique
            ):
                continue
            unique.append(result)
        # Impact enumerates affected scenes. Reading prioritizes the strongest
        # passages, even if a single adjacent scene accounts for every hit.
        return distinct_sources(unique, limit) if impact else unique[:limit]

    def close(self):
        with self._lock:
            self._db.close()
