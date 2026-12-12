import { useEffect,useState,useRef } from "react";
import { apiGet,apiPost,apiPut,type Draft,type ProjectOutline,type SourceDocumentSummary } from "./api";
import { APP_LOCALE } from "./localization";
import { authoringSha256 } from "./authoring";
import { BookOpen,Link2,Search,Sparkles } from "lucide-react";
import { narrativeText } from "./narrativeMemoryText";
import { isDraftMemoryPin,localHookPins,boundRecallInput,type MemoryPin,type NarrativeHook,createNarrativeHook,updateNarrativeHook,createSharedGrant,inspectMemoryImpact,loadNarrativeMemory,recallNarrativeMemory,splitMemoryIds,withdrawMemoryRecord,memoryPath,type MemoryImpact,type MemoryOverview,type NarrativeEvidence,type RecallResult } from "./narrativeMemory";
import "./NarrativeMemoryPanel.css";
type Props={
  apiBase: string;
  projectId: string;
  sceneId?: string;
  canEdit: boolean;
  projects?: ProjectOutline[];
  modelReady?: boolean;
  sources?: SourceDocumentSummary[];
  onStageEvidence?: (evidence: NarrativeEvidence[],sharedGrantIds: string[],sceneId: string) => void;
};
export function NarrativeMemoryPanel(props: Props) {
  return <MemoryWorkbench key={JSON.stringify([props.apiBase,props.projectId])} {...props} />;
}
export function NarrativeEvidenceCard({ item }: {
  item: NarrativeEvidence;
}) {
  const t=narrativeText();
  const en=APP_LOCALE==="en-US";
  const pin=item.source_pin;
  return <article className="narrative-evidence">
    <header>
      <strong>{item.title||item.id}</strong>
      <span>{item.kind==="source_document"? (en? "Reference document":"参考设定资料"):item.kind==="shared_reference"? t.shared:t.local}{item.grant_id? ` · ${t.shared}`:""}</span>
    </header>
    <blockquote>{item.quote}</blockquote>
    {item.source_stale && <p role="alert">{en ? "Source changed; retrieve again before use." : "来源已变化，使用前请重新检索。"}</p>}
    <details>
      <summary>{t.evidence}</summary>
      <p>{t.source}: {item.project_id}</p>
      {isDraftMemoryPin(pin)? <code>{pin.scene_id} · {pin.draft_id} · v{pin.version}</code>:<>
        <p>{en? "Imported reference document, not manuscript or canon":"导入参考资料，不是正文或正式设定"}</p>
        <code>{pin.source_document_id} · {pin.updated_at}</code>
        <code>{pin.checksum_sha256}</code>
      </>}<code>{item.start}–{item.end}</code>
      <code>{item.source_pin.text_sha256}</code>{item.reasons.length>0&&<ul>{item.reasons.map((r,i) => <li key={i}>{memoryMessage(r)}</li>)}</ul>}</details>
  </article>;
}
function MemoryWorkbench({ apiBase,projectId,sceneId="",canEdit,projects=[],sources=[],modelReady=false,onStageEvidence }: Props) {
  const scopeVersion=useRef(0);
  const [selectedSources,setSelectedSources]=useState<string[]>([]),[grantSources,setGrantSources]=useState<string[]>([]);
  const [hookPins,setHookPins]=useState<MemoryPin[]>([]),[editing,setEditing]=useState<NarrativeHook|null>(null);
  const language=projects.find(p => p.id===projectId)?.language;
  const eligibleSources=sources.filter(s => s.project_id===projectId&&s.extraction_status==="ready"&&s.language===language&&(s.language==="zh-CN"||s.language==="en-US"));
  const options=projects.find(p => p.id===projectId)?.chapters.flatMap(c => c.scenes.map(s => ({ id: s.id,label: `${c.title} · ${s.title}` })))??[];
  const sceneLabel=(id: string) => options.find(s => s.id===id)?.label||id;
  const projectLabel=(id: string) => projects.find(p => p.id===id)?.title||id;
  const en=APP_LOCALE==="en-US";
  const [chosen,setChosen]=useState<number[]>([]),[rankConsent,setRankConsent]=useState(false),[ranking,setRanking]=useState<Array<{
    index: number;
    reason: string;
  }>>([]),[auto,setAuto]=useState(true);
  const t=narrativeText(),[tab,setTab]=useState<"recall"|"hooks"|"shared">("recall"),[scene,setScene]=useState(sceneId),[query,setQuery]=useState("");
  const [data,setData]=useState<MemoryOverview|null>(null),[result,setResult]=useState<RecallResult|null>(null),[impact,setImpact]=useState<MemoryImpact|null>(null),[selected,setSelected]=useState<string[]>([]),[busy,setBusy]=useState(false),[notice,setNotice]=useState(""),[failed,setFailed]=useState(false);
  const [title,setTitle]=useState(""),[description,setDescription]=useState(""),[terms,setTerms]=useState(""),[entities,setEntities]=useState(""),[status,setStatus]=useState<"open"|"paid_off"|"abandoned">("open");
  const sourceSnapshot=eligibleSources.map(s => s.id+":"+s.updated_at+":"+s.checksum_sha256).join("|");
  useEffect(() => {
    scopeVersion.current++;
    setSelectedSources([]);
    setGrantSources([]);
    setConsent(false);
    setResult(null);
  },[sourceSnapshot]);
  const [target,setTarget]=useState(""),[scenes,setScenes]=useState(""),[rationale,setRationale]=useState(""),[consent,setConsent]=useState(false);
  useEffect(() => {
    scopeVersion.current++;
    setScene(sceneId);
    setResult(null);
    setImpact(null);
    setHookPins([]);
    setEditing(null);
    setTitle("");
    setDescription("");
    setTerms("");
    setEntities("");
    setStatus("open");
  },[sceneId]);
  useEffect(() => {
    scopeVersion.current++;
    setChosen([]);
    setRankConsent(false);
    setRanking([]);
  },[result]);
  useEffect(() => {
    if(!auto||busy||tab!=="recall"||!scene.trim())
      return;
    let live=true;
    const version=scopeVersion.current;
    const timer=setTimeout(() => {
      recallNarrativeMemory(apiBase,projectId,{ scene_id: scene.trim(),query: query.trim(),shared_grant_ids: selected,source_document_ids: selectedSources }).then(value => {
        if(live&&scopeVersion.current===version) {
          setResult(value);
          setFailed(false);
        }
      }).catch(() => {
        if(live)
          setFailed(true);
      });
    },600);
    return () => {
      live=false;
      clearTimeout(timer);
    };
  },[apiBase,projectId,scene,query,selected,selectedSources,auto,tab]);
  useEffect(() => {
    let live=true;
    loadNarrativeMemory(apiBase,projectId).then(v => {
      if(live)
        setData(v);
    }).catch(() => {
      if(live)
        setFailed(true);
    });
    return () => {
      live=false;
    };
  },[apiBase,projectId]);
  async function action(work: () => Promise<void>) {
    if(busy)
      return;
    scopeVersion.current++;
    setBusy(true);
    setFailed(false);
    setNotice("");
    try {
      await work();
    }
    catch {
      setFailed(true);
    }
    finally {
      setBusy(false);
    }
  }
  async function refresh() {
    setData(await loadNarrativeMemory(apiBase,projectId));
  }
  const requireScene=() => {
    if(!scene.trim()) {
      setNotice(t.selectScene);
      return false;
    }
    return true;
  };
  const allHits = result ? [...result.evidence, ...(result.other_evidence ?? [])] : [];
  const selectedHits = chosen.map(i => allHits[i]).filter(Boolean);
  function evidenceCard(item: NarrativeEvidence, i: number) {
    return <div key={JSON.stringify([item.project_id,item.id,item.start,i])}>
      <label className="narrative-check">
        <input type="checkbox" checked={chosen.includes(i)} disabled={busy||item.source_stale||(!chosen.includes(i)&&chosen.length>=8)} onChange={e => {
          scopeVersion.current++;
          setChosen(old => e.target.checked? [...old,i]:old.filter(n => n!==i));
          setRankConsent(false);
          setRanking([]);
        }} />{en? "Select this exact evidence":"选用这条精确依据"}</label>
      <NarrativeEvidenceCard item={item} />
    </div>;
  }
  if(!projectId)
    return null;
  return <section className="narrative-memory" id="narrative-memory" aria-label={t.title}>
    <header className="narrative-memory-heading">
      <div>
        <span>
          <Sparkles size={17} />{t.title}</span>
        <h2>{t.subtitle}</h2>
      </div>
      <button type="button" disabled={busy} onClick={() => void action(refresh)}>{t.refresh}</button>
    </header>
    <p className="narrative-memory-safety">{t.safety}</p>
    <nav aria-label={t.title}>{(["recall","hooks","shared"] as const).map(key => <button type="button" key={key} aria-pressed={tab===key} onClick={() => setTab(key)}>{key==="recall"? <Search size={15} />:key==="hooks"? <BookOpen size={15} />:<Link2 size={15} />} {t[key]}</button>)}</nav>
    {failed&&<p role="alert" className="narrative-memory-error">{t.error}</p>}{notice&&<p role="status">{notice}</p>}{busy&&<p role="status">{t.busy}</p>}
    {tab!=="shared"&&<label>{en? "Scene":"创作场景"}<select value={scene} onChange={e => {
      scopeVersion.current++;
      setScene(e.target.value);
      setResult(null);
      setImpact(null);
      setHookPins([]);
      setEditing(null);
      setTitle("");
      setDescription("");
      setTerms("");
      setEntities("");
    }}>
      <option value="">{t.currentScene}</option>{options.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}</select>
    </label>}
    {tab==="recall"&&<>
      <label className="narrative-check">
        <input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} />{en? "Automatically recall locally as scene or intent changes":"场景或意图变化时自动本地唤醒"}</label>
      <form onSubmit={e => {
        e.preventDefault();
        if(requireScene())
          void action(async () => {
            const version=scopeVersion.current;
            const value=await recallNarrativeMemory(apiBase,projectId,{ scene_id: scene.trim(),query: query.trim(),shared_grant_ids: selected,source_document_ids: selectedSources });
            if(version===scopeVersion.current)
              setResult(value);
          });
      }}>
        <div className="narrative-actions">
          <button type="button" disabled={busy||!scene} onClick={() => {
            const current=projects.find(p => p.id===projectId)?.chapters.flatMap(c => c.scenes).find(s => s.id===scene);
            if(current) {
              const text=[current.goal,current.conflict,current.outcome,current.emotional_turn,current.properties.planned_summary,current.properties.summary].filter(v => typeof v==="string").join("\n");
              const bounded=boundRecallInput(text);
              scopeVersion.current++;
              setQuery(bounded.text);
              setResult(null);
              setNotice(bounded.truncated? (en? "Plan input is limited to the first 4,000 characters.":"计划检索输入仅使用前 4,000 字符，请按需调整。"):(en? "Scene plan loaded locally; it remains an intention.":"已在本地载入场景计划；计划不代表已经发生。"));
            }
          }}>{en? "Load scene plan":"载入场景计划"}</button>
          <button type="button" disabled={busy||!scene} onClick={() => void action(async () => {
            const version=scopeVersion.current;
            const value=await apiGet<{
              draft: Draft|null;
            }>(apiBase,`/projects/${encodeURIComponent(projectId)}/scenes/${encodeURIComponent(scene)}/draft`);
            if(version!==scopeVersion.current)
              return;
            if(!value.draft||value.draft.project_id!==projectId||value.draft.scene_id!==scene||value.draft.discarded) {
              setNotice(en? "No saved manuscript in this scene.":"这个场景还没有已保存的正文。");
              return;
            }
            const saved_draft = { scene_id: scene, draft_id: value.draft.id, version: value.draft.version,
              text_sha256: await authoringSha256(value.draft.text) };
            if (version !== scopeVersion.current) return;
            const matches = await recallNarrativeMemory(apiBase, projectId, {
              scene_id: scene, query: "", saved_draft, shared_grant_ids: selected, source_document_ids: selectedSources
            });
            if (version !== scopeVersion.current) return;
            setResult(matches);
            setNotice(en ? "Local cross-check of this entire saved scene. No text sent to a model." :
              "已用本场已保存的整份正文查找前文。检索在本地完成，没有调用模型。");
          })}>{en? "Check saved scene":"用本场已存全文检查"}</button>
        </div>
        <label>{t.intent}<textarea value={query} rows={2} maxLength={4000} placeholder={t.intentHint} onChange={e => {
          scopeVersion.current++;
          setQuery(e.target.value);
          setResult(null);
        }} />
        </label>
        <SourceChoices sources={eligibleSources} selected={selectedSources} title={en? "Optional reference documents (none selected by default)":"可选参考设定资料（默认不选用）"} onChange={ids => {
          scopeVersion.current++;
          setSelectedSources(ids);
          setResult(null);
        }} />
        {(data?.incoming_grants??[]).filter(g => !g.revoked).length>0&&<fieldset>
          <legend>{t.incoming}</legend>{data!.incoming_grants.filter(g => !g.revoked).map(g => <label className="narrative-check" key={g.id}>
            <input type="checkbox" checked={selected.includes(g.id)} disabled={g.stale} onChange={e => {
              scopeVersion.current++;
              setResult(null);
              setSelected(old => e.target.checked? [...old,g.id]:old.filter(id => id!==g.id));
            }} />
            <span>{projectLabel(g.source_project_id)} · {(g.scene_ids??[]).map(id => projects.find(p => p.id===g.source_project_id)?.chapters.flatMap(c => c.scenes.map(s => ({ id: s.id,label: `${c.title} · ${s.title}` }))).find(s => s.id===id)?.label||id).join(", ")}<small>{(g.source_document_ids??[]).map(id => sources.find(s => s.id===id)?.title||(en? "Authorized reference document":"已授权设定资料")).join(" · ")}</small>
              <small>{g.stale? (en? "Authorization source changed — ask the owner to grant it again.":"授权来源已变化，请由来源作品重新授权。"):g.rationale}</small>
            </span>
          </label>)}<small>{t.selectedOnly}</small>
        </fieldset>}
        <div className="narrative-actions">
          <button type="submit" className="primary" disabled={busy||!scene.trim()}>{t.search}</button>
          <button type="button" disabled={busy||!scene.trim()} onClick={() => {
            if(requireScene())
              void action(async () => {
                const version=scopeVersion.current;
                const value=await inspectMemoryImpact(apiBase,projectId,scene.trim());
                if(version===scopeVersion.current)
                  setImpact(value);
              });
          }}>{t.impact}</button>
        </div>
        <small>{t.recallNote}</small>
      </form>
      {!result&&<p className="narrative-empty">{t.empty}</p>}{result&&<div className="narrative-results">
        {result.warnings.length>0&&<aside className="narrative-memory-safety" aria-label={t.warning}>{result.warnings.map((w,i) => <p key={i}>{memoryMessage(w)}</p>)}</aside>}
        {result.mandatory_actions.length>0&&<section className="narrative-card">
          <h3>{en? "Mandatory graph actions":"图谱中的必需事项"}</h3>{result.mandatory_actions.map((v,i) => <p key={i}>{displayMemoryValue(v)}</p>)}</section>}
        <h3>{result.evidence.length} {t.records}</h3>
        {!result.evidence.length && <p>{t.noHits}</p>}
        {result.evidence.map(evidenceCard)}
        {!!result.other_evidence?.length && <details className="narrative-card">
          <summary>{en ? "More from other chapters" : "另看其他章节的线索"} · {result.other_evidence.length}</summary>
          {result.other_evidence.map((item, i) => evidenceCard(item, result.evidence.length + i))}
        </details>}
        {selectedHits.length>0&&<section className="narrative-selection">
          <strong>{en? "Selected evidence":"已选依据"} · {chosen.length}/8</strong>
          <p>
            <small>{en? "Only the checked excerpts above go to the next Main Agent turn or optional model ranking. They do not grant Writer access. Mandatory graph items remain unchanged. Digests are not included.":"只有上方勾选的精确片段会用于下一轮主 Agent 或可选模型排序；不授予 Writer 权限。图谱必需事项保持不变，不附带摘要。"}</small>
          </p>
          <div className="narrative-actions">
            <button type="button" disabled={!onStageEvidence||busy||scene!==sceneId||result.scene_id!==sceneId} onClick={() => {
              onStageEvidence?.(selectedHits,selected,scene.trim());
              setNotice(en? "Staged for one Main Agent turn.":"已暂存，供下一轮主 Agent 使用。");
            }}>{en? "Use in next Main Agent turn":"本轮给主 Agent"}</button>
          </div>
          <p>
            <small>{!modelReady? (en? "Model ranking unavailable: configure a discussion model. You can skip this and use local recall.":"未配置讨论模型，可跳过模型排序并直接使用本地线索。"):en? "Optional model ranking":"可选模型排序"}</small>
          </p>
          <label className="narrative-check">
            <input type="checkbox" checked={rankConsent} onChange={e => setRankConsent(e.target.checked)} />{en? "I allow one model request with my intent and these selected excerpts (may cost credits).":"我同意将创作意图和这些已选片段发送模型，进行一次排序（可能计费）。"}</label>
          {!query.trim() && <small>{en ? "Ranking needs a short intent in the query box." : "模型排序需要先填写一段创作意图。"}</small>}
          <button type="button" disabled={!modelReady||!rankConsent||busy||!query.trim()} onClick={() => void action(async () => {
            try {
              const requestVersion=scopeVersion.current;
              const value=await apiPost<{
                ranking: Array<{
                  index: number;
                  reason: string;
                }>;
              }>(apiBase,memoryPath(projectId)+"/rank",{ scene_id: scene.trim(),query: query.trim(),evidence: selectedHits,shared_grant_ids: selected,confirm: true });
              if(scopeVersion.current===requestVersion) {
                setRanking(value.ranking);
                setRankConsent(false);
              }
            }
            catch {
              setNotice(en? "Model ranking is unavailable. Check the discussion model connection and budget; local results remain available.":"模型排序暂不可用，请检查讨论模型连接与额度；本地结果仍可使用。");
            }
          })}>{en? "Ask model to rank selected evidence":"模型排序已选依据"}</button>{ranking.length>0&&<ol>{ranking.map((r,i) => <li key={i}>{selectedHits[r.index-1]?.title||r.index} · {r.reason}</li>)}</ol>}</section>}
        {!!result.omitted_hook_count && <p>{en ? "Further optional matches" : "另有可选伏笔未展开"} · {result.omitted_hook_count}</p>}
        {result.hooks.map(h => <article className="narrative-hook" key={h.id}>
          <small>{t.hookPlan}</small>
          <h4>{h.title}</h4>
          <p>{h.description}</p>{h.source_stale&&<p role="alert">{en? "Hook evidence is stale; review the current manuscript.":"伏笔依据已变化，请重新核对当前正文。"}</p>}
        </article>)}</div>}
      {impact&&<section className="narrative-impact">
        <h3>{t.impactTitle}</h3>
        <p>{t.impactHelp}</p>
        <h4>{t.structured}</h4>{!impact.structured.length&&<p>{t.noImpact}</p>}<ul>{impact.structured.map((r,i) => <li key={i}>
          <strong>{sceneLabel(r.scene_id)}</strong> · {memoryMessage(r.reason)}<small>{r.path.map(p => `${sceneLabel(p.source_id)} —${memoryMessage(p.type)}→ ${sceneLabel(p.target_id)}`).join(" · ")}</small>
        </li>)}</ul>{impact.inferred.length>0&&<>
          <h4>{t.inferred}</h4>
          <ul>{impact.inferred.map((r,i) => <li key={i}>{r.title||r.scene_id} · {memoryMessage(r.reason)}
            {r.quote && <details><summary>{r.matched_terms?.slice(0,4).join(" / ")}</summary>
              <blockquote>{r.quote}</blockquote><small>v{r.source_pin?.version} · {r.start}–{r.end}</small>
            </details>}</li>)}</ul>
        </>}{impact.warnings.map((w,i) => <p key={i}>{memoryMessage(w)}</p>)}</section>}</>}
    {tab==="hooks"&&<>
      <div className="narrative-hook-list">{!data?.hooks.length&&<p className="narrative-empty">{t.noHooks}</p>}{data?.hooks.map(h => <article className="narrative-hook" key={h.id}>
        <header>
          <strong>{h.title}</strong>
          <span>{t[h.status]}</span>
        </header>
        <p>{h.description}</p>
        <small>{h.scene_id? sceneLabel(h.scene_id):""} · {h.trigger_terms.join(" · ")}</small>
        <details>
          <summary>{t.evidence}</summary>
          <p>{t.hookPlan}</p>
          <code>{h.entity_ids.join(", ")}</code>
          {h.evidence_refs.map(p => <p key={p.draft_id}>{sceneLabel(p.scene_id)} · v{p.version}<code>{p.text_sha256}</code>
          </p>)}
        </details>
        <select aria-label={t.hooks} value={h.status} disabled={!canEdit||busy} onChange={e => void action(async () => {
          await updateNarrativeHook(apiBase,projectId,h,e.target.value as typeof h.status);
          await refresh();
          setNotice(t.hookSaved);
        })}>{(["open","paid_off","abandoned"] as const).map(v => <option key={v} value={v}>{t[v]}</option>)}</select>
        <button type="button" disabled={!canEdit||busy} onClick={() => {
          setEditing(h);
          setTitle(h.title);
          setDescription(h.description);
          setTerms(h.trigger_terms.join(","));
          setEntities(h.entity_ids.join(","));
          setStatus(h.status);
          setHookPins(h.evidence_refs);
          setNotice(en? "Editing the existing author plan; saved evidence stays pinned until explicitly replaced.":"正在编辑作者计划，原有精确依据会保留，除非明确替换。");
        }}>{en? "Edit":"编辑"}</button>
        <button type="button" disabled={!canEdit||busy} onClick={() => void action(async () => {
          await withdrawMemoryRecord(apiBase,projectId,"hooks",h.id);
          await refresh();
          setNotice(t.removed);
        })}>{t.remove}</button>
      </article>)}</div>
      <form className="narrative-card" onSubmit={e => {
        e.preventDefault();
        void action(async () => {
          const hook={ title: title.trim(),description,scene_id: editing ? editing.scene_id : (scene.trim()||null),entity_ids: splitMemoryIds(entities),trigger_terms: splitMemoryIds(terms),status,evidence_refs: hookPins };
          if(editing)
            await apiPut(apiBase,memoryPath(projectId)+"/hooks/"+encodeURIComponent(editing.id),{ expected_version: editing.version,hook });
          else
            await createNarrativeHook(apiBase,projectId,hook);
          setEditing(null);
          setHookPins([]);
          setTitle("");
          setDescription("");
          setTerms("");
          setEntities("");
          await refresh();
          setNotice(t.hookSaved);
        });
      }}>
        <h3>{editing? (en? "Edit hook":"编辑伏笔"):t.add}</h3>
        {editing && <p><small>{en ? "Editing the original target: " : "正在编辑原目标："}{editing.scene_id ? sceneLabel(editing.scene_id) : (en ? "unbound author plan" : "未绑定场景的作者计划")}</small></p>}
        <label>{t.titleField}<input required maxLength={200} value={title} onChange={e => setTitle(e.target.value)} />
        </label>
        <label>{t.description}<textarea maxLength={4000} rows={3} value={description} onChange={e => setDescription(e.target.value)} />
        </label>
        <label>{t.terms}<input value={terms} onChange={e => setTerms(e.target.value)} />
        </label>
        <section>
          <strong>{en? "Exact saved manuscript evidence":"绑定精确保存正文依据"}</strong>
          <p>
            <small>{en? "Only this book’s saved Draft snapshots can be attached. Reference documents and other books are excluded.":"只可绑定本书保存正文的精确快照；参考资料和其他作品不作为伏笔正文依据。"}</small>
          </p>{hookPins.map(p => <label className="narrative-check" key={p.draft_id}>
            <input type="checkbox" checked onChange={() => setHookPins(old => old.filter(v => v.draft_id!==p.draft_id))} />{sceneLabel(p.scene_id)} · v{p.version}</label>)}<button type="button" disabled={busy||!scene} onClick={() => void action(async () => {
              const version=scopeVersion.current;
              const value=await apiGet<{
                draft: Draft|null;
              }>(apiBase,`/projects/${encodeURIComponent(projectId)}/scenes/${encodeURIComponent(scene)}/draft`);
              if(version!==scopeVersion.current)
                return;
              const draft=value.draft;
              if(!draft||draft.discarded||draft.project_id!==projectId||draft.scene_id!==scene) {
                setNotice(en? "Save manuscript first.":"请先保存这个场景的正文。");
                return;
              }
              const hash=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(draft.text));
              if(version!==scopeVersion.current)
                return;
              const pin={ scene_id: scene,draft_id: draft.id,version: draft.version,text_sha256: Array.from(new Uint8Array(hash),n => n.toString(16).padStart(2,"0")).join("") };
              setHookPins(old => [...old.filter(p => p.scene_id!==scene),pin]);
              setNotice(en? "Attached the exact current saved manuscript snapshot.":"已明确绑定当前保存正文的精确快照。");
            })}>{en? "Attach this scene’s saved manuscript":"绑定此场景已保存正文"}</button>
          <button type="button" disabled={!result||!localHookPins(selectedHits,projectId).length||busy} onClick={() => {
            if(result)
              setHookPins(localHookPins(selectedHits,projectId));
          }}>{en? "Replace with selected local evidence":"用已选本书正文依据替换"}</button>
        </section>
        <label>{t.hooks}<select value={status} onChange={e => setStatus(e.target.value as typeof status)}>{(["open","paid_off","abandoned"] as const).map(v => <option key={v} value={v}>{t[v]}</option>)}</select>
        </label>
        <button className="primary" disabled={!canEdit||busy||!title.trim()}>{t.save}</button>
        <button type="button" disabled={busy} onClick={() => {
          setEditing(null);
          setTitle("");
          setDescription("");
          setTerms("");
          setEntities("");
          setHookPins([]);
          setStatus("open");
        }}>{en? "Reset editor":"重置编辑"}</button>
      </form>
    </>}
    {tab==="shared"&&<>
      <p>{en? "Share only selected scene snapshots or reference documents with a named book. No whole-book access, canon changes or Writer permission. Revoke at any time.":"仅向指定作品共享勾选的场景快照或设定资料，不开放整本书、不更改正式设定、不授予 Writer 权限。可随时撤销。"}</p>
      <h3>{t.outgoing}</h3>{!data?.grants.filter(g => !g.revoked).length&&<p className="narrative-empty">{t.noGrants}</p>}{data?.grants.filter(g => !g.revoked).map(g => <article key={g.id} className="narrative-card">
        <strong>{projectLabel(g.source_project_id)} → {projectLabel(g.target_project_id)}</strong>
        <p>{g.rationale}</p>
        <details>
          <summary>{t.pin} · {g.scene_ids.length}</summary>{g.pins.map(p => <p key={p.scene_id}>
            <code>{sceneLabel(p.scene_id)} · v{p.version}</code>
            <code>{p.text_sha256}</code>
          </p>)}{g.source_pins?.map(p => <p key={p.source_document_id}>{sources.find(s => s.id===p.source_document_id)?.title||(en? "Reference document":"设定资料")}<code>{p.updated_at}</code>
            <code>{p.text_sha256}</code>
          </p>)}</details>
        <button type="button" disabled={!canEdit||busy} onClick={() => void action(async () => {
          await withdrawMemoryRecord(apiBase,projectId,"grants",g.id);
          await refresh();
          setNotice(t.removed);
        })}>{t.revoke}</button>
      </article>)}<form className="narrative-card" onSubmit={e => {
        e.preventDefault();
        if(!consent)
          return;
        void action(async () => {
          await createSharedGrant(apiBase,projectId,{ target_project_id: target.trim(),scene_ids: splitMemoryIds(scenes),source_document_ids: grantSources,rationale: rationale.trim(),confirm: true });
          setConsent(false);
          await refresh();
          setNotice(t.grantSaved);
        });
      }}>
        <label>{en? "Target book":"目标作品"}<select required value={target} onChange={e => {
          setTarget(e.target.value);
          setConsent(false);
        }}>
          <option value="">{en? "Choose a book":"选择作品"}</option>{projects.filter(p => p.id!==projectId).map(p => <option key={p.id} value={p.id}>{p.title}</option>)}</select>
        </label>
        <fieldset>
          <legend>{en? "Share only these scenes":"只共享这些场景"}</legend>{options.map(s => <label className="narrative-check" key={s.id}>
            <input type="checkbox" checked={splitMemoryIds(scenes).includes(s.id)} onChange={e => {
              setScenes((e.target.checked? [...splitMemoryIds(scenes),s.id]:splitMemoryIds(scenes).filter(id => id!==s.id)).join(","));
              setConsent(false);
            }} />{s.label}</label>)}</fieldset>
        <SourceChoices sources={eligibleSources} selected={grantSources} title={en? "Exact reference documents to share":"明确共享的设定资料"} onChange={ids => {
          setGrantSources(ids);
          setConsent(false);
        }} />
        <label>{t.rationale}<input required value={rationale} onChange={e => {
          setRationale(e.target.value);
          setConsent(false);
        }} />
        </label>
        <label className="narrative-check">
          <input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />{en? "I confirm sharing only the selected exact scene and document snapshots.":"我确认只共享所选场景与资料的当前精确快照。"}</label>
        <button className="primary" disabled={!canEdit||busy||!consent||!target.trim()||(!splitMemoryIds(scenes).length&&!grantSources.length)||!rationale.trim()}>{t.grant}</button>
      </form>
    </>}
  </section>;
}
export function memoryMessage(value: string|undefined): string {
  const en=APP_LOCALE==="en-US";
  const messages: Record<string,[
    string,
    string
  ]>={
    author_memory_not_character_knowledge: ["作者记忆不等于人物已经知晓。","Author memory does not mean a character knows it."],
    planning_is_not_realized_evidence: ["计划不等于已发生事实，请对照保存正文核实。","Plans are intentions; verify them against saved prose."],
    dependency_is_not_proof_of_contradiction: ["存在依赖不代表出现矛盾；请人工核对。","A dependency does not prove a contradiction; review it."],
    structured_dependency_requires_recheck: ["明确结构依赖，需要复查。","Structured dependency requires review."],
    possible_textual_reference_requires_review: ["文本可能提及，需要人工核实。","Possible textual reference; verify it."],
    keyword: ["匹配关键词","Keyword match"],offline_concept: ["本地关联概念","Related local concept"],trigger_or_graph_hint: ["命中唤醒词或图谱提示","Trigger or graph hint"],
    SEEDED_IN: ["埋设伏笔","Setup"],PAID_OFF_IN: ["回收伏笔","Payoff"],CAUSES: ["因果前提","Cause"],CONSEQUENCE_OF: ["后续影响","Consequence"],POINTS_TO: ["线索指向","Clue link"],OCCURRED_IN_SCENE: ["事件所在场景","Event scene"]
  };
  return messages[value??""]?.[en? 1:0]||(en? "Additional local relevance or scope notice; verify the source.":"还有本地关联或范围提示，请结合来源核实。");
}
function SourceChoices({ sources,selected,onChange,title }: {
  sources: SourceDocumentSummary[];
  selected: string[];
  onChange: (ids: string[]) => void;
  title: string;
}) {
  const en=APP_LOCALE==="en-US";
  return <fieldset>
    <legend>{title}</legend>
    <small>{en? "Only available references in this book’s language appear. Nothing is selected automatically.":"仅列出本书语言一致且可用的资料。不会自动选用任何资料。"}</small>{sources.length? sources.map(s => <label className="narrative-check" key={s.id}>
      <input type="checkbox" checked={selected.includes(s.id)} disabled={!selected.includes(s.id)&&selected.length>=30} onChange={e => onChange(e.target.checked? [...selected,s.id]:selected.filter(id => id!==s.id))} />
      <span>{s.title}<small>{s.relative_path}</small>
      </span>
    </label>):<p>
      <small>{en? "No eligible reference documents. Import and classify a document first.":"暂无可用设定资料。请先导入资料并确认其语言。"}</small>
    </p>}</fieldset>;
}
function displayMemoryValue(value: unknown): string {
  if(typeof value==="string")
    return value;
  if(!value||typeof value!=="object")
    return "";
  const item=value as Record<string,unknown>;
  return typeof item.type==="string"? memoryMessage(item.type)+(APP_LOCALE==="en-US"? " · Check against exact saved manuscript; not yet proven realized.":" · 请对照保存正文核实，不代表已经实现。"):typeof item.title==="string"? item.title:"";
}
