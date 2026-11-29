import { ApiRequestError } from "./api";
import { authoringPath, type AuthoringSession } from "./authoring";

export type TurnEvent = { type: "status"; status: string } | { type: "text_delta"; text: string } | { type: "text_reset" } | { type: "tool_activity"; tool: string; status: "started" | "completed" };
export type LiveTurn = { text: string; phase: string; tool?: string };
export function reduceLiveTurn(previous: LiveTurn, event: TurnEvent): LiveTurn {
  if (event.type === "text_reset") return { ...previous, text: "" };
  if (event.type === "text_delta") return { ...previous, text: previous.text + event.text, phase: "writing", tool: undefined };
  if (event.type === "tool_activity") return { ...previous, phase: "working", tool: event.status === "started" ? event.tool : undefined };
  return { ...previous, phase: event.status, tool: undefined };
}
// NDJSON is decoded as bytes arrive. Only explicitly public text events reach the UI.
export function streamAuthoringTurn(base: string, project: string, session: string, body: unknown, onEvent: (event: TurnEvent) => void): Promise<AuthoringSession> {
  return streamScopedTurn(base, authoringPath(project, session), project, session, body, onEvent);
}
export function streamIndependentTurn(base: string, session: string, body: unknown, onEvent: (event: TurnEvent) => void): Promise<AuthoringSession> {
  return streamScopedTurn(base, `/conversations/${encodeURIComponent(session)}`, "__standalone_main__", session, body, onEvent);
}
async function streamScopedTurn(base: string, path: string, project: string, session: string, body: unknown, onEvent: (event: TurnEvent) => void): Promise<AuthoringSession> {
  const response = await fetch(base + path + "/turn/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!response.ok) {
    let category: string | null = null;
    try { const payload = await response.json(); const value = payload.detail?.category ?? payload.category; if (typeof value === "string") category = value; } catch { /* Never display raw provider bodies. */ }
    throw new ApiRequestError(response.status, "Turn request failed", category);
  }
  if (!response.body) throw new ApiRequestError(0, "Turn stream unavailable");
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "", terminal: AuthoringSession | null = null;
  function consume(line: string) {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (terminal) throw new ApiRequestError(0, "Duplicate terminal result");
    if (event.type === "error") throw new ApiRequestError(0, "Turn failed", typeof event.category === "string" ? event.category : null);
    if (event.type === "result") {
      const value = event.result?.session;
      if (!value || value.id !== session || value.project_id !== project || value.turn_status === "running") throw new ApiRequestError(0, "Invalid turn scope or terminal result");
      terminal = value; return;
    }
    if (event.type === "text_delta" && typeof event.text === "string" || event.type === "text_reset" || event.type === "status" && typeof event.status === "string" || event.type === "tool_activity" && typeof event.tool === "string" && ["started", "completed"].includes(event.status)) onEvent(event);
  }
  try {
    while (true) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      let newline: number;
      while ((newline = buffer.indexOf("\n")) >= 0) { consume(buffer.slice(0, newline)); buffer = buffer.slice(newline + 1); }
      if (chunk.done) break;
    }
    consume(buffer);
    if (!terminal) throw new ApiRequestError(0, "Turn disconnected before terminal result");
    return terminal;
  } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
}

export function followsLiveOutput(scrollTop: number, scrollHeight: number, clientHeight: number) { return scrollHeight - scrollTop - clientHeight < 64; }
