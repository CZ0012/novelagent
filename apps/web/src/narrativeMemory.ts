import { apiDelete,apiGet,apiPost,apiPut } from "./api";
export type MemoryPin={
  scene_id: string;
  draft_id: string;
  version: number;
  text_sha256: string;
};
export type SourceMemoryPin={
  kind: "source_document";
  source_document_id: string;
  updated_at: string;
  checksum_sha256: string;
  text_sha256: string;
};
export type NarrativeHook={
  id: string;
  version: number;
  project_id: string;
  title: string;
  description: string;
  scene_id: string|null;
  entity_ids: string[];
  trigger_terms: string[];
  status: "open"|"paid_off"|"abandoned";
  evidence_refs: MemoryPin[];
  source_stale?: boolean;
  kind: "author_hook";
  canon: false;
};
export type SharedGrant={
  id: string;
  source_project_id: string;
  target_project_id: string;
  scene_ids: string[];
  pins: MemoryPin[];
  source_document_ids?: string[];
  source_pins?: SourceMemoryPin[];
  stale?: boolean;
  rationale: string;
  revoked: boolean;
};
export type NarrativeEvidence={
  id: string;
  title: string;
  project_id: string;
  quote: string;
  score: number;
  reasons: string[];
  kind: "draft_evidence"|"shared_reference"|"source_document";
  source_document_id?: string;
  source_stale?: boolean;
  source_pin: MemoryPin|SourceMemoryPin;
  start: number;
  end: number;
  grant_id?: string;
};
export type RecallResult={
  other_evidence?: NarrativeEvidence[];
  checked_draft?: MemoryPin | null;
  omitted_hook_count?: number;
  project_id: string;
  scene_id: string;
  evidence: NarrativeEvidence[];
  hooks: NarrativeHook[];
  mandatory_actions: unknown[];
  graph_pins: unknown[];
  warnings: string[];
};
export type MemoryOverview={
  hooks: NarrativeHook[];
  grants: SharedGrant[];
  incoming_grants: SharedGrant[];
};
export type MemoryImpact={
  structured: Array<{
    scene_id: string;
    path: Array<{
      relationship_id: string;
      type: string;
      source_id: string;
      target_id: string;
    }>;
    depth: number;
    reason: string;
  }>;
  inferred: Array<{
    quote?: string;
    matched_terms?: string[];
    start?: number;
    end?: number;
    source_pin?: MemoryPin;
    scene_id?: string;
    reason?: string;
    title?: string;
  }>;
  warnings: string[];
};
export const memoryPath=(project: string) => `/projects/${encodeURIComponent(project)}/narrative-memory`;
export const loadNarrativeMemory=(api: string,project: string) => apiGet<MemoryOverview>(api,memoryPath(project));
export const recallNarrativeMemory=(api: string,project: string,input: {
  saved_draft?: MemoryPin;
  scene_id: string;
  query: string;
  shared_grant_ids: string[];
  source_document_ids?: string[];
}) => apiPost<RecallResult>(api,memoryPath(project)+"/recall",{ ...input,limit: 12,other_limit:3 });
export const inspectMemoryImpact=(api: string,project: string,scene_id: string) => apiPost<MemoryImpact>(api,memoryPath(project)+"/impact",{ scene_id,max_hops: 4 });
export const createNarrativeHook=(api: string,project: string,input: Pick<NarrativeHook,"title"|"description"|"scene_id"|"entity_ids"|"trigger_terms"|"status"|"evidence_refs">) => apiPost<NarrativeHook>(api,memoryPath(project)+"/hooks",input);
export const updateNarrativeHook=(api: string,project: string,entry: NarrativeHook,status: NarrativeHook["status"]) => apiPut<NarrativeHook>(api,memoryPath(project)+"/hooks/"+encodeURIComponent(entry.id),{ expected_version: entry.version,hook: { title: entry.title,description: entry.description,scene_id: entry.scene_id,entity_ids: entry.entity_ids,trigger_terms: entry.trigger_terms,evidence_refs: entry.evidence_refs,status } });
export const createSharedGrant=(api: string,project: string,input: {
  target_project_id: string;
  scene_ids: string[];
  source_document_ids?: string[];
  rationale: string;
  confirm: true;
}) => apiPost<SharedGrant>(api,memoryPath(project)+"/grants",input);
export async function withdrawMemoryRecord(api: string,project: string,kind: "hooks"|"grants",id: string) {
  return apiDelete(api,memoryPath(project)+`/${kind}/${encodeURIComponent(id)}`);
}
export function splitMemoryIds(value: string) {
  return [...new Set(value.split(/[,，\n]/).map(s => s.trim()).filter(Boolean))];
}
export function isDraftMemoryPin(pin: MemoryPin|SourceMemoryPin): pin is MemoryPin {
  return "draft_id" in pin;
}
export function localHookPins(evidence: NarrativeEvidence[],projectId: string): MemoryPin[] {
  const pins=evidence.filter(e => e.project_id===projectId&&!e.grant_id&&e.kind==="draft_evidence"&&isDraftMemoryPin(e.source_pin)&&!e.source_stale).map(e => e.source_pin as MemoryPin);
  return [...new Map(pins.map(p => [p.draft_id+":"+p.version,p])).values()];
}
export function boundRecallInput(text: string) {
  const characters=Array.from(text);
  return { text: characters.slice(0,4000).join(""),truncated: characters.length>4000 };
}
