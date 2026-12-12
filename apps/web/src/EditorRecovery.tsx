import { useEffect, useRef, useState } from "react";
import { apiGet, apiPost, type Draft } from "./api";

export type Recovery = { base_draft_id: string | null; base_version: number | null; text: string; summary: string };
export function recoveryMatchesDraft(recovery: Recovery, draft: Draft | null): boolean {
  return recovery.base_draft_id === (draft?.id ?? null) && recovery.base_version === (draft?.version ?? null);
}
// Serialize writes (including clears) across scene switches. No browser prose storage.
let writes: Promise<unknown> = Promise.resolve();
function enqueue(write: () => Promise<unknown>) {
  const next = writes.catch(() => undefined).then(write);
  writes = next;
  return next;
}

export function useEditorRecovery(options: {
  apiBase: string; projectId: string; sceneId: string; ready: boolean; draft: Draft | null;
  text: string; summary: string; dirty: boolean;
  onRecover: (recovery: Recovery) => void;
}) {
  const { apiBase, projectId, sceneId, ready, draft, text, summary, dirty } = options;
  const scope = JSON.stringify([apiBase, projectId, sceneId]);
  const [loaded, setLoaded] = useState<{ scope: string; workspace: string; pending: Recovery | null } | null>(null);
  const [failed, setFailed] = useState(false);
  const live = useRef(options); live.current = options;
  const loadedRef = useRef(loaded); loadedRef.current = loaded;
  const touched = useRef(false);
  const flushPending = useRef<(() => void) | null>(null);
  const cancelPending = useRef<(() => void) | null>(null);
  const active = loaded?.scope === scope ? loaded : null;
  useEffect(() => {
    const flush = () => flushPending.current?.();
    window.addEventListener("pagehide", flush);
    return () => { window.removeEventListener("pagehide", flush); flush(); flushPending.current = null; };
  }, [scope, ready]);

  useEffect(() => {
    if (!ready || !projectId || !sceneId) return;
    let current = true;
    setFailed(false); touched.current = false;
    // Wait for the previous scene's final write before reading it again.
    void writes.catch(() => undefined).then(() => apiGet<{ workspace_id: string; recovery: Recovery | null }>(apiBase,
      `/projects/${projectId}/scenes/${sceneId}/editor-recovery`)).then(result => {
      if (current) setLoaded({ scope, workspace: result.workspace_id, pending: result.recovery });
    }).catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [apiBase, projectId, sceneId, scope, ready]);

  useEffect(() => {
    if (!ready || !active || active.pending) return;
    if (!dirty && !touched.current) return;
    touched.current = dirty;
    const payload = { workspace_id: active.workspace, base_draft_id: draft?.id ?? null,
      base_version: draft?.version ?? null, text, summary, clear: !dirty };
    // Debounce ordinary typing; flush on scope changes/unmount so navigation does
    // not leave only an older snapshot. Abrupt process termination may lose 400ms.
    let sent = false;
    const send = () => {
      if (sent) return; sent = true;
      void enqueue(() => apiPost(apiBase, `/projects/${projectId}/scenes/${sceneId}/editor-recovery`, payload))
        .catch(() => { if (live.current.apiBase === apiBase && live.current.projectId === projectId && live.current.sceneId === sceneId) setFailed(true); });
    };
    const timer = window.setTimeout(send, 400);
    flushPending.current = send;
    cancelPending.current = () => { window.clearTimeout(timer); sent = true; };
    return () => { window.clearTimeout(timer); };
  }, [apiBase, projectId, sceneId, ready, active, draft?.id, draft?.version, text, summary, dirty]);

  const pending = active?.pending ?? null;
  const recoverable = Boolean(ready && pending && !dirty && recoveryMatchesDraft(pending, draft));
  return {
    pending, recoverable, failed,
    recover() {
      const now = live.current;
      if (!pending || !recoverable || now.dirty || !now.ready || !recoveryMatchesDraft(pending, now.draft)) return;
      options.onRecover(pending);
      touched.current = true;
      setLoaded({ ...active!, pending: null });
    },
    discard() {
      const current = loadedRef.current;
      if (!current || current.scope !== scope) return;
      cancelPending.current?.();
      flushPending.current = null;
      void enqueue(() => apiPost(apiBase, `/projects/${projectId}/scenes/${sceneId}/editor-recovery`, {
        workspace_id: current.workspace, base_draft_id: null, base_version: null, text: "", summary: "", clear: true
      })).then(() => {
        if (live.current.apiBase === apiBase && live.current.projectId === projectId && live.current.sceneId === sceneId) {
          touched.current = false; setLoaded({ ...current, pending: null }); setFailed(false);
        }
      }).catch(() => setFailed(true));
    }
  };
}

export function EditorRecoveryNotice({ state, english, disabled }: {
  state: ReturnType<typeof useEditorRecovery>; english: boolean; disabled: boolean;
}) {
  if (!state.pending && !state.failed) return null;
  return <div className="manuscript-reading-hint" role="status">
    {state.failed ? (english ? "Local recovery cache unavailable. Save your draft explicitly." : "本地恢复缓存暂不可用，请及时保存草稿。") :
      (english ? "Unsaved text and summary found in this workspace. Recovery changes only the editor." : "此工作区找到未保存的正文和摘要。恢复只载入编辑器，仍需手动保存。")}
    {state.pending && <div>
      {!state.recoverable && <p>{english ? "Recovery is blocked while the editor has changes or the saved draft baseline differs." : "当前已有编辑或已保存草稿版本已变化，无法覆盖恢复。"}</p>}
      <button type="button" disabled={disabled || !state.recoverable} onClick={state.recover}>{english ? "Recover edits" : "恢复编辑"}</button>
      <button type="button" disabled={disabled} onClick={state.discard}>{english ? "Discard recovery copy" : "丢弃恢复副本"}</button>
    </div>}
  </div>;
}
