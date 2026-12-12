import { apiGet, apiPost, apiPut, apiPatch, ApiRequestError, type ModelExecution, type ProposalArtifact, type ProjectOutline } from "./api";
export type ReferenceHosts = {
  codex_trial: boolean;
  model: string | null;
  global_instructions: boolean;
};
export type ReferenceTrialExecution = {
  host: "codex_app_server_trial";
  model: string;
};
export type ReferenceExecution = ModelExecution | ReferenceTrialExecution;
export type ReferenceReceipt = {
  stage: string;
  model: string;
  status: string;
};
export type ReferenceRunStatus = {
  state: "new" | "reserved" | "running" | "completed" | "failed" | "unknown";
  run_id: string | null;
  proposal_id: string | null;
  planned_calls: number;
  completed_stages: string[];
  active_stage: string | null;
  remaining_calls: number;
  partial_characters: number;
};
export type ReferenceHistoryItem = {
  fingerprint: string;
  state: ReferenceRunStatus["state"];
  started_at: string | null;
  names: string[];
  rhythm: PassageRhythm | null;
  receipts: ReferenceReceipt[];
};
export type ReferenceResumeAuthorization = {
  resume_run_id: string;
  authorize_retry: true;
};
export type ReferenceWritingInput = {
  instruction: string;
  style_scene_ids: string[];
  character_ids: string[];
  expected_current_draft_id: string | null;
  source_document_id?: string;
  mode: "create" | "rewrite";
  separate_actors: boolean;
  host?: "codex_trial";
};
export type RelationshipLead = {
  title: string;
  quote: string;
  scene_id: string;
  purpose: "relationship";
  confidence: "possible";
  source_term: string;
  target: { start: number; end: number; term: string; quote: string };
  reason: string;
};
export type PassageRhythm = {
  paragraphs: number;
  median_paragraph_characters: number;
  single_quoted_line_pct: number;
  quotes_with_other_text_pct: number;
  at_most_fifteen_characters_pct: number;
};
export type PerformanceOption = {
  intention: string;
  withheld: string;
  response: string;
  gesture: string;
  line: string;
};
export type RelationshipReview = {
  proposal_id: string;
  version: number;
  text_sha256: string;
  reference_revision: string;
  relationships: RelationshipLead[];
  rhythm: PassageRhythm | null;
  performances: PerformanceOption[];
  fingerprint: string;
  canon: false;
};
export type ReferenceWritingPreview = {
  fingerprint: string;
  target: {
    kind: "empty" | "draft" | "source_document";
    text: string;
    title: string;
  };
  previous_excerpt: string;
  style_rhythm?: PassageRhythm | null;
  rhythm_sources?: { scene_id: string; draft_id: string; version: number; text_sha256: string }[];
  style_examples: Array<{
    scene_id: string;
    title: string;
    quote: string;
  }>;
  actors: Array<{
    character_id: string;
    name: string;
    examples: Array<{
      title: string;
      quote: string;
      kind: string;
      scene_id: string;
    }>;
    reason: string;
  }>;
  references: Array<RelationshipLead | {
    title: string;
    quote: string;
    scene_id: string;
    purpose?: "interaction";
  }>;
  calls: number;
  model_execution: {
    main: ReferenceExecution;
    writer: ReferenceExecution;
  };
  warnings: string[];
  messages: {
    main: unknown[];
    actors: unknown[];
    writer: unknown[];
  };
};
export const referenceWritingPath = (project: string, scene: string) => `/projects/${encodeURIComponent(project)}/scenes/${encodeURIComponent(scene)}/reference-writing`;
export const previewReferenceWriting = (base: string, project: string, scene: string, input: ReferenceWritingInput) => apiPost<ReferenceWritingPreview>(base, `${referenceWritingPath(project, scene)}/preview`, input);
export const generateReferenceWriting = (base: string, project: string, scene: string, input: ReferenceWritingInput, fingerprint: string, resume?: ReferenceResumeAuthorization) => apiPost<{
  proposal: ProposalArtifact;
  calls: number;
  receipts?: ReferenceReceipt[];
}>(base, `${referenceWritingPath(project, scene)}/generate`, { ...input, expected_fingerprint: fingerprint, confirm: true, ...resume });
export const loadReferenceRunStatus = (base: string, project: string, scene: string, fingerprint: string) => apiGet<ReferenceRunStatus>(base, `${referenceWritingPath(project, scene)}/status?${new URLSearchParams({ fingerprint })}`);
export const recentReferenceRuns = (base: string, project: string, scene: string) =>
  apiGet<{ runs: ReferenceHistoryItem[] }>(base, `${referenceWritingPath(project, scene)}/recent`);
export const reviewReferenceProposal = (base: string, project: string, scene: string, proposal: string, version: number) => apiGet<RelationshipReview>(base, `${referenceWritingPath(project, scene)}/review?${new URLSearchParams({ proposal_id: proposal, expected_version: String(version) })}`);
export function referenceRunAction(status: ReferenceRunStatus | null) {
  if (!status)
    return "loading" as const;
  if (status.state === "reserved" || status.state === "running")
    return "wait" as const;
  if (status.state === "completed")
    return "open" as const;
  if (status.state === "failed" || status.state === "unknown")
    return "resume" as const;
  return "generate" as const;
}
export function referenceResumeAuthorization(status: ReferenceRunStatus | null, consent: boolean): ReferenceResumeAuthorization | undefined {
  if (!consent || !status?.run_id || (status.state !== "failed" && status.state !== "unknown"))
    return undefined;
  return { resume_run_id: status.run_id, authorize_retry: true };
}
export const loadReferenceHosts = (base: string) => apiGet<ReferenceHosts>(base, "/reference-writing/hosts");
export function referenceTrialSelected(optIn: boolean, hosts: ReferenceHosts | null) {
  return optIn && hosts?.codex_trial === true;
}
export function referenceFailureMessage(error: unknown, en: boolean) {
  if (error instanceof ApiRequestError) {
    if (error.status === 409)
      return en ? "Inputs, model or availability changed. Review and preview again before submitting." : "输入、模型或可用状态已变化，请检查后重新预览再提交。";
    if (error.status === 403)
      return en ? "Writing permission is required. Local sign-in does not grant StoryGraph permission." : "需要 StoryGraph 写作权限；本机登录不会授予此权限。";
    if (error.status === 422)
      return en ? "Some selected inputs are invalid. Check the target, references and instruction." : "部分输入无效，请检查目标、参照范围与写作要求。";
    if (error.status >= 500)
      return en ? "The model host did not complete the request. A call may have started; do not blindly retry." : "模型宿主未完成请求，调用可能已经开始；请勿直接重复提交。";
  }
  return en ? "Request failed. Check the local backend and review the request before retrying." : "请求失败，请检查本地后端并核对本轮请求后再重试。";
}
export type ReferenceStatus = {
  state: "ready" | "stale" | "indexing" | "error" | "pending";
  indexed_scenes: number;
  total_scenes: number;
  revision: string;
  canon: false;
};
export type ReferenceCharacter = {
  id: string;
  name: string;
  aliases: string[];
  origin: "graph" | "manuscript" | "author";
  usage_count: number;
  version: number;
  trusted_candidate?: boolean;
};
export type ReferenceUsage = {
  id: string;
  character_id: string | null;
  name: string;
  addressee_id: string | null;
  kind: string;
  start: number;
  end: number;
  quote: string;
  context_quote?: string;
  context_start?: number;
  context_end?: number;
  confidence: "explicit" | "inferred" | "ambiguous";
  candidate_ids: string[];
  signals: string[];
  scene_id: string;
  scene_title: string;
  chapter_id: string;
  chapter_title: string;
  draft_id: string;
  version: number;
  text_sha256: string;
  correction_version: number;
  canon: false;
};
export type ReferencePage = {
  usages: ReferenceUsage[];
  total_matches: number;
  more: boolean;
  next_offset: number | null;
  status: ReferenceStatus;
};
export const referencePath = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/references`;
export function loadReferenceCharacters(base: string, project: string, beforeScene = "") {
  return apiGet<{
    characters: ReferenceCharacter[];
    status: ReferenceStatus;
  }>(base, `${referencePath(project)}/characters${beforeScene ? `?${new URLSearchParams({ before_scene_id: beforeScene })}` : ""}`);
}
export function loadReferenceUsages(base: string, project: string, options: {
  before_scene_id?: string;
  character_id?: string;
  kind?: string;
  query?: string;
  offset?: number;
}) {
  const params = new URLSearchParams();
  Object.entries(options).forEach(([k, v]) => {
    if (v !== undefined && v !== "")
      params.set(k, String(v));
  });
  return apiGet<ReferencePage>(base, `${referencePath(project)}/usages?${params}`);
}
export function refreshReferences(base: string, project: string) {
  return apiPost<ReferenceStatus>(base, `${referencePath(project)}/refresh`, {});
}
export function saveReferenceAliases(base: string, project: string, c: ReferenceCharacter, aliases: string[]) {
  return apiPut(base, `${referencePath(project)}/aliases`, { expected_version: c.version, name: c.name, character_id: c.id, aliases });
}
export function correctReferenceUsage(base: string, project: string, u: ReferenceUsage, character_id: string | null, addressee_id: string | null) {
  return apiPatch(base, `${referencePath(project)}/usages/${encodeURIComponent(u.id)}`, { expected_version: u.correction_version, character_id, addressee_id });
}
export function referenceAtCaret(text: string, caret: number, characters: ReferenceCharacter[]): ReferenceCharacter | undefined {
  const hits = characters.flatMap(c => [c.name, ...c.aliases].filter(Boolean).map(name => ({ c, name }))).filter(({ name }) => {
    const start = text.indexOf(name, Math.max(0, caret - name.length));
    if (start < 0 || start > caret) return false;
    const after = text.slice(start + name.length);
    if (/^(?:(?:女王|国王|公主)?号|舰|船|公司|系统)/.test(after)) return false;
    return !/^[A-Za-z]/.test(name) || (!/[A-Za-z]/.test(text[start - 1] ?? "") && !/^[A-Za-z]/.test(after));
  }).sort((a, b) => b.name.length - a.name.length);
  if (!hits.length || hits.some(h => h.name.length === hits[0].name.length && h.c.id !== hits[0].c.id))
    return undefined;
  return hits[0].c;
}
export function groupReferenceUsages(usages: ReferenceUsage[]) {
  const groups = new Map<string, {
    chapter: string;
    uncertain: boolean;
    kind: string;
    usages: ReferenceUsage[];
  }>();
  for (const u of usages) {
    const uncertain = u.confidence !== "explicit" || u.candidate_ids.length > 1 || !u.character_id;
    const key = JSON.stringify([u.chapter_id, uncertain, u.kind]);
    const g = groups.get(key) ?? { chapter: u.chapter_title || u.chapter_id, uncertain, kind: u.kind, usages: [] };
    g.usages.push(u);
    groups.set(key, g);
  }
  return [...groups.values()];
}
export function visibleReferenceCharacters(characters: ReferenceCharacter[], query = "", includeQuestionable = false, selected: string[] = [], limit = 80) {
  const needle = query.trim().toLocaleLowerCase();
  const matches = characters.filter(c => selected.includes(c.id) || ((includeQuestionable || c.trusted_candidate !== false) && (!needle || [c.name, ...c.aliases].some(name => name.toLocaleLowerCase().includes(needle)))));
  const pinned = matches.filter(c => selected.includes(c.id));
  return { characters: [...pinned, ...matches.filter(c => !selected.includes(c.id)).slice(0, Math.max(0, limit - pinned.length))], total: matches.length };
}
export function updateStyleChapterRange(project: ProjectOutline | undefined, targetSceneId: string, selected: string[], start: number, end: number, operation: "add" | "remove") {
  if (!project || !Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end < start || end > project.chapters.length)
    return { ids: selected, error: "invalid" as const };
  const ordered = project.chapters.flatMap(c => c.scenes.map(s => s.id));
  const target = ordered.indexOf(targetSceneId);
  const earlier = new Set(target < 0 ? [] : ordered.slice(0, target));
  const range = project.chapters.slice(start - 1, end).flatMap(c => c.scenes.map(s => s.id)).filter(id => earlier.has(id));
  const rangeSet = new Set(range);
  const next = operation === "add" ? [...new Set([...selected, ...range])] : selected.filter(id => !rangeSet.has(id));
  if (next.length > 40)
    return { ids: selected, error: "limit" as const };
  return { ids: next, error: null };
}
export function referenceGenerationTask(mode: "create" | "rewrite") {
  return mode === "rewrite" ? "revision" : "writing";
}
export function referenceWritingAvailability(input: {
  canGenerate: boolean;
  dirty: boolean;
  protectedScope: boolean;
  sceneId: string;
  indexReady: boolean;
  mode: "create" | "rewrite";
  hasPov: boolean;
  hasLocation: boolean;
  discussionReady: boolean;
  writingReady: boolean;
  revisionReady: boolean;
}) {
  const missingCreationContext = input.mode === "create" && (!input.hasPov || !input.hasLocation);
  const previewBlocked = !input.canGenerate || input.dirty || input.protectedScope || !input.sceneId || !input.indexReady || missingCreationContext;
  const writerReady = input.mode === "rewrite" ? input.revisionReady : input.writingReady;
  return { missingCreationContext, previewBlocked, generationBlocked: previewBlocked || !input.discussionReady || !writerReady, writerReady };
}
