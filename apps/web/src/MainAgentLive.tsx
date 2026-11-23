import { AssistantReply } from "./AssistantReply";
import { useEffect, useState } from "react";
import { apiGet } from "./api";
import { uiText } from "./localization";
import type { LiveTurn } from "./authoringStream";

export type DiscussionEffort = {
  profile_id: string;
  model: string;
  options: string[];
  configured: string | null;
};

const choices = new Map<string, string>();
const storagePrefix = "storygraph.discussion-effort.v1:";

function allowedChoice(level: unknown, options: string[]): level is string {
  return typeof level === "string" && (options.includes(level) || (level === "provider_default" && options.length > 0));
}

export function readEffortChoice(storage: Pick<Storage, "getItem">, scope: string, options: string[]) {
  try {
    const saved = JSON.parse(storage.getItem(storagePrefix + scope) ?? "null");
    if (saved?.scope === scope && allowedChoice(saved.level, options)) return saved.level;
  } catch { /* The connection still works when storage is unavailable. */ }
  return "default";
}

export function saveEffortChoice(storage: Pick<Storage, "setItem">, scope: string, level: string) {
  try { storage.setItem(storagePrefix + scope, JSON.stringify({scope, level})); }
  catch { /* Remember it for this window even when storage is unavailable. */ }
}

type Loaded = { requestKey: string; scope: string; capability: DiscussionEffort; selection: string };
export function useDiscussionEffort(apiBase: string, modelKey = "") {
  const requestKey = JSON.stringify([apiBase, modelKey]);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failedKey, setFailedKey] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setFailedKey("");
    void apiGet<DiscussionEffort>(apiBase, "/settings/agent/discussion-effort")
      .then(capability => {
        if (!active) return;
        const scope = JSON.stringify([apiBase, capability.profile_id, capability.model]);
        const remembered = choices.get(scope);
        let selection = "default";
        if (allowedChoice(remembered, capability.options)) selection = remembered;
        else {
          try { selection = readEffortChoice(window.localStorage, scope, capability.options); }
          catch { /* Even accessing localStorage is optional. */ }
        }
        setLoaded({requestKey, scope, capability, selection});
      }).catch(() => { if (active) { setFailedKey(requestKey); setLoaded(null); } });
    return () => { active = false; };
  }, [apiBase, requestKey, revision]);

  const current = loaded?.requestKey === requestKey ? loaded : null;
  function select(level: string) {
    if (!current || (level !== "default" && !allowedChoice(level, current.capability.options))) return;
    choices.set(current.scope, level);
    try { saveEffortChoice(window.localStorage, current.scope, level); } catch { /* Optional preference. */ }
    setLoaded({...current, selection:level});
  }
  return {
    capability: current?.capability ?? null,
    selection: current?.selection ?? "default",
    select,
    failed: failedKey === requestKey,
    retry: () => setRevision(n => n+1),
    request: current && current.selection !== "default" ? {
      reasoning_effort: current.selection,
      expected_profile_id: current.capability.profile_id,
      expected_model: current.capability.model,
    } : {},
  };
}

export function EffortSelector({ effort, disabled }: { effort: ReturnType<typeof useDiscussionEffort>; disabled: boolean }) {
  const t = uiText.mainAgentLive, labels: Record<string, string> = t.levels;
  const {capability} = effort;
  return <div className="main-agent-effort">
    <label>{t.effort}
      <select disabled={disabled || !capability?.options.length} value={effort.selection} onChange={event => effort.select(event.target.value)}>
        <option value="default">{t.configured}{capability?.configured && ` · ${labels[capability.configured] ?? capability.configured}`}</option>
        {!!capability?.options.length && <option value="provider_default">{t.default}</option>}
        {capability?.options.map(level => <option key={level} value={level}>{labels[level] ?? level}</option>)}
      </select>
    </label>
    {capability && !capability.options.length && <small>{t.unsupported}</small>}
    {effort.failed && <button type="button" disabled={disabled} onClick={effort.retry}>{uiText.authorDesk.retry}</button>}
  </div>;
}

export function LiveTurnView({ value }: { value: LiveTurn | null }) {
  const t = uiText.mainAgentLive;
  if (!value) return null;
  const toolLabels = uiText.authoring.toolsLabels;
  const tool = value.tool && (toolLabels[value.tool as keyof typeof toolLabels] ?? t.tool);
  const status = tool ? `${t.using} · ${tool}` :
    value.phase === "thinking" ? t.thinking : value.phase === "writing" ? t.writing : t.working;
  return <article className="main-agent-live" aria-busy="true">
    <div className="main-agent-live-status" role="status"><span className="main-agent-live-dot"/>{status}</div>
    {value.text && <div className="main-agent-live-text"><strong>{uiText.authoring.assistant}</strong><p><AssistantReply text={value.text} streaming/></p></div>}
  </article>;
}
