import { invoke } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";
import { apiGet, apiPost, apiPut, type SourceDocumentImportRequest, type SourceDocumentImportResult, type SourceDocumentSummary } from "./api";
import { APP_LOCALE } from "./localization";
import { classifyDocumentFile, extractDocumentFile } from "./documentImport";
import { classifyWorkFile, type WorkFileCategory } from "./workFolderClassification";
import { workFolderText } from "./workFolderText";
import "./WorkFolder.css";

type Identity = { backend_url: string; workspace_id: string; project_id: string };
export type FolderFile = { relative_path: string; name: string; size: number; sha256: string; change: "added" | "modified" | "unchanged" };
export type FolderScan = { binding_id: string; folder_name: string; folder_path: string; files: FolderFile[]; missing: string[]; skipped: number; limited: boolean };
type Decision = { relative_path: string; sha256: string; category: WorkFileCategory; included: boolean };
type Manifest = { version: number; entries: Decision[] };
type Row = FolderFile & { category: WorkFileCategory; included: boolean; reason: string; supported: boolean; error?: string };
export function folderRows(scan: FolderScan, manifest: Manifest): Row[] {
  return scan.files.map(file => {
    const prior = manifest.entries.find(entry => entry.relative_path === file.relative_path);
    const hint = classifyWorkFile(file.relative_path);
    const supported = classifyDocumentFile(file.name).kind === "supported";
    return {
      ...file, supported, category: prior?.category ?? hint.category,
      included: supported && (prior?.included ?? (hint.category === "manuscript" || hint.category === "setting")),
      reason: prior ? "reviewed" : hint.reason
    };
  });
}
export function folderDecisionPending(row: Row, manifest: Manifest): boolean {
  return !manifest.entries.some(entry => entry.relative_path === row.relative_path && entry.sha256 === row.sha256 && entry.category === row.category && entry.included === row.included);
}
export function assembledManuscriptCandidate(row: Row): boolean {
  return row.supported && row.category === "manuscript" && /\.txt$/i.test(row.name) && row.size >= 32 * 1024;
}
/** Staged checklist only: never mutates the reviewed manifest or imports files. */
export function selectOnlyAssembledManuscript(rows: Row[], selected: Row): Row[] {
  if (!assembledManuscriptCandidate(selected) || !rows.some(row => row.relative_path === selected.relative_path && row.sha256 === selected.sha256)) return rows;
  return rows.map(row => ({ ...row, included: row.relative_path === selected.relative_path && row.sha256 === selected.sha256, error: undefined }));
}
export function exactFolderSource(sources: SourceDocumentSummary[], path: string, sha256: string): string | undefined {
  return sources.find(source => source.relative_path === path && source.checksum_sha256 === sha256 && source.extraction_status === "ready")?.id;
}
async function nativeFile(identity: Identity, binding: string, file: FolderFile): Promise<File> {
  const response = await invoke<ArrayBuffer | number[]>("work_folder_read", {
    identity, bindingId: binding, relativePath: file.relative_path, sha256: file.sha256
  });
  return new File([new Uint8Array(response)], file.name);
}
const MAX_BROWSER_FILES = 500;
const MAX_FILE_BYTES = 16 * 1024 * 1024;
const MAX_BROWSER_BYTES = 128 * 1024 * 1024;
export function boundedBrowserFiles(files: File[]): { files: File[]; skipped: number; limited: boolean } {
  const accepted: File[] = [];
  let bytes = 0, skipped = 0, limited = false;
  for (const file of files) {
    if (classifyDocumentFile(file.name).kind !== "supported" || file.size > MAX_FILE_BYTES) { skipped++; continue; }
    if (accepted.length >= MAX_BROWSER_FILES || bytes + file.size > MAX_BROWSER_BYTES) { skipped++; limited = true; continue; }
    accepted.push(file); bytes += file.size;
  }
  return { files: accepted, skipped, limited };
}

export type FolderImportResult = {
  imported: number;
  failed: number;
  sourceId?: string;
  selectedFile?: { path: string; sha256: string };
};

export function WorkFolderPanel({ apiBase, projectId, projectTitle, canWrite, prepareImport, onImported, onCreate, onClose, onSummary, modelReady = false, modelLabel = "", projectLanguage = "zh-CN", canCreate = true, locale = APP_LOCALE }: {
  apiBase: string; projectId: string; projectTitle?: string; canWrite: boolean; modelReady?: boolean; modelLabel?: string; projectLanguage?: string; canCreate?: boolean; locale?: string;
  prepareImport: (file: File) => Promise<SourceDocumentImportRequest>;
  onImported: (project: string, result: FolderImportResult) => Promise<void>;
  onCreate: (title: string, language: string) => Promise<string>;
  onClose: () => void;
  onSummary?: (value: { busy: boolean; changes: number; failed: boolean }) => void;
}) {
  const t = workFolderText(locale);
  const desktop = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [scan, setScan] = useState<FolderScan | null>(null);
  const [manifest, setManifest] = useState<Manifest>({ version: 0, entries: [] });
  const [rows, setRows] = useState<Row[]>([]);
  const [preferredManuscript, setPreferredManuscript] = useState<{ path: string; sha256: string } | null>(null);
  const [judgment, setJudgment] = useState<{ path: string; sha256: string; filename: string; excerpt: string; sent: boolean; rationale?: string } | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [status, setStatus] = useState("");
  const [title, setTitle] = useState(""), [language, setLanguage] = useState("zh-CN");
  const [attach, setAttach] = useState(false), [returning, setReturning] = useState(false);
  const generation = useRef(0), lock = useRef(false), active = useRef(true);
  const createdProject = useRef<string | null>(null);
  const browserFiles = useRef(new Map<string, File>());
  const summaryHandler = useRef(onSummary); summaryHandler.current = onSummary;
  const pendingCount = rows.filter(row => row.supported && folderDecisionPending(row, manifest)).length + (scan?.missing.length ?? 0);
  useEffect(() => { summaryHandler.current?.({ busy, changes: pendingCount, failed: Boolean(error) }); }, [busy, pendingCount, error]);
  useEffect(() => { active.current = true; return () => { active.current = false; generation.current++; }; }, []);

  function current(epoch: number) { return active.current && epoch === generation.current; }
  async function suggestContent(nextRows: Row[], read: (row: Row) => Promise<File>, epoch: number) {
    let count = 0, bytes = 0;
    for (const row of nextRows) {
      if (!current(epoch)) return;
      if (!row.supported || row.category !== "uncertain" || row.reason === "reviewed") continue;
      // Bound local extraction work, including Word and RTF, before any network import.
      if (count >= 12 || row.size > 2 * 1024 * 1024 || bytes + row.size > 4 * 1024 * 1024) continue;
      count++; bytes += row.size;
      try {
        const result = await extractDocumentFile(await read(row));
        if (result.errorCode || result.checksumSha256 !== row.sha256) continue;
        const hint = classifyWorkFile(row.relative_path, result.text?.slice(0, 1600));
        row.category = hint.category; row.reason = hint.reason;
        row.included = hint.category === "manuscript" || hint.category === "setting";
      } catch { /* Unreadable files remain uncertain and excluded. */ }
    }
  }
  async function accept(value: FolderScan, id: Identity, epoch: number, isReturn: boolean) {
    const saved = projectId
      ? await apiGet<Manifest>(apiBase, `/projects/${encodeURIComponent(projectId)}/work-folder/${value.binding_id}`)
      : { version: 0, entries: [] };
    const nextRows = folderRows(value, saved);
    await suggestContent(nextRows, row => nativeFile(id, value.binding_id, row), epoch);
    if (!current(epoch)) return;
    createdProject.current = null; setJudgment(null); setPreferredManuscript(null);
    setIdentity(id); setScan(value); setManifest(saved); setRows(nextRows);
    setTitle(value.folder_name); setStatus(t.review); setAttach(isReturn || (!canCreate && Boolean(projectId))); setReturning(isReturn);
  }
  async function run(work: (epoch: number) => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError("");
    const epoch = generation.current;
    try { await work(epoch); }
    catch { if (current(epoch)) setError(t.error); }
    finally { lock.current = false; if (current(epoch)) setBusy(false); }
  }
  async function initialize(epoch: number) {
    const health = await apiGet<{ workspace: string }>(apiBase, "/health");
    const id = { backend_url: apiBase, workspace_id: health.workspace, project_id: projectId || "__onboarding__" };
    if (!current(epoch)) return;
    setIdentity(id);
    const value = await invoke<FolderScan | null>("work_folder_scan", { identity: id });
    if (value) await accept(value, id, epoch, Boolean(projectId));
  }
  useEffect(() => {
    if (!desktop) return;
    const epoch = generation.current;
    let cancelled = false;
    setBusy(true); setError("");
    // Boot is scoped independently of actionLock so StrictMode's cleanup and
    // second setup cannot suppress initialization while the first GET settles.
    void initialize(epoch).catch(() => {
      if (!cancelled && current(epoch)) setError(t.error);
    }).finally(() => {
      if (!cancelled && current(epoch)) setBusy(false);
    });
    return () => { cancelled = true; };
  }, []);

  async function choose(epoch: number) {
    if (!identity) return;
    const staging = { ...identity, project_id: "__onboarding__" };
    const value = await invoke<FolderScan | null>("work_folder_select", { identity: staging });
    if (value) await accept(value, staging, epoch, false);
  }
  async function refresh(epoch: number) {
    if (!identity) return;
    const value = await invoke<FolderScan | null>("work_folder_scan", { identity });
    if (value) await accept(value, identity, epoch, returning);
  }
  async function browserChoose(selection: File[], epoch: number) {
    const bounded = boundedBrowserFiles(selection);
    const map = new Map<string, File>(), files: FolderFile[] = [];
    for (const file of bounded.files) {
      if (!current(epoch)) return;
      const relative = (file.webkitRelativePath || file.name).split("/").slice(1).join("/") || file.name;
      const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
      map.set(relative, file);
      files.push({ relative_path: relative, name: file.name, size: file.size, sha256: Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, "0")).join(""), change: "added" });
    }
    const folder = selection[0]?.webkitRelativePath.split("/")[0] || t.title;
    const value: FolderScan = { binding_id: `browser-${Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(folder))), byte => byte.toString(16).padStart(2,"0")).join("").slice(0,24)}`, folder_name: folder, folder_path: "", files, missing: [], skipped: bounded.skipped, limited: bounded.limited };
    const saved = { version: 0, entries: [] };
    const nextRows = folderRows(value, saved);
    await suggestContent(nextRows, async row => map.get(row.relative_path)!, epoch);
    if (!current(epoch)) return;
    browserFiles.current = map; createdProject.current = null; setJudgment(null); setPreferredManuscript(null);
    setScan(value); setManifest(saved); setRows(nextRows); setTitle(folder);
    setAttach(!canCreate && Boolean(projectId)); setReturning(false); setStatus(t.review);
  }
  function editRow(path: string, patch: Partial<Row>) {
    if ("included" in patch || "category" in patch) setPreferredManuscript(null);
    setRows(values => values.map(row => row.relative_path === path ? { ...row, ...patch, error: undefined } : row));
  }
  function selectAssembled(row: Row) {
    if (busy || !canWrite || !assembledManuscriptCandidate(row)) return;
    setRows(values => selectOnlyAssembledManuscript(values, row));
    setPreferredManuscript({ path: row.relative_path, sha256: row.sha256 });
    setStatus(t.onlyAssembledStaged);
  }
  async function previewJudgment(row: Row, epoch: number) {
    const file = desktop && identity && scan ? await nativeFile(identity, scan.binding_id, row) : browserFiles.current.get(row.relative_path);
    if (!file) throw new Error("missing");
    const result = await extractDocumentFile(file);
    if (result.errorCode || result.checksumSha256 !== row.sha256 || !result.text?.trim()) throw new Error("extraction");
    if (current(epoch)) setJudgment({ path: row.relative_path, sha256: row.sha256, filename: row.name, excerpt: result.text.slice(0,1600), sent:false });
  }
  async function requestJudgment(epoch: number) {
    if (!judgment || judgment.sent || !modelReady || !canWrite) return;
    const selected = judgment;
    // Revalidate the selected local bytes before the explicit paid request.
    if (desktop && identity && scan) {
      const row = rows.find(value => value.relative_path === selected.path && value.sha256 === selected.sha256);
      if (!row) throw new Error("stale");
      await nativeFile(identity, scan.binding_id, row);
    }
    if (!current(epoch)) return;
    setJudgment(value => value && { ...value, sent:true });
    const result = await apiPost<{ category: WorkFileCategory; rationale: string }>(apiBase, "/work-folder/classify", {
      filename: selected.filename, excerpt: selected.excerpt, language: attach ? projectLanguage : language
    });
    if (!current(epoch)) return;
    if (!["manuscript","setting","old_draft","uncertain"].includes(result.category)) throw new Error("invalid classification");
    editRow(selected.path,{ category:result.category, included:false, reason:"model" });
    setJudgment(value => value?.sha256 === selected.sha256 ? { ...value, rationale:result.rationale } : value);
  }
  async function confirm(epoch: number) {
    if (!scan || rows.some(row => row.included && row.category === "uncertain")) return;
    let target = projectId, nativeIdentity = identity;
    if (!target || !attach) {
      if (!canCreate) throw new Error("permission");
      target = createdProject.current ?? await onCreate(title.trim() || scan.folder_name, language);
      createdProject.current = target;
    }
    if (!current(epoch)) return;
    if (desktop && identity?.project_id === "__onboarding__") {
      nativeIdentity = { ...identity, project_id: target };
      await invoke("work_folder_rebind", { identity, targetIdentity: nativeIdentity, expectedBindingId: scan.binding_id });
    }
    const route = `/projects/${encodeURIComponent(target)}/work-folder/${scan.binding_id}`;
    let saved = desktop ? await apiGet<Manifest>(apiBase, route) : manifest;
    let imported = 0, failed = 0;
    let sourceId: string | undefined;
    for (const row of rows) {
      if (!current(epoch)) return;
      if (!row.supported) continue;
      if (!folderDecisionPending(row, saved)) {
        // Recover a native acknowledgement that failed after the durable decision saved.
        if (desktop) {
          try { await invoke("work_folder_acknowledge", { identity: nativeIdentity, bindingId: scan.binding_id, files: [{ relative_path: row.relative_path, sha256: row.sha256 }] }); }
          catch { failed++; if (current(epoch)) editRow(row.relative_path, { error: t.fileError }); }
        }
        continue;
      }
      try {
        if (row.included) {
          const file = desktop && nativeIdentity ? await nativeFile(nativeIdentity, scan.binding_id, row) : browserFiles.current.get(row.relative_path);
          if (!file) throw new Error("missing");
          const request = await prepareImport(file);
          if (request.checksum_sha256 !== row.sha256 || request.extraction_status !== "ready") throw new Error("extraction");
          request.relative_path = `work-folder/${scan.binding_id}/${row.relative_path}`;
          const result = await apiPost<SourceDocumentImportResult>(apiBase, `/projects/${encodeURIComponent(target)}/sources`, request);
          if (result.document.extraction_status !== "ready") throw new Error("extraction");
          if (!sourceId || (preferredManuscript?.path === row.relative_path && preferredManuscript.sha256 === row.sha256)) sourceId = result.document.id;
          imported++;
        }
        const decision = { relative_path: row.relative_path, sha256: row.sha256, category: row.category, included: row.included };
        saved = desktop ? await apiPut<Manifest>(apiBase, route, { expected_version: saved.version, entries: [decision] })
          : { version: saved.version + 1, entries: [...saved.entries.filter(entry => entry.relative_path !== row.relative_path), decision] };
        if (current(epoch)) { setManifest(saved); editRow(row.relative_path, {}); }
        if (desktop) await invoke("work_folder_acknowledge", { identity: nativeIdentity, bindingId: scan.binding_id, files: [{ relative_path: row.relative_path, sha256: row.sha256 }] });
      } catch {
        failed++; if (current(epoch)) editRow(row.relative_path, { error: t.fileError });
      }
    }
    if (!current(epoch)) return;
    setStatus(failed ? t.partial(imported, failed) : t.done(imported));
    if (failed) setError(t.retry);
    if (!failed || target === projectId) {
      const preferred = preferredManuscript && rows.find(row => row.included && row.supported && row.relative_path === preferredManuscript.path && row.sha256 === preferredManuscript.sha256);
      const first = preferred || rows.find(row => row.included && row.supported);
      if (preferred && !sourceId) {
        const listed = await apiGet<{ sources: SourceDocumentSummary[] }>(apiBase, `/projects/${encodeURIComponent(target)}/sources`);
        if (!current(epoch)) return;
        sourceId = exactFolderSource(listed.sources, `work-folder/${scan.binding_id}/${preferred.relative_path}`, preferred.sha256);
      }
      await onImported(target, { imported, failed, sourceId,
        selectedFile: first && { path: `work-folder/${scan.binding_id}/${first.relative_path}`, sha256: first.sha256 } });
    }
  }
  return <section className="work-folder-panel" aria-label={t.title}>
    <header><h2>{t.reviewPane}</h2><button type="button" onClick={onClose} aria-expanded="true" aria-controls="work-folder-review">{t.closeReview}</button></header>
    <div className="work-folder-body">
    <p>{t.boundary}</p>
    {error && <p role="alert">{error}</p>}
    {status && <p role="status">{status}</p>}
    <div className="work-folder-actions">
      {desktop ? <>
        <button type="button" disabled={busy || !identity || !canWrite} onClick={() => void run(choose)}>{t.choose}</button>
        <button type="button" disabled={busy || !canWrite} onClick={() => void run(identity ? refresh : initialize)}>{t.refresh}</button>
      </> : <label>{t.choose}<input type="file" multiple {...({ webkitdirectory: "" } as {})} disabled={busy || !canWrite} onChange={event => {
        const files = Array.from(event.target.files ?? []); event.target.value = "";
        void run(epoch => browserChoose(files, epoch));
      }} /></label>}
    </div>
    {!desktop && <p>{t.browser}</p>}
    {scan && <>
      <p className="work-folder-path">{scan.folder_path || scan.folder_name}</p>
      <p>{t.scope(projectTitle)} · {t.skipped(scan.skipped)}{scan.limited && ` · ${t.limited}`}</p>
      {scan.missing.length > 0 && <div role="status"><strong>{t.missing}</strong><ul>{scan.missing.map(path => <li key={path}>{path}</li>)}</ul><p>{t.keepMissing}</p></div>}
      <fieldset disabled={busy || !canWrite}>
        <legend>{t.destination}</legend>
        {returning ? <p>{t.attach(projectTitle || projectId)}</p> : <>
          {projectId && <label><input type="checkbox" checked={attach} disabled={!canCreate} onChange={event => setAttach(event.target.checked)} />{t.attach(projectTitle || projectId)}</label>}
          {!canCreate && <p>{t.createPermission}</p>}
          {(!projectId || !attach) && <>
            <p>{t.newProject}</p>
            <label>{t.projectName}<input value={title} onChange={event => setTitle(event.target.value)} /></label>
            <label>{t.language}<select value={language} onChange={event => setLanguage(event.target.value)}><option value="zh-CN">简体中文</option><option value="en-US">English</option></select></label>
          </>}
        </>}
      </fieldset>
      {rows.some(assembledManuscriptCandidate) && <p className="work-folder-assembled-hint">{t.assembledHint}</p>}
      <div className="work-folder-table"><table>
        <thead><tr><th>{t.include}</th><th>{t.file}</th><th>{t.category}</th><th>{t.change}</th></tr></thead>
        <tbody>{rows.map(row => <tr key={row.relative_path}>
          <td><input type="checkbox" aria-label={`${t.include} ${row.relative_path}`} checked={row.included} disabled={busy || !row.supported || !canWrite} onChange={event => editRow(row.relative_path, { included: event.target.checked })} /></td>
          <td>{row.relative_path}<small>{row.supported ? t.reasons[row.reason as keyof typeof t.reasons] : t.unsupported}</small>{row.error && <small role="alert">{row.error}</small>}
            {assembledManuscriptCandidate(row) && <button className="work-folder-assembled" type="button" disabled={busy || !canWrite} onClick={() => selectAssembled(row)}>{t.onlyAssembled}</button>}
            {row.supported && row.category === "uncertain" && <button type="button" disabled={busy || !canWrite} onClick={() => void run(epoch => previewJudgment(row,epoch))}>{t.judgePreview}</button>}
          </td>
          <td><select aria-label={`${t.category} ${row.relative_path}`} value={row.category} disabled={busy || !canWrite} onChange={event => editRow(row.relative_path, { category: event.target.value as WorkFileCategory })}>{Object.entries(t.categories).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></td>
          <td>{folderDecisionPending(row, manifest) ? t.changes[row.change] : t.reviewed}</td>
        </tr>)}</tbody>
      </table></div>
      {judgment && <section className="work-folder-judgment" aria-label={t.judgePreview}>
        <h3>{t.judgePreview} · {judgment.filename}</h3>
        <p>{t.judgeDisclosure} · {modelLabel || t.noModel}</p>
        <pre>{judgment.excerpt}</pre>
        {judgment.rationale && <p role="status">{t.judgeResult} {judgment.rationale}</p>}
        <button type="button" disabled={busy || !canWrite || !modelReady || judgment.sent} onClick={() => void run(requestJudgment)}>{t.judgeSend}</button>
        <button type="button" disabled={busy} onClick={() => setJudgment(null)}>{t.close}</button>
        {judgment.sent && !judgment.rationale && <p>{t.judgeNoRetry}</p>}
      </section>}
      <p>{t.uncertain}</p>
    </>}
    </div>
    {scan && <footer className="work-folder-footer">
      <button type="button" className="primary" disabled={busy || !canWrite || (!canCreate && !attach) || !rows.length || (!attach && !title.trim()) || rows.some(row => row.included && row.category === "uncertain")} onClick={() => void run(confirm)}>{busy ? t.working : t.confirm}</button>
    </footer>}
  </section>;
}
