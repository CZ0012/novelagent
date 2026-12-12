# Manuscript references v1

## Authority and local lifecycle

The local reference database is a projection of current saved scene Drafts.
Character names, speech attributions, aliases, actions, recipients, situation
cues and author corrections here belong to an editorial index. No entry creates
a Graph node, confirms a fact or establishes what a reader or a character knows.
The existing review, temporal and disclosure contracts retain their authority.

The shared API backend starts a background worker during its lifespan. Each
committed Draft mutation queues a project without calling a model. Concurrent
updates coalesce. SQLite revision triggers invalidate a stale snapshot even if
a different process saved the new text. At startup, refresh missed work from
the current outline and active Drafts. Unchanged scenes can reuse parsed
references. Check the parser generation, current Draft ID, version, language,
text digest, scene identity, relevant cast and aliases. A racing save cannot
make stale partial results available as ready. Editing and saving remain
available while the worker catches up. An error requires a new revision or
explicit local refresh. Persistent workspaces use references.sqlite and the
demo uses memory. This database contains private text and local author
corrections. Keep it out of release assets and back it up with the workspace.

## Local navigation

Read-only GET routes under `/projects/{id}/references` expose status,
`/characters` and `/usages`. The optional before_scene_id restricts the
query to strict predecessors in narrative order. Scene order is not proof of
world time. The manuscript explorer can look across the author's book. Model
preparation always supplies the target and excludes subsequent scenes.

Each usage identifies the full local project, scene, Draft version and hash,
half-open UTF-16 range, exact text, kind (speech, action or mention), optional
speaker/actor and addressee IDs, ambiguous candidates and attribution quality.
The recipient filter follows addressee links. Inferred candidates remain
uncertain. A selected range always opens the exact cited Draft after verification.
Do not equate a spoken name with its speaker, or a vessel with a similarly
named person. Name discovery is heuristic. The UI limits the number displayed
and distinguishes less supported candidates.

POST `/refresh` requests an offline rebuild. PUT `/aliases` and PATCH
`/usages/{usage_id}` require full author permission and exact expected versions.
Aliases are book scoped. Corrections are bound to a specific evidence record,
never silently reapplied to different prose.

## Reference-assisted writing

Use POST `/projects/{id}/scenes/{scene}/reference-writing/preview` to select a
same-language saved Draft, a precisely mapped individual chapter of a reviewed
Source intake, or an empty scene with required context. A title-only source
chapter containing original text is never automatically promoted to a Draft.
Only an explicit source selection in rewrite mode permits reading that exact
chapter for this action. Require the approved intake identity, revision,
chapter/scene graph bindings and the author's expected current Draft ID.
Ordinary exact-text editing may show missing planning POV/location as gaps;
creating from a blank scene retains required-context gates. Protected projects,
active visibility policies and enrolled scenes reject this alternate path.
Use their existing positive Writer route. Reject targets over 24,000 characters.
Historical Drafts with a different or unconfirmed language are omitted from
automatic passages. Reject an explicitly selected ineligible style scene or
target. A language change never relabels old prose. The immediate
predecessor's critical language gap still blocks reference writing.

The writing input names mode, instruction, expected_current_draft_id,
optional source_document_id, style_scene_ids (up to 40 prior scenes),
character_ids (up to four, empty allows automatic suggestions), separate_actors
and an optional explicitly selected trial host. The preview contains the exact
fixed messages, chapter body, prior ending, selected examples and execution
choices. Style examples include up to six bounded contiguous samples from the
selected range. Relevance can return several examples from the same chapter.
The resulting fingerprint binds the actual inputs, index snapshot, execution
scope and target. Preview never calls a provider.

POST `/generate` repeats these inputs and requires confirm=true, the exact
expected_fingerprint and generation permission. Reserve the fingerprint before
dispatch. No silent provider fallback, replay of failed/uncertain requests or
automatic paid retries. Revalidate the inputs and permissions surrounding each
model call and before saving the proposal. Reserve every stage and record its
status without storing credentials, private model reasoning or raw errors.

1. One Main planning request evaluates the scene, intended outcome and sources.
2. Up to four optional independent character performance requests each receive
   a single name, that person's attributed historical examples and fixed local
   situation labels. Never pass a full target, private author instruction,
   conversation, another actor's response or the Main plan to a role. These
   creative options are distinct from the preexisting character simulation
   tool. They are not an exhaustive simulation of private character knowledge.
3. One Writer receives the reviewed fixed inputs plus the validated Main
   suggestions and possible performances. The Writer alone composes narration,
   speech and transitions. Suggestions remain noncanon.

Normal execution freezes discussion for Main and roles, writing for a new
scene, or revision for rewriting. The output is an unaccepted scene_draft
Proposal. Only a true target Draft uses kind=draft as a revision baseline.
Source targets retain exact source_document provenance and empty Draft CAS.
Style, usage and preceding excerpts have distinct source refs. Existing
explicit human review and adoption are still required.

## Additional local evidence and retained state

Per-scene rows include bounded explicit kinship and relative-age statements.
The comparison checks shared names or titles and, when resolved, the other
participant. It can miss long-distance pronouns, reversals and disguised
identities. Treat every hit as a possible problem. Show at most four distinct
earlier passages with their exact UTF-16 spans and a target term. No automatic
substitution or promotion to knowledge, fact or character belief is allowed.

Actor situation cues are an ordered list of up to seven early, middle or late
appearances with fixed local labels. They are hints. A historical example may
show how the person reacts but does not locate an object in the current scene.
No raw target, neighboring dialogue, plan or free-form instruction enters the
isolated role messages. A performance may choose silence.

Only the explicitly selected earlier style scenes contribute to paragraph
statistics. Keep all of their Draft pins as style_statistics references. Report
the paragraph count, median length, share of single quoted paragraphs, share
of other paragraphs with quoted material and share up to fifteen characters.
These are punctuation-based descriptions, never selection gates or scores.
Only the chosen bounded style windows become style_excerpt references.

GET /status?fingerprint=... returns the scene-scoped state, current attempt ID,
number of planned and remaining calls, current stage, completed stage names,
incomplete character count and final proposal ID. The scene-scoped /recent
list returns at most ten latest distinct inputs, stage labels, display names,
reference statistics and safe receipt summaries. Opening history never grants
permission. GET /review?proposal_id=...&expected_version=... rechecks the
current unaccepted Proposal version, completed run, project, scene, language,
protected scope and current earlier index. The result includes the exact text
hash, descriptive rhythm, validated public performance suggestions and
possible relationship issues. Earlier evidence can change after a save.

The local proposals.sqlite ledger reserves the input fingerprint and records
each attempt. It stores completed public stage outputs with input and output
digests, never private reasoning, raw provider errors or tokens. When supported
by the trial host, partial final-answer text is copied periodically as incomplete
and cannot be used as a validated stage. The public state progression is
reserved, running and then completed, failed or unknown. A failed or unknown
attempt requires an identical fresh preview, confirm=true, authorize_retry=true
and the exact previous resume_run_id. Only one caller can claim it. Recheck
hashes, schema, permissions and downstream inputs before reusing a completed
stage. Missing or unvalidated work consumes new calls. A running reservation,
including one abandoned by sudden process termination, cannot be reclaimed
by this path. Never auto-retry an uncertain dispatch. Completed runs can be
reopened but cannot dispatch again under the same fingerprint.

## Explicit trial host and CLI

The configured provider is the default. The optional codex_trial path uses
the official local Codex app-server over stdio with an existing ChatGPT
sign-in. Require the specified gpt-6.3-astra selection and a matching provider.
Create a new temporary thread per call, with tools, search and external
integrations disabled. Do not translate the sign-in into a bearer key or read
the token store. This host has its own model parameters and usage accounting.
A plan's remaining allowance and any duplicate billing cannot be inferred
from local receipt counts. The default trial timeout is 3600 seconds per call.

PowerShell example with placeholders for an existing, isolated JSON workspace
and a reviewed ReferenceWritingInput JSON file. The first command is local.

```powershell
python -m apps.cli.reference_trial --workspace WORKSPACE --project PROJECT --scene SCENE --request request.json --output trial --model gpt-6.3-astra
python -m apps.cli.reference_trial --workspace WORKSPACE --project PROJECT --scene SCENE --request request.json --output trial --model gpt-6.3-astra --expected-fingerprint PREVIEW_SHA256 --max-calls 6 --authorize
```

Where a local global instruction file exists, review it and pass its SHA-256
using --approved-global-instructions-sha256 on both commands. This additional
host input may apply independently of the manuscript. Do not authorize an
unreviewed file. For explicit continuation, use a new output folder, the same
preview fingerprint and the flags --resume-run-id and --authorize-retry.
The private trial output may contain preview, receipt, partial text, final
proposal, plain text and local review. Only a completed proposal is actionable.

Only a separately prepared Windows development package can offer this host
over the local API. Check the peer, Host, origin, JSON content type, executable
location under WindowsApps, exact binary hash and applicable global instruction
digest. The marker beside the packaged backend contains no sign-in data and is
not a release asset. Never accept program paths, credentials or arbitrary
commands from the browser. Neither host silently switches to the other.
StoryGraph's independent login callback exposes only an allowlisted diagnostic
code. The callback URL, code, OAuth state and raw responses remain private.
