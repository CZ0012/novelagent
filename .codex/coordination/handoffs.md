# Cross-Agent Handoffs

Use this file when one agent discovers a problem that another agent must address. Handoffs should be concrete, branch-aware, and small enough to act on.

## Open Handoffs

No open handoffs.

## Handoff Template

```text
Task:
From:
Requested agent:
Source branch:
Relevant files:
Problem:
Expected change:
Contract boundary:
Verification:
Unblock condition:
Status:
```

## Closed Handoffs

### SG-003-HANDOFF-001

Task: SG-003D
From: Front Agent
Requested agent: Workflow / Backend Creation Agent
Source branch: `codex/sg-003-front-proposal-inbox`
Relevant files: `apps/web/src/App.tsx`, `apps/web/src/api.ts`, `apps/api/main.py`, `storygraph/stores/proposal_store.py`
Problem: The `协作草稿箱` UI needs explicit backend promotion routes before it can safely expose `转为场景草稿`, `抽取为候选事实`, and `提交 canon review` actions.
Expected change: Add permission-gated backend routes that promote accepted/non-terminal proposal content through existing Draft Store, CandidateFact, and ReviewService boundaries without direct Graph Store writes.
Contract boundary: `proposal_artifact_v1` remains non-canon; promotions must record proposal/version refs in derived audit metadata and preserve existing `candidate_fact_v1` and ReviewService semantics.
Verification: API tests prove proposal create/revise/review does not mutate Graph/Draft/Candidate stores, while explicit promotion routes mutate only their intended stores with required permission gates.
Resolution: Added accepted `scene_draft` proposal promotion to Draft Store, accepted `fact_draft` proposal promotion to pending CandidateFacts from a real source draft, and `scene_generation` `output_target=proposal_workspace`.
Status: closed

## SG-023B — Presets, exact continuation, and provider discovery

Status: closed; independently checked and integrated. Owner: Contract/Creation Agent.

- Added `agent_runtime_v1` and additive Proposal/workflow provenance clarifications.
- Settings persist custom System prompt presets with immutable built-ins and partial-update compatibility; named Chinese concise, balanced, and English precise choices affect creative provider calls only.
- Added `continue_scene`: explicit scoped Draft ID, bounded trailing input excerpt, complete original Draft prefix retained server-side, new reviewable Proposal only.
- Added configured third-party model discovery without automatic switching; provider errors omit raw response bodies and network reasons.
- CLI loads the same workspace provider and preset settings. Existing direct local CLI permissions remain distinct from API permission controls.
- Verification: 35 focused Python tests passed (including 18 new preset/provider/continuation tests); Ruff passed for changed runtime and test files.
- Root owns README, architecture, desktop docs, live private-source testing, release and GitHub delivery. Front Agent owns localized UI controls and explicit continuation action. Check Agent owns independent full-suite validation.
- No private manuscript or credentials were copied into tracked files or coordination.

## SG-023 final integration

Status: closed. Code, acceptance, GitHub source synchronization and v0.1.12 publication complete; remote assets match the locally verified installer/signature/metadata.

The persistent-workspace factory mismatch, stale editor load/save scope, predictable structure-apply partial writes, and English catalog runtime dependency are fixed. Automated checks, production browser validation, private chapter continuation/revision/restart, hidden packaged backend startup, updater signature verification and in-memory tamper rejection passed. Private text stays outside tracked files. Scope and unverified browser download completion are recorded in `docs/acceptance-0.1.12.md`; no hard-crash cross-store transaction or whole-novel benchmark claim is made.

## SG-024 — Partial Windows update repair

Status: closed. Local repair and public v0.1.13 software/update release complete; downloaded assets match verified local package.

Review reproduced the main-before-backend-before-registry failure path and destructor-cleanup gap in pinned Windows updater. Native prepare/cancel gate, bounded managed process shutdown, exclusive replacement probe and exact-install-path NSIS preflight now guard updates. Web uses download/dirty-guard/prepare/install and reports legacy/current/unknown backend versions separately. Check ran 5 maintained installer checks including real lock failure and unrelated same-name process preservation; 8 Rust and 55 Web tests passed, plus 7 API/version regressions. Main verified Chinese/English browser diagnostics, installed 0.1.13 binary/runtime/installation-record consistency, updater signature and untouched author workspace files. Evidence: `docs/windows-update-recovery.md`. No private installation paths or workspace contents enter software release.


## SG-025 — Novel editor verification

Status: closed. Code, production-browser acceptance, independent package verification and public v0.1.14 software release complete. Re-downloaded installer, signature and latest.json exactly match the verified local files.

Front delivered a real folding outline, adjacent Agent and scoped title/metadata edits. Review found stale metadata targeting and malformed language-input cases; owners fixed and rechecked them. Production browser acceptance additionally found nullable planning fields causing ContextPack validation500 for minimal scenes; Creation normalized projections with explicit gaps and kept the complete-generation safety gate. Final Python suite316 passed/1skipped, Web62passed and productionbuild passed. Root verified same-scene dirty preservation, exact saved-Draft continuation/selection proposals, pinned chapter metadata and bilingual/responsive behavior using only isolated synthetic fixtures. No author workspace mutation or external model call in this task.

Final installer: pinned updater signature verified, tampered copy rejected, exact backend/Web payloads match final builds. Native updater guard remains unchanged from verified 0.1.13. Changed source and decoded package credential/private-path scans passed; no user application process was stopped.

## SG-026 — Update preparation sharing violation

Initial finding (resolved below): the installed 0.1.13 client downloads and verifies the update, then fails its native replacement probe with Windows error 32 and restores its managed backend. Installer execution is not reached. This path was introduced by the 0.1.13 safety fix; 0.1.14 did not change it. Creation investigates real PyInstaller parent/child shutdown and probe timing, while Front separates failure stage from recovery outcome. No private paths, credentials or manuscript content belong in tracked records.

SG-026 verification: native transient-sharing retry and reviewed outline language repair are complete. Final validation: 377 Python passed/1 skipped, 75 Web, 11 Rust, 35 real backend lifecycle iterations and 5 real NSIS guard cases. Browser review/apply and an authorized private-copy provider response verified unchanged drafts, IDs and relations. Independent source and decoded-package privacy checks passed, pinned signature verified and tamper rejected. Publishing v0.1.15; running author app and original novel workspace remain untouched.

SG-026 closed: software commit 7715712/tag v0.1.15 and signed public release published. Re-downloaded installer, signature and latest.json match the independently verified local files byte for byte. Latest release metadata is stable v0.1.15 with exactly three software assets. No installed app or original novel workspace was modified. Older clients blocked by preparation require saving work, tray Quit and one manual same-directory installation.

## SG-027 final integration handoff (2026-09-25)

Front delivered manuscript reading/editing, exact selection requests, composition UI and bilingual catalogs; Contract/Creation delivered frozen backend/contracts with 420 distinct tested cases. Review delivered bounded red/green diffs and cleared provenance, CAS, recovery and cross-scope guards. Main completed synthetic browser and authorized isolated private-provider acceptance, including targeted fixes for missing composition application and diff layout overflow. Check independently validates final source, sidecar, signed package and exclusion of private data before publication.


## SG-028 final handoff

All product owners are frozen. Independent reciprocal reviews repaired URL diagnostic leakage, inaccurate rule-based model attribution, explicit-profile fallback, RTF deletion visibility and DOCX entry-name ambiguity. Main verified real files and authorized third-party calls only in ignored copies; malformed model JSON remains a rejected result. Check approved the signed 0.1.17 installer, source/bytecode/assets correspondence and exclusion of credentials and novel workspace data. Main owns software-only publication and public-byte verification.


SG-028 closed after signed release publication and three-asset download comparison. Backend, Front and Import owners completed reciprocal review; Main verified user-facing bilingual behavior and preserved original configuration/data. Check approved final source, sidecar and installer. See docs/acceptance-0.1.17.md for results and protocol limitations.

## 0.2.0 local candidate verification (2026-10-25)

Final backend full regression:755 passed,1skipped. Front245 fulltests plus20focused finaldisplay checks/build passed. Local Windows0.2.0 installer static/signature/tamper/privacy audit and isolatedpersistentbackend/restart smoke passed; no installation orpublication. Source16newruntime modules/75compiledsource matches and7Webassets verified. Offline browser exercised complete21stage bookbundle review/accept/apply and100chapter/200scene directory; fixtures clearly labeled synthetic.

Full real-provider book acceptance remains open under SG-031-BUDGET. Implementation/package evidence is not a substitute for that goal criterion. See docs/acceptance-0.2.0.md; author workspace/key material and generated acceptance outputs remain outside Git.


## 2026-10-25 Front final source and browser follow-up

Front fixed Context evidence, dirty Draft omission, source_changed recovery guidance, explicit Context build/refresh, and large-project inspector layout. Complete frontend259tests passed before the final button/layout additions; latest14focusedchecks/build passed. Main verified the isolated100chapter/200scene UI in Edge: Context action populates approvedplan/budget/seed protection, graph collapsed and expanded keep Context readable. Evidence remains in ignored UI-fixture folder; no real novel quality claim, paid model call, or author workspace mutation from UI test. Role rules mirrored by Main because Front could not write protected coordination files.

## SG-032 readiness handoff — 2026-10-27

Independent Review完成投影、完整作者审查权威、精确编辑授权和checkpoint fail-closed审查；omniscient belief合同偏差经Main授权最小修复，49项定向通过。API测试保留导入前HOME/key隔离且恢复环境，11项及Ruff通过。报告在忽略的 .storygraph/writer-visibility-independent-review-20261027.md。最终全回归、Web确认、新包构建交Main；旧59e2721包不含修改。真实整书50/100章规划，旧Writer v6为局部修正后通过；新隔离只有离线UI/假模型证据，文学目标仍active。未改源计划、未真实调用、未提交。


## Reliable chronology integration handoff

Independent synthetic reproduction confirmed automatic narrative NEXT_SCENE can expose a later event at an earlier parallel Scene entry. Main authorized a bounded shared-helper correction; explicit manual chronology remains authoritative, legacy automatic edges require exact creation/source binding, and reads exclude stale proofs without mutating canon. Creation owns implementation/tests; Review owns matching contracts/docs and independent acceptance. Ongoing noncanon planning remains separate; no private prose, credentials or live runtime state belongs here.

Reliable chronology review handoff: contracts/docs/role guidance synchronized with all four automatic application paths and complete internal fork/join order. Independent synthetic checks verify no future-state projection, both-branch state/knowledge convergence, audited time-edit recovery, unaudited mutation rejection and unchanged unapplied Project-only PLAN snapshot. Scene evidence fingerprint already invalidates old reports when unsafe relations leave actual facts. Narrow parser/provenance issues found during review are resolved. Main owns final whole-suite validation and rebuilt local candidate; no paid call or author-workspace mutation in this software review.


Final handoff, 2026-10-27: Creation/Review work for SG-031 and SG-032 is closed under the bounded acceptance criteria. Main completed mechanical source/currentness reconciliation, independent framework and adjacent-prose review, preserved unsuccessful evidence and prepared local delivery. Runtime source remains ab343b8 and the verified0.2.0 installer is unchanged. No agent has pending model dispatch or source changes. See docs/acceptance-0.2.0.md for exact verification and limitations; private fiction artifacts remain ignored, outside coordination.


Deployment handoff, 2026-10-27: user explicitly requested GitHub delivery and in-app installation. v0.2.0 is now published and actual native upgrade is verified. Main leaves the application running on an isolated acceptance reading workspace; saved model settings and the original workspace are preserved. Public release status documentation supersedes historical unpublished-candidate notes; no runtime code changed in deployment.


SG-033 contract/backend/frontend handoff: new authoring models, versioned CAS store, strict tool loop with isolated fixed-question role simulation, and authoring studio are in the working tree. Main is implementing API/source resolution, approval and writing handoff. Independent tests found and Backend fixed stale-source adoption, dangling references, and missing actor/card dependency invalidation. This is progress evidence, not complete acceptance. Main retains sole paid dispatch under new separate50CNY cap; no model calls have yet been authorized by a runner.

SG-033 Front journal/source handoff, 2026-11-01: inspected the versioned collaboration contract and real project/session-scoped API before implementation. Added explicit newest-first history search with 40-record pages, server next_offset navigation, window/total/more indicators, and exact historical proposal detail. Historical patches remain read-only original records rather than being rebased onto the current design. Source reselection pins the editor's opening session version, requires reload after concurrent change, sends only explicitly checked Source/outline IDs, and leaves Draft pins under server authority. Successful source updates invalidate local Writer/structure previews; backend-projected proposed cards and stale pending proposals remain visible. Stale or unverified proposals cannot be adopted; rejection stays available. No raw JSON author form, model dispatch, backend/API changes, commits, branch changes or publication in this Front task. Full Web suite: 286 passed; TypeScript typecheck and production build passed. Main owns integrated acceptance and any separate paid verification.

SG-033 final handoff — complete, 2026-11-02. All owners are frozen on codex/sg-033-author-collaboration. Main accepts the bounded author trial and final independent checks; pending-only revision, existing-field edits, exact quote tools, explicit current-card review, one within-budget completed-output correction, source/canon/Draft/CAS guards and actual Writer isolation are integrated. Full backend1386pass/1skip, finalWeb291pass+typecheck/build and audited0.3.0 local candidate pass. Original author data and prior budget were not altered. No new release or installed update is claimed. See docs/acceptance-0.3.0.md; real text/receipts/keys never belong in coordination.
SG-034 integration closed. Dock and Studio delivered one project-scoped conversation and structured navigation. Tools delivered the internal MCP, scoped passage input, real structure/review queries and restricted modes. Independent review reproduced cross-chapter navigation and checked the character boundary. Main corrected the real trace parser handoff, missing-scene routing, layout issues found in browser testing, and cited Draft pin removal, then verified the integrated source.

SG-036 implementation handoff. Login and Provider verified encrypted local registration, scoped streaming inference, authorization/quota failure handling and no silent retries. Front integrated explicit consent and session Writer choice with ordinary writing, per-scene overrides, usage controls and inspector navigation. Independent review checked the local HTTP boundary and the UI connection-change race. Main owns integration, verification and release.

SG-038 handoff. Desk extracted the author shell and restoration controls; Connections integrated independent settings recovery and atomic one-click assignment; Memory introduced local author context, searchable message index and independent title state. Main integrated chat navigation, project notebook and same-payer title selection. Browser review used synthetic auth/model/workspace state and its own headless client. No author window capture or paid requests.
SG-039 handoff: the strict synthetic upstream rejected malformed input before parsing and accepted the fixed Main command sequence. The browser consumes only finite backend categories. The original failed session is neither rewritten nor retried.
SG-040 handoff. Provider validated SSE terminal contracts and finite thinking signals; turn worker and UI aligned on provisional/reset/terminal events. Independent browser QA reproduced and verified the welcome footer overflow fix, early real deltas, a dispatched tool and failure/disconnect recovery with synthetic accounts. Root owns final local integration.

SG-041 | Native picker grants a staging binding. Front finalizes the target after the author chooses it. Confirmed file decisions use project/binding/version scope. The Main overview receives only library metadata and approved categories. Check exercises reopen, changes and absence independently from source access.
SG-043 | Rule Checks handed localized bounded detection and legacy analyzer coverage to Main. Evidence handed previous manuscript input pins to the writing and review UI. Recovery handed its new local router to Main. Cross-scope, no-model, scope wording, separate opt-ins and protected refusal are acceptance criteria.
SG-044 | Index handed scoped retrieval and exact phrase impacts to Memory API. Review verified and repaired inverse Event occurrence traversal. Main integrated the one-turn evidence and separate ranking path with UI, validated disclosure and storage boundaries, and retained relevance-first results.
SG-045 | Parser emits ambiguous/explicit/inferred reference records and a versioned parser generation. Store invalidates exact revision snapshots on Draft commit, graph/alias edits and corrections. UI uses separate full explorer and prior-only writer rosters. Main integrates local preview and one-shot dispatch. Trial CLI is explicitly selected, not an authentication fallback in desktop or API.

SG-045 | Relationship extraction handed bounded UTF-16 lead comparisons to the reference store. Main integrated the preflight and exact-Proposal recheck, stage recovery, role display and recent runs. The source and Windows build share these gates. The local opt-in host configuration stays out of release assets.
