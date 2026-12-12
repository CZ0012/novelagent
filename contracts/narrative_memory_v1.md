# Narrative memory v1

## Purpose and authority

This is a local author-facing recall service. The Graph Store remains authoritative for
approved canon. Exact prose is evidence of what was written, including statements
and false beliefs. Index concepts, hooks, co-occurrences, ranking reasons and plans
are suggestions or intentions. They confer no character knowledge, reader inference,
Writer disclosure grant, Proposal adoption or graph mutation.

## Storage and scope

Persistent workspaces use `narrative_memory.sqlite`. The demo uses memory. Local
FTS5 caches contain manuscript excerpts in plaintext. The current indexed version of
a scene is its latest active Draft. At recall/impact time a complete local snapshot
is compared with the indexed fingerprints. Only changed entries are re-tokenized.
The snapshot still reads the current texts. Draft IDs, versions, SHA-256 of the full
UTF-8 text, titles and the index format are part of invalidation. A missing Draft is
removed on the next sync. This is a disposable search projection. Hook records and
grants in the same file are durable author data and must be backed up with the
workspace. Revocation denies future requests and does not erase history or promise
secure deletion of derived SQLite pages.

The target must be an actual scene in the requested project outline. Ordinary
recall searches only its strict narrative predecessors. Narrative order does not
supply world chronology. Graph constraints and time queries retain the approved
scene-entry rules of temporal_state_v1 and context_pack_v1. A separately selected
reference document is searched as a reference, potentially containing later
material. The author must explicitly select any such document. Do not silently
include the complete imported source of the book.

## HTTP

All routes are relative to `/projects/{project_id}/narrative-memory`. Read
operations require read permission. Mutating a hook or grant requires full
permission. Local operations do not call any provider.

- GET lists the project's hook records and incoming/outgoing sharing decisions.
- POST `/recall` accepts `scene_id`, `query` (up to 4000 characters), optional
  `terms`, `limit` (1–30, default 12), `source_document_ids` and
  `shared_grant_ids`. Optional `other_limit` (0–3, default 0) asks for a separate
  local shelf of earlier chapters. A local whole-scene check instead supplies an empty query
  and `saved_draft` containing scene_id, draft_id, version and text_sha256. The
  current target must match that pin before and after retrieval. Never substitute
  a revised chapter behind the author's back.
- POST `/hooks` stores an author record with title, description, optional intended
  scene_id, entity_ids, trigger_terms, status and optional `evidence_refs` of
  exact own-project Draft pins. Status is `open`, `paid_off` or `abandoned` in
  this local record only. PUT `/hooks/{id}` requires expected_version and a
  complete replacement hook. DELETE removes a local hook only. No graph hook
  changes. A changed attached source marks the match stale.
- POST `/grants` requires target_project_id, rationale, confirm=true and at least
  one selected scene or source. Freeze exact revisions and the shared language.
  The receiving author must select that grant on each query. Reject foreign,
  revoked, missing, archived, stale or mismatched sources. DELETE
  `/grants/{id}` revokes from the owning project. The grant covers the chosen
  revisions as author references, never all future revisions or an entire book.
- POST `/impact` takes scene_id and max_hops (1–8, default 4). Return dependency
  paths separately from possible shared wording. Directed setup/payoff, causal
  and occurrence links, and explicit local hook dependencies are review leads.
  A reversed occurrence traversal connects the source scene to its events.
  A hook path is labeled `author_hook` and is not a canon edge. The text scan
  compares the latest two active versions against later scenes and supplies
  exact matched phrases and ranges. The result is bounded. Absence of a match
  is not proof of no effect. No transitive closure of simple reading order.
- POST `/rank` requires read_generate, confirm=true, a scene, nonempty intent,
  one to eight explicitly selected evidence objects and any shared_grant_ids.
  The separate Memory Agent makes one request through the discussion connection.
  It sees only intent, ordinals, selected quotes and reference kind/scope. It
  may return a subset of distinct one-based indices with short relevance reasons.
  Invalid results, stale evidence and uncertain failures cannot silently retry,
  change provider or alter graph constraints. Ranking does not select evidence
  for another workflow.

## Selection and evidence

Local search combines bilingual token retrieval, limited offline concept families,
specific phrases, local cast/place hints and planned obligations. The strongest
matches keep their positions even if all belong to the immediately preceding
scene. Optional `other_evidence` considers distinct remaining chapters with at
least 80 percent of the last primary score. It never displaces the primary hits
or increases the number of excerpts allowed for a model call. Explicit
target hooks and mandatory planning actions stay separate from optional suggestions.
An overlapping window is at most 340 Python characters. Hits carry project, scoped
object ID, kind, exact quote, half-open UTF-16 offsets, version pin and full-text
digest. A source_document carries its stable ID, updated_at, binary checksum and
extracted text digest, never a fabricated Draft version. A shared hit needs its
grant ID. Model dispatch accepts at most 360 characters per quote, 8 quotes total.
Re-read every pin and literal and discard client-supplied labels and rankings.
No unselected return text, hidden graph properties, dormant registry or hook
descriptions enter the provider through this route.

Project Main may accept `memory_selection` with scene_id, evidence, shared_grant_ids
and confirm=true in one ordinary authoring turn. Check the current navigation
scene, authoritative language, exact pins, grants and ranges before reserving
the turn and on its normal freshness checks. Reject standalone chat, selected
passage and exact-Draft reconciliation combinations. Main receives the validated
excerpts as noncanon data only. Staging is transient. Sending consumes the
attachment even on error. Replies and derived suggestions may quote text and
remain in session history. This never binds a new complete source, authorizes a
character simulation or changes the protected Writer view.

No claim of exhaustive extraction, dense embeddings, independent world-time
proof or measured live model quality follows from offline retrieval tests.

The separate [manuscript reference index](manuscript_references_v1.md)
can combine earlier local relevance results with character usages and possible
relationship issues. This does not authorize additional books, future scenes,
unselected imports or any increase to the Memory Agent's own limits.
