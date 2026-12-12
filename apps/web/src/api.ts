export type ContextGap = {
  kind: string;
  ref: string;
  severity: "low" | "medium" | "high" | "critical";
  message: string;
  source?: string | null;
};

export type TemporalStateField = "life_status" | "physical_state" | "location_id" | "owner_id";
export type TemporalStateValue = { field: TemporalStateField; status: "resolved" | "unknown" | "ambiguous"; value: string | null; assertion_refs: string[]; reason?: string | null };
export type TemporalStateProjection = { contract_version: "temporal_state_v1"; project_id: string; subject_id: string; scene_id: string; at_scene_start: boolean; states: TemporalStateValue[]; complete: boolean };
export type TemporalStatePatch = { contract_version: "temporal_state_v1"; field: TemporalStateField; value: string | null; valid_from_scene: string; expected_slot_fingerprint: string; source_text_sha256: string; action?: "assert" | "correct"; supersedes_assertion_id?: string | null };

export type ApprovedScenePlan = {
  semantics: "approved_plan_not_realized_facts"; planned_summary?: string | null; planned_outcome: string | null; emotional_turn: string | null; target_length: number | null;
  causal_preconditions: Array<{ scene_id: string; relation_id: string; planned_summary: string | null; planned_outcome: string | null }>;
  foreshadowing_actions: Array<{ id: string; relation_id: string; action: "seed" | "payoff"; clue_text: string | null; planned_payoff: string | null; seed_scene_ids: string[]; do_not_reveal_payoff: boolean }>;
};
export type ContextPack = {
  writer_visibility_required?: boolean;
  contract_version: "context_pack_v1";
  project_id: string;
  output_language: OutputLanguage;
  scene_id: string;
  chapter_id: string;
  pov_character_id: string;
  location_id: string;
  timeline_position: string;
  scene_goal: string;
  scene_plan?: ApprovedScenePlan | null;
  canon_entities?: Array<{ id: string; type: string; properties: Record<string, unknown> }>;
  conflict: string;
  required_characters: string[];
  active_relationships: string[];
  knowledge_boundaries: Array<{
    character_id: string;
    knows: string[];
    does_not_know: string[];
    falsely_believes: string[];
    suspects: string[];
    hides: string[];
    source_refs: string[];
  }>;
  must_include: string[];
  must_not_violate: string[];
  unresolved_foreshadowing: string[];
  relevant_world_rules: string[];
  previous_scene_summary?: string | null;
  style_constraints: Record<string, unknown>;
  retrieved_style_samples: string[];
  temporal_states?: TemporalStateProjection[];
  missing_context: ContextGap[];
  provenance: {
    graph_query_ids: string[];
    draft_refs: string[];
    style_sample_refs: string[];
    author_instruction_refs: string[];
    built_at: string;
  };
  budget: {
    target_tokens: number;
    estimated_tokens: number;
    priority_order: string[];
    dropped_items: string[];
  };
};

export type Draft = {
  id: string;
  project_id: string;
  scene_id: string;
  version: number;
  content_language?: OutputLanguage | null;
  language_inferred?: boolean;
  text: string;
  summary?: string | null;
  discarded: boolean;
  provenance?: Record<string, unknown> & { model_execution?: ModelExecution | null };
  created_at: string;
  updated_at: string;
};

export type SourceMediaType =
  | "text/plain"
  | "text/markdown"
  | "application/rtf"
  | "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

export type SourceExtractionStatus = "ready" | "failed" | "archived";
export type OutputLanguage = "zh-CN" | "en-US";
export type SourceLanguage = string;
export type CrossLanguagePolicy = "project_only" | "explicit_reference";

export type SourceImportProvenance = {
  imported_by: string;
  imported_via: "local_file";
  source_last_modified_ms?: number | null;
  note?: string | null;
};

export type SourceDocumentSummary = {
  contract_version: "source_document_v1";
  id: string;
  project_id: string;
  title: string;
  relative_path: string;
  media_type: SourceMediaType;
  language: SourceLanguage;
  byte_size: number;
  checksum_sha256: string;
  extraction_status: SourceExtractionStatus;
  character_count: number;
  warnings: string[];
  error?: string | null;
  provenance: SourceImportProvenance;
  created_at: string;
  updated_at: string;
};

export type SourceDocument = SourceDocumentSummary & {
  extracted_text?: string | null;
};

export type SourceDocumentImportRequest = {
  title: string;
  relative_path: string;
  media_type: SourceMediaType;
  language: SourceLanguage;
  byte_size: number;
  checksum_sha256: string;
  extraction_status: "ready" | "failed";
  extracted_text?: string | null;
  warnings: string[];
  error?: string | null;
  provenance: SourceImportProvenance;
};

export type SourceDocumentImportResult = {
  document: SourceDocumentSummary;
  created: boolean;
  updated: boolean;
};

export type SourceDocumentUpdateRequest = {
  language: SourceLanguage;
  expected_updated_at: string;
};

export type ProposalArtifactType =
  | "scene_draft"
  | "fact_draft"
  | "scene_rebuild"
  | "canon_patch"
  | "outline_draft"
  | "project_structure_draft";

export type ProposalStatus =
  | "drafting"
  | "agent_revised"
  | "author_revised"
  | "ready_for_review"
  | "accepted"
  | "rejected";

export type ProposalRef = {
  kind: string;
  ref: string;
  note?: string | null;
  quote?: string | null;
  source_span?: Record<string, unknown> | null;
};

export type ProposalReviewDecision = {
  status: "none" | "accepted" | "rejected";
  reviewer?: string | null;
  reviewed_at?: string | null;
  note?: string | null;
};

export type ProposalArtifact = {
  contract_version: "proposal_artifact_v1";
  id: string;
  project_id: string;
  artifact_type: ProposalArtifactType;
  status: ProposalStatus;
  content_language?: OutputLanguage | null;
  language_inferred?: boolean;
  title: string;
  body: string;
  body_format: "plain_text" | "markdown" | "structured_json";
  target_refs: ProposalRef[];
  source_refs: ProposalRef[];
  provenance: {
    created_by: string;
    created_via: "manual" | "llm" | "import" | "workflow" | "api";
    workflow_run_id?: string | null;
    model_ref?: string | null;
    model_execution?: ModelExecution | null;
    note?: string | null;
  };
  version: number;
  derived_refs: ProposalRef[];
  review_decision: ProposalReviewDecision;
  created_at: string;
  updated_at: string;
};

export type ProposalDraftPromotionResult = {
  proposal: ProposalArtifact;
  draft: Draft;
};

export type DocumentFactExtractionResult = {
  proposal: ProposalArtifact;
  source_draft: Draft;
  candidate_previews: CandidateFact[];
  truncated: boolean;
};

export type ProjectStructureDraftResult = {
  proposal: ProposalArtifact;
  outline: {
    schema: "project_structure_draft_v1";
    project_id: string;
    source_title: string;
    summary: string;
    chapters: Array<{
      title: string;
      chapter_index: number;
      summary: string;
      purpose: string;
      scenes: Array<{
        title: string;
        scene_index: number;
        summary: string;
        goal: string;
        conflict: string;
        timeline_position?: string | null;
        pov_label?: string | null;
        location_label?: string | null;
      }>;
    }>;
    truncated?: boolean;
  };
  truncated: boolean;
};

export type ProjectStructureApplyResult = {
  proposal: ProposalArtifact;
  chapters: GraphNodePayload[];
  scenes: GraphNodePayload[];
  already_applied: boolean;
};

export type AgentDiscussionMode = "discuss" | "revise_selection" | "revise_scene" | "continue_scene" | "create_scene";

export type AgentDiscussionSource = {
  kind: string;
  ref: string;
  title: string;
  text: string;
  language: SourceLanguage;
  note?: string | null;
};

export type ProseInputGrants = { instruction: boolean; instruction_sha256: string; target: "none" | "draft" | "selection"; draft_id?: string; version?: number; text_sha256?: string; start?: number; end?: number; expected_text?: string; offset_unit?: "utf16" };

export type WriterChoice = { profile_id: string; profile_name: string; model: string; auth_mode: "api_key" | "chatgpt_plan"; fingerprint: string; reason?: string; ready?: boolean };
export type AgentDiscussionRequest = {
  previous_scene_pin?: { scene_id: string; draft_id: string; version: number; text_sha256: string };
  writer_choice?: Pick<WriterChoice, "profile_id" | "fingerprint">;
  prose_input_grants?: ProseInputGrants;
  mode: AgentDiscussionMode;
  instruction: string;
  selected_text?: string | null;
  selected_start?: number | null;
  selected_end?: number | null;
  base_text?: string | null;
  include_context_pack: boolean;
  include_latest_draft: boolean;
  included_draft_id: string | null;
  local_sources: AgentDiscussionSource[];
  source_document_ids: string[];
  allow_web_search: boolean;
  web_search_query?: string | null;
  cross_language_policy: CrossLanguagePolicy;
};

export type AgentDiscussionResult = {
  agent_preset_role?: "configured_only" | "transmitted" | "none";
  agent_preset_transmitted?: boolean;
  model_execution?: ModelExecution;
  proposal: ProposalArtifact;
  reply: string;
  web_results: Array<{
    title: string;
    url: string;
    snippet: string;
  }>;
  truncated_sources: string[];
  replacement_applied: boolean;
};

export type ProposalCandidatePromotionResult = {
  proposal: ProposalArtifact;
  source_draft: Draft;
  candidates: CandidateFact[];
};

export type GraphNodePayload = {
  id: string;
  type: string;
  status: string;
  properties: Record<string, unknown>;
};

export type SceneOutline = {
  id: string;
  title: string;
  scene_index?: number | null;
  status?: string | null;
  pov_character_id?: string | null;
  location_id?: string | null;
  timeline_position?: string | null;
  goal?: string | null;
  conflict?: string | null;
  outcome?: string | null;
  emotional_turn?: string | null;
  previous_scene_id?: string | null;
  style_constraints?: Record<string, unknown> | null;
  properties: Record<string, unknown>;
};

export type ChapterOutline = {
  id: string;
  title: string;
  volume_index?: number | null;
  chapter_index?: number | null;
  status?: string | null;
  summary?: string | null;
  purpose?: string | null;
  properties: Record<string, unknown>;
  scenes: SceneOutline[];
};

export type ProjectOutline = {
  id: string;
  title: string;
  genre?: string | null;
  language?: string | null;
  language_inferred?: boolean;
  language_status?: "confirmed" | "inferred" | "needs_review";
  status: string;
  properties: Record<string, unknown>;
  chapters: ChapterOutline[];
};

export type ProjectGraphPreview = {
  project_id: string;
  nodes: Array<{
    id: string;
    type: string;
    label: string;
  }>;
  relationships: Array<{
    id: string;
    source_id: string;
    source_label: string;
    type: string;
    target_id: string;
    target_label: string;
  }>;
  timeline: Array<{
    id: string;
    label: string;
    state: string;
    chapter_id: string;
    scene_index?: number | null;
  }>;
  truncated: boolean;
};

export type WorkflowRun = {
  id: string;
  contract_version: "workflow_run_v1";
  workflow_name: string;
  project_id: string;
  output_language?: OutputLanguage | null;
  language_inferred?: boolean;
  scene_id?: string | null;
  status: string;
  current_step?: string | null;
  steps: WorkflowStep[];
  review_payload: {
    status: "none" | "pending";
    candidate_ids: string[];
    source_draft_id?: string | null;
    note?: string | null;
  };
  created_at: string;
  updated_at: string;
};

export type WorkflowStep = {
  name: string;
  status: string;
  started_at?: string | null;
  completed_at?: string | null;
  artifact_refs: Record<string, unknown>;
  message?: string | null;
};

export type ContinuityReport = {
  contract_version: "continuity_report_v1";
  output_language?: OutputLanguage | null;
  status: string;
  summary: string;
  issues: Array<{
    id: string;
    issue_type: string;
    severity: string;
    description: string;
    suggestion: string;
    blocking: boolean;
  }>;
  checked_dimensions: string[];
};

export type StyleSample = {
  id: string;
  project_id: string;
  language?: OutputLanguage | null;
  language_inferred?: boolean;
  text: string;
  summary?: string | null;
  created_at: string;
};

export type CandidateFact = {
  id: string;
  project_id: string;
  fact_type: string;
  subject_id: string;
  relation: string;
  object_id?: string | null;
  value?: string | null;
  source_scene_id: string;
  source_draft_id: string;
  source_span: {
    start_offset: number;
    end_offset: number;
    quote: string;
  };
  confidence: number;
  status: string;
  rationale: string;
  evidence: Array<{
    kind: string;
    ref: string;
    note?: string | null;
    quote?: string | null;
  }>;
  proposed_graph_patch: {
    operation: string;
    target: string;
    properties: Record<string, unknown>;
    source_ref: string;
  };
  review: {
    status: string;
    reviewer?: string | null;
    reviewed_at?: string | null;
    note?: string | null;
  };
  created_at: string;
};

export type SceneRunResult = {
  context_pack: ContextPack;
  draft: Draft | null;
  proposal?: ProposalArtifact | null;
  continuity_report: ContinuityReport | null;
  candidates: CandidateFact[];
  workflow_run: WorkflowRun;
};

export type AgentPermissionLevel = "read_only" | "read_generate" | "full";

export type ModelProtocol = "chat_completions" | "responses" | "anthropic_messages";
export type ReasoningEffort = "low" | "high" | "max";
export type TurnReasoningEffort = ReasoningEffort | "none" | "minimal" | "medium" | "xhigh" | "ultra";
export type ThinkingMode = "provider_default" | "enabled" | "disabled";
export type ModelTask = "planning" | "writing" | "revision" | "discussion" | "extraction" | "continuity";
export type ModelExecution = { task: ModelTask; profile_id: string; profile_name: string; protocol: ModelProtocol; model: string; auth_mode?: "api_key" | "chatgpt_plan"; thinking_mode?: ThinkingMode | null; reasoning_effort?: TurnReasoningEffort | null };
export type ConnectionProfile = { auth_mode?: "api_key" | "chatgpt_plan"; chatgpt_account_id?: string | null; account_ready?: boolean; id: string; name: string; protocol: ModelProtocol; base_url: string; model: string; json_mode: boolean; thinking_mode?: ThinkingMode; reasoning_effort?: ReasoningEffort | null; api_key_configured: boolean; api_key_preview?: string | null };
export type ConnectionProfileUpdate = Pick<ConnectionProfile, "auth_mode" | "chatgpt_account_id" | "id" | "name" | "protocol" | "base_url" | "model" | "json_mode" | "thinking_mode" | "reasoning_effort"> & { api_key?: string | null; clear_api_key?: boolean };
export type TaskAssignments = Partial<Record<ModelTask, string | null>>;

export type AgentSettings = {
  selected_preset_id: string;
  agent_presets: AgentPreset[];
  scene_writer: "rule_based" | "llm";
  llm_protocol?: ModelProtocol;
  llm_thinking_mode?: ThinkingMode;
  llm_reasoning_effort?: ReasoningEffort | null;
  connection_profiles?: ConnectionProfile[];
  task_assignments?: TaskAssignments;
  resolved_tasks?: Partial<Record<ModelTask, ModelExecution>>;
  provider_label: string;
  llm_base_url: string;
  llm_model: string;
  api_key_configured: boolean;
  api_key_preview?: string | null;
  llm_json_mode: boolean;
  permission_level: AgentPermissionLevel;
  permission_descriptions?: Record<AgentPermissionLevel, string>;
};

export type AgentSettingsUpdate = {
  selected_preset_id?: string;
  scene_writer: "rule_based" | "llm";
  llm_protocol?: ModelProtocol;
  llm_thinking_mode?: ThinkingMode;
  llm_reasoning_effort?: ReasoningEffort | null;
  connection_profiles?: ConnectionProfileUpdate[];
  task_assignments?: TaskAssignments;
  provider_label: string;
  llm_base_url: string;
  llm_model: string;
  llm_api_key?: string | null;
  clear_api_key?: boolean;
  llm_json_mode: boolean;
  permission_level: AgentPermissionLevel;
};

export type AgentPreset = {
  id: string;
  name: string;
  description: string;
  system_prompt: string;
  builtin: boolean;
};

export type AgentPresetInput = Pick<AgentPreset, "name" | "description" | "system_prompt">;

export type AgentModels = {
  model_execution?: ModelExecution;
  models: Array<{ id: string }>;
  current_model: string;
  current_model_available: boolean | null;
  status: "ok" | "unavailable";
  error: string | null;
};

export type DemoSeedResult = {
  project_id: string;
  scene_id: string;
  nodes_created: number;
  nodes_updated?: number;
  relationships_created: number;
  relationships_updated?: number;
  nodes_skipped: string[];
  relationships_skipped: string[];
};

export type DemoArchiveResult = {
  project_id: string;
  nodes_archived: number;
  relationships_archived: number;
};

export async function apiGet<T>(baseUrl: string, path: string): Promise<T> {
  const response = await fetch(`${baseUrl}${path}`);
  return parseResponse<T>(response);
}

export async function apiPost<T>(
  baseUrl: string,
  path: string,
  body?: unknown
): Promise<T> {
  const response = await fetch(`${baseUrl}${path}`, {
    method: "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  return parseResponse<T>(response);
}

export async function apiPut<T>(
  baseUrl: string,
  path: string,
  body?: unknown
): Promise<T> {
  const response = await fetch(`${baseUrl}${path}`, {
    method: "PUT",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  return parseResponse<T>(response);
}

export async function apiPatch<T>(
  baseUrl: string,
  path: string,
  body?: unknown
): Promise<T> {
  const response = await fetch(`${baseUrl}${path}`, {
    method: "PATCH",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  return parseResponse<T>(response);
}

export async function apiDelete<T>(baseUrl: string, path: string): Promise<T> {
  return parseResponse<T>(await fetch(`${baseUrl}${path}`, { method: "DELETE" }));
}

export class ApiRequestError extends Error {
  readonly status: number;
  readonly technicalDetails: string;
  readonly category: string | null;

  constructor(status: number, technicalDetails: string, category: string | null = null) {
    super("API request failed");
    this.name = "ApiRequestError";
    this.status = status;
    this.technicalDetails = technicalDetails;
    this.category = category;
  }
}

export function isGeneratedLanguageConflict(error: unknown): boolean {
  return error instanceof ApiRequestError && /Generated output field .+ clearly conflicts with output_language (?:zh-CN|en-US)\./.test(error.technicalDetails);
}

export function isInvalidModelOutput(error: unknown): boolean {
  return error instanceof ApiRequestError && (error.category === "model_output_invalid" || /^Agent discussion response must be (?:JSON|a JSON object)\.?$/.test(error.technicalDetails));
}

async function parseResponse<T>(response: Response): Promise<T> {
  const text = await response.text();
  let payload: any = {};
  try {
    payload = text ? JSON.parse(text) : {};
  } catch {
    if (!response.ok) {
      throw new ApiRequestError(response.status, text || response.statusText);
    }
    throw new ApiRequestError(response.status, "Backend returned invalid JSON.");
  }
  if (!response.ok) {
    const detail = payload?.detail?.message ?? payload?.detail ?? response.statusText;
    throw new ApiRequestError(
      response.status,
      typeof detail === "string" ? detail : JSON.stringify(detail),
      typeof payload?.detail?.category === "string" ? payload.detail.category : null
    );
  }
  return payload as T;
}
