"""Local chapter boundaries in a single, explicitly chosen Source revision."""

from dataclasses import asdict, dataclass
import hashlib
import json
import re

from storygraph.core.errors import ContractError
from storygraph.core.time import utc_now
from storygraph.models.draft import Draft
from storygraph.models.project import localized
from storygraph.models.source import SourceDocument

_NUMBER = r"[零〇一二两三四五六七八九十百千万\d]+"
_CHAPTER = re.compile(
    rf"(?:第[ \t]*{_NUMBER}[ \t]*[章回]|chapter[ \t]+(?:\d+|[ivxlcdm]+)\b)"
    r"(?:[\s:：.、—_-].*)?|(?:序章|楔子|尾声|后记|番外|prologue|epilogue)(?:[\s:：.、—_-].*)?",
    re.I,
)
_VOLUME = re.compile(rf"(?:第{_NUMBER}卷|volume\s+\d+)(?:[\s:：.、—_-].*)?", re.I)
_UNFINISHED = re.compile(r"(?:[（(\[【](?:未|未写|待写|未完成|待续|TBD)[）)\]】])$", re.I)
MAX_CHAPTERS = 500
MAX_CHAPTER_CHARS = 200_000


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Chapter:
    title: str
    start: int
    end: int
    characters: int
    empty: bool
    marked: bool


@dataclass(frozen=True)
class ManuscriptIndex:
    chapters: list[Chapter]
    source_hash: str
    fingerprint: str
    written: int
    preamble_chars: int

    def outline(self, document: SourceDocument) -> dict:
        return {
            "schema": "project_structure_draft_v1",
            "project_id": document.project_id,
            "source_title": document.title,
            "manuscript_index": self.fingerprint,
            "chapters": [
                {
                    "chapter_index": n,
                    "title": item.title,
                    "scenes": [
                        {
                            "scene_index": 1,
                            "title": localized(
                                document.language,
                                zh="正文",
                                en="Manuscript",
                            ),
                        }
                    ],
                }
                for n, item in enumerate(self.chapters, 1)
            ],
        }


def scan_manuscript(document: SourceDocument) -> ManuscriptIndex:
    """Scan once. Only heading lines and volume dividers are outside body spans."""
    text = document.extracted_text
    if document.extraction_status != "ready" or not text or not text.strip():
        raise ContractError("manuscript_unavailable")
    boundaries: list[tuple[str, int, int, bool]] = []
    position = 0
    for line in text.splitlines(keepends=True):
        title = re.sub(r"^#{1,6}\s*", "", line.strip().lstrip("\ufeff")).strip()
        if 0 < len(title) <= 120:
            volume = bool(_VOLUME.fullmatch(title))
            if volume or _CHAPTER.fullmatch(title):
                boundaries.append((title, position, position + len(line), volume))
        position += len(line)
    if not any(not row[3] for row in boundaries):
        # A split chapter file may contain prose only. Never silently split by length.
        boundaries = [(document.title[:120], 0, 0, False)]

    chapters: list[Chapter] = []
    preamble = 0
    cursor = offset = 0
    for i, (title, heading, begin, volume) in enumerate(boundaries):
        end = boundaries[i + 1][1] if i + 1 < len(boundaries) else len(text)
        if i == 0:
            preamble += len(text[:heading].strip())
        if volume:
            preamble += len(text[begin:end].strip())
            continue
        if len(chapters) >= MAX_CHAPTERS:
            raise ContractError("manuscript_too_many_chapters")
        body = text[begin:end]
        # Incremental Unicode -> UTF-16 mapping, including CRLF and astral characters.
        offset += len(text[cursor:begin].encode("utf-16-le")) // 2
        stop = offset + len(body.encode("utf-16-le")) // 2
        chapters.append(
            Chapter(
                title, offset, stop, len(body), not body.strip(), bool(_UNFINISHED.search(title))
            )
        )
        cursor, offset = end, stop
    written = len(chapters)
    while written and (chapters[written - 1].marked or chapters[written - 1].empty):
        written -= 1
    digest = sha(text)
    payload = [
        document.project_id,
        document.id,
        document.updated_at,
        document.checksum_sha256,
        document.language,
        document.title,
        digest,
        [asdict(row) for row in chapters],
    ]
    fingerprint = sha(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return ManuscriptIndex(chapters, digest, fingerprint, written, preamble)


def initial_drafts(
    document: SourceDocument,
    index: ManuscriptIndex,
    scene_ids: list[str],
    written: int,
    proposal_id: str,
) -> list[Draft]:
    """Build exact initial Drafts, never include author-designated title-only chapters."""
    if not 0 <= written <= len(index.chapters) or len(scene_ids) != len(index.chapters):
        raise ContractError("manuscript_range")
    encoded = document.extracted_text.encode("utf-16-le")
    now = utc_now()
    drafts = []
    for row, scene_id in zip(index.chapters[:written], scene_ids):
        if row.empty:
            continue
        if row.characters > MAX_CHAPTER_CHARS:
            raise ContractError("manuscript_chapter_too_long")
        text = encoded[row.start * 2 : row.end * 2].decode("utf-16-le")
        provenance = {
            "kind": "source_document",
            "source_document_id": document.id,
            "source_checksum_sha256": document.checksum_sha256,
            "source_updated_at": document.updated_at,
            "extracted_text_sha256": index.source_hash,
            "start": row.start,
            "end": row.end,
            "offset_unit": "utf16",
            "text_sha256": sha(text),
            "previous_draft_id": None,
            "structure_proposal_id": proposal_id,
            "manuscript_index": index.fingerprint,
            "written_chapters": written,
        }
        identity = json.dumps([document.project_id, scene_id, provenance], sort_keys=True)
        drafts.append(
            Draft(
                id="draft_book_" + sha(identity)[:32],
                project_id=document.project_id,
                scene_id=scene_id,
                content_language=document.language,
                version=1,
                text=text,
                provenance=provenance,
                created_at=now,
                updated_at=now,
            )
        )
    return drafts
