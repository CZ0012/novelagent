# Project Agent Instructions

## Scope

These instructions apply to the whole repository.

This repository is being prepared for the StoryGraph Agent project: a long-form fiction writing system driven by structured canon, graph retrieval, draft isolation, human review, and continuity checks.

## Current Phase

The project has moved from instruction and contract setup into MVP implementation.

The current source version is 0.5.0 with Main-Agent author collaboration under
`contracts/authoring_session_v1.md`. Its bounded real author trial is recorded in
`docs/acceptance-0.3.0.md`. Preserve the distinction between a tested candidate,
the published release and an author's installed version. Keep author design, explicit Writer permissions,
exact-Draft evidence and Graph canon separate. Do not infer universal novel
consistency or a newly published update from this limited trial.

The source workbench adds a persistent Main Agent below the manuscript, an
in-process MCP tool registry and packaged writing skills. Its UI and tool
integration checks are separate from the earlier 0.3.0 candidate's literary
trial and from the installed desktop release. See the Main Agent workbench
section of `contracts/authoring_session_v1.md`.

The 0.5.0 manuscript and narrative workbench is governed by
contracts/narrative_memory_v1.md and contracts/manuscript_references_v1.md.
Keep local indexing separate from model dispatch, preserve explicit approval
and versioned evidence for each recovery, and keep book text, trial outputs
and machine-specific connection data out of Git and release assets.

Application source files are allowed when they are explicitly aligned with `docs/architecture.md` and the versioned contracts under `contracts/`. Keep implementation scoped to the StoryGraph Agent architecture and preserve the canon safety rules below.

The MVP can run through the local CLI, FastAPI + React/Vite, a source-built Tauri package or the v0.5.0 Windows GitHub Release. Each release ships an NSIS installer, its Tauri updater signature and latest.json. Local build outputs remain ignored. The historical 0.1.16-to-0.2.0 in-app upgrade was verified for both desktop and bundled backend. Report installation checks separately from artifact and download checks.

The desktop MVP should keep a Chinese-first UI, hide the managed backend console window in packaged Windows builds, use the root `VERSION` as the release version source, expose a signed in-app update check/install path for Tauri builds, and ship reproducible icon assets under `apps/desktop/src-tauri/icons/`.

GitHub synchronization in this repository currently means only the software release/update channel: GitHub Release assets, updater signatures, and `latest.json`. It must not be described as synchronization for local novel workspaces, canon, drafts, imported documents, project settings, or review state.

## Architecture Source

The architecture source of truth is:

- `docs/architecture.md`

Before implementing future work, read that document and the relevant contract files under `contracts/`.

## Multi-Agent Workflow

Codex development subagent role instructions live in:

- `.codex/agents/main_agent.md`
- `.codex/agents/review_agent.md`
- `.codex/agents/check_agent.md`
- `.codex/agents/front_agent.md`
- `.codex/agents/contract_agent.md`
- `.codex/agents/creation_agent.md`

Shared local coordination files live in:

- `.codex/coordination/README.md`
- `.codex/coordination/board.md`
- `.codex/coordination/handoffs.md`
- `.codex/coordination/blockers.md`
- `.codex/coordination/branches.md`
- `.codex/coordination/decisions.md`

Use the Main Agent as the planning and coordination layer. The Main Agent should split work, confirm contract boundaries, assign subagents, and keep all agents aligned with `docs/architecture.md`, `contracts/`, and the coordination files above.

The product/runtime contracts may still mention Context Agent, Writing Agent, Canon Agent, Graph Agent, or QA Agent as StoryGraph workflow modules. Do not treat those contract names as the current Codex development subagent roster unless a task explicitly instantiates one of them as a specialized Creation Agent.

For asynchronous work, agents should update the local Markdown coordination files instead of relying on hidden chat state. Use git branches to make parallel changes visible: record each task branch in `.codex/coordination/branches.md`, prefer branch names like `codex/sg-123-short-scope`, and use handoff records when one agent finds a problem that another owner must fix. Coordination files are planning artifacts only; they must not contain secrets, API keys, private draft prose, or runtime canon state.

## Canon Safety Rules

- The Graph Store is the source of truth for canon state.
- Draft text, generated summaries, imported documents, and model hypotheses must not directly mutate canon.
- Automated extraction may only produce `CandidateFact` records or proposed graph patches.
- A candidate fact becomes canon only after explicit human review.
- Every canon write must have provenance: source scene, source draft, rationale, reviewer decision, and event log entry.
- Vector search may assist retrieval, but it must never override graph canon.

## Contract Rules

- Treat files in `contracts/` as versioned boundaries between agents and future implementation modules.
- Keep contract changes small and explicit.
- When changing a contract, update all affected subagent instructions in the same task.
- Do not silently rename fields, statuses, node labels, edge labels, or report severities.

## Documentation Rules

- Prefer precise Markdown over implementation sketches.
- JSON examples are allowed in contract documents, but they are illustrative unless explicitly marked as required.
- Avoid unrelated code files; implementation should stay scoped to the MVP architecture and versioned contracts.
- When changing local usage, runtime startup, or desktop packaging behavior, update `README.md`, `docs/architecture.md`, `apps/desktop/README.md`, and affected subagent instructions in the same task.
- Keep CLI, API + Web, source-built desktop, and signed release usage instructions distinct. The desktop shell must be documented as a host for the same backend workflow, not as a separate canon-writing path.
- Keep GitHub Release download fallback, source-built local outputs, Tauri updater artifacts, and published signed updater channels distinct. Do not describe a local artifact as an installed auto-update channel unless the signed `latest.json` release path exists.
- The verified Windows updater artifact naming is the NSIS setup executable plus `setup.exe.sig`; do not document a `nsis.zip` artifact unless the build actually produces one.
- Distinguish Tauri updater signing from Windows Authenticode code signing. Tauri updater signatures allow in-app update verification; Authenticode signing is a separate production distribution step.

## Shell And File Writing Notes

This workspace uses PowerShell by default. Distinguish PowerShell from Windows PowerShell when documenting commands.

When writing multi-line raw content from PowerShell in future tasks, prefer single-quoted here-strings so `$`, backticks, braces, Markdown, JSON, YAML, and regexes are not interpolated unexpectedly.
