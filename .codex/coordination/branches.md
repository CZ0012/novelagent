# Branch Map

Use this file to make asynchronous local git work visible. A branch entry does not imply that the branch has been pushed, committed, reviewed, or merged.

## Naming

Preferred format:

```text
codex/sg-123-short-scope
```

Use the existing user-requested branch name if the user asks for one.

## Active And Planned Branches

| Branch | Task | Owner | Base | Scope | Status | Merge target |
| --- | --- | --- | --- | --- | --- | --- |
| `codex/desktop-workbench` | SG-001 | Main Agent | existing branch | Subagent roster and coordination Markdown baseline. | current branch | project default branch when ready |
| `codex/sg-002-real-api-demo-cleanup` | SG-002 | Main Agent | `codex/desktop-workbench` | Coordinate demo cleanup and actual API-backed demonstration flow into implementable workstreams. | ready-for-review | project default branch when ready |
| `codex/sg-002-contract-api-boundary` | SG-002A | Contract Agent | `codex/sg-002-real-api-demo-cleanup` | Confirm existing v1 contracts and FastAPI routes cover the real API demo flow. | ready-for-review | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-002-front-real-api-workbench` | SG-002B | Front Agent | `codex/sg-002-real-api-demo-cleanup` | Remove or isolate frontend sampleData and keep all claimed workspace state API-backed. | ready-for-review | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-002-backend-real-flow` | SG-002C | Backend/API Creation Agent | `codex/sg-002-real-api-demo-cleanup` | Verify persistent JSON workspace routes for project, draft, workflow, candidates, and review. | ready-for-review | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-002-desktop-api-host` | SG-002D | Desktop Creation Agent | `codex/sg-002-real-api-demo-cleanup` | Validate Tauri as a host for the same FastAPI + React workbench and managed backend. | ready-for-review | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-002-docs-runtime-truth` | SG-002E | Docs Creation Agent | `codex/sg-002-real-api-demo-cleanup` | Keep docs honest about CLI, API/Web, desktop source builds, and signed release/update channels. | ready-for-review | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-002-check-real-api-demo` | SG-002F | Check Agent | `codex/sg-002-real-api-demo-cleanup` | Run tests, lint/build checks, contract drift checks, permission checks, and canon-safety checks. | ready-for-review | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-002-review-acceptance` | SG-002G | Review Agent | `codex/sg-002-real-api-demo-cleanup` | Final acceptance review for demo cleanup and real API-backed workflow claims. | planned | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-002-real-agent-docx-test` | SG-002H | Test Creation Agent | `codex/sg-002-real-api-demo-cleanup` | Private smoke test using the local LLM key and user-supplied local DOCX without storing prose. | ready-for-review | `codex/sg-002-real-api-demo-cleanup` |
| `codex/sg-003-proposal-workspace` | SG-003 | Main Agent | `codex/desktop-workbench` | Coordinate Proposal Workspace planning and phased implementation. | done | project default branch when ready |
| `codex/sg-003-proposal-contract` | SG-003A | Contract Agent | `codex/sg-003-proposal-workspace` | Define `proposal_artifact_v1`, API semantics, statuses, provenance, review decisions, and promotion boundaries. | done | `codex/sg-003-proposal-workspace` |
| `codex/sg-003-proposal-store-api` | SG-003B | Backend/API Creation Agent | `codex/sg-003-proposal-workspace` | Implement Proposal Store models and FastAPI routes with versioning and permission gates. | done | `codex/sg-003-proposal-workspace` |
| `codex/sg-003-workflow-proposals` | SG-003C | Workflow Creation Agent | `codex/sg-003-proposal-workspace` | Route future Agent scene/fact outputs into proposal artifacts before promotion. | done | `codex/sg-003-proposal-workspace` |
| `codex/sg-003-front-proposal-inbox` | SG-003D | Front Agent | `codex/sg-003-proposal-workspace` | Add the API-backed Chinese-first `协作草稿箱` UI. | done | `codex/sg-003-proposal-workspace` |
| `codex/sg-003-docs-proposal-workspace` | SG-003E | Docs Creation Agent | `codex/sg-003-proposal-workspace` | Document Proposal Workspace boundaries, promotion paths, and canon safety. | done | `codex/sg-003-proposal-workspace` |
| `codex/sg-003-check-proposal-workspace` | SG-003F | Check Agent | `codex/sg-003-proposal-workspace` | Run proposal tests, lint/build checks, permission checks, and contract drift checks. | done | `codex/sg-003-proposal-workspace` |
| `codex/sg-003-review-acceptance` | SG-003G | Review Agent | `codex/sg-003-proposal-workspace` | Final acceptance review for iterative proposal workspace behavior. | done | `codex/sg-003-proposal-workspace` |
| `codex/sg-004-release-0.1.2` | SG-004 | Main Agent | `codex/desktop-workbench` | Version, package, publish, and verify the 0.1.2 desktop release/update channel. | done | GitHub `main` / release tag `v0.1.2` |
| `codex/sg-004-version-bump` | SG-004A | Release Creation Agent | `codex/sg-004-release-0.1.2` | Synchronize 0.1.2 source versions and release docs. | done | `codex/sg-004-release-0.1.2` |
| `codex/sg-004-release-checks` | SG-004B | Check Agent | `codex/sg-004-release-0.1.2` | Verify tests, lint, Web build, installer build, and local release assets. | done | `codex/sg-004-release-0.1.2` |
| `codex/sg-004-github-release` | SG-004C | Release Creation Agent | `codex/sg-004-release-0.1.2` | Commit, push, tag, and publish GitHub Release assets for v0.1.2. | done | GitHub release `v0.1.2` |
| `codex/sg-004-release-acceptance` | SG-004D | Review Agent | `codex/sg-004-release-0.1.2` | Verify the published GitHub latest release and updater metadata. | done | `codex/sg-004-release-0.1.2` |
| `codex/sg-005-import-structure-draft` | SG-005 | Main Agent | `main` | Project-level imported novel analysis, `project_structure_draft` proposals, explicit apply-to-chapters/scenes, and sidebar project view/edit/create cleanup. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-006 | Main Agent | current branch | Repeat-safe `project_structure_draft` apply semantics, API regression coverage, and Web notice handling. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-007 | Main Agent | current branch | Existing Scene metadata edit route and Web controls for resolving imported structure scenes before writing. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-008 | Main Agent | current branch | Project-scoped Character/Location list APIs and Web POV/location option controls. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-009 | Main Agent | current branch | Existing Chapter metadata edit route and Web controls for correcting imported chapter structure. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-010 | Main Agent | current branch | Complete Web Chapter metadata form coverage for volume, purpose, and status. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-011 | Main Agent | current branch | Complete Web Scene metadata form coverage for outcome, emotional turn, previous scene, and status. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-012 | Main Agent | current branch | Web Scene style constraint editor for Context Pack writing. | done | project default branch when ready |
| `codex/sg-005-import-structure-draft` | SG-013 | Main Agent | current branch | Publish 0.1.6 software release/update assets and push GitHub state. | done | GitHub release `v0.1.6` / project default branch when ready |
| `codex/sg-014-import-hint-prefill` | SG-014 | Main Agent | `codex/sg-005-import-structure-draft` | Web-only imported Scene POV/location hint prefill into explicit Character/Location seed forms. | done | project default branch when ready |
| `codex/sg-014-import-hint-prefill` | SG-015 | Main Agent | current branch | Web-only link-back from newly seeded Character/Location nodes into the current Scene metadata form. | done | project default branch when ready |
| `codex/sg-014-import-hint-prefill` | SG-016 | Main Agent | current branch | Web-only exact match from imported Scene POV/location hints to existing Character/Location canon nodes. | done | project default branch when ready |
| `codex/sg-017-agent-discussion-localization` | SG-017 | Main Agent | `codex/sg-014-import-hint-prefill` | Chinese-first localization coverage plus Agent discussion/selected-text revision into non-canon Proposal Store artifacts. | done | `main` / release tag `v0.1.7` |
| `codex/sg-018-persistent-source-library` | SG-018 | Main Agent | `main` at `643a6bf` | Project-scoped persistent Source Store/API/UI, explicit Agent source selection, atomic fact-draft promotion hardening, and release 0.1.8 validation. | done | `main` / release tag `v0.1.8` |
| `codex/sg-019-language-isolation` | SG-019 | Main Agent | `main` at `5437ad1` | Strict `zh-CN`/`en-US` UI, project output, source-language, Agent prompt, deterministic fallback isolation, v0.1.9 release, and v0.1.10 reader-layout hotfix. | done | `main` / release tags `v0.1.9`, `v0.1.10` |
| `codex/sg-022-reviewable-rewrite` | SG-022 | Main Agent | `main` at `7e7dc76` | Source-to-Agent handoff, explicit input manifest and Draft pinning, exact Draft baseline diff review, dirty lifecycle guards, resizable Source panes, and target-safe retry-safe Draft promotion. | done | `main` / release tag `v0.1.11` |

## SG-002 Branch Notes

- The current workspace is on `codex/desktop-workbench`; SG-002 edits may be developed there until the user asks for physically separate local branches.
- The real-agent smoke input is local and private. Do not commit imported document content, API keys, generated prose, or workspace database files.
- KouriChat configuration was corrected locally to `llm_json_mode=false` because the provider rejected the OpenAI JSON response_format parameter. `deepseek-v4-flash` returned repeated provider busy responses, so the local config now uses the tested working KouriChat model `gpt-4o-mini`.
- If a subtask needs a contract shape change, pause implementation and record a handoff to Contract Agent before changing code.

## SG-003 Branch Notes

- Current implementation is starting on `codex/desktop-workbench` after SG-002 commit `283839a`; physical branch splits can be created later if parallel edits become necessary.
- Proposal artifacts are collaboration records only. They must not become canon, current scene drafts, CandidateFacts, or workflow checkpoints without explicit backend promotion paths and permission checks.
- Phase 1 contract/model/store/API is implemented and covered by focused tests plus full Python `pytest` and `ruff`.
- Explicit promotion/workflow boundaries are implemented: accepted `scene_draft` proposals can promote to Draft Store, accepted `fact_draft` proposals can submit CandidateFacts only from a real source draft, and `scene_generation` can output a `scene_draft` proposal with later steps skipped.
- Web `协作草稿箱` and docs are implemented. Any richer multi-user collaboration, richer editor UX, or deeper desktop smoke coverage should split into SG-004 rather than block SG-003.
- Check/Review stale-version feedback was fixed by requiring `expected_version` on proposal accept/reject routes and Web calls, plus regression coverage.
- Final verification on 2026-06-21: `python -m pytest -q` passed with 108 passed / 1 skipped, `python -m ruff check .` passed, `npm --prefix apps/web run build` passed, `git diff --check` reported no whitespace errors, and local API/Web previews were healthy.

## SG-004 Branch Notes

- Current implementation is still on `codex/desktop-workbench`; the release branch name is recorded for visibility, while the physical branch can stay as-is unless the user asks for branch splitting.
- GitHub publishing for this task means only software release/update synchronization: commit/tag/push plus GitHub Release assets and `latest.json`.
- Local Tauri output uses `StoryGraph Agent_0.1.2_x64-setup.exe`; GitHub Release upload uses normalized `StoryGraph.Agent_0.1.2_x64-setup.exe` and matching `.sig`, matching the existing v0.1.1 release asset convention.
- Local verification for the release commit passed: `pytest`, `ruff`, Web build, version consistency, full installer build, and regenerated 0.1.2 `latest.json`.
- Do not publish local workspaces, canon state, drafts, imported manuscript files, API keys, signing private keys, or generated private prose.

## SG-005 Branch Notes

- Current implementation is on `codex/sg-005-import-structure-draft` from `main` commit `ea19442`.
- Contract Agent scope: add the smallest `project_structure_draft` proposal boundary and explicit promotion/apply semantics.
- Front Agent scope: empty project should guide import/analyze first; the sidebar should show project info with Edit/New controls, not a persistent create form or prominent demo initialization.
- Backend/API Creation Agent scope: project-level imported document analysis may create only a Proposal Artifact; accepted structure proposals can create Chapter/Scene graph nodes through explicit backend apply.
- Check Agent scope: verify no imported manuscript text, API keys, or generated private prose enter Git or coordination files; generation must not write canon facts or CandidateFacts.
- Final verification on 2026-06-22: focused project-structure API tests passed, full `python -m pytest -q` passed with 114 passed / 1 skipped, `python -m ruff check .` passed, `npm --prefix apps/web run build` passed, local browser smoke confirmed no prominent demo initialization and import-first empty workspace copy, and `git diff --check` reported no whitespace errors.

## SG-006 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because SG-006 is a narrow follow-up to the same import-structure apply path.
- Repeated apply must not create duplicate Chapter/Scene canon nodes, CandidateFacts, or unrelated story-bible nodes.
- Existing target ids are reused only when their provenance matches the same structure proposal id and a non-future proposal version; unrelated id collisions remain conflicts.
- Final verification on 2026-07-04: focused project-structure API tests, full Python tests, Ruff, Web build, and diff whitespace checks passed.

## SG-007 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because SG-007 follows the same imported-structure authoring path.
- Scene metadata edits are explicit author operations; they may update an existing Scene node with provenance but must not create CandidateFacts, story-bible nodes, drafts, or proposal artifacts.
- Imported `pov_label` and `location_label` remain hints until the author enters stable `pov_character_id` and `location_id` values.
- Final verification on 2026-07-04: focused project-structure API tests, full Python tests, Ruff, Web build, and diff whitespace checks passed.

## SG-008 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because SG-008 supports the imported-structure scene metadata path.
- Character/Location lists are read-only convenience APIs over existing canon nodes; they must not infer or create story-bible entries from imported labels.
- Web controls should show stable IDs next to display names and keep manual ID entry possible for advanced author workflows.
- Final verification on 2026-07-04: focused project-structure API tests, full Python tests, Ruff, Web build, and diff whitespace checks passed.

## SG-009 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because SG-009 supports the same imported-structure author correction path.
- Chapter metadata edits are explicit author operations; they may update an existing Chapter node with provenance but must not create scenes, CandidateFacts, Drafts, Proposal Artifacts, or unrelated graph nodes.
- Editing a Chapter title does not rename the stable chapter id; IDs remain stable graph refs.
- Final verification on 2026-07-04: focused project-structure API tests, full Python tests, Ruff, Web build, and diff whitespace checks passed.

## SG-010 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because SG-010 completes the Chapter metadata editor introduced in SG-009.
- The frontend should send only supported Chapter metadata fields and explicit author provenance to the existing Chapter PATCH route.
- This task should not alter structure proposal application, scene creation, CandidateFact review, or story-bible seed semantics.
- Final verification on 2026-07-04: full Python tests, Ruff, Web build, and diff whitespace checks passed.

## SG-011 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because SG-011 completes the Scene metadata editor introduced in SG-007.
- Scene outcome, emotional turn, previous scene id, and status are planning metadata used by Context Pack / writing workflows; editing them must remain an explicit author operation with provenance.
- This task should not alter CandidateFact extraction/review or structure proposal application semantics.
- Final verification on 2026-07-04: focused project-structure API tests, full Python tests, Ruff, Web build, and diff whitespace checks passed.

## SG-012 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because SG-012 extends the Scene metadata editor for Context Pack writing.
- Style samples remain soft retrieval guidance; `style_constraints` become hard Context Pack guidance only when the author explicitly edits the Scene metadata.
- This task should not create style samples, CandidateFacts, Drafts, Proposal Artifacts, chapters, or unrelated graph nodes.
- Final verification on 2026-07-04: focused project-structure API tests, full Python tests, Ruff, Web build, and diff whitespace checks passed.

## SG-013 Branch Notes

- Current implementation continues on `codex/sg-005-import-structure-draft` because the user asked to publish the accumulated MVP progress after SG-012.
- GitHub work is only for software release/update distribution: commit/tag/push plus GitHub Release installer, `.sig`, and `latest.json`.
- Do not publish local story workspace data, canon state, drafts, imported manuscript files, API keys, signing private keys, or generated private prose.
- Final verification on 2026-07-04: branch and tag were pushed, GitHub Release `v0.1.6` is latest, assets are uploaded, and the latest updater endpoint returns version 0.1.6.

## SG-014 Branch Notes

- Current implementation is on `codex/sg-014-import-hint-prefill` so post-release MVP work is separated from the v0.1.6 release branch.
- Imported `pov_label` and `location_label` remain non-canon hints. Prefill actions may only update local Web form state; canon Character/Location creation still requires the existing explicit seed buttons and full permission.
- This task should not change `project_structure_draft` apply semantics, CandidateFact review, backend seed contracts, or imported document storage.
- Final verification on 2026-07-04: Web build, Python tests, Ruff, diff whitespace check, and API/Web local smoke passed.

## SG-015 Branch Notes

- Current implementation continues on `codex/sg-014-import-hint-prefill` because SG-015 is a narrow Web follow-up to the imported Scene hint resolution path.
- Character/Location seed buttons remain the only canon write in this flow. Filling Scene `pov_character_id`, `required_characters`, or `location_id` is local form state until the author explicitly saves Scene metadata.
- This task should not change backend seed contracts, structure proposal apply semantics, CandidateFact review, or imported document storage.
- Final verification on 2026-07-04: Web build, Python tests, Ruff, and diff whitespace checks passed.

## SG-016 Branch Notes

- Current implementation continues on `codex/sg-014-import-hint-prefill` because SG-016 completes the same imported hint resolution UI.
- Existing Character/Location matching is exact and uses already-loaded project-scoped canon list APIs. It may only fill local Scene form state; saving the Scene remains an explicit author action.
- This task should not create new backend routes, change seed contracts, alter CandidateFact review, or infer canon facts from imported prose.
- Final verification on 2026-07-04: Web build, Python tests, Ruff, and diff whitespace checks passed.

## SG-017 Branch Notes

- Current implementation is on `codex/sg-017-agent-discussion-localization`, created from `codex/sg-014-import-hint-prefill`, so merging it to `main` carries the previous SG-014 through SG-016 branch state plus the new Agent discussion/localization work.
- Agent discussion may read the current Context Pack, current draft editor text, already-imported local-library snippets, and author-enabled web search snippets. These are inputs to a non-canon Proposal Store artifact only.
- Selected-text revision can generate a full `scene_draft` proposal, but it must not overwrite the current Draft Store draft until the author explicitly accepts and promotes the proposal.
- GitHub synchronization for this branch remains only the software release/update channel: tag, release assets, updater signature, and `latest.json`.

## SG-018 Branch Notes

- Source documents are private local project data. Their full text, API credentials, extracted private prose, workspace databases, and local file paths must not enter Git or coordination Markdown.
- Source Store is a retrieval/provenance layer, not Draft Store, Proposal Store, Candidate Store, Graph Store, Event Log, or canon.
- This task keeps initial format support to TXT, Markdown, and DOCX. Legacy CP936 RTF and PDF/OCR support are planned only after the persistent source boundary is verified.
- GitHub publication remains software release/update distribution only; it does not synchronize local Source Store documents or other novel workspace state.

## Branch Entry Template

```text
Branch:
Task:
Owner:
Base:
Scope:
Changed areas:
Check status:
Review status:
Merge target:
Notes:
```

## SG-023 branch strategy

Branch: `codex/sg-023-complete-author-workbench`
Owner: Main Agent; Front / Contract-Creation / Check agents share disjoint file ownership.
Base: clean `main` at task start.
Scope: approachable bilingual UX, independently loaded locales, Agent presets, concrete defect fixes and real private continuation validation.
Changed areas: Front owns apps/web; Contract/Creation owns preset backend, API and contracts; Main owns documentation/release/private verification; Check starts read-only and coordinates any fixes.
Check status: passed (269 Python, 46 Web, 3 Rust tests; packaged backend and signature verified)
Review status: passed; final English dependency defect fixed and browser resource isolation verified
Merge target: main / GitHub software repository after validation. Agents must not switch the shared checkout or commit other owners' work.

SG-023 delivery: software commit `95aa11f` synchronized to main and integration branch; public v0.1.12 release verified by downloading all assets and comparing bytes. Follow-up documentation records publication evidence; all SG-023 work is complete.

## SG-024 branch strategy

Branch: `codex/sg-024-safe-desktop-update`; base: clean SG-023 delivery commit `8632d81`.
Root owns Web version diagnostics, API health version, docs, version bump and local installation repair. Creation owns desktop lifecycle/NSIS preflight and native tests. Review independently audits lifecycle and packaging. Shared checkout; no agent switches or commits.
Check/review: passed native lifecycle, Web ordering/version diagnostics, generated NSIS hook and executable lock/scope fixtures. Merge target: main; signed0.1.13 local installation and workspace-preservation checks passed.

SG-024 delivery complete: software commit `78c36f7` synchronized to main and repair branch; public v0.1.13 release assets re-downloaded and matched. Final documentation records publication verification.

## SG-025 branch strategy

Branch: `codex/sg-025-novel-editor-workbench`; base: clean `4c8856b`.
Front owns apps/web; Contract/Creation owns backend output-language validation and relevant contracts/tests; Main owns documentation, version/release work and private acceptance; Review and Check inspect independently. Shared checkout, no agent branch switches or commits.
Check/review: passed. Final Python suite 316 passed/1 skipped; 62 Web tests and production-browser acceptance passed. Final package signature, payload/source equality and credential/privacy scans passed. Software commit fc30027 and v0.1.14 are synchronized; public release assets were downloaded and matched. Local story content and credentials remain excluded.

## SG-026 branch strategy

Branch: `codex/sg-026-update-readiness`; base: clean `c60fd93`. Creation owns native readiness and regression fixtures; Front owns stage-aware update errors and Web tests; Main owns docs/version/release and independent verification. Shared checkout; agents do not switch branches or commit. User supplied error identifies Windows sharing violation 32 at the preparation probe; root keeps the live author application untouched.

SG-026 scope addition: Contract/Creation owns outline_language_repair service, two scoped API routes, narrow canon_patch/Graph contract clarification and tests. Front owns graph label coverage and review/apply UI. Main owns isolated provider/browser acceptance and release; Review independently audits transaction, language, provenance and UI scope guards.

SG-026 delivery: all owners frozen, independent review passed and final signed package verified. Final source/build baseline carries 0.1.15 in all 13 version locations. Main publishes only software and signed release assets; no private fixture, story workspace or credential is staged.

SG-026 publication complete: 7715712/tag v0.1.15 synchronized to main and this integration branch. All three public assets re-downloaded and matched; latest channel resolves to stable v0.1.15. Private test fixtures remain ignored.

## SG-027 branch strategy

Branch `codex/sg-027-manuscript-workspace`, base clean ccde8fb. Main owns integration, docs, acceptance and release; Front owns manuscript/Agent workspace; Contract/Creation owns generation and import-to-draft APIs/contracts; Review audits exact text scope, provenance, storage boundaries and user workflow. Shared checkout; no agent branch switching or commits.

SG-027 integration: all product owners frozen. Chapter/scene preview, exact source adoption, reviewed composition and bounded accessible diffs have independent review and production-browser acceptance. Source and sidecar credential scans passed. Main owns final signed package publication; original author workspace and installation remain untouched.

SG-027 publication complete: software 510df35 and tag v0.1.16 synchronized to main and the integration branch. All three public assets match the independently audited signed package byte for byte; latest resolves to stable v0.1.16. Original installation, story workspace and credentials are unchanged.

## SG-028 branch strategy

Branch `codex/sg-028-model-routing-and-imports`, base clean 3e2f917. Shared checkout: Backend owns provider/config/API/task routing and contracts; Front owns settings and import UI wiring; Import owner owns isolated document parser/helpers/tests; Main coordinates, diagnoses source files read-only, tests actual configured Claude Opus 4.6 in an ignored copy, documents and releases. Agents do not switch branches or commit.


SG-028 publication complete: software 5fb634f/tag v0.1.17 synchronized to main and the integration branch. All three public assets match the independently verified package; no original application/workspace changed, no private data published. Protocol compatibility is distinguished from successful structured generation; the documented rejected Anthropic task is not claimed as a successful revision.

## SG-029 branch strategy

`codex/sg-029-longform-collaboration` starts from clean SG-028 source. Shared checkout with disjoint ownership: Planning owns new longform models/services/contract/tests; Semantic Review owns new canon snapshot/review models/services/contract/tests; Front owns apps/web/src; Main owns API/config/context integration, role instructions, documentation and acceptance. Agents must not switch branches or commit independently. No author workspace or credentials enter source or coordination. Model calls use explicitly authorized credentials only in ignored acceptance workspaces, with usage tracked. Software publication is a separate final operation.

SG-031 2026-10-26 ownership on shared codex/sg-029-longform-collaboration: Citation Protocol owns semantic_review.py, citation regression tests, generation_review_v1 and narrow alias paragraphs in role instructions. Scale Review is read-only. Longform Operator alone owns guarded real acceptance execution and ignored recovery controls, initially held pending protocol verification. Main owns coordination, integration/docs, independent acceptance and eventual package rebuild. No agent branch switching or commits.

SG-032 readiness 2026-10-27：共享 codex/sg-029-longform-collaboration，HEAD f4871ac + 未提交Writer Visibility。Review仅授权修复belief guard/回归及API导入隔离lint，现冻结；文档补充仅acceptance/board/handoffs/branches。Main拥有最终回归、Web确认、提交及新包构建。旧已核验59e2721安装器是历史基线。各owner不切分支、不提交、不操作真实规划或付费调用。


Reliable chronology work continues on shared codex/sg-029-longform-collaboration, base a2a6a09 (runtime baseline 6a7d2f6). Creation owns core implementation, Review contracts/docs and independent review. No branch switching or agent commits; Main integrates and rebuilds candidate after validation. Existing novel planning output is not software source and is not modified by this fix.


Final 2026-10-27: codex/sg-029-longform-collaboration contains the completed bounded implementation and acceptance documentation. Runtime ab343b8 is frozen, locally packaged and verified; final changes only record evidence and close coordination. Main owns final documentation commit. No branch switching, additional worktree, remote push or release publication occurred during this closing step.


Deployment 2026-10-27: codex/sg-029-longform-collaboration and v0.2.0 were pushed under explicit user release authorization. The release tag remains at7a7584b; later documentation only records successful publication/install and does not replace release assets or change runtime source.


SG-033 uses codex/sg-033-author-collaboration from clean9a6789c, shared checkout/disjoint files. Root integrates/commits; children do not switch branches or commit. Published v0.2.0 stays the installed baseline until a separately verified newer package/update.

SG-033 closing checkpoint 2026-11-02: codex/sg-033-author-collaboration contains the completed implementation and bounded real trial, with independent full checks and the final source-matched local0.3.0 installer. Children made no commits or branch switches. Main performs the final source/documentation commit; no remote push/tag/release/install in this goal. Published/installedv0.2.0 remains a separately verified baseline.
SG-034 uses local codex/sg-034-main-workspace from 54edbee. Shared checkout with disjoint App/dock, authoring studio, and runtime/tool ownership; Main owns contracts, docs and integration. Main integrates locally after tests.
SG-034 local branch codex/sg-034-main-workspace is integrated and verified. All contributors worked in the shared checkout and Main owns its local commit.

SG-035 prepares the v0.3.0 release on codex/sg-034-main-workspace. Fast-forward main from its existing ancestor, publish the version tag, and verify the GitHub release assets and same-page language controls.
SG-036 uses codex/sg-036-chatgpt-plan from 2c25345. Shared checkout and disjoint scopes; Main owns local commits, version tags and the authorized v0.3.1 GitHub Release.
SG-038 uses codex/sg-038-author-workbench based on efe7a1e, carrying forward SG-037 changes. Shared disjoint scopes, Main integrates and releases 0.4.0 after tests. No separate 0.3.2 release.
SG-039 uses codex/sg-039-main-json-input from cbd1fec. Main integrates the wire correction and release docs; independent reviewers own synthetic tests and minimal safe error mapping. No novel or login artifacts in Git.
SG-040 uses local codex/sg-040-main-live based on 89e4f3d. Provider, turn service, browser and independent QA ownership are disjoint. Root integrates locally. Public channel and installed versions stay 0.4.1; batch publication awaits further author issues.

SG-041 uses codex/sg-040-main-live. Main owns the coordinated commit, fast-forward of main, v0.4.2 tag and signed software release. Test workspaces and credentials remain local.
SG-042 uses codex/sg-042-workbench-layout based on cf5c1a6. Shared checkout, disjoint control/library/outer split ownership; local UI fixes only.
SG-043 uses codex/sg-043-manuscript-continuation from 320efe5. Main owns source migration and integration; Evidence owns semantic review, Rule Checks owns local QA, Recovery owns editor buffers. Shared tree with disjoint modules, local changes only.
SG-043 verified on local codex/sg-043-manuscript-continuation. Shared tree remains available for author trial and review. No merge, push or release.
SG-044 uses local codex/sg-044-narrative-memory from SG-043 shared development tree. Preserve existing uncommitted SG-043 work. Disjoint service, UI and integration ownership. No release or installation.
SG-044 | Local workbench, API, index, author controls and isolated trial complete on codex/sg-044-narrative-memory. Shared source remains unmerged, no release or installed update.
SG-045 uses codex/sg-045-narrative-references with prior SG043/044 local changes preserved. Disjoint parsing, store, web, CLI trial host, sign-in diagnostics and writer integration. Local source only; no publication or install.

SG-045 | codex/sg-045-narrative-references includes the earlier layout, manuscript intake and narrative memory work. Integrate into main for the approved v0.5.0 release. Read-only review and optional database verification require no parallel Git writes.

SG-045 | Fast-forwarded codex/sg-045-narrative-references into main. Pushed main and the annotated v0.5.0 tag atomically. The verification record follows as a documentation-only change.
