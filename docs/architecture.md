# 基于图数据库的长篇小说 Agent 框架设计方案

> 目标：设计一个专门服务于长篇小说创作的 Agent 系统，使其能够长期维护世界观、人物关系、势力结构、时间线、伏笔、文风与叙事节奏，避免普通 RAG/记忆库在长文本创作中快速污染、冗余和失控。

---

## 0. 项目代号

**StoryGraph Agent**

一个面向长篇小说创作的图数据库驱动 Agent 框架。

核心理念：

> 不把“小说全文”当作记忆，而把“小说世界状态”建模为可查询、可验证、可回滚的结构化图谱。

---

## 1. 背景判断

目前大多数 AI 小说写作工具仍主要依赖以下模式：

1. 直接调用 LLM 续写。
2. 使用大纲、角色卡、世界观卡片作为上下文。
3. 使用向量数据库检索历史片段。
4. 人工维护“故事圣经”或 Codex。

这些方法对短篇、单章、局部润色有效，但在长篇小说中会暴露明显问题：

- 上下文窗口不足。
- 向量检索容易召回语义相似但叙事状态错误的内容。
- 角色关系、秘密、人物知识边界难以稳定维护。
- 世界规则、地点状态、势力格局容易漂移。
- 文风、叙述视角、人物口吻难以跨几十万字保持一致。
- 普通记忆库会被废稿、推测、临时设定、重复摘要污染。

因此，本项目的关键不是“让 LLM 多记一点”，而是建立一个**叙事状态管理系统**。

---

## 2. 设计目标

### 2.1 产品目标

StoryGraph Agent 应该帮助作者完成：

- 长篇小说世界观管理。
- 角色、势力、地点、事件关系维护。
- 章节/场景规划。
- 场景级正文生成。
- 伏笔埋设与回收追踪。
- 时间线与因果链检查。
- 人物知识边界检查。
- 文风一致性维护。
- 草稿事实抽取与人工确认。
- 多轮修订与版本回滚。
- 中文优先、可切换 `zh-CN` / `en-US` 且与项目正文语言解耦的本地作者工作台界面。
- 清晰区分当前可用的 CLI / API + Web 工作台、源码构建桌面包，以及已发布的 Tauri updater 签名桌面安装器。
- 桌面版应让作者不必理解开发环境即可启动本地后端、打开写作工作台、管理本地项目数据，并通过程序内更新通道获得新版。

### 2.2 工程目标

系统应满足：

- 可本地运行。
- 模块化，方便 Codex 分阶段实现。
- 图数据库与向量库解耦。
- 正文、摘要、事实、风格样本分层存储。
- 所有 canon 变更可追溯来源。
- 自动生成内容不得直接污染 canon。
- 支持人工审阅后写入正式设定。
- 当前 MVP 必须明确标注本地可用入口、源码构建桌面包和已发布签名更新通道之间的差异。
- 可安装桌面版必须复用同一本地 API、工作流引擎、Graph Store、Draft Store 和 ReviewService，不得另建一套 canon 写入逻辑。
- 应维护单一明确版本号来源，并同步到 Python、Web、Tauri/Rust 和前端显示。
- 桌面 updater 必须使用签名 artifact 和明确 release endpoint；更新安装不得绕过后端 canon/review 边界。
- GitHub 同步在当前项目中只表示软件发布/更新通道，不表示本地小说 workspace、canon、草稿、导入文档、项目设置或审阅状态同步。
- Windows 桌面包启动本地后端时不得显示额外空控制台窗口，后端输出应进入日志。
- 桌面图标、品牌资源和本地化文案属于桌面/前端体验层，不得引入 canon 数据路径。

---

## 3. 非目标

MVP 阶段不追求：

- 一键生成完整百万字小说。
- 完全自动替代作者决策。
- 复杂多人协作编辑器。
- 商业级排版出版流程。
- 复杂 UI。
- 对所有小说类型通用的完美写作模型。

MVP 应优先做成一个**本地引擎 + API + CLI + Web UI + 桌面宿主** 的创作引擎。桌面版不应另起一套逻辑，而应作为同一本地 API 与工作流引擎之上的桌面工作台。

项目对作者公开的使用方式应表述为：

- CLI 本地工作区，用于持久化 demo、图谱种子、场景流程和待审事实。
- FastAPI + React/Vite Web 工作台，用于本地浏览器中的写作、Context Pack 检查和人工审阅。
- Tauri 桌面应用，可从源码构建本地 Windows 可执行文件、NSIS 安装器和 updater artifact；仓库不提交签名 release 二进制。
- 签名发布通道，通过 [v0.3.0 GitHub Release](https://github.com/CZ0012/novelagent/releases/tag/v0.3.0) 提供 NSIS 安装器、匹配的 `setup.exe.sig` 与 `latest.json`，供程序内更新检查与安装使用。已实际验证从 0.1.16 在软件内升级至 0.2.0，并核对桌面与捆绑后端版本；源码构建输出与已发布资产仍分别记录。该版本具有 Tauri updater 签名，尚无 Windows Authenticode 代码签名。小说数据与模型连接配置保留在本地，不随 GitHub 发布或更新分发。

其中 GitHub Release 只负责软件 release 资产分发，不承载小说项目数据同步。当前已验证的 Windows updater artifact 命名是 NSIS setup executable 加 `setup.exe.sig`，不是 `nsis.zip`。

---

## 4. 核心架构

```text
┌───────────────────────────────────────────────┐
│        Author / Editor / Desktop Workbench     │
└───────────────────────┬───────────────────────┘
                        │
┌───────────────────────▼───────────────────────┐
│              LangGraph Orchestrator            │
│ 工作流状态、节点调度、HITL 中断、任务路由       │
└───────┬───────────────┬───────────────┬───────┘
        │               │               │
        ▼               ▼               ▼
┌─────────────┐ ┌─────────────┐ ┌─────────────┐
│ Graph Store │ │ Vector Store│ │ Draft Store │
│ Canon 状态  │ │ 语义检索    │ │ 正文/版本   │
└──────┬──────┘ └──────┬──────┘ └──────┬──────┘
       │               │               │
       ▼               ▼               ▼
┌───────────────────────────────────────────────┐
│              Context Pack Builder             │
│      写作前构造场景上下文包，而非全文回忆       │
└───────────────────────┬───────────────────────┘
                        ▼
┌───────────────────────────────────────────────┐
│        StoryGraph Writing Agent Modules        │
│ Plot / Character / World / Style / Scene / QA │
└───────────────────────┬───────────────────────┘
                        ▼
┌───────────────────────────────────────────────┐
│              State Extraction Layer           │
│      从草稿中抽取事实变更、矛盾、伏笔等        │
└───────────────────────┬───────────────────────┘
                        ▼
┌───────────────────────────────────────────────┐
│             Human Review / Canon Commit       │
│       人工确认后写入正式图谱，支持回滚         │
└───────────────────────────────────────────────┘
```

实现原则：

- LangGraph 负责**长流程编排**：规划、上下文构建、写作、检查、抽取、人工审阅、提交或回滚。
- 图数据库负责**canon 真相源**：角色关系、知识边界、秘密、伏笔、地点状态、事件因果。
- Draft Store 负责**文本与版本**：正文、废稿、修订、作者批注。
- Source Store 负责**项目资料与来源追踪**：持久保存来源元数据和抽取文本，只有作者显式选择后才能进入 Agent 输入；它不是 canon 或 Draft Store，初版也不保存原文件字节。
- Proposal Store 负责**非 canon 协作产物**：Agent 与作者共同修改的场景草稿提案、事实草稿提案、场景重建和 canon patch 提议。
- Vector Store 负责**相似性辅助**：风格样本、情绪节奏片段、历史场景摘要。
- StoryGraph Writing Agent 不直接写入 canon，只能提出 `CandidateFact` 或 `GraphPatch`，经人工审阅后提交。

---

## 5. 数据分层

### 5.1 Graph Store：叙事状态图谱

图数据库只保存结构化叙事状态，不保存整章正文。

适合保存：

- 人物。
- 地点。
- 组织/势力。
- 物品。
- 事件。
- 秘密。
- 伏笔。
- 世界规则。
- 场景。
- 章节。
- 时间线。
- 人物关系。
- 人物知识状态。
- 因果关系。

### 5.2 Draft Store：正文与版本

保存：

- 小说正文。
- 章节草稿。
- 场景草稿。
- 修订版本。
- 废稿。
- 作者批注。

Draft 的稳定 ID 也是 Proposal 审阅基线。除了当前场景最新草稿读取，后端提供精确作用域读取 `GET /projects/{project_id}/scenes/{scene_id}/drafts/{draft_id}`：至少需要本地 read permission，且 Draft 的 `project_id`、`scene_id` 必须同时与路径一致；缺失、跨项目或跨场景统一 fail-closed 为 not-found，不泄露正文或 metadata。该路由按 ID 返回原始历史版本，包括已标记 discarded 的 Draft，不得替换成最新版本。工作台在 Agent 请求中包含已保存 Draft 时还会提交清单所示的 `included_draft_id`；后端向 provider 发送的 Draft、提案记录的唯一 Draft source ref 与清单 ID 必须完全相同，不能在请求执行时偷换成较新的 Draft。

推荐：SQLite/PostgreSQL + 文件系统。

### 5.3 Proposal Store：协作草稿与提案

保存所有尚未进入 Draft Store、Candidate Store 或 Graph Store 的协作产物：

- `scene_draft`：场景正文提案，可由 Agent 生成或作者导入/编辑。
- `fact_draft`：事实抽取提案，必须引用真实来源草稿后才能提交 CandidateFact。
- `scene_rebuild`：重建场景结构、节奏、冲突或视角的计划。
- `canon_patch`：对 canon 图谱的拟议修改，不能直接写入 Graph Store。
- `outline_draft`：大纲、章节或场景计划草稿。

Proposal Artifact 使用 `proposal_artifact_v1`，保存 `source_refs`、`target_refs`、`provenance`、`version`、`review_decision` 和 `derived_refs`。作者和 Agent 的每次修改都应产生新版本。跨语言内容版本必须原子重写完整 `title` 与 `body`，不能只改 `content_language`；状态、审阅决定与 derived-ref 版本保留前一版本快照。legacy 未知语言提案只有经过完整内容修订才能获得已确认语言，不能通过状态迁移或项目当前语言伪确认。

审阅 `scene_draft` 时，客户端从所选 Proposal 版本的 `source_refs` 解析 Draft 基线：恰好一个唯一 `kind = draft` ID 才能通过精确 Draft 路由读取；零个表示没有记录基线，多个表示多义，二者都不得静默回退到当前/最新草稿。客户端可据此对原文逐字计算双语安全的 diff，并用 `/versions` 展示内容和状态历史；diff 结果、展开状态和未保存 dirty 状态只存在客户端内存，不进入 Proposal/Draft/Source/Graph/Workflow 等 store，也不翻译任一侧文本。

边界：

- Proposal Artifact 不是 canon，也不是当前场景草稿。
- 接受 Proposal Artifact 只表示作者接受该协作提案，不等于写入 canon。
- `scene_draft` 只有经过显式 promotion API 才能进入 Draft Store。
- `scene_draft` promotion 请求始终显式携带 `scene_id`。Proposal 若声明一个唯一 Scene target，请求必须匹配；声明多个不同 Scene target 属于多义；零 target 的 legacy Proposal 才可兼容使用显式请求 Scene。目标不一致、多义或越界必须在任何 Draft/derived-ref 写入前返回 `409`，失败不产生部分写入。
- 已有且仅有一个合法 Draft derived ref 的重复 promotion 返回同一 Draft 与当前 Proposal，不创建新版本；即使丢失首次响应后的原样重试仍携带派生前 `expected_version`，也应在完整状态/类型/语言/目标/作用域校验后走此幂等返回，而不是仅因版本旧而拒绝。多条 derived Draft ref，或引用缺失、跨项目、跨场景 Draft，均返回 `409`，不得另建替代草稿。
- 初次提升在单个 API 进程内串行。若 Draft 已创建而 derived-ref 调用同步失败，后端先确认该引用是否实际提交；未提交时仅补偿删除本次创建且仍完全一致的 Draft，再返回失败，不能留下孤儿。两个 SQLite Store 之间仍无跨库 2PC，进程或机器在提交间隔硬崩溃的恢复保留给后续对账任务，但普通同步错误和并发重试不得借此留下部分写入。
- `fact_draft` 只有在提供真实 Draft Store `source_draft_id` 时，才能通过 ReviewService 提交 pending CandidateFact。
- CandidateFact promotion 与最终 canon commit 都必须执行项目归属校验：来源场景、既有 subject/object、目标关系及关系两端只能属于 `CandidateFact.project_id`；新建节点/关系由受信任提交路径补齐同一 `project_id`，显式冲突则整批原子拒绝且不产生 Candidate、Graph 或 Event Log 部分写入。
- CandidateFact 审阅决策使用 pending compare-and-set；并发接受/编辑/拒绝/延后只能有一个胜者。同步 graph commit 失败时仅在审阅记录仍等于本次写入值时补偿回原 pending。Neo4j 内一次候选提交的 node/relation delta 与全部 provenance events 必须位于同一个 write transaction；SQLite Candidate Store 与外部 Neo4j 之间仍无跨库 2PC，进程在两阶段之间硬崩溃的极端情况需要后续对账恢复任务处理。
- Rejected proposal 不能派生 Draft、CandidateFact 或 Graph 写入。

推荐：SQLite JSON payload store，主键为 `(id, version)`，列表默认只返回每个 proposal 的最新版本。

### 5.4 Source Store：项目资料与来源追踪

Source Store 按 `project_id` 持久保存作者导入的 Source Document，边界由 `source_document_v1` 定义。当前接受 TXT、Markdown、DOCX 和 RTF 纯文本抽取，并保存稳定 ID、标题、规范化相对路径、media type、语言、原文件字节数与 `checksum_sha256`、抽取状态、字符数、warning/error、provenance 与时间戳。

本地 Web/Tauri 客户端负责从用户选择的文件抽取文本，并把 `extracted_text` 与 metadata 通过 JSON 提交给同一本地 FastAPI；初版 Source Store 不保存原文件字节。资料列表只返回不含 `extracted_text` 的 summary；只有同项目详情读取和作者显式选择的后端 Agent/结构分析可以取得全文。绝对本地路径、全文、API key 和私有资料不得进入 proposal ref、workflow event、协调 Markdown、日志或 Git。

边界：

- Source Document 是本地私有来源资料，不是 canon、Draft、Proposal、CandidateFact、Style Sample、Event Log 或 workflow checkpoint。
- Source Document 不能替代 `candidate_fact_v1` 要求的真实 `source_draft_id`；事实提取仍需经过 Draft Store、pending CandidateFact 和 ReviewService。
- 跨项目来源 ID 必须拒绝且不得泄露元数据或文本。
- Source Store 文档默认不进入任何 Agent 输入；Agent 讨论只解析作者本次显式选择的 `source_document_ids`，结构分析则只解析路由路径中指定的单个 ready Source Document ID。
- “交给 Agent”只在客户端临时选择该稳定 Source Document ID 并导航到 Agent 面板；它不复制 `extracted_text`，不写任何 store，不触发模型/提案/草稿动作，也不自动改变跨语言策略。真正发送时仍由作者确认清单并让后端按 ID 解析。
- `source_document` 是新持久来源的 ProposalRef kind；旧 `imported_document` 只作为不可解析的 legacy opaque provenance 保留。
- 归档只使文档退出活动资料库和 Agent 解析，不删除本地内容；初版不提供 delete API。

#### 5.4.1 语言边界

语言权威边界由 `contracts/language_policy_v1.md` 定义：

- `ui_locale` 是 Web/Tauri 客户端本地显示偏好，只支持 `zh-CN` / `en-US`，默认 `zh-CN`；它不属于项目，也不得写入任何 story/canon store。
- `Project.language` 是项目正文及新 Agent 输出的权威语言，只支持 `zh-CN` / `en-US`。
- `output_language` 由后端在生成或 workflow 开始时从 `Project.language` 派生并冻结，不是第三个用户偏好，也不能被作者指令或来源资料覆盖。
- `SourceDocument.language` 是来源自身的 canonical BCP 47 tag；`und` 可保存但在任何跨语言策略下都不得进入模型，必须由作者先明确标注。
- 默认 `cross_language_policy = project_only`；只有作者在同一请求中显式选择稳定来源 ID 和 `explicit_reference` 才能引用已知、合法、不同语言的资料。该动作不翻译资料，也不改变输出语言。
- `ContextPack.output_language`、`Draft.content_language`、`ProposalArtifact.content_language`、`WorkflowRun.output_language`、`StyleSample.language` 和 `ContinuityReport.output_language` 保存合同规定的语言快照；项目改语言只影响未来输出，不重写历史数据。
- legacy Context Pack、Draft、Proposal Artifact、WorkflowRun、StyleSample 或 ContinuityReport 缺少快照时保持可读，projection 必须明确标记推导值；新建 pack、版本、run、sample 或 report 必须持久化快照，不能改写旧文本或旧报告来完成迁移。

### 5.5 Vector Store：语义检索

保存：

- 风格样本 embedding。
- 场景摘要 embedding。
- 已完成正文片段 embedding。
- 人物口吻样本 embedding。
- 相似情绪/节奏片段 embedding。

注意：向量库只负责“相似性”，不负责 canon 判断。

MVP 可先使用本地确定性风格样本检索：将作者显式提供的风格片段保存到 SQLite，并用项目、POV、语气、对白风格、标签与词汇重叠做稳定排序。真实 embedding 后端（LanceDB / Chroma / pgvector）应作为后续可替换 adapter 接入，不应改变 graph canon 规则。

### 5.6 Event Log：可回滚变更流

保存每一次 canon 更新：

```json
{
  "event_id": "evt_001",
  "source": "scene_012_draft_v3",
  "operation": "CREATE_RELATION",
  "target": "Character:A -> KNOWS_SECRET -> Secret:X",
  "confidence": 0.91,
  "status": "pending_review",
  "created_at": "2026-06-10T12:00:00Z"
}
```

---

## 6. 图数据库模型

### 6.1 节点类型

#### Project

表示一部小说项目。

字段：

- id
- title
- genre
- language
- target_length
- narrative_pov
- style_profile_id

其中 `language` 的语义是 `language_policy_v1` 中的项目内容语言，不是 UI locale 或 Source Document language。新项目只允许 `zh-CN` / `en-US`。

#### Character

人物。

字段：

- id
- name
- aliases
- gender
- age
- role
- personality
- desire
- fear
- wound
- public_identity
- hidden_identity
- current_status
- arc_stage

#### Organization

组织/势力。

字段：

- id
- name
- type
- goal
- ideology
- resources
- territory
- current_status

#### Location

地点。

字段：

- id
- name
- type
- parent_location_id
- description
- atmosphere
- current_status
- rules

#### Item

重要物品。

字段：

- id
- name
- type
- owner_id
- ability
- limitation
- current_location_id
- current_status

#### Event

故事事件。

字段：

- id
- name
- event_type
- timeline_position
- summary
- cause
- consequence
- visibility
- status

#### Scene

场景。

字段：

- id
- chapter_id
- scene_index
- title
- pov_character_id
- location_id
- timeline_position
- goal
- conflict
- outcome
- emotional_turn
- draft_id

#### Chapter

章节。

字段：

- id
- volume_index
- chapter_index
- title
- summary
- purpose
- status

#### Secret

秘密。

字段：

- id
- content
- holder_id
- truth_status
- reveal_plan
- revealed_at_scene_id

#### Foreshadowing

伏笔。

字段：

- id
- seed_scene_id
- payoff_scene_id
- clue_text
- hidden_meaning
- status
- importance

#### WorldRule

世界规则。

字段：

- id
- domain
- rule
- examples
- exceptions
- severity

#### StyleProfile

文风画像。

字段：

- id
- name
- pov
- tense
- sentence_rhythm
- diction
- metaphor_style
- dialogue_style
- banned_patterns

---

### 6.2 边类型

#### 人物关系

```text
(Character)-[:KNOWS]->(Character)
(Character)-[:LOVES]->(Character)
(Character)-[:HATES]->(Character)
(Character)-[:LOYAL_TO]->(Character|Organization)
(Character)-[:BETRAYED]->(Character|Organization)
(Character)-[:FAMILY_OF]->(Character)
(Character)-[:MENTOR_OF]->(Character)
(Character)-[:RIVAL_OF]->(Character)
```

边属性：

- strength: -1.0 到 1.0
- public_status
- private_status
- since_event_id
- last_changed_scene_id

#### 知识边界

```text
(Character)-[:KNOWS_SECRET]->(Secret)
(Character)-[:BELIEVES_FALSELY]->(Secret|Event)
(Character)-[:SUSPECTS]->(Secret|Character|Organization)
(Character)-[:HIDES_FROM]->(Secret|Character)
```

这是长篇小说最关键的图谱能力之一。

#### 空间与归属

```text
(Character)-[:LOCATED_AT]->(Location)
(Organization)-[:CONTROLS]->(Location)
(Item)-[:LOCATED_AT]->(Location)
(Item)-[:OWNED_BY]->(Character|Organization)
(Location)-[:PART_OF]->(Location)
```

#### 事件与因果

```text
(Event)-[:CAUSES]->(Event)
(Event)-[:CONSEQUENCE_OF]->(Event)
(Character)-[:PARTICIPATED_IN]->(Event)
(Event)-[:OCCURRED_AT]->(Location)
(Event)-[:OCCURRED_IN_SCENE]->(Scene)
```

#### 伏笔

```text
(Foreshadowing)-[:SEEDED_IN]->(Scene)
(Foreshadowing)-[:POINTS_TO]->(Secret|Event|Character|Item)
(Foreshadowing)-[:PAID_OFF_IN]->(Scene)
```

#### 章节结构

```text
(Project)-[:HAS_CHAPTER]->(Chapter)
(Chapter)-[:HAS_SCENE]->(Scene)
(Scene)-[:NEXT_SCENE]->(Scene)
```

---

## 7. 事实状态分类

为了防止记忆污染，所有事实必须有状态。

```text
CANON          已确认设定，可用于强约束
DRAFT_FACT     草稿事实，待确认
HYPOTHESIS     模型推测，不可作为强约束
CONFLICT       与现有 canon 冲突
DEPRECATED     已废弃设定
STYLE_SAMPLE   文风样本
```

任何自动抽取结果默认进入 `DRAFT_FACT`，必须经 Human Review 才能进入 `CANON`。

---

## 8. 单 Agent 能力模块设计

本项目只包含一个核心 Agent：**StoryGraph Writing Agent**。它是面向作者的长篇小说辅助写作 Agent，负责理解作者意图、调用工具、组织写作流程、生成文本、检查连贯性，并把候选状态变更提交给作者审阅。

下列内容都是 StoryGraph Writing Agent 在 LangGraph 中拆分出来的**能力模块 / 工作流节点 / 子流程**。每个模块都应有明确输入、输出 schema、可观察日志和可测试行为。

推荐将整体工作流拆成几个 LangGraph 子流程：

- `planning_flow`：故事圣经、卷/幕/章节/场景规划。
- `scene_generation_flow`：构建 Context Pack、生成场景、连贯性检查、修订。
- `state_review_flow`：状态抽取、候选事实生成、人工审阅、canon commit。
- `style_flow`：风格画像、风格样本检索、文风漂移检查。

### 8.1 Intent Router / Director Node

意图理解与任务编排节点。

职责：

- 接收作者意图。
- 判断当前任务类型：规划、写作、修订、检查、查询、审阅。
- 决定需要查询图谱、向量库、正文库还是调用 LLM。
- 选择进入哪个 LangGraph 子流程。
- 汇总输出给作者。

### 8.2 Plot Planning Module

剧情规划能力模块。

职责：

- 维护卷、幕、章节、场景结构。
- 设计冲突升级。
- 检查因果链。
- 规划高潮、反转、伏笔回收。

### 8.3 Character Consistency Module

人物一致性能力模块。

职责：

- 管理人物欲望、恐惧、创伤、弧光。
- 检查人物行为是否符合当前动机。
- 维护人物关系变化。
- 维护人物知道/不知道什么。

### 8.4 World Consistency Module

世界观一致性能力模块。

职责：

- 管理地点、势力、历史、规则。
- 检查世界规则冲突。
- 维护势力格局和资源分布。

### 8.5 Style Module

文风能力模块。

职责：

- 提取风格画像。
- 检查文风漂移。
- 提供场景写作风格提示。
- 维护人物对白口吻。

### 8.6 Scene Writing Module

场景写作能力模块。

职责：

- 只负责当前场景正文。
- 不直接更新 canon。
- 必须基于 Context Pack 写作。
- 输出正文和简短创作说明。

### 8.7 Continuity Check Module

连贯性检查能力模块。

职责：

- 检查时间线矛盾。
- 检查人物不可能知道的信息。
- 检查地点状态矛盾。
- 检查关系状态矛盾。
- 检查伏笔是否遗漏或误回收。

### 8.8 State Extraction Module

状态抽取能力模块。

职责：

- 从新草稿中抽取候选事实。
- 抽取关系变化。
- 抽取秘密揭露。
- 抽取地点/物品状态变化。
- 抽取新伏笔和已回收伏笔。
- 输出结构化 JSON。

### 8.9 Revision Module

修订能力模块。

职责：

- 根据连贯性检查报告修订正文。
- 根据文风检查报告统一文风。
- 根据作者反馈局部改写。

---

## 9. 写作流程

### 9.1 新建项目

```text
用户输入：小说类型、主题、目标字数、叙述视角、文风参考。
系统生成：Project、初始 StyleProfile、初始世界设定、主角设定。
```

### 9.2 创建故事圣经

系统帮助作者建立：

- 核心主题。
- 主线冲突。
- 主角欲望。
- 反派目标。
- 世界规则。
- 主要势力。
- 主要地点。
- 初始人物关系。

### 9.3 规划章节

Plot Planning Module 生成：

- 卷结构。
- 幕结构。
- 章节目标。
- 每章冲突与转折。
- 关键伏笔。
- 关键揭示点。

### 9.4 写作前构建 Context Pack

每次写场景前，系统生成一个紧凑上下文包。

示例：

```yaml
contract_version: context_pack_v1
project_id: project_001
output_language: zh-CN
scene_id: scene_014
chapter_id: chapter_007
pov_character_id: character_linj
location_id: location_old_bell_tower
timeline_position: 暴雨夜，王城政变后三日
scene_goal: 林烬寻找失踪的密信
conflict: 钟楼已被银鸦会控制
required_characters:
  - character_linj
  - character_helianya
active_relationships:
  - 林烬不信任赫连鸦
  - 赫连鸦暗中保护林烬
knowledge_boundaries:
  - character_id: character_linj
    knows:
      - 密信可能藏在钟楼
    does_not_know:
      - 赫连鸦是其母亲旧部
    falsely_believes: []
    suspects: []
    hides: []
    source_refs:
      - graph_knowledge_linj_014
  - character_id: character_helianya
    knows:
      - 密信内容指向王室血统秘密
    does_not_know: []
    falsely_believes: []
    suspects: []
    hides:
      - 自己曾效忠林烬的母亲
    source_refs:
      - graph_knowledge_helianya_014
must_include:
  - 钟声异常提前响起
  - 林烬发现半枚黑色火漆
must_not_violate:
  - 林烬此时不能知道自己的真实身世
  - 银鸦会不能公开暴露首领身份
style_constraints:
  pov: 第三人称有限视角
  tense: null
  tone: 冷峻、克制、带隐约诗性
  sentence_rhythm: 长短句交替
  diction: 克制、具体
  dialogue_style: 短句，含潜台词
  banned_patterns: []
unresolved_foreshadowing: []
relevant_world_rules: []
previous_scene_summary: null
retrieved_style_samples: []
missing_context: []
provenance:
  graph_query_ids: []
  draft_refs: []
  style_sample_refs: []
  author_instruction_refs: []
  built_at: "2026-06-17T00:00:00Z"
budget:
  target_tokens: 4000
  estimated_tokens: 600
  priority_order: [P0, P1, P2, P3, P4, P5, P6, P7]
  dropped_items: []
```

### 9.5 生成场景草稿

Scene Writing Module 只根据 Context Pack 和必要的风格样本生成正文。

输出：

- 场景正文。
- 场景摘要。
- 情绪转折。
- 自检说明。

### 9.6 连贯性检查

Continuity Check Module 读取：

- Context Pack。
- 生成草稿。
- 相关 canon 图谱。
- 相关历史场景摘要。

输出：

```json
{
  "contract_version": "continuity_report_v1",
  "project_id": "project_001",
  "output_language": "zh-CN",
  "scene_id": "scene_014",
  "draft_id": "draft_014_v3",
  "context_pack_id": "context_scene_014_v1",
  "status": "needs_revision",
  "summary": "草稿让视角人物提前得知了受限信息。",
  "issues": [
    {
      "id": "issue_001",
      "issue_type": "knowledge_boundary_violation",
      "severity": "high",
      "description": "林烬在本场景中推断出赫连鸦与其母亲有关，但当前 canon 中他尚无足够线索。",
      "violated_nodes": ["character_linj", "secret_lineage"],
      "evidence": [
        {
          "kind": "draft_text",
          "ref": "draft_014_v3",
          "quote": "他终于明白了自己的血脉来源。",
          "note": "这超出了当前场景允许的人物知识边界。"
        }
      ],
      "suggestion": "改为林烬只注意到赫连鸦对旧王徽记反应异常。",
      "blocking": false
    }
  ],
  "checked_dimensions": ["knowledge_boundary", "timeline", "location_state"],
  "provenance": {
    "graph_query_ids": [],
    "context_pack_ref": "context_scene_014_v1"
  },
  "created_at": "2026-06-17T00:00:00Z"
}
```

### 9.7 状态抽取

State Extraction Module 输出候选图更新：

```json
{
  "new_facts": [
    {
      "type": "ItemLocatedAt",
      "subject": "半枚黑色火漆",
      "relation": "LOCATED_AT",
      "object": "北境旧钟楼",
      "status": "DRAFT_FACT",
      "source_scene_id": "scene_014",
      "confidence": 0.95
    }
  ],
  "relationship_changes": [
    {
      "subject": "林烬",
      "relation": "SUSPECTS",
      "object": "赫连鸦",
      "delta": 0.2,
      "reason": "赫连鸦提前知道钟声异常。",
      "status": "DRAFT_FACT"
    }
  ],
  "foreshadowing": [
    {
      "clue": "钟声提前响起",
      "points_to": "王城地下钟阵被人启动",
      "status": "DRAFT_FACT"
    }
  ]
}
```

### 9.8 人工确认 Canon Commit

作者可选择：

- 接受。
- 修改后接受。
- 标记为废弃。
- 标记为伏笔但暂不解释。
- 回滚。

在 LangGraph 中，这一步应实现为 human-in-the-loop 节点：

```text
State Extraction Module -> interrupt(review_payload) -> ReviewService -> Canon Commit / Reject / Edit
```

`interrupt` 只暂停工作流，不改变 canon。只有 `ReviewService` 收到明确接受或编辑后的结果时，才允许写入 Graph Store 与 Event Log。

---

## 10. 检索策略

### 10.1 不推荐

```text
把最近 20 章全文塞进上下文。
把所有历史摘要都塞进上下文。
向量检索 top-k 后直接拼接。
让 LLM 自己判断哪些设定重要。
```

### 10.2 推荐

使用混合检索：

```text
Graph Traversal + Vector Retrieval + Rule Filter + Context Budgeting
```

检索步骤：

1. 根据当前场景确定核心节点：POV 人物、地点、章节、冲突对象。
2. 从图数据库查询 1-2 跳强相关 canon。
3. 查询人物知识边界。
4. 查询未回收伏笔。
5. 查询该地点近期状态变化。
6. 查询相关人物关系变化。
7. 从向量库检索风格相近片段和情绪相近片段。
8. 压缩为 Context Pack。
9. 按优先级裁剪上下文。

### 10.3 上下文优先级

```text
P0: 当前场景硬约束
P1: 人物知识边界
P2: 当前人物关系与目标
P3: 世界规则和地点状态
P4: 未回收伏笔
P5: 上一场景结果
P6: 风格样本
P7: 远期背景摘要
```

---

## 11. 推荐技术栈

### 11.1 MVP 推荐

```text
Python 3.11+
FastAPI
Pydantic
LangGraph
Neo4j Community / Neo4j Desktop
SQLite（本地 Draft Store / Event Log）
LanceDB / Chroma / pgvector
OpenAI / Claude / local LLM provider adapter
Typer CLI
React + Vite 简单前端
Tauri 桌面壳
pytest / Ruff
```

MVP 的架构取向：

- LangGraph 是正式的工作流运行时，负责长流程、状态、暂停、恢复、流式输出与人审节点。
- 自研部分集中在领域服务：`ContextPackBuilder`、`CanonService`、`ReviewService`、`DraftService`、`RetrievalService`。
- Graph Store 不依赖 LangGraph 的 memory store；小说 canon 应存入图数据库。
- LangGraph 的 state 只保存当前工作流状态、临时产物、运行轨迹和待审 payload。

### 11.2 图数据库选型

#### Neo4j

优点：

- 成熟。
- Cypher 查询生态好。
- 可视化工具好。
- 适合复杂关系建模。
- 近期已有 graph-native agent memory 方向的实验项目。

缺点：

- 需要服务。
- 部署略重。

#### Kuzu

优点：

- 嵌入式。
- 适合本地原型。
- Python 集成简单。
- 不需要单独数据库服务。

缺点：

- 生态和可视化弱于 Neo4j。

建议：

- 默认优先实现 `Neo4jGraphStore`。
- Kuzu 可作为可选实验 backend，用于纯本地、无服务依赖的原型。
- 不应把项目锁死在 Kuzu 上；其公开项目已出现归档和维护连续性风险，应通过 `GraphStore` 接口隔离。
- 若未来需要多人协作、图可视化、复杂查询、生态集成，Neo4j 更稳。

### 11.3 Agent 框架选型

#### LangGraph

适合：

- 多步骤工作流。
- 状态机式写作工作流。
- 长期记忆 namespace/store。
- 人工审阅节点。
- 持久化 checkpointer。
- 失败后恢复。
- 流式输出。
- 子流程拆分。
- time travel / replay 式调试。

注意：

- LangGraph 的长期记忆更偏 JSON store；本项目仍应将核心 canon 放入图数据库。
- 不建议把能力模块实现成彼此对话的独立自治体，而应做成 typed node、tool call、service call 和 schema 输出。
- 人工审阅、canon commit、危险写操作必须通过显式节点，不允许 LLM 直接调用底层写库接口。

#### 自研轻量 Orchestrator

适合：

- 早期避免框架复杂性。
- 精确控制写作流程。
- 更容易让 Codex 逐文件实现。

建议：

- 不再作为主编排层。
- 保留为领域服务与工具函数，而不是完整工作流引擎。
- 如果需要极小 POC，可以先用普通 Python 函数串起 `build_context -> write -> check -> extract`，但正式 MVP 应尽早迁入 LangGraph，避免后期重写工作流状态与人审逻辑。

### 11.4 桌面软件模块

桌面版应服务作者的实际写作流，而不是只做图谱管理器。建议使用：

```text
Tauri
React + Vite
FastAPI local backend
WebSocket / SSE 流式输出
Neo4j / SQLite / Vector Store 本地连接
```

核心界面模块：

- Project Workspace：项目、卷、章节、场景树；Web/桌面工作台必须从后端 `/projects` 读取真实项目树，不能把前端 fixture 或占位数据当成真实 workspace。
- Source Library / 资料库：通过同一本地 FastAPI 持久导入、列出、查看和归档项目 Source Document；列表不下发全文，跨项目不可见，Agent 来源默认不选中且只能由作者逐项显式选择。“交给 Agent”只传递稳定 ID 到客户端临时选择并导航，不复制全文、不写 store、不自动切换跨语言策略。
- Scene Editor：正文编辑器、版本切换、局部改写、批注；按稳定 ID 精确读取的历史或 discarded Draft 可作为 Proposal diff 审阅基线，但不会替换当前草稿。
- Agent Discussion / Agent 对话：围绕当前场景、草稿选区、作者显式选择的同项目 Source Document 和可选联网搜索与 LLM 讨论；不选择 `source_document_ids` 时不得默认发送任何资料全文。发送前清单应明确目标 Scene、项目输出语言、是否包含及具体哪个已保存 Draft ID/version、Context Pack 行为、所选 Source summary/language、跨语言策略与联网搜索状态。工作台把清单中的精确 Draft ID 作为 `included_draft_id` 提交；后端按项目和场景解析同一 Draft，并把同一 ID 写入 Proposal source ref，不能回退到 latest。输出只能是 Proposal Store 中的非 canon `scene_rebuild` 或 `scene_draft` 协作提案，不能直接覆盖 Draft Store 或写入 Graph Store。
- Proposal Workspace / 协作草稿箱：展示、编辑、审阅和提升 `proposal_artifact_v1`；从所选 Proposal 版本的唯一 Draft source ref 读取精确基线并在客户端计算不翻译文本的 diff，零/多基线明确显示不可比较，不能回退最新 Draft。未保存 title/body 与 dirty/diff UI 状态只在客户端存在，必须阻止危险状态转换或导航直至作者保存、放弃或取消；该模块必须来自后端 Proposal Store，不得使用前端 fixture 冒充持久化数据。
- Context Pack Inspector：写作前上下文包，可查看、锁定、调整硬约束。
- Agent Run Panel：展示工作流当前节点、事件、检查结果和失败重试；场景工作流按钮应明确包含 `build_context`、`write_draft`、`check_continuity`、`extract_state`、`human_review`。
- Pending Facts Review：候选事实、关系变化、秘密揭露、伏笔状态的人审队列。
- Graph View：人物关系、知识边界、地点、事件因果、伏笔网络的可视化。
- Timeline View：章节、场景、事件、角色位置和秘密揭示时间线。
- Style Lab：风格样本、人物口吻样本、文风漂移报告。
- Settings：模型供应商、API key、本地模型、数据库路径、备份与导出；配置 API key 只表示保存凭据引用，不等于启用 LLM 写作，仍需选择 LLM 写作模式、保存设置、具备权限并拥有有效 context。
- Language / 语言：UI locale 是本地客户端偏好并独立于项目；项目语言是后端项目设置。中文界面可以编辑英文项目，英文界面也可以编辑中文项目。

桌面进程不直接操作 canon。它通过 FastAPI 调用后端服务，后端服务再经 LangGraph、ReviewService、GraphStore 完成状态变更。

### 11.5 本地安装与桌面打包要求

当前状态：

- `apps/desktop` 已是可构建的 Tauri shell，包含 npm scripts、Rust crate、Windows icon、后端启动/停止/状态命令、系统托盘隐藏/退出生命周期、PyInstaller backend sidecar 和 NSIS bundle 配置。
- 当前可运行入口是 CLI、FastAPI + React/Vite Web 工作台、面向桌面宿主的持久化后端入口 `python -m apps.api.desktop_server`，以及源码构建的 Tauri 桌面应用。
- `apps.api.desktop_server` 启动 `apps.api.desktop:app`，使用 `STORYGRAPH_HOME` 或 Windows `%LOCALAPPDATA%\StoryGraph Agent\workspace` 下的持久化 workspace，并强制选择 JSON graph backend；它只创建 workspace，不会自动 seed demo canon。持久化或桌面空 workspace 应先显示项目创建；创建项目后，作者可以导入已有小说/资料，由 Agent 生成非正典 `project_structure_draft`，经作者接受并显式应用后才创建正式 Chapter/Scene 节点。需要默认 demo project 时，仍可调用 `POST /demo/seed`，该路径要求 full 权限并记录 reviewer、rationale 和 source_ref。已初始化的内置 demo 可以通过工作台或 `POST /demo/archive` 归档为非当前 canon 项目，以便回到空项目树。
- 默认 `apps.api.main:app` 开发入口可用于本地 demo；不传入 settings 时它使用 seeded in-memory stores，不应被描述为完整桌面产品或持久化作者项目入口。
- 历史 v0.1.13 的 Tauri 构建验证记录：`npm --prefix apps/desktop run build:installer` 会重新构建 Web 资源、使用固定的 PyInstaller 6.21.0 生成 backend sidecar，并产出本地 NSIS 安装器 `apps/desktop/src-tauri/target/release/bundle/nsis/StoryGraph Agent_0.1.13_x64-setup.exe`、Tauri updater 签名 `apps/desktop/src-tauri/target/release/bundle/nsis/StoryGraph Agent_0.1.13_x64-setup.exe.sig`、用于 GitHub Release 的无空格副本及 `latest.json`。具体产物版本由根 VERSION 决定。这些产物是本地源码构建输出；只有上传并发布后才构成签名 release channel。已验证产物不包含 `nsis.zip`。
- 桌面壳只应复用健康且 `/health.workspace` 与配置工作区一致的本机后端；如果端口被其他工作区的旧后端占用，应在设置页报告冲突，而不是继续加载旧 workspace 的项目树。
- FastAPI 当前提供本地 agent permission level：`read_only`、`read_generate`、`full`。这是防误操作的本地操作者授权分级，不是身份认证；保存设置页或调用 `/settings/agent` 代表本地操作者显式授权，因此可升降权限并立即生效；CLI 当前不执行同一权限闸门。
- SG-018 持久资料库路径由 `source_document_v1` 约束：React/Vite 与 Tauri 工作台在本地抽取 `.txt`、`.md`、`.markdown`、`.docx` 文本并把 text + metadata JSON 逐个提交到项目 Source Store；初版后端不保存原文件字节。重启后仍可按稳定 ID 与相对路径读取。导入响应和列表只返回 summary；作者打开同项目详情时才取得 `extracted_text`。v0.1.7 的浏览器内存 `local_sources` / `imported_document` 流程可在迁移期兼容，但不得冒充持久资料，新的 Source Store proposal ref 统一使用 `source_document`。作者可显式让 Agent 从单个来源详情生成 `project_structure_draft`；该草稿只包含章节/场景结构 JSON，且只有作者接受并应用后才创建 Chapter/Scene 节点。Agent 对话只解析本次请求中的 `source_document_ids`、由 `included_draft_id` 精确固定且作用域匹配的已保存 Draft、显式选择的 Context Pack 和作者开启的联网搜索，并只生成 `scene_rebuild` 或 `scene_draft` proposal，不覆盖当前草稿、不创建候选事实、不写 canon。旧客户端省略 additive Draft ID 时可兼容读取 latest，但工作台不得使用该回退。CLI 文件输入仍只包括单个 UTF-8 文本作为风格样本或场景草稿。
- Web 工作台的项目树、当前场景选择、Graph 预览和 Timeline 预览必须来自后端项目/章节/场景数据；前端占位数据不得被 Context Pack、Draft Store、CandidateFact 或 Graph Store 当成真实 workspace 来源。
- 设置页保存 API key、base URL 或模型名称不应自动切换到 LLM writer。LLM 写作只有在 scene writer mode 选择 `llm`、设置已保存、权限至少为 `read_generate`、当前项目/场景有效且 Context Pack 可构建时才应运行。
- SG-019 语言隔离由 `language_policy_v1` 约束：Web/Tauri 在客户端本地持久化 `ui_locale`，不得放入 `/settings/agent` 或项目数据；后端从 `Project.language` 派生 `output_language`。legacy inline Agent source 与 legacy text structure request 必须提交有效 `source_language`，缺失或非法返回 `422`；`und` 在 `project_only` 和 `explicit_reference` 下都阻断模型使用。

可安装桌面版的目标：

- 提供普通作者可启动的本地软件入口，例如通过 Tauri/NSIS 生成的 Windows 安装包或免安装可执行目录。
- 启动时自动启动或连接 FastAPI 本地后端，并把 React 工作台作为主界面。
- 使用设置页管理本地 workspace、模型供应商、API key 引用、权限分级、图数据库连接和备份路径。
- 默认使用本地持久化工作区，避免作者误以为内存 demo 是正式项目存储。
- 保留 CLI 与 API 的可用性，桌面版只是更友好的宿主，不替代后端契约。
- 打包必须包含 Windows icon/bundle 资源，并记录 clean checkout 上的构建与 smoke test 结果。
- Source Store 导入本身只写 Source Document；它不得顺带写 Proposal Store、Draft Store、StyleSample Store、Candidate Store、Graph Store 或 Event Log。后续每个转换动作仍需独立、显式、permission-gated 的后端 API。Agent 从来源正文生成的章节/场景结构必须先表现为作者可编辑的 `project_structure_draft`，只有作者接受并显式应用后才可创建 Chapter/Scene 节点。LLM 从资料抽出的设定必须先表现为作者可编辑的 `fact_draft`，并以真实 Draft Store 来源满足 CandidateFact provenance 后才可提交 pending review，不得自动提交 canon。Agent 对话和局部改写只能写 Proposal Store；即使成功把选中段落替换为完整 `scene_draft` proposal，也必须由作者在协作草稿箱中显式接受/提升后才会进入 Draft Store。

边界控制：

- 桌面层不得直接写 Graph Store、Draft Store、Candidate Store 或 Event Log。
- 所有 canon 变更仍必须通过后端 human seed API 或 CandidateFact review API。
- 桌面层不得把前端临时状态、占位数据、LLM 输出、Proposal Artifact、导入文本或用户未确认草稿写入 canon。
- 桌面层不得把 GitHub Release metadata、版本号、updater 状态、icon metadata、本地化 labels 或 release notes 写入 Graph Store、Draft Store、Context Pack 或 CandidateFact。
- 桌面层可以负责进程启动、健康检查、日志位置、workspace 选择和用户设置，但不能持有绕过 ReviewService 的 canon 写入口。
- 打包文档必须明确区分 PowerShell 命令与 Windows PowerShell 命令。

验收标准：

- 新用户能通过 README 的安装/启动步骤打开桌面或 Web 工作台。
- 持久化或桌面空 workspace 不显示内存 demo 作为真实项目；用户可创建项目，并通过导入已有小说生成可审阅的 `project_structure_draft` 后再应用为正式章节/场景。内置演示只能通过明确 full 权限 API seed 操作初始化，不应占据作者主工作流入口。
- 桌面启动后能显示 API 健康状态，并在后端不可用时给出可恢复错误。
- 场景生成、Proposal Workspace、Context Pack 检查、连续性报告和待审事实流程与 API/CLI 使用同一 contract。
- 工作台运行 Agent 工作流时清楚呈现 `build_context`、`write_draft`、`check_continuity`、`extract_state`、`human_review`。
- 接受、编辑接受、拒绝或延后 CandidateFact 后，workflow review pause 状态与 `workflow_run_v1` / `review_payload_v1` 保持一致。
- 重启软件后，配置为持久化的 workspace 不丢失图谱、Source Documents、协作草稿、草稿、候选事实、工作流运行记录和风格样本；归档 Source Document 仍保留详情但不得进入 Agent 输入。
- `ui_locale × Project.language` 四种组合均符合 `language_policy_v1` 验收矩阵；来源语言不改变输出语言，默认不跨语言，显式跨语言也不自动翻译。

---

## 12. 目录结构建议

```text
storygraph-agent/
  README.md
  pyproject.toml
  .env.example
  /apps
    /api
      main.py
      routes/
    /cli
      main.py
    /web
      package.json
      src/
    /desktop
      src-tauri/
      src/
  /storygraph
    /core
      config.py
      ids.py
      errors.py
    /models
      project.py
      character.py
      organization.py
      location.py
      item.py
      event.py
      scene.py
      chapter.py
      secret.py
      foreshadowing.py
      style.py
      fact.py
    /stores
      graph_base.py
      graph_neo4j.py
      graph_kuzu.py
      draft_store.py
      vector_store.py
      event_log.py
    /workflows
      state.py
      planning_graph.py
      scene_generation_graph.py
      state_review_graph.py
      style_graph.py
    /agents
      director.py
      plot_architect.py
      character_keeper.py
      world_keeper.py
      style_keeper.py
      scene_writer.py
      continuity_checker.py
      state_extractor.py
      revision_editor.py
    /services
      context_pack_builder.py
      canon_service.py
      draft_service.py
      review_service.py
      retrieval_service.py
      style_service.py
      llm_service.py
    /prompts
      scene_writer.md
      state_extractor.md
      continuity_checker.md
      style_checker.md
    /schemas
      context_pack.schema.json
      extraction.schema.json
      continuity_report.schema.json
    /tests
      test_graph_store.py
      test_context_pack.py
      test_state_extraction.py
      test_continuity_checker.py
  /examples
    /fantasy_project
      seed.yaml
      chapters.yaml
      scenes/
  /docs
    architecture.md
    graph_schema.md
    api.md
    prompts.md
```

---

## 13. 核心数据结构

### 13.1 ContextPack

```python
from pydantic import BaseModel
from typing import Literal, list, dict, Optional

class KnowledgeBoundary(BaseModel):
    character_id: str
    knows: list[str]
    does_not_know: list[str]
    falsely_believes: list[str]
    suspects: list[str]

class StyleConstraints(BaseModel):
    pov: str
    tense: str | None = None
    tone: str
    sentence_rhythm: str | None = None
    dialogue_style: str | None = None
    banned_patterns: list[str] = []

class ContextPack(BaseModel):
    project_id: str
    output_language: Literal["zh-CN", "en-US"]
    scene_id: str
    chapter_id: str
    pov_character_id: str
    location_id: str
    timeline_position: str
    scene_goal: str
    conflict: str
    required_characters: list[str]
    active_relationships: list[str]
    knowledge_boundaries: list[KnowledgeBoundary]
    must_include: list[str]
    must_not_violate: list[str]
    unresolved_foreshadowing: list[str]
    relevant_world_rules: list[str]
    previous_scene_summary: str | None = None
    style_constraints: StyleConstraints
    retrieved_style_samples: list[str] = []
```

### 13.2 CandidateFact

```python
class CandidateFact(BaseModel):
    id: str
    fact_type: str
    subject_id: str
    relation: str
    object_id: str | None = None
    value: str | None = None
    source_scene_id: str
    source_draft_id: str
    confidence: float
    status: str  # DRAFT_FACT / CANON / CONFLICT / DEPRECATED
    rationale: str
```

### 13.3 ContinuityIssue

```python
class ContinuityIssue(BaseModel):
    issue_type: str
    severity: str  # low / medium / high / critical
    description: str
    violated_nodes: list[str]
    evidence: list[str]
    suggestion: str
```

---

## 14. API 草案

### 14.1 Project

```http
POST /projects
GET /projects/{project_id}
PATCH /projects/{project_id}
```

`Project.language` 只接受 `zh-CN` / `en-US`。创建请求为兼容旧客户端可在省略时默认 `zh-CN`，但响应/UI 必须显式显示解析值，且不得从 `ui_locale` 推导。项目读 projection 返回 `language_status`，兼容推导时另返回 `language_inferred = true`。语言修改必须提供 `expected_language` 与 `language_change_policy = future_outputs_only`，并通过 Graph Store 的专用 `update_project_language` compare-and-set 原子写入；通用 `update_node`、seed 或 CandidateFact patch 不得修改该字段。该修改只影响未来输出；详情与兼容迁移见 `language_policy_v1`。

### 14.2 Canon Graph

```http
GET  /projects/{project_id}/characters
POST /projects/{project_id}/characters
GET  /projects/{project_id}/locations
POST /projects/{project_id}/locations
POST /projects/{project_id}/organizations
POST /projects/{project_id}/world-rules
GET  /projects/{project_id}/graph/query
```

### 14.3 Planning

```http
POST /projects/{project_id}/outline
POST /projects/{project_id}/chapters
PATCH /projects/{project_id}/chapters/{chapter_id}
POST /projects/{project_id}/chapters/{chapter_id}/scenes
PATCH /projects/{project_id}/scenes/{scene_id}
```

### 14.4 Writing

```http
POST /projects/{project_id}/scenes/{scene_id}/context-pack
GET  /projects/{project_id}/scenes/{scene_id}/draft
GET  /projects/{project_id}/scenes/{scene_id}/drafts/{draft_id}
POST /projects/{project_id}/scenes/{scene_id}/draft
POST /projects/{project_id}/scenes/{scene_id}/revise
POST /projects/{project_id}/scenes/{scene_id}/runs/scene-generation
POST /projects/{project_id}/scenes/{scene_id}/runs/scene-generation { "output_target": "proposal_workspace" }
POST /projects/{project_id}/scenes/{scene_id}/extract-document-facts
POST /projects/{project_id}/scenes/{scene_id}/agent-discussion { "source_document_ids": [], "include_latest_draft": true, "included_draft_id": "draft_001", "cross_language_policy": "project_only" }
```

精确 Draft 路由至少要求 `read_only` permission，并返回 exact Draft projection。只有路径项目和场景都与 Draft 存储归属一致时才成功；历史或 discarded Draft 仍可按 ID 读取。缺失、跨项目和跨场景统一返回 not-found，且不得回退到最新 Draft。该路由用于解析 Proposal 的稳定审阅基线，不是草稿选择或写入操作。

`source_document_ids` 默认为空；后端只解析作者本次显式选择、属于同项目、`ready` 且未归档的 Source Document。任一 ID 无效时整次请求失败，不静默忽略或跨项目读取。语言默认要求与项目完全一致；显式跨语言必须同时选择 ID 与 `explicit_reference`，`und` 永远阻断，检查失败必须发生在 provider 调用前。

当前工作台开启已保存 Draft 输入时必须同时提交清单中的 `included_draft_id`。后端只按路径项目和 Scene 精确读取该 ID；缺失或越界统一在 provider 调用及 Proposal 创建前失败。provider 输入中的 Draft ID/version/text 与新 Proposal 的唯一 Draft source ref 必须对应同一记录。关闭 Draft 输入时该字段必须为空；只有未升级的旧客户端在开启输入但省略字段时保留 latest-Draft 兼容。

### 14.5 Source Library

```http
POST /projects/{project_id}/sources
GET  /projects/{project_id}/sources
GET  /projects/{project_id}/sources/{source_document_id}
PATCH /projects/{project_id}/sources/{source_document_id}
POST /projects/{project_id}/sources/{source_document_id}/archive
POST /projects/{project_id}/sources/{source_document_id}/structure-draft
```

`POST /sources` 接受本地客户端已抽取的 text + import metadata JSON，并要求至少 `read_generate` permission；响应为 `document` summary 加明确的 `created` / `updated` 布尔值。幂等键是项目、规范化相对路径与原文件 `checksum_sha256`：相同 ready 记录为 no-op，失败记录可原 ID 重试，路径相同但 checksum 改变时创建新稳定 ID。列表不返回 `extracted_text`，详情可以返回；archive 同样要求至少 `read_generate` 且不删除内容。Source language 必须是合法 canonical BCP 47 tag 或 `und`，元数据修正 PATCH 只改语言且使用 `expected_updated_at`。单文档 `structure-draft` 与 Agent discussion 都要求 `read_generate`；前者从路径中的 Source Document ID 解析一个 ready 来源，后者只解析请求中显式多选的 `source_document_ids`，两者都只产出非 canon proposal。Legacy inline/structure text 请求缺少有效 `source_language` 必须返回 `422`。完整字段和错误/兼容语义见 `contracts/source_document_v1.md` 与 `contracts/language_policy_v1.md`。

Source→Agent 的 UI handoff 不属于上述转换 API：它只把 stable ID 放进 Agent 面板的临时选择并导航，不复制 `extracted_text`、不调用 provider、不创建 artifact、不写任何 store，也不自动改变 `cross_language_policy`。只有作者随后显式发送 Agent 请求时，后端才按现有 Source/语言/permission 边界解析该 ID。

### 14.6 Proposal Workspace

```http
POST /projects/{project_id}/proposals
GET  /projects/{project_id}/proposals
GET  /projects/{project_id}/proposals/{proposal_id}
GET  /projects/{project_id}/proposals/{proposal_id}/versions
PATCH /projects/{project_id}/proposals/{proposal_id}
POST /projects/{project_id}/proposals/{proposal_id}/revise
POST /projects/{project_id}/proposals/{proposal_id}/submit-review
POST /projects/{project_id}/proposals/{proposal_id}/accept
POST /projects/{project_id}/proposals/{proposal_id}/reject
POST /projects/{project_id}/proposals/{proposal_id}/promote/draft
POST /projects/{project_id}/proposals/{proposal_id}/promote/candidate-facts
```

`/versions` 返回持久 Proposal 历史；客户端可结合所选版本唯一的 `source_refs[kind = draft]` 与精确 Draft 路由计算临时 diff，不新增 Proposal 字段。零个 Draft source ref 表示没有基线，多个不同 Draft ref 表示多义，均不得使用当前/最新 Draft 猜测。

`promote/draft` 要求 `full` permission 与显式请求 `scene_id`。Proposal 的不同 Scene target 集合为零时兼容使用请求值、为一时必须匹配、超过一时返回 `409`；项目/场景作用域、状态、类型、语言、目标和既有 derived ref 均在写入前验证，首次写入还校验版本，目标失败不写 Draft 或 derived ref。重复请求若已有且仅有一个同项目同场景的有效 Draft derived ref，则以不变响应形状返回当前 Proposal 与原 Draft，不创建任何版本；该幂等分支允许响应丢失后的原请求仍携带派生前 `expected_version`。derived ref 多义、缺失目标 Draft 或越界时返回 `409`。同步记录 derived ref 失败且实际未提交时，后端补偿删除本次刚创建且未变化的 Draft；提交间硬崩溃的跨库对账仍是后续恢复工作。

### 14.7 Checking

```http
POST /projects/{project_id}/scenes/{scene_id}/check-continuity
POST /projects/{project_id}/scenes/{scene_id}/extract-state
POST /demo/archive
```

### 14.8 Review

```http
GET  /projects/{project_id}/facts/pending
POST /projects/{project_id}/facts/{fact_id}/accept
POST /projects/{project_id}/facts/{fact_id}/reject
POST /projects/{project_id}/facts/{fact_id}/edit
```

---

## 15. Prompt 设计原则

### 15.1 Scene Writing Prompt

必须强调：

- 只写当前场景。
- 不擅自揭示秘密。
- 不改变 canon，除非 Context Pack 明确要求。
- 不引入重大新设定，除非被要求。
- 保持 POV 限制。
- 保持人物当前知识边界。
- 使用指定文风。
- 严格使用 Context Pack 的 `output_language` 输出所有正文、标题、摘要和回退内容；作者指令与来源语言不得覆盖它。
- 跨语言来源只作为显式参考，不自动翻译，不改变输出语言。

### 15.2 State Extraction Prompt

必须强调：

- 只抽取文本中明确发生的事实。
- 不推测作者意图。
- 区分事实、暗示、推测。
- 所有输出必须有 source span。
- 默认状态为 DRAFT_FACT。
- 在抽取开始前冻结并使用来源 Draft 的 `content_language` 或 WorkflowRun 的 `output_language`；`rationale`、evidence `note` 以及其他由 Agent 生成、面向作者阅读的解释字段必须使用该语言，不能由 UI locale、作者指令或所选来源覆盖。
- 机器字段、enum、稳定 ID 与 bounded verbatim source quote 保持原始合同语义；短引文可以保留来源语言，但不能据此把其余解释字段切换语言。

### 15.3 Continuity Check Prompt

必须强调：

- 找出与 canon 不一致之处。
- 找出人物不应知道的信息。
- 找出世界规则冲突。
- 找出时间线冲突。
- 给出最小修改建议，不重写全文。

---

## 16. MVP 开发路线

### Phase 1：基础骨架

目标：能创建项目、人物、地点、章节、场景。

任务：

- 初始化 Python 项目。
- 定义 Pydantic models。
- 实现 Draft Store。
- 实现 Event Log。
- 实现 Graph Store 抽象接口。
- 实现 Neo4j backend。
- 建立 LangGraph workflow state 与 checkpointer。
- 实现最小 `scene_generation_graph` 骨架。
- 实现 CLI 创建项目。

验收：

- 可创建一个项目。
- 可添加人物、地点、关系。
- 可查询人物关系图。
- 可运行一次空流程：`build_context -> END`。

### Phase 2：Context Pack

目标：能根据场景自动构建上下文包。

任务：

- 实现 ContextPackBuilder。
- 实现图查询：人物关系、地点状态、知识边界、未回收伏笔。
- 实现上下文优先级裁剪。
- 将 ContextPackBuilder 接入 LangGraph 节点。

验收：

- 输入 scene_id，输出 YAML/JSON Context Pack。
- 通过 LangGraph 运行时可追踪 Context Pack 构建过程。

### Phase 3：场景生成

目标：能基于 Context Pack 生成场景草稿。

任务：

- 实现 LLM provider adapter。
- 编写 Scene Writing prompt。
- 保存 draft。
- 生成 scene summary。

验收：

- 输入 scene_id，按 Context Pack 的 `output_language` 生成对应语言的场景草稿；`zh-CN` 可按 1000-3000 字验收，`en-US` 使用合同化长度/token 目标而不是套用“中文字数”。

### Phase 4：状态抽取与人工确认

目标：草稿不直接污染 canon。

任务：

- 实现 State Extraction Module。
- 输出 CandidateFact。
- 实现 pending facts 列表。
- 实现 accept/reject/edit。
- accept 后写入图数据库。
- 使用 LangGraph interrupt 实现人工审阅暂停与恢复。

验收：

- 新草稿中的关系变化能被抽取为待确认事实。
- 人工确认后图谱更新。
- 被拒绝或编辑的候选事实不会污染 canon。

### Phase 5：连贯性检查

目标：发现基础矛盾。

任务：

- 实现 Continuity Check Module。
- 检查知识边界。
- 检查人物位置。
- 检查地点状态。
- 检查时间线。

验收：

- 故意让角色知道不该知道的秘密，系统能报错。

### Phase 6：风格维护

目标：降低文风漂移。

任务：

- 实现 StyleProfile。
- 从样本文本提取风格。
- 检索相似风格片段。
- 实现 Style Checker。

验收：

- 同一 POV 的多个场景文风更一致。

### Phase 7：Web UI 与可安装桌面壳

目标：让作者能以写作工作台方式使用。

任务：

- 项目页面。
- 人物/地点/组织管理页面。
- 场景写作页面。
- Pending facts 审阅页面。
- 简单图谱可视化。
- LangGraph run panel。
- Tauri 桌面壳。
- 完善并验证 Tauri/Rust 桌面工程文件。
- 本地 FastAPI 后端启动、健康检查、错误恢复和日志定位。
- 本地数据库路径与模型供应商设置。
- 持久化 workspace 选择与重启恢复。
- Windows 安装包、updater artifact 或可执行目录打包流程。
- 桌面窗口关闭时隐藏到系统托盘；托盘菜单的显式退出动作才停止受管后端并退出应用。
- 后端 sidecar 的无控制台启动、日志重定向和异常恢复。
- 程序内签名更新检查、安装前停止受管后端、安装后重启。
- 单一版本号同步、中文 UI 文案和桌面图标资源。
- 当前 CLI、API + Web、桌面入口的使用文档。

验收：

- CLI、本地 API + Web 工作台、桌面入口的用途和限制在 README 中清楚区分。
- 桌面版能启动同一 React 工作台，并通过 FastAPI 完成所有草稿、检查、抽取和审阅操作。
- 桌面层没有任何绕过 ReviewService 的 canon 写入路径。
- 打包产物可在没有开发服务器的情况下启动本地工作台。
- 打包版启动后不显示额外后端空终端窗口，后端输出进入日志。
- 设置页能显示当前版本，并在 Tauri runtime 中使用签名 updater 检查、安装和重启；浏览器 runtime 可降级为 release 下载提示。
- updater 需要明确区分本地源码构建 artifact 与已发布签名 release channel。

---

## 17. Codex 实施任务清单

可以按以下顺序交给 Codex：

### Task 1

创建 Python 项目骨架，使用 `uv` 或 `poetry`，安装 FastAPI、Pydantic、Typer、pytest。

### Task 2

实现 `/storygraph/models` 下所有核心 Pydantic model。

### Task 3

实现 `GraphStore` 抽象类，包含：

- create_node
- update_node
- create_relation
- query_neighbors
- query_scene_context
- get_character_knowledge
- get_unresolved_foreshadowing

### Task 4

实现 KuzuGraphStore 或 Neo4jGraphStore 的第一个版本。

### Task 5

实现 DraftStore，支持：

- create_draft
- update_draft
- get_draft
- list_versions
- mark_discarded

### Task 6

实现 ContextPackBuilder。

### Task 7

实现 LLMProvider 接口和 OpenAIProvider。

### Task 8

实现 Scene Writing Module。

### Task 9

实现 State Extraction Module，要求输出 JSON schema。

### Task 10

实现 ReviewService，将 CandidateFact 从 pending 提交为 canon。

### Task 11

实现 Continuity Check Module。

### Task 12

实现 Typer CLI：

```bash
storygraph init
storygraph add-character
storygraph add-location
storygraph add-relation
storygraph build-context --scene scene_001
storygraph write-scene --scene scene_001
storygraph extract-state --scene scene_001
storygraph review-facts
```

### Task 13

实现 FastAPI 路由。

### Task 14

增加测试用例。

### Task 15

创建一个 `examples/fantasy_project` 作为端到端 demo。

### Task 16

整理当前使用文档，明确 CLI、API + Web 工作台、Tauri 桌面壳三种入口的状态、启动方式和限制。

要求：

- README 必须区分 CLI、API + Web、源码构建桌面安装器和未签名 release artifact。
- Web 工作台启动文档必须包含 FastAPI 与 Vite 两个进程。
- CLI workspace 文档必须说明本地持久化路径。
- `apps/desktop/README.md` 必须说明桌面构建状态、安装器输出路径和桌面层 canon 边界。

### Task 17

实现可安装桌面工作台。

要求：

- 补齐或修正 Tauri/Rust crate、构建脚本、icon/bundle 资源。
- 使用中文优先 UI 文案，避免用户面向界面残留英文操作流。
- 桌面启动时自动启动或连接本地 FastAPI 后端。
- 桌面启动后端时不得弹出额外空控制台窗口；后端 stdout/stderr 应进入日志。
- 桌面主界面复用 React/Vite 工作台。
- 设置页管理 workspace、后端状态、模型供应商、API key、权限、版本号和程序内更新。
- 版本号以根目录 `VERSION` 为源，必须同步 `pyproject.toml`、`apps/web/package.json`、`apps/web/src/version.ts`、`apps/desktop/package.json`、`apps/desktop/src-tauri/Cargo.toml` 和 `apps/desktop/src-tauri/tauri.conf.json`。
- Tauri updater 必须使用签名 artifact、公钥和明确 endpoint；安装更新前应停止受管后端，安装后重启应用。
- 普通浏览器工作台只能提供 release 下载提示，不能伪装成已具备程序内安装能力。
- 图标资源应保存在 `apps/desktop/src-tauri/icons/`，生成脚本应可复现本地 `.ico`。
- 打包为 Windows 可运行产物。
- 本地源码构建输出、Tauri updater artifact（NSIS setup exe + `setup.exe.sig`）、GitHub Release 下载 fallback、已发布签名 release channel 和 Windows Authenticode 代码签名必须在文档中明确区分。
- GitHub 同步只指软件发布/更新通道，不能描述为小说 workspace、canon、草稿、导入文档或审阅状态同步。
- 所有 canon 变更仍走后端 human seed 或 CandidateFact review API。

---

## 18. 关键风险与解决方案

### 18.1 风险：图谱过度复杂

解决：

- MVP 只保留 8 类节点和 15 类边。
- 不要一开始建模所有细节。
- 用 JSON 字段承载低频属性。

### 18.2 风险：LLM 抽取事实不稳定

解决：

- 使用严格 JSON schema。
- 要求 source span。
- 默认 DRAFT_FACT。
- 人工确认后才进入 CANON。

### 18.3 风险：写作变得机械

解决：

- 图谱只约束事实，不约束文学表达。
- Scene Writing Module 应保留创作自由。
- Style Module 只给软约束。

### 18.4 风险：上下文包太长

解决：

- 设定 token budget。
- 按 P0-P7 优先级裁剪。
- 图谱查询限制 hop 数。
- 长背景用摘要，不用全文。

### 18.5 风险：向量库召回垃圾

解决：

- 向量库结果必须经过类型过滤。
- 正文片段、风格样本、摘要分 collection。
- 不允许向量库结果覆盖 canon。

---

## 19. 评估指标

### 19.1 连贯性指标

- 人物知识边界违规次数。
- 时间线冲突次数。
- 地点状态冲突次数。
- 关系状态冲突次数。

### 19.2 创作质量指标

- 作者接受率。
- 每章人工修改比例。
- 文风漂移评分。
- 人物口吻一致性评分。
- 伏笔回收完整率。

### 19.3 系统指标

- Context Pack 平均 token 数。
- 检索耗时。
- 图查询耗时。
- 草稿生成耗时。
- Pending fact 接受率。

---

## 20. 最小 Demo 场景

建议用一个小型奇幻项目测试：

- 3 个主要人物。
- 2 个组织。
- 3 个地点。
- 1 个秘密。
- 2 个伏笔。
- 5 个场景。

测试目标：

1. 主角不知道自己的真实身世。
2. 反派知道但不能公开说。
3. 某个物品从地点 A 移动到地点 B。
4. 一个伏笔在第 2 场景埋下，第 5 场景回收。
5. 系统能发现主角在第 3 场景提前知道秘密的错误。

---

## 21. 参考资料

- Neo4j Agent Memory / graph-native memory：
  - https://github.com/neo4j-labs/agent-memory
  - https://neo4j.com/blog/developer/meet-lennys-memory-building-context-graphs-for-ai-agents/
- LangGraph long-term memory：
  - https://docs.langchain.com/oss/python/concepts/memory
  - https://docs.langchain.com/oss/python/langchain/long-term-memory
- Kuzu embedded graph database：
  - https://kuzudb.github.io/docs
  - https://github.com/kuzudb/kuzu
- LlamaIndex / RAG orchestration：
  - https://github.com/run-llama/llama_index

---

## 22. 总结

StoryGraph Agent 的核心不是“更长上下文”，而是：

```text
结构化 canon + 可控草稿 + 人工确认 + 图检索 + 风格样本 + 连贯性检查
```

长篇小说写作最需要维护的不是文字本身，而是叙事状态：

- 谁是谁。
- 谁知道什么。
- 谁和谁是什么关系。
- 哪个秘密何时被揭示。
- 哪个伏笔何时回收。
- 哪个地点处于什么状态。
- 哪条世界规则不能被破坏。
- 当前场景应该推动什么变化。

图数据库适合成为这个系统的核心，因为小说世界本质上就是一个动态变化的关系网络。

## 23. v0.1.12 作者工作台与运行配置

- 日常入口为写作、资料、智能体对话、协作草稿；工作流、上下文、质检、事实和设置放入可收起的工具与检查面板。章节/场景维护默认折叠，正文编辑区域占据可用高度；当前草稿和所选提案可导出纯文本。
- Web 的中英文 catalog 使用动态 import 分别打包，启动前加载完整语言包，失败保留原有完整语言。新增语言由显式注册表与完整性测试约束。桌面原生窗口、托盘和错误消息使用独立 JSON 语言资源，按当前 locale 解析缓存。
- `agent_runtime_v1` 定义本地配置、预设 CRUD、第三方模型列表和 `continue_scene`。预设是额外 System prompt 偏好，不改变语言、JSON、正典或人工审阅权限。内置中文简练预设要求中文少用状语；自定义预设保存在工作区，CLI/API/桌面共用。运行只保存预设 ID 与内容哈希，不把密钥或完整提示词复制到正文 provenance。
- `continue_scene` 必须固定已保存的同项目同场景 Draft ID。服务端以完整原稿加新增正文构造独立 scene_draft Proposal；长稿可只发送结尾片段，但不能截断持久原稿。提案编辑、接受和转为草稿保持现有边界，事实进入正典仍需人工审阅。
- 第三方模型列表只反映配置端点返回的模型标识，不能据此断定真实厂商或底层模型。列表不支持、模型下线和调用超时都有明确失败反馈，不能自动更换模型；外部错误正文和网络原因不得泄露密钥或原稿。
- 传入 `StoryGraphSettings(workspace)` 的 API 工厂默认使用空的持久 JSON 图谱，避免 SQLite 草稿已持久化但项目图谱仍在内存。显式 memory backend 和无 settings 开发 demo 保持兼容。桌面仍使用同一持久后端；CLI 读取保存的模型与预设配置。
- 编辑器读取与保存按 API 地址、项目、场景和请求序号隔离；切换危险目标前保护未保存内容，保存响应不能覆盖期间新输入的文字，读取失败时禁止把旧缓存写入新目标。浏览器 API 地址是独立非秘密客户端偏好，桌面宿主保留其原生连接配置。
- 结构提案应用在写入前检查所有章节、场景和关系 ID 冲突；同一 API 进程串行应用。已完整验证的 derived graph refs 支持丢失响应后携带原版本号重试，不能重复创建节点。该预检查不宣称跨 SQLite/Neo4j 的硬崩溃事务恢复已经完成。

验收与限制见 `docs/acceptance-0.1.12.md`；本地化扩展见 `docs/localization.md`。源码构建输出、Tauri updater 签名、GitHub 发布资产与 Windows Authenticode 签名继续分开表述。GitHub 只同步软件与更新通道，测试原稿、续写、工作区、密钥均保留本地。

## 24. v0.1.13 Windows 更新一致性

桌面主程序版本与连接的后端版本必须分别验证。`/health` 增加只读 `version`，取自运行的 FastAPI application version；旧后端可以通过 OpenAPI 的 `info.version` 诊断。未知或不一致的后端不能被“桌面已是最新版本”掩盖，该诊断不改变工作区或 Agent 配置。

更新先下载签名安装包，再保护未保存编辑，调用 `prepare_backend_update` 锁住后端启动并等待受管进程退出。退出或文件访问失败必须阻止安装；失败恢复通过 `cancel_backend_update` 解除锁定，并仅恢复本次停止的受管后端。Windows updater 会直接退出进程，不能依赖 Rust Drop 完成更新前清理。

NSIS 安装器必须在覆盖主程序前执行独立 pre-install 检查，兼容旧 updater 调用新安装器。清理后端只允许匹配当前安装目录内的确切可执行路径；任何无法确认可写的状态均在覆盖前中止。该检查修复已知进程占用导致的部分更新，不宣称断电或任意磁盘故障下的原子安装。完整恢复说明见 `docs/windows-update-recovery.md`。安装目录与小说工作区继续保持独立。


## 25. 小说编辑工作区

日常写作以目录、正文和 Agent 三栏组织。章节控制展开与收起，场景是打开文稿的叶节点；在其他页面点击当前场景也应返回正文。Agent 与检查/设置共用右侧面板，不能挤出第四栏；窄屏按顺序呈现，避免覆盖正文。章/场景元数据改名仍通过显式保存写入原有带来源的 API。

目录改名和高级属性编辑固定 API、项目及节点 ID，不能把当前场景作为旧表单的保存目标。标题只提交 title，高级表单只提交实际改动字段；同类标题/高级编辑互斥。跨作用域切换和关闭页面保护未保存的正文、提案与元数据；点击已经打开的场景只切回正文，不触发丢弃编辑。

Agent 打开、选区和续写入口复用父工作区唯一的正文与提案状态，不复制草稿缓存。发送清单展示目标场景、输出语言和确切已保存 Draft；完整输入、来源和联网选项分级收起。未保存正文与语言阻断保持可见，独立保存后再发送，防止异步保存闭包引用旧 Draft。结果只进入 Proposal Store，仍经差异查看、接受和转草稿，不能直接覆盖正文或正典。当前单次请求不隐含多轮聊天记忆。

结构语言校验补充短标题并在首次应用前检查实际提案内容。旧英文结构不因界面语言或软件更新被改写，已完整应用的提案保持可验证幂等重试。专名和稳定标识不自动翻译；没有自动付费重试。

最小场景尚未填写的规划字段按 `context_pack_v1` 投影为空字符串，并报告 `missing_context`；不能把数据库里的 null 直接传给必填字符串而导致 500。讨论和基于已保存 Draft 的续写可使用带缺失提示的上下文。完整场景生成继续遵守原有必要信息门槛；投影默认值不写回图谱。

## 26. 更新准备与文件释放

v0.1.15 的原生更新准备在受管后端退出后，对 Windows sharing/lock violation 32/33 最多等待 10 秒。其他错误立即报告，持续占用仍阻止安装；不能为了通过检查扩大进程终止范围。准备工作运行于阻塞工作线程，窗口继续响应。错误阶段（下载/验证、准备、安装器启动）与后端恢复结果分别展示；恢复失败时不能提示继续反复安装。

0.1.13/0.1.14 中已有的一次性检查可能阻止接收本次修复。此时须保存编辑、从托盘退出，再将最新签名安装器覆盖安装到原目录一次；无需卸载或删除小说工作区。真实 one-file 双进程与暂时/持续锁验收见 `docs/windows-update-recovery.md`。

## 27. 目录语言修复

图谱节点与关系类型通过独立中英文UI catalog 显示可读名称；稳定类型标识不改变，作者的目录标题与摘要不作为界面字串自动翻译。对于旧版生成后保存的错误语言内容，作者可以显式生成目录语言修复提案。该操作仅发送章/场景已有的白名单文本字段，不读取或发送正文、来源资料、关系或人物设定。

修复复用 canon_patch 的窄 structured_json schema，冻结项目输出语言、稳定节点 ID 与原字段值。生成和接受均不写正典；只有作者显式应用已接受且版本匹配的修订，才按全量归属、类型、字段、语言与原值检查更新原节点。图谱、目录和时间线共用这些节点，不能通过重建目录产生新 ID 或重复关联。JSON/内存后端使用锁内克隆、原子持久化与状态交换；无法保证批量原子性的后端必须明确拒绝。完成事件作为重复应用证据，不能仅凭当前值等于新值认定已应用。

## 28. 正文预览、编辑与新篇章生成

作者工作区以真实 Draft 正文为阅读来源。点击章节时按场景顺序拼接已保存正文；点击场景时默认预览，并提供显式编辑模式。阅读与编辑共用同一份父级草稿状态，不能通过切换模式丢失未保存文字。没有 Draft 的结构节点必须明确说明“仅有规划、尚无正文”，给出手动写作、资料选段载入和 Agent 起草入口；不能把摘要伪装成正文，也不能猜测旧导入引用对应的原文范围。

正文选区记录确切已保存 Draft ID、原样选中文字与 UTF-16 起止位置。后端校验边界、Unicode 字符完整性及原文相等后才生成改写；重复出现的相同段落依靠位置区分。预览中的标题、按钮和跨场景选择不作为正文范围。Agent 修改继续生成独立 Proposal，按其版本记录的精确 Draft 基线显示删除/新增；颜色配合符号与标签，长文比较有明确计算上限和退化说明。接受及采用仍是独立动作。

资料载入正文是作者显式选择原文范围的本地操作，校验 Source ID、版本/校验和、精确范围和当前 Draft ID，保留来源摘要信息，不改动 Graph Store。原样载入只允许资料语言与项目正文语言一致；跨语言资料需明确选择为 Agent 参考，让输出继续遵守项目语言，不能把英文原稿标记为中文。

新章节或卷先产生可审阅的结构与初稿提案。卷采用现有 Chapter.volume_index 和可读卷名组织，不新增隐式 Volume canon 类型。生成只保存 Proposal，应用需已接受的精确版本，使用稳定派生 ID 新建章节、场景和初稿，不能覆盖既有节点或正文；持久化与幂等恢复边界由对应合同和测试限定。项目大纲、明确选择的资料以及固定的正文上下文在发送前可见；模型来源由配置决定，不隐式更换第三方模型。

新结构应用采用可恢复的分阶段持久化：先原子发布 JSON 图谱及事件，再批量保存 SQLite 草稿和提案派生记录，不宣称跨库事务。后续阶段失败会明确返回可重试错误，重复应用依据完整创建事件与节点/关系证据恢复，不能只凭 ID 或标题相同认定成功。当前该路径仅支持 JSON/内存 Graph Store，Neo4j 在具备等价能力前明确拒绝。


## 29. 模型任务分工与协议适配

默认连接保留原有平面配置，命名连接作为高级选项。planning、writing、revision、discussion、extraction、continuity 六类任务可引用连接，未指定时继承默认；模型 ID 不决定协议，也不证明第三方服务实际使用的厂商模型。旧配置缺少 llm_protocol 时沿用 chat_completions。场景工作流和 CLI 使用相同解析规则。规划任务包括新章/卷及分阶段整书框架；规则质检与标记抽取保留为兼容入口，语义审查和自然正文状态抽取使用明确的独立模型请求。

每次请求冻结配置、任务、协议、确切模型 ID 和预设。进行中的调用不受后续设置变更影响。结果和 Proposal/Draft/工作流来源记录非敏感 model_execution，旧历史不得补造模型来源。局部修改和人工审阅保留原来源，新的模型生成记录新的执行快照。密钥只保存在本地配置；前端收到掩码与是否已配置，不保存明文到浏览器存储。

适配 Chat Completions、Responses 和 Anthropic Messages 的同步文本请求；Responses 显式 store:false，Anthropic 使用原生鉴权和 system 字段。不启用远端工具循环、响应 ID 续接或托管记忆。返回值必须是已完成的正文文本，推理块不能成为正文，截断、工具调用或无效 JSON 明确失败。允许一个完整 JSON 围栏，不猜测修复无效 JSON，也不隐式更换协议或付费重试。模型清单查询只验证读取清单能力。

RTF 导入遵循 Source 合同：本地有界纯文本解析支持 Unicode、中文 GBK 和段落，跳过内嵌对象与格式。零字节、读取字节不一致、容器无效、编码不支持与无正文分别报告；Office 临时文件先跳过。诊断不得回显原文、密钥或绝对路径。导入、模型生成和草稿继续不直接写正典。

## 30. SG-029 长篇规划、Agent 风格与证据审查

长篇规划由 longform_plan_v1 定义，使用 Proposal Store 分阶段保存全书蓝图与最多五章的展开批次。生成只产生非正典提案；确切版本被作者接受后，通过显式应用和完整图谱快照校验建立世界、人物、风格、章场节点及来源事件。目标五十万字按卷/章/场景分配并验证总预算，不能把预算或合成测试当成实际完成正文。已写项目不能被新蓝图覆盖；重复应用依据完整事件证据恢复。

项目 StyleProfile 是作者确认的 Agent 设计文风，优先于通用模型预设，场景可有显式覆盖。Context Pack 保存 profile ID/hash、rubric 和有名称的结构化实体事实，中文 token 预算采用保守估算。必要正典超出预算时报 critical 缺口，不删除硬规则换取表面成功。

generation_review_v1 定义独立付费语义检查：固定 Draft 或 Proposal 版本、正文 hash、全项目正典 fingerprint、选中证据 fingerprint 与风格 fingerprint；报告持久保存在 generation_reviews.sqlite。场景检索包含相关人物/地点/秘密/规则及远距离伏笔，遗漏不相关事实可明确排除，必要证据被截断则不允许宣称通过。模型引用必须是原文子串和合法同项目正典 ID。检查失败/证据不合法/覆盖不足为 inconclusive；不自动重试或修改正文。接受/采用、场景起草、事实审阅仍分别执行。

continuity 为显式第六任务连接，原规则检查入口保持无付费行为。新长篇项目设置 require_semantic_review，在 Agent scene_draft 采用前校验最新通过报告。draft_state_extraction_v1 从确切保存正文提取有原文跨度的状态变化，先写 fact_draft；不能把模型解释或提案自动当作 canon。当前这些增强通过 API/工作台使用，桌面复用相同后端，CLI 原有工作流单独保留。模型相关检查不能从逻辑上保证任意小说永无矛盾；验收必须包含自然中文对抗样例与真实调用证据。

## 31. 历史状态与明确修正

`temporal_state_v1` 在现有正典 Event 节点保存审阅通过的状态断言，不覆盖人物或物品的过去。首批类型为生死、伤势、位置、归属；明确初始值来自作者确认的 initial_state。写作读取场景入口状态，场景中途发生的死亡或转移不能提前变成开场事实。NEXT_SCENE 可达关系决定先后；未知、断链、循环或不可比较的顺序必须报告缺口。

自然抽取的兼容状态变化经 append_state 候选审阅后提交，记录完整来源正文 hash、原文跨度和字段历史指纹，防止陈旧来源或并发审阅覆盖新历史。本地 JSON 先原子持久化断言及审计事件，再发布内存状态；Neo4j 未有等价支持时明确拒绝。作者可以针对错误历史状态提交明确修正候选：同一项目、实体、字段及生效场景，固定修订后保存的真实原文范围，接受后新增纠正记录并保留旧证据；模型不能自行纠正或删除历史。

## 32. 独立整书规划任务

`planning_run_v1` 将整书设计保存在非正典规划分支。一次明确创建授权限定调用次数、每步修订次数和批量大小；依次生成蓝图、章场批次、语义检查与有限定点修订，再检查完整蓝图及全书场景结果/因果/伏笔清单。最终汇总检查不声称检查了尚不存在的五十万字正文。来源和结果使用精确提案版本与 hash，子提案不能被程序伪造成人工接受。

任务进度和调用预约与提案共用 SQLite 事务；已保存结果重启后可继续。未确认外部调用结果不会自动重发；需要用户明确选择可能再次付费的恢复。停止只允许当前调用结束并保存结果，不再发起下一次调用。配置、正典或来源变化必须暂停；预算不能悄悄增加。用户可以明确重新检查或选择阶段和修订要求恢复，旧产物保留。

整书完成后生成固定全部子提案和报告的 bundle。作者接受该清单并显式应用后，本地后端在图谱锁内校验全部来源、审查时效、全书结构和当前正典，一次发布世界、风格、章场及审计事件。派生收据失败可以根据完整事件恢复；不宣称跨数据库硬崩溃事务或外部模型调用恰好一次。桌面复用同一本地后端，CLI 的原场景流程继续与新增工作台规划任务区分。

## 33. 明确推理设置、调用上限与结果不确定性

以 `agent_runtime_v1`、`planning_run_v1` 和 `generation_review_v1` 为边界。只有官方 HTTPS api.deepseek.com 的 Chat Completions 连接允许明确 thinking_mode 与 low/high/max reasoning_effort；disabled 与明确 effort 不能同时使用。provider_default 加明确 effort 可由服务商启用推理。默认连接使用 llm_reasoning_effort，命名连接使用 reasoning_effort；省略保留原值，明确 null 清除。请求冻结连接、模型、预设与明确 effort；历史 ModelExecution 在 effort 缺失或 null 时不新增该键，避免伪造来源或改变旧任务指纹。

输出预算在服务构造 LLMRequest 时明确给出，财务防护在发请求前可看到最终上限；服务商适配器不得在背后扩张。没有明确推理选项时保留原预算。明确 low/high 或只开启 thinking 时，通常在原服务预算上加 32768 token，扩张后的总上限为 65536；max 同样受该总上限约束。当前规划上限为 52768；语义审查在实际耗尽旧上限后，明确通过已校验的服务级 allowance 选择 65536 总上限，默认或 disabled 的审查仍为原 8000。预算包含推理与最终结构化输出，不是预期用量、费用报价或足够完成任意任务的保证。这个本地预算策略不能改变实际 effort/model，也不放宽 schema 或自动重试。结构化规划审查在线路上只发送一次完整解析结构，附元数据、原文 hash 与准确引用登记表；本地原始文本不变，仍用于严格引文与时效校验，不丢字段或模糊修补。

适配器以安全的 ProviderError 区分已知失败与未知传输结果，保持 RuntimeError 兼容。完整 HTTP 响应、完整但无效或截断的输出属于已知失败；连接、超时、部分读取及未分类传输异常保守处理为未知。语义审查不得把未知失败变成普通可重查：诊断报告与 paused/uncertain_call 状态一并持久化，原 pending_call 和调用预约保留，需要明确 retry_uncertain_call 才能再次请求。已知截断仍不通过审查，但允许已有明确重查流程。两种情况都不退还已预约调用次数，不保存外部错误正文、凭据或隐藏推理文本。

## 34. 场景入口知识与已批准规划上下文

跨批规划必须原样传递此前场景 timeline_position，不因新批次重置事件日数；
事件发生时间、报告/上传时间与明确标注的回溯框架分开。较丰富的最近 12 场景
之外，非空 prior_scene_outcome_ledger 保留全部先前规划的 ID、时间、结果及
同蓝图 POV/地点身份，不生成状态摘要，也不将计划当成已实现事实。手动路径
只通过精确父蓝图映射图谱身份；未知映射拒绝。账本最多 2000 场景/120000 字符，
超限明确暂停，不删掉窗口外原件已封存、后续仅为副本等关键历史。源版本、哈希
和正典指纹继续固定。最终整书账本也携带时间与必需人物引用。

规划任务的步骤/整书审阅目标上限明确为 200000 字符，普通场景/通用审阅保持
100000。容量依据是实际 40 场景投影 37193 字符、仅作尺寸测试的重复至 200 场景
估算 129125 字符，以及独立合成 200 场景夹具 67873 字符；这些不是实际百章质量
验收。更大的真实输入仍须价格预检并在上限处失败。新增历史上下文使后续批次及
最终报告过期；无前序场景的第一批目标哈希保持不变。生成还应在既有字段中明确
决定性结论、独立证据与推理桥梁，区分保管/真实性与内容能证明什么、原始来源与
衍生副本、作者真相与人物实际获知；不新增虚构内容 schema 或伪造证据。

ContextPackBuilder 的省略/null 预算按项目解析：已批准长篇或启用语义审阅保护的
项目采用 AUTO 8000–16000 tokens，旧项目继续固定 4000。AUTO 从 8000 开始，
只有必要上下文超出时，基于同一图谱锁内的一次源数据/来源快照，按必要估算加
256 token 余量后向上取 2000 步长，最多 16000；不重读来源、不推断或删除 P0。
正常场景仍为 8000，超出 16000 仍严格阻断。显式正整数（包括 8000/4000）严格保留，
不自动提额；布尔值、零和负值拒绝。上下文 API 无请求体、空对象或 null 目标均选
项目默认，CLI build-context 同样默认自动解析并允许 --target-tokens 明确覆盖。
正文、对话、工作流和语义审阅共用同一构建器。P0 场景意图、正典、知识、状态和
文风仍受保护；超出目标继续返回 critical context_budget_exceeded 并在请求前阻止
完整起草，不能删硬上下文伪装成功。此估算不是供应商分词器或整个 HTTP 请求上限。

CLI、API 与源码构建桌面后端共用的模型 HTTP socket 超时默认值为 300 秒，
以容纳已观察到的数分钟思考与语义审查响应。启动前显式设置
`STORYGRAPH_LLM_TIMEOUT_SECONDS` 仍覆盖默认值，包括原有的 60 秒配置。
这不是整书任务总时限，不新增重试、协议切换或模型替换。超时的付费请求
仍可能结果未知，必须保留预约并遵守明确的未知调用恢复流程。

以 `context_pack_v1`、`graph_store_v1` 和 `temporal_state_v1` 为准。写作的知识边界与类型化状态都读取场景入口。当前场景内才获得的知识不能提前用于开场；有效期结束于当前场景的旧知识仍在入口可用。只有明确审阅的 Character.initial_knowledge 与先前可达的获知记录可作为入口知识，不从人物简介、作者全知或模型猜测推断。默认 through-scene 查询继续兼容，场景审查显式标记入口投影并排除失效/未来知识边。

可选 scene_plan 标记为 approved_plan_not_realized_facts，携带当前场景预期结局、情绪转折、篇幅预算、最多 30 条直接因果前置规划和当前伏笔埋设/回收动作。仅在既有规划判定成立后，才把当前已批准 Scene.summary 投影为可选 planned_summary；旧场景只有摘要不会因此升级为已批准规划，也不读取章节或未来场景摘要。该摘要完整属于受保护 P0，超预算时明确阻断而不截断；其中时刻、离场与动作是待在正文兑现的节拍，不是已经发生的正典，模型不得为扩写随意新增重大取证或秘密身份披露。运行使用已归属项目的稳定图谱 ID，不把本地规划 ID 或标题猜成引用。前置摘要/结局是已批准意图，不证明正文已写或事件已经实现；Draft 摘要仍是固定引用的非正典证据。埋设动作不发送隐藏回收含义，回收动作才携带相应预期解释。

这些语义节拍属于受保护的 P0 上下文，不机械复制到 must_include；文风仍由作者批准的风格约束控制。缺失、跨项目、无有效说明或超限的前置/伏笔关联产生 critical 缺口；预算不足时报告并阻止完整生成，不能截掉硬规划或补造前提。缺少规划的旧场景保持 scene_plan=null，不回写投影默认值。API/Web 与源码桌面共用此后端，CLI 保留既有入口；GitHub 仍只服务软件发布/更新。真实模型覆盖与剩余限制另记于 docs/acceptance-0.2.0.md，不把合成规模、篇幅分配或假服务商测试宣称为已完成真实百章整书验收。


Planning runs default to 80 model calls and allow an explicit per-run ceiling of
512 through creation or resume. Existing stored limits do not change automatically.
Resume cannot set a limit below cumulative reserved calls; increasing the limit
preserves call counts, outputs and history. The Web controls use the same ceiling.
This technical per-run bound is separate from any shared monetary or global-call
guard and does not authorize additional spending or automatic retries. Desktop
builds need a rebuilt backend and Web bundle to include this source change.


Plan semantic review supplies the frozen author instruction as a separate trusted
style source, including manual expansions through their exact parent blueprint.
Style findings still need exact target and applicable style evidence. Registry
aliases prioritize style/canon sources before target segments; full target input
is preserved. The brief participates in currentness checks, so earlier plan
reports may need explicit fresh review. Existing failed responses are unchanged;
no review is retried automatically. Rebuild the desktop backend to include this
source change in a local candidate.

## Local Writer Visibility v1 boundary

Writer-purpose positive projection is governed by `contracts/writer_visibility_v1.md`. Policies are CAS-versioned local Proposal SQLite records with project defaults and scene overrides, separate from Graph/canon and PLAN fingerprints. The full author Context Pack remains available for canon review; protected prose consumes only approved surface plans, positive claims, explicit public names and a source-labelled style capsule. Serialized protection survives loss of the runtime resolver sidecar by failing closed. Exact same-project Draft/version/hash/UTF-16 reader references and private expected inference are review constraints, not automatic reader facts or editing grants. Scene semantic-review freshness/adoption includes the current disclosure constraint; canonical style remains authoritative. API/Writer both preflight before provider calls, and Web preview displays actual transmitted messages. Legacy unisolated mode is explicit. This does not implement an inferred Reader Store.


Protected continuation, whole-scene revision and selection revision use explicit per-request instruction/editing-target grants with saved Draft version/hash/UTF-16 validation. Selection sends only the selected span. The Agent panel can preview the same actual action messages without a model call; an action button authorizes its displayed input without another confirmation. Additional sources/search/history are not implicitly disclosed. Legacy unprotected prose preserves the original full-context behavior and is explicitly marked `legacy_unisolated`.


## 叙述目录与可靠世界时序

`temporal_state_v1` 的场景入口状态和角色知识共用可靠世界偏序。Chapter/Scene目录顺序、`previous_scene_id`和规划`CAUSES`不是“前场全部事件已在后场开头发生”的证明。新长篇单批、整书bundle、结构导入及正文篇章composition的应用不再无条件按叙述槽位创建世界`NEXT_SCENE`；只有已接受`timeline_position`的确定区间能证明严格先于时才自动连边。明确并行/倒叙本身是合法小说结构。无法解析的日期、重叠和接触边界不从章号补齐，角色已跟踪事实在不可比时保留unknown/ambiguous缺口。

新的自动边保存确切时间文本hash与来源标记；只读投影验证同项目、应用/创建证据及现有时间一致。旧自动边由实际派生身份、source和创建事件窄识别，时间编辑使旧自动证明失效；不会把旧边当人工授权、删除历史或静默修改canon。作者显式手工NEXT_SCENE保留权威。目录和非正典前Draft摘要仍按叙述次序展示，不能转成人物知情或实际世界状态。正文critic允许不同的可靠世界前驱，不再假定世界前驱必须等于目录上一场。

这仍是场景粒度的偏序，没有引入场景内事件时钟、模型NLP猜测或新提案schema。当前未应用Project-only规划分支的生成/审查输入及canon fingerprint保持原规则；旧小说提案/响应不改造、不自动重审或付费重试。该行为进入CLI、API/Web与源码桌面的共同后端，旧安装器不自动包含修复，需单独重建核验。GitHub不承载小说数据同步。

自动持久化边可以保持稀疏，但内部读取必须合并全部仍有效的明确区间先于关系与人工世界时序，保证两个并行分支都已结束后的汇合场景能读取两边事实。内部偏序可用快照内索引/bitset，不写密集正典边、不加模型消息，也不跨图谱变更复用缓存。时间编辑使旧自动边证明失效后，不得仅靠未经审计的属性改动绕过unknown；作者通过现有场景编辑留下完整新时间及来源/审阅审计事件后，可以据新合法事实重建内部时序，旧边和收据仍不改写，后续只改标题也不抹去已批准时间。

默认项目级模型证据也排除已判定无可靠依据的自动NEXT_SCENE，避免长篇规划服务使用默认项目快照时把历史目录连边当成作者世界真相。已有场景项目的真实可信证据变化应使其旧PLAN证据指纹失效；底层完整canon hash仍含历史，当前未应用Project-only项目的快照/规划输入逐值不变。明确purpose=plan的既有投影本已排除结构NEXT_SCENE，不改其字段、窗口、提示或schema。


## SG-033：作者对话与叙事设计工具（0.3.0 本地开发候选）

创作策划属于主 Agent 的判断工作；框架提供受限工具、持久化决定、来源绑定、差异与影响分析。新边界见 contracts/authoring_session_v1.md。作者可从尚未确定真相的灵感或显式选择的既有资料开始；author_decided 仅表示设计层选择，不等于 Graph Store 正典。待定真相、备选解释、角色信念及人物说法分别保存。

主 Agent 的有界工具循环可查阅已选来源、检索会话与设计、读取角色视图、独立推演角色、计算变更影响并提出局部设计补丁。角色推演使用新的受限模型请求，固定服务端问题，不发送主会话或任意主 Agent 问题文字；子调用与主调用共享明确调用上限。正文仍使用原有 Writer Visibility 正向投影，不继承作者完整讨论。

作者明确采用设计补丁后，场景卡可以预览并编译到既有场景的写作策略。空项目还需经过可审阅的最小场景结构创建桥，方可试写；该桥只创建所审阅的人物、地点与计划，不要求完整世界或整书大纲，也不实现拟议剧情。已绑定场景的计划变更须通过同一路径预览原值/新值并明确审阅应用，仅更新该场景所列计划字段，保留未触及的正典与其他场景。完整作者计划 `author_summary` 与正向披露的 `surface_plan` 分开，后者不能自动覆盖完整作者摘要。正式设定写入仍须有审阅、来源、理由与事件记录。影响到的已编译策略必须因设计变更失效，而不能仅依赖 Graph 是否变化。

结构审阅与 Writer 边界编译是两个独立步骤；进入现有 Agent 写作后，生成正文仍须经过正文审阅及明确采用。写后回查固定真实 Draft 的版本、全文哈希与 UTF-16 引文，只生成读者已呈现及角色获知的待审记录；计划不是实际发生的证据。保留源版本、失败结果和未确定项，禁止自动把猜测或导入文本提升为正典。

会话、消息与提案历史在本地持久化，界面提供分页检索与历史提案详情，当前上下文窗口不代表全部历史。会话可明确重选既有 Source/outline 素材；来源改变使受影响卡片和策略需要重新核验与采用，不自动替换旧来源版本或复用旧编译结果。来源、设计、结构、披露、正文和事实审阅保留各自独立边界。

局部设计修改由框架合并实际提供的字段，并生成完整待审版本；修改待审方案时保留原方案及未改内容。同内容的下游卡复核也必须绑定明确卡片快照，不能用空操作或模型口头声明代替审批。正文核对由框架预读所选精确 Draft，并提供本回合批量引文定位及证据提案工具；模型判断获知与呈现，框架计算范围、填写来源并保留其他设计字段。已完成输出最多使用原回合额度中的一次格式/指定结构修正；来源或版本冲突、不确定调用与网络错误仍立即停止。

SG-033 验收时的源码 VERSION 为 0.3.0，当时测试了本地候选。真实作者协作闭环已完成有限验收：两张设计卡、一份 659 字符正文、精确引文回查、跨场影响分析及修改认知后的重新审核。工程测试、实际文学样本与五十万字级既有框架验收分别记录，不能互相替代；详见 [0.3.0 验收记录](acceptance-0.3.0.md)。当时已验证的安装基线为 v0.2.0。后续桌面发行包含下节的主 Agent 工作台。[v0.3.0 发布页](https://github.com/CZ0012/novelagent/releases/tag/v0.3.0)API/Web 和源码桌面共用上述后端，不新增正典写入通道；CLI 保留原有命令，暂无 authoring 会话命令。GitHub 仍仅用于软件发布/更新，不同步小说工作区。

## SG-034 主 Agent 工作台

正文和主 Agent 共用一个可调高的上下工作区。主会话的作用域是后端连接和作品，读章、看设计、切换场景属于本轮定位。空工作台接收灵感后创建本地项目、保存会话，并在讨论模型就绪时发起第一轮。项目和会话先落盘，后续模型调用失败时作者可以回到已有内容。

主 Agent 在既有有界循环内作为 MCP 客户端，服务端运行在同一后端进程中。工具提供项目查询、角色推演、影响分析、设计提案和界面定位；资源提供随程序分发的创作方法。模型连接沿用 discussion 任务配置。作者选择只聊构思或只做检查时，服务端收窄可用工具；协作模式可创建待审提案。角色模拟和 Writer 使用各自独立的输入。正式采用设计、审阅正文与写入正典仍由已有入口负责。

客户端以当前项目内的章场标识传递定位。用户可给单轮讨论附上已保存正文中的一段，服务端核对全文版本和哈希并按 UTF-16 范围读取。完整正文引用另行选择。对应协议见 [作者会话合同](../contracts/authoring_session_v1.md)。

## 0.3.1 模型连接与场景 Writer

Windows 本地后端可以并行管理 API Key 连接和作者单独批准的 ChatGPT 套餐连接。每项任务解析指定连接快照。账号凭据由当前 Windows 用户的 DPAPI 加密，存储在小说工作区之外，Web 仅获得连接状态和可选模型列表。登录能力限本机访问。官方套餐容量不足或流响应失败会停止该请求。现有场景、角色、读者披露和作品语言规则继续由框架决定实际模型输入。

主 Agent 从可用连接中为当前创作会话选择正文模型并给出理由；生成前校验连接指纹和账号授权，在写作界面显示当前模型和计费来源。作者可覆盖本次选择，正文仍走原有预览、生成提案和审阅流程。[模型运行合同](../contracts/agent_runtime_v1.md) · [作者会话合同](../contracts/authoring_session_v1.md)

## 0.4.0 作者工作台

左侧保存每个作品的章场、活动会话和页面定位，上下分区共用单一正文编辑状态和主会话。搜索结果绑定作品、会话和消息 ID，历史消息可在同一对话中定位。设置的两个状态读取独立恢复。直接保存连接时只合并该连接，选择用作主 Agent 时另外更新 discussion 分配；迟到读取和局部保存保留其他设置草稿。

项目指令和可追溯记忆属于本地作者上下文。当前作品和语言的相关条目供 Main 参考，角色推演与 Writer 继续通过各自的受限输入构建器。新会话标题有独立版本和执行状态；模型发现时记录该连接的可用模型，命名按模型、账号和服务范围校验，并与主回合预算分别计量。[作者会话合同](../contracts/authoring_session_v1.md)

### 0.4.1 的主 Agent 请求适配

主 Agent 内部仍通过严格单对象命令调用 MCP。Responses 适配器在 JSON 模式下确保输入消息含明确的格式要求，其余指令、作者上下文和角色信息沿用原有范围。桌面与 Web 共用该后端；回合是否成功由终止事件和响应内容共同决定。[0.4.1 验收记录](acceptance-0.4.1.md)

## 0.4.2 主 Agent 流式对话与本地作品文件夹

工作台有独立对话和作品内对话两个入口。独立对话存放在本地会话日志，使用主 Agent 的模型连接，模型只获得该对话的上下文。作者可以把整段对话关联到选定作品；同一事务迁移日志归属、标题与搜索索引，保留消息编号和历史文本。归入作品后的新回复使用该作品的语言。

主 Agent 从当前作品的章场和资料索引说明环境，标明本轮所选正文，按需求给出资料页或作品文件夹入口。桌面宿主保存目录授权，前端在本地提取文件、建议分类并显示变化。作者可选择用主模型判断一段预览，随后确认分类与导入范围。资料库按文件内容保留版本，已确认的目录清单按项目独立存储。作者在 Word 中继续修改文件时，工作台可以发现修订并提示核对。[作者会话合同](../contracts/authoring_session_v1.md)

工作台通过 POST 流消费当前回合的公开事件。回复按上游文本增量显示，只有通过现有格式、语言、工具和范围校验的结果才进入会话日志。UI 区分本地请求处理中、服务商思考信号、工具运行与正在生成回复；作者可继续回看之前的消息。显式思考强度只影响本轮 Main 模型快照。角色推演和后续写作使用各自原有配置。网络断开后从已保存会话恢复，不能自动再次提交。API/Web 和源码桌面共用该路径。

工作台的文件核对清单和创作区共享有界的垂直空间，资料阅读区和主 Agent 在创作区内独立分配高度。资料库按分配给它的容器计算可用高度。选中文稿只加载本地阅读视图；供模型使用的资料仍由原有选择操作控制。

## 合订稿续写（0.5.0）

作品文件夹可单选一份合订 TXT，避免混入分章稿、历史大纲和废稿。资料页提供独立的本地全文分章入口，使用现有 Source Store。标题独占一行，卷名不占章节序号。保留带「（未）」等标记的尾部章节标题，作者可在预览里更改最后已写章。卷首文字、未纳入的文字和原件仍在来源资料中。旧结构分析入口独立保留，达到字符、章节或场景上限时提示检测到的截断。

目录和正文分两步。后端按确切来源生成索引指纹，作者核对并确认后记录结构提案和审阅决定，经现有结构应用路径创建章场，批量保存派生引用。第二次确认后才按 UTF-16 原文范围批量初始化空场景的 Draft，后续编辑保留版本。两步之间可重开同一资料恢复进度，不能据此承诺跨库崩溃原子性。前序场景只表示阅读顺序。桌面壳继续复用本地 API。示例和边界见 [Source 契约](../contracts/source_document_v1.md)。

语义审阅跟踪已声明上一场的最新有效正文版本与全文摘要哈希。作者可以预览并明确附带最多 1,500 字符的原文尾段作为非正典证据。空场景的普通起草还可另行勾选这段文字，写作授权与审阅授权互不继承。受保护 Writer 保持原先的正向许可，不能借此扩大范围。规则质检只报告有限的明确知情表达；模型审阅仍须单独触发。编辑器恢复副本只存在于本地独立缓存，恢复需版本一致并经作者选择。

本次涉及 [Agent 运行](../contracts/agent_runtime_v1.md)、[语义审阅](../contracts/generation_review_v1.md)、[规则检查](../contracts/continuity_report_v1.md) 和 [提案](../contracts/proposal_artifact_v1.md) 契约。源码构建、正式发布和作者的实际安装分别核验，GitHub 仅用于软件更新。

## 叙事记忆与跨章影响分析（0.5.0）

见 [narrative_memory_v1](../contracts/narrative_memory_v1.md)。编辑器和项目笔记共用一个叙事记忆面板，服务端复用当前作品的 Graph、Source 和 Draft Store。SQLite FTS5 按作品和授权范围维护原文窗口，在检索时核对当前版本，只有发生变化的条目需要重建分词索引。使用中文双字、英文单词、具体短语、稀有度、有限概念词表与场景实体提示。自动提示在本机执行，不调用模型。正文证据按叙述顺序限定在目标场景之前，世界时间和角色认知仍由原有规则判定。全场写后查证按保存版本与哈希执行。目录顺序本身不能证明世界时序。

主结果按相关度排序，允许相邻章节独占多条。界面另行请求最多三条相关度相近的其他章节线索，默认收起，不挤占主要结果。直接指定本场的伏笔及必需规划关系独立保留。作者设定触发词或实体时，系统可唤醒相关计划。版本变化的引文需要重查。显式作者连接、图谱因果、埋设和回收路径与正文相似性分开报告。影响分析参考当前及上一版用语寻找可能受改动影响的后文，并显示命中片段。模型查看设计影响时只获取结构依赖与版本元数据，不自动传送下游正文。

跨书只允许同语言作品间显式授权指定场景的当前保存稿或指定资料的确切修订。接收作品还要选用授权。撤销或来源失效时停止后续访问。主 Agent 单轮附件与独立记忆排序各有显式选择，最多八段，后者通过讨论连接调用一次。作者计划、引文、模型建议均不得自动成为正典或 Writer 输入。正文演示、压测和真实服务商验收分别记录。

本地索引包含明文片段。与伏笔和授权记录一起保存在工作区的 narrative_memory.sqlite，按本地作者资料保护。桌面宿主和 Web 使用相同 API，CLI 没有新增记忆交互入口，工作区不会随 GitHub 更新包发布。

## 人物引用与参照写作（0.5.0）

后端在 API 生命周期中启动一本书一份逻辑索引的后台任务。已存正文变化会排队重算。Graph Store 继续保存已确认设定，references.sqlite 保存可重建的人名、别名、台词、动作、受话者、称谓证据及作者的局部修正。启动补索引和保存触发的更新不能联网。每条引用绑定场景、Draft 版本、哈希和 UTF-16 原文范围。自动归属可以错误，不能代替角色知识授权。别名修正仍需完整权限，工作区备份应包含此库。

工作台允许作者浏览整本书。参照写作准备输入时只读取目标之前的已存场景，另外允许一个明确选定的当前底稿。合订稿对应章节必须通过原始导入提案、来源、目录和版本校验。规划章节不会因此变成 Draft。现有受保护项目、需要语义审阅的场景及生效中的可见性约束继续走原写作流程。

本地按人物提及、说话对象、相似处境及近期活动筛选旧例。普通全文检索继续按相关度排名，强相关的相邻章可同时入选。独立的亲属称谓检查只提示可能冲突，作者可对看原文。文风范围限同语言的 40 个先前场景，按整段统计节奏，正文样本最多六段。整本索引、其他人物的推演和主 Agent 计划不会发送给单个人物。每个角色只接收自己的名字、历史用例和分阶段的本场情境标签。

参照写作预览固定本次底稿、参照、指令、模型配置和输入指纹。作者授权后按主 Agent 规划、零至四次独立推演、Writer 统一成文的顺序调用。结果落在待审提案。工作台可以重新打开近期记录查看进度、角色建议、段落分布和提案里的称谓疑点。记录保存在 proposals.sqlite 中。已校验的阶段公开结果可在同一预览下显式授权复用。中断的流式正文不进入提案，结果不明的请求不能自动重放。每轮之前和模型返回之后重新核对输入与权限。

已配置连接仍是默认入口。独立的 CLI 试写或带本机校验配置的 Windows 开发版可选用本机官方 Codex app-server。每个角色使用单独的临时线程，禁用工具和外部搜索。程序不读取 Codex 登录令牌，不将其写入 StoryGraph。该路径使用单独的 ChatGPT 登录和对应额度，选择时检查本机边界，不允许远程客户端指定程序路径、模型或命令。原生登录回调只显示允许的错误类别，保留原有校验。具体输入、验证、调用上限和恢复语义见 [manuscript_references_v1](../contracts/manuscript_references_v1.md)。本地构建、签名发布与用户安装需要分别验证。
