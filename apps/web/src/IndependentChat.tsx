import { useEffect, useRef, useState } from "react";
import { AssistantReply } from "./AssistantReply";
import { ApiRequestError, apiGet, apiPost } from "./api";
import { authoringToolNavigation, type AuthoringSession } from "./authoring";
import { streamIndependentTurn, followsLiveOutput, reduceLiveTurn, type LiveTurn } from "./authoringStream";
import { EffortSelector, LiveTurnView, useDiscussionEffort } from "./MainAgentLive";
import { modelProviderFailureKey } from "./modelProviderErrors";
import { uiText } from "./localization";
import { independentChatText } from "./independentChatText";
import type { SessionNavigation } from "./projectContext";
import "./IndependentChat.css";

type ChatRow = Pick<AuthoringSession, "id" | "title" | "version" | "updated_at"> & {
  title_metadata?: { state: string };
};
type ChatMessages = AuthoringSession["messages"];

function ChatMessage({ message }: { message: ChatMessages[number] }) {
  return <article className={`authoring-message ${message.role}`}>
    <strong>{message.role === "author" ? uiText.authoring.author : uiText.authoring.assistant}</strong>
    <div>{message.role === "assistant" ? <AssistantReply text={message.content} /> : message.content}</div>
  </article>;
}

export function IndependentConversations({ apiBase, locale, selectedId, revision, onOpen, onTitle }: {
  apiBase: string; locale: string; selectedId: string | null; revision: number;
  onOpen: (id: string) => void; onTitle: (id: string, title: string) => void;
}) {
  const t = independentChatText(locale);
  const [rows, setRows] = useState<ChatRow[]>([]);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const titleHandler = useRef(onTitle);
  titleHandler.current = onTitle;

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const started = Date.now();
    setFailed(false);
    async function load() {
      try {
        const params = new URLSearchParams({ query, offset: String(offset), limit: "25" });
        const value = await apiGet<{ sessions: ChatRow[]; more?: boolean }>(apiBase, `/conversations?${params}`);
        if (!active) return;
        setRows(value.sessions);
        setMore(Boolean(value.more));
        const selected = value.sessions.find(row => row.id === selectedId);
        if (selected) titleHandler.current(selected.id, selected.title);
        const pending = value.sessions.some(row => ["pending", "started"].includes(row.title_metadata?.state ?? ""));
        if (pending && Date.now() - started < 60_000) timer = setTimeout(load, 1800);
      } catch { if (active) setFailed(true); }
    }
    timer = setTimeout(load, query ? 180 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [apiBase, revision, selectedId, query, offset, refresh]);

  return <section className="independent-conversations" aria-label={t.chats}>
    <h3>{t.chats}</h3>
    <label>
      <span className="visually-hidden">{t.search}</span>
      <input placeholder={t.search} value={query} onChange={event => {
        setQuery(event.target.value); setOffset(0);
      }} />
    </label>
    <button type="button" onClick={() => setRefresh(value => value + 1)}>{t.refresh}</button>
    {failed && <p role="alert">{t.loadError}</p>}
    <ul className="desk-chat-list">{rows.map(row => <li key={row.id}>
      <button type="button" className="desk-chat-link" aria-current={selectedId === row.id ? "page" : undefined}
        onClick={() => onOpen(row.id)}>{row.title}</button>
    </li>)}</ul>
    {!rows.length && !failed && <p>{t.noChats}</p>}
    {(offset > 0 || more) && <nav>
      <button type="button" aria-label={uiText.authorDesk.previous} disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 25))}>‹</button>
      <button type="button" aria-label={uiText.authorDesk.next} disabled={!more} onClick={() => setOffset(offset + 25)}>›</button>
    </nav>}
  </section>;
}

export function IndependentChat({ apiBase, locale, bootstrapSessionId, navigation, canGenerate, modelReady,
  modelLabel, modelKey, onSession, onOpenSettings, onOpenFolder, projects, onLinked, displayedTitle }: {
  apiBase: string; locale: string; bootstrapSessionId?: string; navigation?: SessionNavigation;
  canGenerate: boolean; modelReady: boolean; modelLabel: string; modelKey: string;
  onSession: (id: string | null, version: number) => void;
  onOpenSettings: () => void; onOpenFolder: () => void;
  projects: Array<{ id: string; title: string }>;
  onLinked: (project: string, session: string) => void;
  displayedTitle?: { id: string; title: string };
}) {
  const t = independentChatText(locale);
  const effort = useDiscussionEffort(apiBase, modelKey);
  const [session, setSession] = useState<AuthoringSession | null>(null);
  const [message, setMessage] = useState("");
  const [earlier, setEarlier] = useState<ChatMessages>([]);
  const [historyOffset, setHistoryOffset] = useState(40);
  const [hasEarlier, setHasEarlier] = useState(false);
  const [historyBusy, setHistoryBusy] = useState(false);
  const [linkProject, setLinkProject] = useState("");
  const [language, setLanguage] = useState(locale === "en-US" ? "en-US" : "zh-CN");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const [live, setLive] = useState<LiveTurn | null>(null);
  const [pending, setPending] = useState("");
  const epoch = useRef(0), lock = useRef(false);
  const sessionRef = useRef<AuthoringSession | null>(null);
  const selectedId = useRef<string | undefined>(undefined);
  const onSessionRef = useRef(onSession);
  onSessionRef.current = onSession;
  const scroll = useRef<HTMLDivElement>(null), follow = useRef(true);

  function accept(value: AuthoringSession) {
    if (value.project_id !== "__standalone_main__") throw new Error("Wrong conversation scope");
    sessionRef.current = value;
    selectedId.current = value.id;
    setSession(value);
    onSessionRef.current(value.id, value.version);
    setEarlier([]);
    setHistoryOffset(value.messages.length);
    setHasEarlier(Boolean(value.history_has_more?.messages));
  }
  async function load(id: string, current: number) {
    try {
      const value = await apiGet<{ session: AuthoringSession }>(apiBase, `/conversations/${encodeURIComponent(id)}`);
      if (current !== epoch.current) return;
      accept(value.session);
      setUncertain(false);
      setError("");
    } catch (error) {
      const gone = error instanceof ApiRequestError && (error.status === 404
        || (error.status === 409 && error.category === "authoring_session_not_found"));
      if (!gone) throw error;
      if (current !== epoch.current) return;
      // Legacy saved IDs may have moved into a book. Drop that pointer without
      // reading another scope or selecting an unrelated project's history.
      selectedId.current = undefined;
      sessionRef.current = null;
      setSession(null); setEarlier([]); setHasEarlier(false);
      setUncertain(false); setError("");
      onSessionRef.current(null, 0);
    }
  }
  useEffect(() => {
    const current = ++epoch.current;
    sessionRef.current = null;
    setSession(null); setEarlier([]); setHasEarlier(false); setHistoryBusy(false);
    setLinkProject(""); setLive(null); setPending(""); setMessage("");
    setError(""); setUncertain(false); setBusy(false); lock.current = false;
    const selected = navigation ? navigation.sessionId : bootstrapSessionId;
    selectedId.current = selected;
    onSessionRef.current(selected || null, 0);
    setLoading(Boolean(selected));
    if (selected) void load(selected, current).catch(() => {
      if (current === epoch.current) setError(t.loadError);
    }).finally(() => { if (current === epoch.current) setLoading(false); });
    return () => { epoch.current++; };
  }, [apiBase, navigation?.nonce]);
  useEffect(() => {
    const element = scroll.current;
    if (element && follow.current) element.scrollTop = element.scrollHeight;
  }, [session?.messages.length, live?.text, pending]);

  async function send() {
    if (lock.current || busy || loading || !message.trim() || !canGenerate || !modelReady
      || uncertain || session?.turn_status === "running") return;
    lock.current = true; setBusy(true); setError(""); follow.current = true;
    const current = epoch.current, body = message.trim();
    let value = sessionRef.current;
    try {
      if (!value) {
        const created = await apiPost<{ session: AuthoringSession }>(apiBase, "/conversations", {
          title: Array.from(body).slice(0, 60).join(""), idea: body, language, auto_title: true
        });
        if (current !== epoch.current) return;
        value = created.session;
        accept(value);
      }
      setPending(body); setMessage(""); setLive({ text: "", phase: "working" });
      const result = await streamIndependentTurn(apiBase, value.id, {
        expected_version: value.version, message: body, max_steps: 6,
        collaboration_mode: "discuss", ...effort.request
      }, event => {
        if (current === epoch.current) setLive(previous => reduceLiveTurn(previous ?? { text: "", phase: "working" }, event));
      });
      if (current === epoch.current) accept(result);
    } catch (exc) {
      if (current === epoch.current) {
        const key = modelProviderFailureKey(exc);
        setError(key ? uiText.errors[key] : t.failure);
        setUncertain(true);
      }
    } finally {
      if (current === epoch.current) {
        lock.current = false; setBusy(false); setLive(null); setPending("");
      }
    }
  }
  async function refreshConversation() {
    if (!selectedId.current || busy || loading) return;
    const current = epoch.current;
    setLoading(true);
    try { await load(selectedId.current, current); }
    catch { if (current === epoch.current) setError(t.failure); }
    finally { if (current === epoch.current) setLoading(false); }
  }
  async function readEarlier() {
    if (!session || historyBusy) return;
    const current = epoch.current, id = session.id;
    setHistoryBusy(true); setError("");
    try {
      const path = `/conversations/${encodeURIComponent(id)}/history?kind=messages&offset=${historyOffset}&limit=40`;
      const page = await apiGet<{ records: ChatMessages; next_offset: number | null; more: boolean }>(apiBase, path);
      if (current !== epoch.current || sessionRef.current?.id !== id) return;
      setEarlier(values => [...page.records.slice().reverse(), ...values]);
      setHistoryOffset(page.next_offset ?? historyOffset);
      setHasEarlier(page.more);
    } catch { if (current === epoch.current) setError(t.loadError); }
    finally { if (current === epoch.current) setHistoryBusy(false); }
  }
  async function recover() {
    if (!session || busy || !canGenerate) return;
    const current = epoch.current;
    setBusy(true); setError("");
    try {
      const value = await apiPost<{ session: AuthoringSession }>(apiBase, `/conversations/${encodeURIComponent(session.id)}/recover`, {
        expected_version: session.version
      });
      if (current === epoch.current) { accept(value.session); setUncertain(false); }
    } catch { if (current === epoch.current) setError(t.failure); }
    finally { if (current === epoch.current) setBusy(false); }
  }
  async function link() {
    if (!session || !linkProject || busy || loading || !canGenerate || session.turn_status === "running") return;
    const selected = session, current = epoch.current;
    setBusy(true); setError("");
    try {
      const result = await apiPost<{ project_id: string; session_id: string; version: number }>(apiBase,
        `/conversations/${encodeURIComponent(selected.id)}/link`, {
          project_id: linkProject, expected_version: selected.version
        });
      // Unmount or a conversation switch invalidates a late attachment response.
      if (current === epoch.current) onLinked(result.project_id, result.session_id);
    } catch {
      if (current === epoch.current) { setError(t.linkFailed); setUncertain(true); }
    } finally { if (current === epoch.current) setBusy(false); }
  }

  const locked = busy || loading || !canGenerate || uncertain || session?.turn_status === "running";
  const title = displayedTitle?.id === session?.id ? displayedTitle?.title : session?.title;
  const messages = [...earlier, ...(session?.messages ?? [])].filter((item, index, all) =>
    item.role !== "tool" && all.findIndex(value => value.id === item.id) === index);
  const workflowMessages = session?.messages.filter(item => item.role === "tool" && item.tool_name === "open_workflow") ?? [];

  return <section className="independent-chat" aria-label={t.independent}>
    <header>
      <div><h1>{title || t.independent}</h1><p>{t.noProject}{session && ` · ${t.saved}`}</p></div>
      <button type="button" className="work-folder-open" onClick={onOpenFolder}>{t.folder}</button>
    </header>
    {session && projects.length > 0 && <details className="independent-link">
      <summary>{t.link}</summary><p>{t.linkHelp}</p>
      <label>{t.linkTarget}
        <select value={linkProject} disabled={busy || loading || !canGenerate} onChange={event => setLinkProject(event.target.value)}>
          <option value="">{t.chooseProject}</option>
          {projects.map(project => <option key={project.id} value={project.id}>{project.title}</option>)}
        </select>
      </label>
      <button type="button" disabled={busy || loading || !canGenerate || !linkProject || session.turn_status === "running"}
        onClick={() => void link()}>{t.linkConfirm}</button>
    </details>}
    {!session && <div className="independent-chat-intro"><h2>{t.empty}</h2><p>{t.help}</p></div>}
    {loading && <p role="status">{t.loading}</p>}
    {error && <p role="alert">{error}</p>}
    {(uncertain || session?.turn_status === "running" || (error && selectedId.current)) && <div role="status">
      <p>{t.running}</p>
      <button type="button" disabled={busy || loading || !selectedId.current} onClick={() => void refreshConversation()}>{t.retry}</button>
    </div>}
    {session?.turn_status === "running" && !busy && <details>
      <summary>{uiText.authoring.recover}</summary><p>{uiText.authoring.recoverHelp}</p>
      <button type="button" disabled={!canGenerate || loading} onClick={() => void recover()}>{uiText.authoring.recover}</button>
    </details>}
    <div ref={scroll} className="independent-chat-messages" role="region" aria-label={uiText.authoring.conversation}
      tabIndex={0} onScroll={event => {
        const element = event.currentTarget;
        follow.current = followsLiveOutput(element.scrollTop, element.scrollHeight, element.clientHeight);
      }}>
      {hasEarlier && <button type="button" disabled={historyBusy || busy} onClick={() => void readEarlier()}>{t.older}</button>}
      {messages.map(item => <ChatMessage key={item.id} message={item} />)}
      {pending && <article className="authoring-message author"><strong>{uiText.authoring.author}</strong><p>{pending}</p></article>}
      <LiveTurnView value={live} />
      {workflowMessages.map(item => {
        const target = authoringToolNavigation(item.content);
        if (!target || (target.target !== "work_folder" && target.target !== "settings")) return null;
        const folder = target.target === "work_folder";
        return <button key={item.id} type="button" onClick={folder ? onOpenFolder : onOpenSettings}>{folder ? t.folder : t.settings}</button>;
      })}
    </div>
    {!canGenerate && <p>{t.readonly}</p>}
    {!modelReady && <p>{t.needsModel}<button type="button" onClick={onOpenSettings}>{t.settings}</button></p>}
    <form className="independent-chat-composer" onSubmit={event => { event.preventDefault(); void send(); }}>
      <small>{modelLabel}</small>
      {!session && <label>{t.language}
        <select value={language} disabled={locked} onChange={event => setLanguage(event.target.value)}>
          <option value="zh-CN">中文</option><option value="en-US">English</option>
        </select>
      </label>}
      <EffortSelector effort={effort} disabled={Boolean(locked)} />
      <label><span className="visually-hidden">{t.placeholder}</span>
        <textarea rows={4} maxLength={12000} placeholder={t.placeholder} value={message}
          disabled={Boolean(locked)} onChange={event => setMessage(event.target.value)} />
      </label>
      <button type="submit" className="primary" disabled={Boolean(locked) || !modelReady || !message.trim()}>{t.send}</button>
    </form>
  </section>;
}
