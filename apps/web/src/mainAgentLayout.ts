export const MAIN_AGENT_LAYOUT_KEY = "storygraph.ui.main-agent-layout.v1";
export const DEFAULT_MAIN_AGENT_SHARE = 48;
export function clampMainAgentShare(value: number): number {
  return Number.isFinite(value) ? Math.max(28, Math.min(72, Math.round(value))) : DEFAULT_MAIN_AGENT_SHARE;
}
export function readMainAgentShare(storage: Pick<Storage, "getItem">, scopeKey?: string): number {
  try {
    const candidates = [scopeKey ? storage.getItem(`${MAIN_AGENT_LAYOUT_KEY}:project:${scopeKey}`) : null, storage.getItem(MAIN_AGENT_LAYOUT_KEY)];
    for (const raw of candidates) {
      try { const parsed = JSON.parse(raw ?? "null"); if (parsed?.version === 1 && typeof parsed.share === "number") return clampMainAgentShare(parsed.share); } catch { /* Try the legacy default when a project preference is invalid. */ }
    }
  } catch { /* Storage may be unavailable. */ }
  return DEFAULT_MAIN_AGENT_SHARE;
}
export function writeMainAgentShare(storage: Pick<Storage, "setItem">, share: number, scopeKey?: string) {
  try { storage.setItem(scopeKey ? `${MAIN_AGENT_LAYOUT_KEY}:project:${scopeKey}` : MAIN_AGENT_LAYOUT_KEY, JSON.stringify({ version: 1, share: clampMainAgentShare(share) })); } catch { /* Layout works with storage disabled. */ }
}
export function splitKeyboardShare(key: string, share: number, shift: boolean, side: "top" | "bottom", min: number, max: number): number | null {
  if (key === "Home") return min;
  if (key === "End") return max;
  const step = (side === "top" ? 1 : -1) * (shift ? 10 : 2);
  if (key === "ArrowUp") return Math.max(min, Math.min(max, share - step));
  if (key === "ArrowDown") return Math.max(min, Math.min(max, share + step));
  return null;
}
