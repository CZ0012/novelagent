import { useState } from "react";
import { apiGet, type AgentDiscussionRequest } from "./api";

type Pin = NonNullable<AgentDiscussionRequest["previous_scene_pin"]>;
export type PriorInput = { previous_scene_evidence: Pin | null; excerpt: string | null; max_chars: number };
export type PriorChoice = { pin: Pin; excerpt: string; scope: string };

export function priorChoice(data: PriorInput, scope: string): PriorChoice | null {
  const e = data.previous_scene_evidence;
  if (!e?.draft_id || !data.excerpt?.trim()) return null;
  const { scene_id, draft_id, version, text_sha256 } = e;
  return { scope, excerpt: data.excerpt, pin: { scene_id, draft_id, version, text_sha256 } };
}

export function PreviousExcerpt({ apiBase, endpoint, disabled, zh, choice, onChange }: {
  apiBase: string; endpoint: string; disabled: boolean; zh: boolean;
  choice: PriorChoice | undefined; onChange: (value: PriorChoice | undefined) => void;
}) {
  const [preview, setPreview] = useState<PriorChoice | null>(null);
  const [status, setStatus] = useState<"idle" | "loading" | "missing" | "error">("idle");
  const scope = JSON.stringify([apiBase, endpoint]);
  const active = choice?.scope === scope ? choice : undefined;
  const data = active ?? preview;
  async function load() {
    setStatus("loading");
    try {
      const next = priorChoice(await apiGet<PriorInput>(apiBase, endpoint + "/previous-excerpt"), scope);
      setPreview(next); setStatus(next ? "idle" : "missing");
    } catch { setStatus("error"); }
  }
  return <section className="prior-excerpt">
    <button type="button" disabled={disabled || status === "loading"} onClick={() => {
      onChange(undefined); setPreview(null); void load();
    }}>{zh ? (data ? "重新核对前文" : "查看上一场结尾") : (data ? "Refresh excerpt" : "Read previous ending")}</button>
    {status === "error" && <p role="alert">{zh ? "前文不可用，请检查写作授权和当前场景。受保护场景只使用已批准的写作信息。" : "Check scene permissions. Protected writing uses its approved inputs only."}</p>}
    {status === "missing" && <p>{zh ? "上一场没有可用的同语言正文。" : "No preceding text is available in this language."}</p>}
    {data && <>
      <pre>{data.excerpt}</pre>
      <label><input type="checkbox" disabled={disabled} checked={!!active}
        onChange={e => onChange(e.target.checked ? data : undefined)} />
        {zh ? `本次写作附上这段前文（第 ${data.pin.version} 版，最多 1,500 字符）`
          : `Include this excerpt in this request (v${data.pin.version}, up to 1,500 characters)`}</label>
      <small>{zh ? "仅作衔接参考，不认定为正式设定。" : "Continuity reference only. This does not establish canon."}</small>
    </>}
  </section>;
}
