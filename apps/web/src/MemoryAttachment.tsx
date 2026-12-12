import type { NarrativeEvidence } from "./narrativeMemory";
import { APP_LOCALE } from "./localization";

export type MemoryAttachment = {
  evidence: NarrativeEvidence[];
  shared_grant_ids: string[];
  scene_id: string;
  confirm: true;
};
export type StagedMemory = {
  apiBase:string; projectId:string; sessionId:string|null; selection: MemoryAttachment;
};
export function currentMemory(staged: StagedMemory | null | undefined, apiBase:string, projectId:string,
  sceneId:string | undefined, sessionId:string|null) {
  if (!staged || staged.apiBase !== apiBase || staged.projectId !== projectId ||
    staged.sessionId !== sessionId || staged.selection.scene_id !== sceneId) return undefined;
  return staged.selection;
}

export function MemoryAttachmentBar({ selection, onRemove, disabled, conflict }: {
  selection: MemoryAttachment; onRemove: () => void; disabled: boolean; conflict: boolean;
}) {
  const zh = APP_LOCALE !== "en-US";
  return <div className="staged-memory">
    <details>
      <summary>{zh ? `下次发送给主 Agent · ${selection.evidence.length} 段前文`
        : `Next Main turn · ${selection.evidence.length} excerpts`}</summary>
      <small>{zh ? "点击发送才会附上这些原文，回复可能引用原文并保存在对话中。不会授权写作模型。" :
        "Sent only on submit. Saved replies may quote them. No Writer access is granted."}</small>
      {selection.evidence.map((row,i) => <blockquote key={i}><strong>{row.title}</strong><br/>{row.quote}</blockquote>)}
    </details>
    <button type="button" disabled={disabled} onClick={onRemove}>{zh ? "移除前文" : "Remove excerpts"}</button>
    {conflict && <span role="alert">{zh ? "请移除前文或取消选段后再发送。" : "Use either this selection or the passage."}</span>}
  </div>;
}
