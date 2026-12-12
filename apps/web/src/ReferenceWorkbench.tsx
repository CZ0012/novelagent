import { useEffect, useRef, useState } from "react";
import { Search, Users, RefreshCw, ArrowRight, Feather } from "lucide-react";
import { apiGet, type Draft, type ProjectOutline, type SourceDocumentSummary } from "./api";
import { authoringSha256 } from "./authoring";
import { APP_LOCALE } from "./localization";
import { modelExecutionLabel } from "./ModelRoutingSettings";
import { correctReferenceUsage, generateReferenceWriting, groupReferenceUsages, loadReferenceCharacters, loadReferenceUsages, previewReferenceWriting, referenceAtCaret, refreshReferences, saveReferenceAliases, visibleReferenceCharacters, updateStyleChapterRange, referenceWritingAvailability, loadReferenceHosts, referenceTrialSelected, referenceFailureMessage, loadReferenceRunStatus, referenceRunAction, referenceResumeAuthorization, type ReferenceRunStatus, type ReferenceExecution, type ReferenceHosts, type ReferenceReceipt, type ReferenceCharacter, type ReferencePage, type ReferenceStatus, type ReferenceUsage, type ReferenceWritingInput, type ReferenceWritingPreview } from "./ReferenceApi";
import "./ReferenceWorkbench.css";
import { recentReferenceRuns, type ReferenceHistoryItem } from "./ReferenceApi";
import { reviewReferenceProposal, type RelationshipLead, type RelationshipReview, type PassageRhythm, type PerformanceOption } from "./ReferenceApi";
type Props = {
  apiBase: string;
  projectId: string;
  sceneId: string;
  project?: ProjectOutline;
  draft: Draft | null;
  draftDirty: boolean;
  canGenerate: boolean;
  canEdit: boolean;
  modelReady: boolean;
  writingReady?: boolean;
  revisionReady?: boolean;
  protectedScope?: boolean;
  sources: SourceDocumentSummary[];
  selection?: string;
  caret?: number;
  onOpenProposal: (id: string) => void;
  onJump?: (usage: ReferenceUsage) => void;
};
export function ReferenceWorkbench(props: Props) {
  return <ReferencePanel key={`${props.apiBase}:${props.projectId}:${props.sceneId}`} {...props} />;
}
function ReferencePanel(p: Props) {
  const en = APP_LOCALE === "en-US", t = (zh: string, english: string) => en ? english : zh;
  const [open, setOpen] = useState(false), [tab, setTab] = useState<"find" | "write">("find"), [characters, setCharacters] = useState<ReferenceCharacter[]>([]), [status, setStatus] = useState<ReferenceStatus | null>(null), [page, setPage] = useState<ReferencePage | null>(null);
  const [character, setCharacter] = useState(""), [query, setQuery] = useState(""), [kind, setKind] = useState(""), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [instruction, setInstruction] = useState(""), [styles, setStyles] = useState<string[]>([]), [actors, setActors] = useState<string[]>([]), [source, setSource] = useState(""), [separate, setSeparate] = useState(true), [preview, setPreview] = useState<ReferenceWritingPreview | null>(null), [aliases, setAliases] = useState("");
  const [original, setOriginal] = useState<{
    usage: ReferenceUsage;
    draft: Draft;
  } | null>(null), [generatedId, setGeneratedId] = useState("");
  const [writerCharacters, setWriterCharacters] = useState<ReferenceCharacter[]>([]), [writerStatus, setWriterStatus] = useState<ReferenceStatus | null>(null);
  const [actorQuery, setActorQuery] = useState(""), [showQuestionable, setShowQuestionable] = useState(false), [exploreQuery, setExploreQuery] = useState(""), [showExploreQuestionable, setShowExploreQuestionable] = useState(false);
  const [rangeStart, setRangeStart] = useState("1"), [rangeEnd, setRangeEnd] = useState("1");
  const [hosts, setHosts] = useState<ReferenceHosts | null>(null), [trialOptIn, setTrialOptIn] = useState(false);
  const [review, setReview] = useState<RelationshipReview | "stale" | null>(null);
  useEffect(() => {
    let live = true;
    setReview(null);
    if (generatedId && !p.protectedScope && writerStatus?.state === "ready") {
      void reviewReferenceProposal(p.apiBase, p.projectId, p.sceneId, generatedId, 1)
        .then(value => { if (live && value.proposal_id === generatedId) setReview(value); })
        .catch(() => { if (live) setReview("stale"); });
    }
    return () => { live = false; };
  }, [generatedId, p.apiBase, p.projectId, p.sceneId, p.protectedScope, writerStatus?.state, writerStatus?.revision]);
  const [receipt, setReceipt] = useState<{
    calls: number;
    receipts: ReferenceReceipt[];
  } | null>(null);
  const trial = referenceTrialSelected(trialOptIn, hosts);
  const [watchedRun, setWatchedRun] = useState<{
    fingerprint: string;
    names: string[];
    rhythm?: PassageRhythm | null;
  } | null>(null);
  const [runState, setRunState] = useState<{
    fingerprint: string;
    status: ReferenceRunStatus;
  } | null>(null);
  const [history, setHistory] = useState<ReferenceHistoryItem[]>([]);
  const [historyError, setHistoryError] = useState(false);
  const resultSection = useRef<HTMLDivElement>(null);
  const previewSection = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open || tab !== "write" || !p.sceneId || p.protectedScope) return;
    let live = true;
    void recentReferenceRuns(p.apiBase, p.projectId, p.sceneId).then(data => {
      if (live) { setHistory(data.runs); setHistoryError(false); }
    }).catch(() => { if (live) setHistoryError(true); });
    return () => { live = false; };
  }, [open, tab, p.apiBase, p.projectId, p.sceneId, p.protectedScope, runState?.status.state, generatedId]);
  useEffect(() => {
    if (preview) previewSection.current?.scrollIntoView({ block: "start" });
  }, [preview]);
  const [retryConsent, setRetryConsent] = useState(false), [runError, setRunError] = useState("");
  const scope = useRef(0), writingScope = useRef(0), pending = useRef(false);
  const scenes = p.project?.chapters.flatMap(c => c.scenes.map(s => ({ ...s, label: `${c.title} · ${s.title}` }))) ?? [];
  const currentIndex = scenes.findIndex(s => s.id === p.sceneId), earlier = currentIndex < 0 ? [] : scenes.slice(0, currentIndex);
  const input: ReferenceWritingInput = { instruction, style_scene_ids: styles, character_ids: actors, expected_current_draft_id: p.draft?.id ?? null, mode: p.draft?.text.trim() || source ? "rewrite" : "create", separate_actors: separate, ...(trial ? { host: "codex_trial" as const } : {}), ...(!p.draft?.text.trim() && source ? { source_document_id: source } : {}) };
  const inputKey = JSON.stringify(input);
  useEffect(() => {
    writingScope.current++;
    setPreview(null);
    setError("");
    setRetryConsent(false);
  }, [inputKey, p.draftDirty, p.canGenerate, p.protectedScope, writerStatus?.state, writerStatus?.revision]);
  useEffect(() => () => {
    scope.current++;
    writingScope.current++;
  }, []);
  useEffect(() => {
    if (!watchedRun)
      return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const fingerprint = watchedRun.fingerprint;
    setRunError("");
    async function poll() {
      try {
        const status = await loadReferenceRunStatus(p.apiBase, p.projectId, p.sceneId, fingerprint);
        if (!live)
          return;
        setRunState({ fingerprint, status });
        setRunError("");
        if (status.state === "completed" && status.proposal_id)
          setGeneratedId(status.proposal_id);
        if (["new", "completed", "failed", "unknown"].includes(status.state) && !pending.current)
          return;
      }
      catch (e) {
        if (live)
          setRunError(referenceFailureMessage(e, en));
      }
      if (live)
        timer = setTimeout(() => void poll(), 2000);
    }
    void poll();
    return () => {
      live = false;
      if (timer)
        clearTimeout(timer);
    };
  }, [watchedRun, p.apiBase, p.projectId, p.sceneId]);
  useEffect(() => {
    setRetryConsent(false);
  }, [preview?.fingerprint]);
  async function action(work: () => Promise<void>) {
    if (pending.current)
      return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await work();
    }
    catch (e) {
      setError(referenceFailureMessage(e, en));
    }
    finally {
      pending.current = false;
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!open)
      return;
    let live = true;
    void loadReferenceHosts(p.apiBase).then(value => {
      if (live) {
        setHosts(value);
        if (!value.codex_trial)
          setTrialOptIn(false);
      }
    }).catch(() => {
      if (live) {
        setHosts(null);
        setTrialOptIn(false);
      }
    });
    return () => {
      live = false;
    };
  }, [open, p.apiBase]);
  useEffect(() => {
    if (!open)
      return;
    let live = true;
    async function load() {
      try {
        const result = await loadReferenceCharacters(p.apiBase, p.projectId);
        if (live) {
          setCharacters(result.characters);
          setStatus(result.status);
        }
      }
      catch (e) {
        if (live)
          setError(referenceFailureMessage(e, en));
      }
    }
    void load();
    const timer = setInterval(() => {
      void load();
    }, 5000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [open, p.apiBase, p.projectId]);
  useEffect(() => {
    if (!open)
      return;
    const version = ++scope.current;
    const timer = setTimeout(() => {
      void loadReferenceUsages(p.apiBase, p.projectId, { character_id: character, query, kind }).then(result => {
        if (scope.current === version) {
          setPage(result);
          setStatus(result.status);
        }
      }).catch(e => {
        if (scope.current === version)
          setError(referenceFailureMessage(e, en));
      });
    }, 250);
    return () => {
      scope.current++;
      clearTimeout(timer);
    };
  }, [open, character, query, kind, p.apiBase, p.projectId, status?.revision]);
  useEffect(() => {
    if (!open || !p.sceneId)
      return;
    let live = true;
    void loadReferenceCharacters(p.apiBase, p.projectId, p.sceneId).then(result => {
      if (live) {
        setWriterCharacters(result.characters);
        setWriterStatus(result.status);
      }
    }).catch(e => {
      if (live)
        setError(referenceFailureMessage(e, en));
    });
    return () => {
      live = false;
    };
  }, [open, p.apiBase, p.projectId, p.sceneId, status?.revision, status?.state]);
  const exploration = visibleReferenceCharacters(characters, exploreQuery, showExploreQuestionable, [character]);
  const writerChoices = visibleReferenceCharacters(writerCharacters, actorQuery, showQuestionable, actors);
  function applyStyleRange(operation: "add" | "remove") {
    const result = updateStyleChapterRange(p.project, p.sceneId, styles, Number(rangeStart), Number(rangeEnd), operation);
    if (result.error) {
      setError(result.error === "limit" ? t("文风范围最多包含 40 个场景，请先移除部分范围。", "Style references allow at most 40 scenes. Remove a range first.") : t("请输入有效的章节顺序范围。", "Enter a valid chapter sequence range."));
      return;
    }
    setError("");
    setStyles(result.ids);
  }
  const selected = characters.find(c => c.id === character);
  useEffect(() => {
    setAliases(selected?.aliases.join("、") ?? "");
  }, [selected?.id, selected?.version]);
  function findSelection() {
    setOpen(true);
    setTab("find");
    void action(async () => {
      const list = characters.length ? characters : (await loadReferenceCharacters(p.apiBase, p.projectId)).characters;
      setCharacters(list);
      const match = referenceAtCaret(p.draft?.text ?? "", p.caret ?? 0, list);
      const names = list.filter(c => [c.name, ...c.aliases].includes((p.selection ?? "").trim()));
      const named = names.length === 1 ? names[0] : undefined;
      setCharacter(named?.id ?? match?.id ?? "");
      setQuery(named || match ? "" : (p.selection ?? "").trim().slice(0, 200));
    });
  }
  function openOriginal(u: ReferenceUsage) {
    void action(async () => {
      const draft = await apiGet<Draft>(p.apiBase, `/projects/${encodeURIComponent(p.projectId)}/scenes/${encodeURIComponent(u.scene_id)}/drafts/${encodeURIComponent(u.draft_id)}`);
      if (draft.id !== u.draft_id || draft.project_id !== p.projectId || draft.scene_id !== u.scene_id || draft.version !== u.version || draft.text.slice(u.start, u.end) !== u.quote || await authoringSha256(draft.text) !== u.text_sha256)
        throw new Error(t("引用版本已变化，请刷新索引。", "Reference version changed. Refresh the index."));
      setOriginal({ usage: u, draft });
    });
  }
  const targetScene = scenes.find(s => s.id === p.sceneId);
  const indexBlocked = writerStatus?.state !== "ready";
  const { missingCreationContext, previewBlocked: blocked, generationBlocked, writerReady } = referenceWritingAvailability({
    canGenerate: p.canGenerate, dirty: p.draftDirty, protectedScope: !!p.protectedScope, sceneId: p.sceneId, indexReady: !indexBlocked,
    mode: input.mode, hasPov: !!targetScene?.pov_character_id, hasLocation: !!targetScene?.location_id,
    discussionReady: trial || p.modelReady, writingReady: trial || (p.writingReady ?? p.modelReady), revisionReady: trial || (p.revisionReady ?? p.modelReady)
  });
  const matchingRun = preview && runState?.fingerprint === preview.fingerprint ? runState.status : null;
  const runAction = referenceRunAction(matchingRun);
  const continuation = runAction === "resume";
  const submitBlocked = generationBlocked || busy || runAction === "loading" || runAction === "wait" || runAction === "open" || (continuation && (!retryConsent || !matchingRun?.run_id));
  const kindLabel = (value: string) => ({ speech: t("台词", "Speech"), action: t("动作", "Action"), mention: t("提及", "Mention"), recipient: t("受话者", "Recipient") }[value] ?? value);
  const statusLabel = status ? ({ ready: t("索引就绪", "Index ready"), stale: t("正文有更新", "Manuscript changed"), indexing: t("后台索引中", "Indexing in background"), error: t("索引失败", "Index failed"), pending: t("等待索引", "Awaiting index") }[status.state]) : t("读取本地索引", "Loading local index");
  return <section className="reference-workbench" aria-label={t("人物与文风", "Characters and style")}>
    <div className="reference-launch">
      <button type="button" aria-expanded={open} onClick={() => setOpen(v => !v)}>
        <Users size={15} />{t("人物与文风", "Characters & style")}</button>
      <button type="button" onClick={findSelection}>
        <Search size={14} />{t("查找人物用例", "Find character usages")}</button>
      <small>{t("本地自动索引 · 按原文定位", "Automatic local index · Exact text")}</small>
    </div>
    {open && <div className="reference-body">
      <header>
        <div>
          <strong>{t("像查找代码引用一样了解人物", "Explore characters through their references")}</strong>
          <p>{t("索引与修正是非正式参考，不改写正文或正式设定。", "Index and corrections are noncanon references; manuscript and canon remain unchanged.")}</p>
        </div>
        <button type="button" disabled={busy || !p.canEdit} onClick={() => void action(async () => setStatus(await refreshReferences(p.apiBase, p.projectId)))}>
          <RefreshCw size={14} />{t("刷新索引", "Refresh index")}</button>
      </header>
      <div className="reference-progress" role="status">{statusLabel}{status && ` · ${status.indexed_scenes}/${status.total_scenes}`} {status && status.total_scenes > 0 && <progress value={status.indexed_scenes} max={status.total_scenes} />}</div>
      <nav className="reference-tabs" aria-label={t("人物工作台", "Character workbench")}>
        <button type="button" aria-pressed={tab === "find"} onClick={() => setTab("find")}>
          <Search size={14} />{t("人物引用", "Character references")}</button>
        <button type="button" aria-pressed={tab === "write"} onClick={() => setTab("write")}>
          <Feather size={14} />{t("参照写作", "Write with references")}</button>
      </nav>
      {error && <p role="alert" className="reference-error">{error}</p>}
      {original && <section className="reference-original" aria-label={t("精确历史正文", "Exact historical manuscript")}>
        <header>
          <strong>{original.usage.chapter_title} · {original.usage.scene_title} · v{original.draft.version}</strong>
          <button type="button" onClick={() => setOriginal(null)}>{t("关闭原文", "Close original")}</button>
        </header>
        <small>{original.draft.id} · {original.usage.start}–{original.usage.end}</small>
        <pre>{original.draft.text.slice(0, original.usage.start)}<mark>{original.draft.text.slice(original.usage.start, original.usage.end)}</mark>{original.draft.text.slice(original.usage.end)}</pre>
      </section>}
      <div ref={resultSection} className="reference-result">
      {tab === "write" && !p.protectedScope && historyError && <p role="status">{t("暂时无法读取近期试写，已保存的提案仍可在提案列表查看。", "Recent trials are unavailable. Saved Proposals are still listed.")}</p>}
      {tab === "write" && !p.protectedScope && history.length > 0 && <details className="reference-history">
        <summary>{t("本场近期试写", "Recent trials for this scene")} · {history.length}</summary>
        <small>{t("只查看记录，不发送新请求。续写中断的任务需重新预览相同输入并明确授权。", "Viewing a record never starts a model call. Resume only from an identical preview with fresh consent.")}</small>
        {history.map(row => <div key={row.fingerprint}>
          <span>{row.started_at ? new Date(row.started_at).toLocaleString(APP_LOCALE) : row.fingerprint.slice(0, 8)} · {runLabel(row.state)} · {row.receipts[0]?.model}</span>
          <button type="button" disabled={busy} onClick={() => {
            setGeneratedId("");
            setRunState(null);
            setPreview(null);
            setRetryConsent(false);
            setReceipt(row.state === "completed" ? { calls: row.receipts.filter(r => r.status !== "reused").length, receipts: row.receipts } : null);
            setWatchedRun({ fingerprint: row.fingerprint, names: row.names, rhythm: row.rhythm });
            if (resultSection.current) {
              const box = resultSection.current.querySelector("details");
              if (box) box.open = false;
              resultSection.current.scrollIntoView({ block: "start" });
            }
          }}>{t("查看进度与结果", "View progress and result")}</button>
        </div>)}
      </details>}
      {runState && runState.status.state !== "new" && <ReferenceRunProgress status={runState.status} />}
      {runError && <p role="alert" className="reference-error">{runError}</p>}
      {receipt && <ReferenceReceipts calls={receipt.calls} receipts={receipt.receipts} />}{generatedId && <p role="status">{t("写作提案已保存，等待审阅。", "Writing Proposal saved for review.")} <button type="button" onClick={() => p.onOpenProposal(generatedId)}>{t("打开提案", "Open Proposal")}</button>
      </p>}
      {review === "stale" && <p role="status">{t("提案或索引已变化，无法核对原版本。提案已保存，无需重新生成。", "The original review is unavailable. The Proposal is saved. Do not regenerate.")}</p>}
      {review && review !== "stale" && review.proposal_id === generatedId && !p.protectedScope && <section className="reference-receipts">
        {review.fingerprint === watchedRun?.fingerprint && <>
          <RoleOptions options={review.performances} names={watchedRun.names} />
          <RhythmComparison samples={watchedRun.rhythm} output={review.rhythm} />
        </>}
        <strong>{t("提案称呼核对", "Proposal relationship check")} · v{review.version}</strong>
        {review.relationships.length === 0 && <p>{t("本地规则未找到明显的亲属称呼冲突，仍需人工审阅。", "No matches under the local kinship rules. Human review is still required.")}</p>}
        {review.relationships.map((row, i) => <RelationshipExcerpt key={i} lead={row} />)}
      </section>}
      </div>
      {tab === "find" ? <>
        <div className="reference-filters">
          <label>{t("人物", "Character")}<select value={character} onChange={e => setCharacter(e.target.value)}>
            <option value="">{t("全部人物", "All characters")}</option>{exploration.characters.map(c => <option key={c.id} value={c.id}>{c.name} · {c.usage_count}</option>)}</select>
          </label>
          <label>{t("查找原文", "Find exact text")}<input value={query} maxLength={200} onChange={e => setQuery(e.target.value)} placeholder={t("姓名、别名或原文片段", "Name, alias or exact passage")} />
          </label>
          <label>{t("用例类型", "Usage type")}<select value={kind} onChange={e => setKind(e.target.value)}>
            <option value="">{t("全部类型", "All types")}</option>{["speech", "action", "mention", "recipient"].map(k => <option key={k} value={k}>{kindLabel(k)}</option>)}</select>
          </label>
        </div>
        {selected && <details className="reference-aliases">
          <summary>{t("姓名与别名修正", "Name and alias correction")} · {selected.name}</summary>
          <label>{t("别名（顿号或逗号分隔）", "Aliases (comma separated)")}<input value={aliases} onChange={e => setAliases(e.target.value)} />
          </label>
          <button type="button" disabled={busy || !p.canEdit} onClick={() => void action(async () => {
            await saveReferenceAliases(p.apiBase, p.projectId, selected, aliases.split(/[、,，\n]/).map(s => s.trim()).filter(Boolean));
            const result = await loadReferenceCharacters(p.apiBase, p.projectId);
            setCharacters(result.characters);
            setStatus(result.status);
          })}>{t("保存非正式别名", "Save noncanon aliases")}</button>
        </details>}
        <div className="reference-roster-filter">
          <label>{t("筛选人物姓名或别名", "Filter character names or aliases")}<input value={exploreQuery} onChange={e => setExploreQuery(e.target.value)} />
          </label>
          <label className="reference-inline">
            <input type="checkbox" checked={showExploreQuestionable} onChange={e => setShowExploreQuestionable(e.target.checked)} />{t("显示待核对姓名候选", "Show questionable name candidates")}</label>
          <small>{t("显示人物", "Characters shown")} {exploration.characters.length}/{exploration.total} · {t("最多显示 80 位，请输入姓名缩小范围。", "Up to 80 shown. Filter by name to narrow the list.")}</small>
        </div>
        <div className="reference-results">{page && <small>{t("原文用例", "Exact usages")} · {page.total_matches}</small>}{groupReferenceUsages(page?.usages ?? []).map((g, i) => <section className="reference-group" key={i}>
          <h4>{g.chapter} <span>{kindLabel(g.kind)}</span>{g.uncertain && <em>{t("归属待确认", "Attribution uncertain")}</em>}</h4>{g.usages.map(u => <UsageCard key={u.id} usage={u} characters={characters} canEdit={p.canEdit && !busy} onJump={openOriginal} onCorrect={(actor, recipient) => void action(async () => {
            await correctReferenceUsage(p.apiBase, p.projectId, u, actor, recipient);
            setPage(await loadReferenceUsages(p.apiBase, p.projectId, { character_id: character, query, kind }));
          })} />)}</section>)}{!page?.usages.length && <p className="reference-empty">{t("暂无匹配。先保存正文，后台会建立索引；也可搜索原文或刷新索引。归属不明的台词会标记为待确认。", "No matches yet. Save manuscript to build the index, search exact text, or refresh. Unattributed speech stays explicitly uncertain.")}</p>}{page?.more && <button type="button" disabled={busy} onClick={() => void action(async () => {
            const next = await loadReferenceUsages(p.apiBase, p.projectId, { character_id: character, query, kind, offset: page.next_offset ?? 0 });
            setPage({ ...next, usages: [...page.usages, ...next.usages] });
          })}>{t("加载更多原文用例", "Load more exact usages")}</button>}</div>
      </> : <div className="reference-writing">
        <p>{t("普通未保护场景 · 仅生成待审提案。目标是当前场景，已有正文时按精确保存版本重写。", "Ordinary unprotected scene · Generates a reviewable Proposal. Target is the current scene; existing prose uses its exact saved Draft.")}</p>
        <div className="reference-target">
          <strong>{scenes.find(s => s.id === p.sceneId)?.label || p.sceneId}</strong>
          <small>{input.mode === "create" ? t("新写", "Create") : t("重写", "Rewrite")}{p.draft && ` · ${p.draft.id} · v${p.draft.version}`}</small>
        </div>
        {blocked && <p className="reference-error">{p.draftDirty ? t("请先保存正文，再预览写作输入。", "Save manuscript before previewing writing inputs.") : p.protectedScope ? t("此场景需要受保护写作流程，请使用 Main Agent 的审阅写作入口。", "This scene requires the protected writing flow. Use reviewed writing in Main Agent.") : missingCreationContext ? t("空白新写需要场景 POV 和地点；已有保存正文或匹配导入原文的重写不受此限制。", "Empty creation needs scene POV and location. Rewriting an exact saved Draft or matched imported original does not.") : indexBlocked ? t("目标之前的人物索引尚未就绪，请等待后台完成或刷新索引。", "The earlier-manuscript index is not ready. Wait for indexing or refresh.") : t("需要写作权限和当前场景。", "Writing permission and a current scene are required.")}</p>}
        <ReferenceTrialHost hosts={hosts} optedIn={trialOptIn} disabled={busy} onChange={setTrialOptIn} />
        <label>{t("写作要求", "Writing instruction")}<textarea rows={3} value={instruction} maxLength={4000} onChange={e => setInstruction(e.target.value)} placeholder={t("描述要写什么、推进到哪里，以及希望保留的口吻。", "Describe what to write, where to take it and the voice to preserve.")} />
        </label>
        {!p.draft?.text.trim() && <label>{t("可选：使用已核对导入章节的原文", "Optional: original text from a reviewed imported chapter")}<select value={source} onChange={e => setSource(e.target.value)}>
          <option value="">{t("不使用导入原文", "No imported original")}</option>{p.sources.filter(s => s.project_id === p.projectId && s.extraction_status === "ready" && s.language === p.project?.language).map(s => <option key={s.id} value={s.id}>{s.title}</option>)}</select>
          <small>{t("仅允许后台已核对、与目标锚定章节匹配的精确原文；未采纳的计划不会进入输入。", "Only exact original text matched to the target by reviewed intake is allowed. Unadopted plans are excluded.")}</small>
        </label>}
        <fieldset>
          <legend>{t("人物建议（默认自动选择）", "Character suggestions (automatic by default)")}</legend>
          <small>{t("可指定最多 4 位人物；仅参考目标之前的正文。", "Choose up to 4 characters; only earlier manuscript is referenced.")}</small>
          <label>{t("筛选可用人物", "Filter available characters")}<input value={actorQuery} onChange={e => setActorQuery(e.target.value)} />
          </label>
          <label className="reference-inline">
            <input type="checkbox" checked={showQuestionable} onChange={e => setShowQuestionable(e.target.checked)} />{t("显示待核对姓名候选（请先核对归属）", "Show questionable candidates (verify attribution first)")}</label>
          <small>{t("仅显示目标之前的人物", "Only characters before the target")} · {writerChoices.characters.length}/{writerChoices.total}</small>
          <div className="reference-checklist">{writerChoices.characters.map(c => <label key={c.id}>
            <input type="checkbox" checked={actors.includes(c.id)} disabled={!actors.includes(c.id) && actors.length >= 4} onChange={e => setActors(v => e.target.checked ? [...v, c.id] : v.filter(id => id !== c.id))} />{c.name}</label>)}</div>
          <label>
            <input type="checkbox" checked={separate} onChange={e => setSeparate(e.target.checked)} />{t("独立人物模拟（会增加调用次数）", "Separate character simulation (additional calls)")}</label>
        </fieldset>
        <fieldset>
          <legend>{t("作者指定文风范围", "Author-selected style range")}</legend>
          <small>{t("仅选择当前目标之前的场景，默认不选。", "Select scenes before the target; none selected by default.")}</small>
          <div className="reference-range">
            <strong>{t("按章节范围选取文风", "Select style by chapter range")}</strong>
            <small>{t("按目录顺序编号，包含起止章。可多次添加不连续的范围，只纳入目标之前的场景，合计最多 40 个。", "Use inclusive chapter numbers. Add several ranges if needed, up to 40 earlier scenes in total.")}</small>
            <div>
              <label>{t("起始章序号", "First chapter")}<input type="number" min={1} max={p.project?.chapters.length ?? 1} value={rangeStart} onChange={e => setRangeStart(e.target.value)} />
              </label>
              <label>{t("结束章序号", "Last chapter")}<input type="number" min={1} max={p.project?.chapters.length ?? 1} value={rangeEnd} onChange={e => setRangeEnd(e.target.value)} />
              </label>
              <button type="button" onClick={() => applyStyleRange("add")}>{t("添加范围", "Add range")}</button>
              <button type="button" onClick={() => applyStyleRange("remove")}>{t("移除范围", "Remove range")}</button>
              <button type="button" onClick={() => setStyles([])}>{t("清空选择", "Clear selection")}</button>
            </div>
            <small>{t("已选择场景", "Selected scenes")}: {styles.length}/40</small>
          </div>
          <div className="reference-checklist">{earlier.map(s => <label key={s.id}>
            <input type="checkbox" checked={styles.includes(s.id)} disabled={!styles.includes(s.id) && styles.length >= 40} onChange={e => setStyles(v => e.target.checked ? [...v, s.id] : v.filter(id => id !== s.id))} />{s.label}</label>)}</div>{!earlier.length && <p>{t("这是首个场景，尚无前文文风可选。", "No earlier scenes are available for style references.")}</p>}</fieldset>
        <button type="button" disabled={blocked || busy || !instruction.trim()} onClick={() => void action(async () => {
          const version = writingScope.current;
          const result = await previewReferenceWriting(p.apiBase, p.projectId, p.sceneId, input);
          if (version === writingScope.current) {
            setPreview(result);
            setRunState(null);
            setReceipt(null);
            setGeneratedId("");
            setWatchedRun({ fingerprint: result.fingerprint, names: result.actors.map(a => a.name), rhythm: result.style_rhythm });
            setRetryConsent(false);
          }
        })}>{t("本地预览精确输入（不调用模型）", "Preview exact inputs locally (no model call)")}</button>
        {preview && <section className="reference-preview" ref={previewSection}>
          <h4>{t("发送前确认", "Review before sending")}</h4>
          <p>{t("预计模型调用", "Expected model calls")}: <strong>{preview.calls}</strong> · {input.mode === "create" ? t("新写", "Create") : t("重写", "Rewrite")}</p>
          <p>{trial ? t("本轮将使用本机 Codex 套餐额度；每次角色调用和统一 Writer 均计入上方次数，不推算金额。", "This request uses local Codex plan allowance. Each role and unified Writer call counts above; no monetary total is inferred.") : t("本轮可能产生已配置服务商费用；上方为调用次数，不是费用金额。", "This request may incur configured provider charges. The number above counts calls, not a monetary amount.")}</p>
          <p>{(!trial && (!p.modelReady || !writerReady)) && <strong>{t("模型连接尚未就绪：可本地预览，配置后才能授权生成。", "Model connection is not ready: local preview is available; configure it before generation.")}<br />
          </strong>}Main: {referenceExecutionName(preview.model_execution.main)}<br />Writer: {referenceExecutionName(preview.model_execution.writer)}</p>{preview.warnings.map((w, i) => <p role="status" key={i}>{w}</p>)}<details>
            <summary>{t("精确目标正文", "Exact target text")} · {preview.target.title}</summary>
            <pre>{preview.target.text || t("空白目标", "Empty target")}</pre>
          </details>
          <details>
            <summary>{t("前文与文风样本", "Earlier text and style examples")}</summary>
            <RhythmComparison samples={preview.style_rhythm} />
            <pre>{preview.previous_excerpt}</pre>{preview.style_examples.map((s, i) => <article key={i}>
              <strong>{s.title}</strong>
              <blockquote>{s.quote}</blockquote>
            </article>)}</details>
          <details>
            <summary>{t("人物、引用与模型输入清单", "Actors, references and model input manifest")}</summary>{preview.actors.map(c => <article key={c.character_id}>
              <strong>{c.name}</strong>
              <p>{c.reason}</p>{c.examples.map((x, i) => <blockquote key={i}>{x.quote}</blockquote>)}</article>)}{preview.references.map((r, i) => <article key={i}>
                {r.purpose === "relationship" ? <RelationshipExcerpt lead={r} /> : <><strong>{r.title}</strong>
                <blockquote>{r.quote}</blockquote></>}
              </article>)}<pre>{JSON.stringify(preview.messages, null, 2)}</pre>
          </details>
          <p>{t("预览展示固定原始输入。生成时 Main 和人物模拟的结果将动态传给 Writer；生成后仍需审阅。", "Preview shows fixed source inputs. Main and character simulation results dynamically enter Writer during generation; output still requires review.")}</p>
          {runAction === "loading" && <p role="status">{t("正在核对此预览是否已有运行，请稍候。", "Checking whether this preview already has a run.")}</p>}
          {runAction === "wait" && <p role="status">{t("此预览正在生成，不能再次提交。可以继续浏览页面，进度会自动更新。", "This preview is already running. You can browse the page while progress updates; a second submission is blocked.")}</p>}
          {runAction === "open" && matchingRun?.proposal_id && <button type="button" onClick={() => p.onOpenProposal(matchingRun.proposal_id!)}>{t("打开已完成提案", "Open completed Proposal")}</button>}
          {continuation && matchingRun && <ReferenceResumeConsent status={matchingRun} checked={retryConsent} disabled={busy} onChange={setRetryConsent} />}
          <button type="button" className="primary" disabled={submitBlocked} onClick={() => void action(async () => {
            if (submitBlocked)
              return;
            setWatchedRun({ fingerprint: preview.fingerprint, names: preview.actors.map(a => a.name), rhythm: preview.style_rhythm });
            resultSection.current?.scrollIntoView({ block: "start" });
            const resume = referenceResumeAuthorization(matchingRun, retryConsent);
            setRetryConsent(false);
            try {
              const result = await generateReferenceWriting(p.apiBase, p.projectId, p.sceneId, input, preview.fingerprint, resume);
              setGeneratedId(result.proposal.id);
              setReceipt({ calls: result.calls, receipts: result.receipts ?? [] });
            }
            finally {
              setPreview(null);
            }
          })}>
            <ArrowRight size={14} />{busy ? t("正在生成，请勿重复提交", "Generating; do not resubmit") : continuation ? t("明确授权剩余调用并继续", "Explicitly authorize remaining calls and resume") : t("授权调用并生成待审提案", "Authorize calls and generate Proposal")}</button>
        </section>}
      </div>}
    </div>}
  </section>;
}
export function UsageCard({ usage: u, characters, canEdit, onCorrect, onJump }: {
  usage: ReferenceUsage;
  characters: ReferenceCharacter[];
  canEdit: boolean;
  onCorrect: (actor: string | null, recipient: string | null) => void;
  onJump?: Props["onJump"];
}) {
  const [correcting, setCorrecting] = useState(false), [nameFilter, setNameFilter] = useState("");
  const en = APP_LOCALE === "en-US", [actor, setActor] = useState(u.character_id ?? ""), [recipient, setRecipient] = useState(u.addressee_id ?? "");
  const options = correcting ? visibleReferenceCharacters(characters, nameFilter, true, [actor, recipient], 40).characters : [];
  useEffect(() => {
    setActor(u.character_id ?? "");
    setRecipient(u.addressee_id ?? "");
  }, [u.character_id, u.addressee_id, u.correction_version]);
  return <article className="reference-usage">
    <div>
      <strong>{u.name || (en ? "Unattributed" : "归属不明")}</strong>
      <small>{u.scene_title} · v{u.version} · {u.start}–{u.end}</small>{onJump && <button type="button" onClick={() => onJump(u)}>{en ? "Open original" : "定位原文"}</button>}</div>
    <blockquote>{u.quote}</blockquote>
    <details onToggle={event => setCorrecting(event.currentTarget.open)}>
      <summary>{en ? "Attribution and exact source" : "归属修正与精确来源"}</summary>
      <code>{u.draft_id} · {u.text_sha256}</code>{u.context_quote && u.context_quote !== u.quote && <blockquote>{u.context_quote}</blockquote>}<p>{en ? "Confidence" : "置信度"}: {({ explicit: en ? "Explicit" : "明确", inferred: en ? "Inferred" : "推测", ambiguous: en ? "Ambiguous" : "待确认" })[u.confidence]} · {u.signals.join(" · ")}</p>
      {correcting && <>
        <label>{en ? "Filter correction names (up to 40 shown)" : "筛选修正姓名（最多显示 40 位）"}<input value={nameFilter} onChange={event => setNameFilter(event.target.value)} />
        </label>
        <label>{en ? "Speaker / actor" : "说话者／行动者"}<select value={actor} onChange={e => setActor(e.target.value)}>
          <option value="">{en ? "Uncertain" : "不确定"}</option>{options.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        </label>
        <label>{en ? "Addressee" : "受话者"}<select value={recipient} onChange={e => setRecipient(e.target.value)}>
          <option value="">{en ? "Uncertain" : "不确定"}</option>{options.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        </label>
        <button type="button" disabled={!canEdit} onClick={() => onCorrect(actor || null, recipient || null)}>{en ? "Save noncanon attribution" : "保存非正式归属修正"}</button>
      </>}
    </details>
  </article>;
}
export function referenceExecutionName(execution: ReferenceExecution) {
  return "host" in execution ? `Codex · ${execution.model === "gpt-6.3-astra" ? "GPT-6.3 Astra" : execution.model} (${APP_LOCALE === "en-US" ? "local trial" : "本机试验"})` : modelExecutionLabel(execution);
}
export function ReferenceTrialHost({ hosts, optedIn, disabled, onChange }: {
  hosts: ReferenceHosts | null;
  optedIn: boolean;
  disabled: boolean;
  onChange: (value: boolean) => void;
}) {
  if (!hosts?.codex_trial)
    return null;
  const en = APP_LOCALE === "en-US";
  return <fieldset className="reference-trial-host">
    <legend>{en ? "Optional model host for this request" : "本轮可选模型宿主"}</legend>
    <label className="reference-inline">
      <input type="checkbox" checked={optedIn} disabled={disabled} onChange={event => onChange(event.target.checked)} />{en ? "Use GPT-6.3 Astra through local Codex sign-in for this request (trial)" : "本轮使用本机 Codex 登录的 GPT-6.3 Astra（试验）"}</label>
    <p>{en ? "Default: configured StoryGraph connection. Local Codex sign-in is separate from StoryGraph sign-in and uses its plan allowance. No fallback to another host. Each role uses a separate temporary thread, followed by a unified Writer. The external model receives only the previewed source inputs plus dynamic planning results." : "默认使用 StoryGraph 已配置连接。本机 Codex 登录与 StoryGraph 登录独立，使用对应套餐额度，不会回退到其他宿主。各角色使用独立临时线程，最后由统一 Writer 成文；外部模型仅接收预览的来源输入及动态规划结果。"}</p>
    {hosts.global_instructions && <p>{en ? "Global instructions from the local Codex host may also apply; they are not StoryGraph source inputs." : "本机 Codex 宿主的全局指令也可能适用，它们不是 StoryGraph 的来源输入。"}</p>}
  </fieldset>;
}
export function RoleOptions({ options, names }: { options: PerformanceOption[]; names: string[] }) {
  if (!options?.length) return null;
  const en = APP_LOCALE === "en-US";
  const fields: [keyof PerformanceOption, string][] = [
    ["intention", en ? "Intention" : "想做什么"], ["withheld", en ? "Withheld" : "没说出口"],
    ["response", en ? "Reaction" : "反应"], ["gesture", en ? "Action" : "动作"], ["line", en ? "Line" : "台词"],
  ];
  return <details className="reference-performances">
    <summary>{en ? "Independent role suggestions" : "查看逐人推演"} · {options.length}</summary>
    <p>{en ? "Creative options only. The Writer decides what reaches the manuscript." : "这里展示角色各自提出的写法。Writer 会结合本场取舍，实际内容请读提案。"}</p>
    {options.map((option, i) => <article key={i}>
      <strong>{names[i] || (en ? "Role " : "角色 ") + (i + 1)}</strong>
      <dl>{fields.map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{option[key] || (en ? "None" : "无")}</dd></div>)}</dl>
    </article>)}
  </details>;
}

export function RhythmComparison({ samples, output }: { samples?: PassageRhythm | null; output?: PassageRhythm | null }) {
  if (!samples && !output) return null;
  const en = APP_LOCALE === "en-US";
  const values = (label: string, r: PassageRhythm) => <tr><th scope="row">{label}</th><td>{r.paragraphs}</td><td>{r.median_paragraph_characters}</td><td>{r.single_quoted_line_pct}%</td><td>{r.quotes_with_other_text_pct}%</td></tr>;
  return <div className="reference-rhythm">
    <table><caption>{en ? "Paragraph rhythm" : "段落节奏"}</caption>
      <thead><tr>{(en ? ["Text", "Paragraphs", "Median length", "One quote only", "Quote with text"] : ["文本", "段落", "段长中位数", "单独一句对白", "引语与其他文字同段"]).map(s => <th key={s} scope="col">{s}</th>)}</tr></thead>
      <tbody>{samples && values(en ? "Selected range" : "参照范围", samples)}{output && values(en ? "Proposal" : "本次提案", output)}</tbody>
    </table>
    <small>{en ? "Counts use paragraph and quotation marks across the selected scenes. They describe rhythm, not literary quality." : "按所选场景的自然段和引号统计。引号也可能用于其他用途，比例仅供对读。"}</small>
  </div>;
}

export function RelationshipExcerpt({ lead }: { lead: RelationshipLead }) {
  const en = APP_LOCALE === "en-US";
  return <article className="reference-relationship">
    <strong>{en ? "Check address" : "称呼待核对"} · {lead.title}</strong>
    <p>{en ? "Earlier" : "前文"} <mark>{lead.source_term}</mark> · {en ? "Here" : "本段"} <mark>{lead.target.term}</mark> · UTF-16 {lead.target.start}–{lead.target.end}</p>
    <blockquote>{lead.quote}</blockquote>
    <small>{lead.reason}</small>
  </article>;
}

export function ReferenceReceipts({ calls, receipts }: {
  calls: number;
  receipts: ReferenceReceipt[];
}) {
  const en = APP_LOCALE === "en-US";
  return <section className="reference-receipts" role="status">
    <h4>{en ? "Last successful generation receipt" : "最近一次成功生成回执"}</h4>
    <p>{en ? "Calls" : "调用次数"}: {calls} · {en ? "Calls may consume plan allowance or incur configured provider charges. No monetary total is inferred here." : "调用可能消耗套餐额度或产生已配置服务商费用，此处不推算金额。"}</p>
    {receipts.length > 0 ? <ul>{receipts.map((item, index) => <li key={index}>
      <strong>{item.stage}</strong> · {item.model} · {item.status}</li>)}</ul> : <p>{en ? "The backend returned no per-role receipts." : "后端未返回逐角色回执。"}</p>}
  </section>;
}
function runLabel(state: ReferenceRunStatus["state"]) {
  const en = APP_LOCALE === "en-US";
  return { new: en ? "Not started" : "尚未开始", reserved: en ? "Reserved" : "等待调用", running: en ? "Generating" : "生成中", completed: en ? "Completed" : "已完成", failed: en ? "Failed" : "失败", unknown: en ? "Interrupted / outcome unknown" : "已中断／结果未知" }[state];
}
export function ReferenceRunProgress({ status }: {
  status: ReferenceRunStatus;
}) {
  const en = APP_LOCALE === "en-US";
  const stage = (value: string) => value === "writer" ? (en ? "Unified Writer" : "统一 Writer") : value === "main" ? (en ? "Main planning" : "Main 规划") : value;
  const state = runLabel(status.state);
  return <section className="reference-run-progress" role="status">
    <h4>{en ? "Generation progress" : "生成进度"} · {state}</h4>
    <p>{en ? "Planned calls" : "计划调用"}: {status.planned_calls} · {en ? "Remaining calls" : "剩余调用"}: {status.remaining_calls}</p>
    {status.active_stage && <p>{en ? "Current phase" : "当前阶段"}: <strong>{stage(status.active_stage)}</strong>{status.active_stage === "writer" && (en ? " — writing can take several minutes; this page has no fixed completion deadline." : " · 成文可能需要数分钟，本页不承诺固定完成时间。")}</p>}
    {status.partial_characters > 0 && <p>{en ? "Writer characters received" : "已收到 Writer 字符"}: {status.partial_characters}</p>}
    <p>{en ? "Completed phases" : "已完成阶段"}: {status.completed_stages.length ? status.completed_stages.map(stage).join(" · ") : (en ? "None yet" : "暂无")}</p>
  </section>;
}
export function ReferenceResumeConsent({ status, checked, disabled, onChange }: {
  status: ReferenceRunStatus;
  checked: boolean;
  disabled: boolean;
  onChange: (value: boolean) => void;
}) {
  const en = APP_LOCALE === "en-US";
  return <fieldset className="reference-resume-consent">
    <legend>{en ? "Explicit continuation authorization" : "明确授权继续"}</legend>
    <p>{en ? `This run failed or its outcome is unknown. Continuing may start ${status.remaining_calls} remaining calls. An interrupted phase may be billed again; completed validated phases will not be automatically replayed.` : `此运行失败或结果未知。继续预计还需 ${status.remaining_calls} 次调用；中断阶段可能重复计费，已完成并通过校验的阶段不会自动重放。`}</p>
    <label className="reference-inline">
      <input type="checkbox" checked={checked} disabled={disabled} onChange={event => onChange(event.target.checked)} />{en ? "I understand possible duplicate billing and authorize only continuation of this freshly previewed run." : "我理解可能重复计费，明确授权仅继续本次重新预览的运行。"}</label>
    {!status.run_id && <p role="alert">{en ? "The backend returned no resumable run identifier. Refresh the local preview before proceeding." : "后端未返回可继续的运行标识，请先刷新本地预览。"}</p>}
    <small>{en ? "Changing the inputs, model or preview resets this consent. Stale checkpoints are rejected by the backend." : "修改输入、模型或预览会清除授权；后端会拒绝过期检查点。"}</small>
  </fieldset>;
}
