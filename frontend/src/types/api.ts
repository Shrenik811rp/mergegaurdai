export type CapabilityTier =
  | "tier:lightweight"
  | "tier:balanced"
  | "tier:free-fallback"
  | "tier:embedding";

export interface DiscoveredModel {
  provider: string;
  model_id: string;
  canonical_id: string;
  modality: "chat" | "embedding";
  context_window: number;
  max_output_tokens: number | null;
  input_cost_per_1m: number | null;
  output_cost_per_1m: number | null;
  supports_function_calling: boolean;
  is_free: boolean;
  status: "DISCOVERED" | "VERIFIED" | "RATE_LIMITED" | "UNAVAILABLE";
}

export interface TierResolution {
  tier: CapabilityTier;
  primary: DiscoveredModel | null;
  fallback_chain: DiscoveredModel[];
}

export interface ModelsAvailableResponse {
  status: string;
  discovered_at: string;
  active_providers: string[];
  count: number;
  models: DiscoveredModel[];
  warnings: string[];
}

export interface ModelsTiersResponse {
  status: string;
  discovered_at: string;
  tiers: Record<CapabilityTier, TierResolution>;
}

export interface ModelsRefreshResponse {
  status: string;
  discovered_at: string;
  active_providers: string[];
  total_models: number;
  tiers: Record<CapabilityTier, TierResolution>;
  warnings: string[];
}

export interface HealthDependencyInfo {
  status?: string;
  pgvector?: string;
  note?: string;
  error?: string;
  [key: string]: unknown;
}

export interface HealthReadyResponse {
  status: string;
  dependencies: Record<string, string | HealthDependencyInfo>;
}

export interface ReviewStartRequest {
  repo_url: string;
  pr_number: number;
  model_tier?: string;
  use_sample_fallback?: boolean;
}

export interface ReviewStartResponse {
  review_id: string;
  thread_id: string;
  status: string;
  stream_url: string;
}

export interface ReviewSummary {
  review_id: string;
  repo_url: string;
  pr_number: number;
  status: string;
  model_tier: string;
  resolved_model_id: string | null;
  total_findings: number;
  hallucination_flags: number;
  latency_ms: number | null;
  estimated_cost_usd: number | null;
  created_at: string;
}

export interface VerifiedFinding {
  file?: string;
  file_path?: string;
  line?: number | null;
  line_number?: number | null;
  severity?: string;
  category?: string;
  rule_id?: string;
  message?: string;
  description?: string;
  suggested_fix?: string;
  fix?: string;
  doc_citation?: string;
  source?: string;
}

export interface ToolCallTraceEntry {
  tool_name: string;
  args: Record<string, unknown>;
  result_summary: string;
  latency_ms: number;
}

export interface RevisionHistoryEntry {
  revision: number;
  trigger: string;
  feedback: string;
  patch_preview: string;
}

export interface ReviewDetailResponse {
  review: ReviewSummary;
  hitl_items: Array<{
    hitl_item_id: string;
    thread_id: string;
    status: string;
    reviewer_note: string | null;
    decided_at: string | null;
  }>;
  pr_diff: {
    pr_payload?: {
      title?: string;
      diff_text?: string;
      source?: string;
      fallback_reason?: string | null;
      files?: Array<{ filename: string; status: string; additions: number }>;
    };
  } | null;
  agent_trace: {
    node_trace?: string[];
    resolved_model_id?: string | null;
    verified_findings?: VerifiedFinding[];
    tool_call_trace?: ToolCallTraceEntry[];
    proposed_patch?: string;
    patch_validation_passed?: boolean;
    patch_retry_count?: number;
    patch_validation_errors?: string[];
    revision_count?: number;
    revision_history?: RevisionHistoryEntry[];
    diff_source?: string;
    fallback_reason?: string | null;
    trigger_source?: string;
    hallucination_flags?: number;
    hallucination_reasons?: string[];
    telemetry?: Record<string, unknown>;
    action_result?: Record<string, unknown>;
  } | null;
}

export interface RagIngestRequest {
  doc_key: string;
  file_name: string;
  content: string;
}

export interface RagIngestResponse {
  doc_key: string;
  file_name: string;
  status: string;
  chunk_count: number;
  content_hash: string;
  embedding_model_id: string;
  mongo_raw_doc_id: string | null;
}

export interface RagDocumentsResponse {
  count: number;
  documents: Array<{
    doc_key: string;
    file_name: string;
    chunk_count: number;
    embedding_model_id: string;
  }>;
}

export interface RetrievedChunk {
  chunk_id: string;
  doc_key: string;
  file_name: string;
  section_heading: string;
  chunk_index: number;
  start_line: number;
  end_line: number;
  content: string;
  citation_id: string;
  rrf_score: number;
}

export interface RAGQueryResponse {
  answer: string;
  citations: RetrievedChunk[];
  verified_citations: string[];
  ungrounded_citations: string[];
  grounding_passed: boolean;
  cache_hit: boolean;
  model_id: string | null;
  provider: string | null;
  latency_ms: number;
}

export interface HitlQueueEntry {
  hitl_item_id: string;
  review_id: string;
  thread_id: string;
  status: "pending" | "approved" | "rejected";
  approval_token: string | null;
  reviewer_note: string | null;
  decided_at: string | null;
  created_at: string;
  repo_url: string;
  pr_number: number;
  model_tier: string;
  resolved_model_id: string | null;
  total_findings: number;
  hallucination_flags: number;
}

export interface HitlDetailResponse {
  hitl_item: {
    hitl_item_id: string;
    review_id: string;
    thread_id: string;
    status: "pending" | "approved" | "rejected";
    approval_token: string | null;
    reviewer_note: string | null;
    decided_at: string | null;
  };
  review: {
    repo_url: string;
    pr_number: number;
    status: string;
    total_findings: number;
    hallucination_flags: number;
  };
  verified_findings?: VerifiedFinding[];
  hallucination_flags?: number;
  hallucination_reasons?: string[];
  proposed_patch?: string;
  patch_validation_passed?: boolean;
  tool_call_trace?: ToolCallTraceEntry[];
  node_trace?: string[];
  trace_count?: number;
  revision_count?: number;
  revision_history?: RevisionHistoryEntry[];
  diff_source?: string;
  fallback_reason?: string | null;
  trigger_source?: string;
  pr_diff: {
    pr_payload?: {
      title?: string;
      diff_text?: string;
      source?: string;
      fallback_reason?: string | null;
    };
  } | null;
  agent_trace: {
    verified_findings?: VerifiedFinding[];
    hallucination_reasons?: string[];
    proposed_patch?: string;
    patch_validation_passed?: boolean;
    tool_call_trace?: ToolCallTraceEntry[];
    node_trace?: string[];
    revision_count?: number;
    revision_history?: RevisionHistoryEntry[];
    diff_source?: string;
    fallback_reason?: string | null;
    action_result?: Record<string, unknown>;
  } | null;
}

export interface HitlDecisionResponse {
  hitl_item_id?: string;
  review_id?: string;
  thread_id?: string;
  decision: "approved" | "rejected" | "revise";
  approval_token?: string;
  review_status: string;
  action_result?: Record<string, unknown>;
  hitl_item?: HitlDetailResponse["hitl_item"];
  verified_findings?: VerifiedFinding[];
  proposed_patch?: string;
  revision_count?: number;
}

export interface WebhookRecentRun {
  review_id: string;
  repo_url: string;
  pr_number: number;
  status: string;
  trigger_source: string;
  total_findings: number;
  hallucination_flags: number;
  created_at: string;
}

export interface WebhookRecentResponse {
  count: number;
  runs: WebhookRecentRun[];
}

export interface PromptSummary {
  name: string;
  version: string;
  description: string;
  default_tier: CapabilityTier;
  required_variables: string[];
}

export interface PromptTemplateSpec extends PromptSummary {
  system_prompt: string;
  user_template: string;
  output_schema_hint: Record<string, unknown>;
}

export interface PromptRenderResponse {
  name: string;
  version: string;
  rendered_system: string;
  rendered_user: string;
  llm_output: string | null;
  telemetry: Record<string, unknown> | null;
}

export interface AnalyticsBIResponse {
  lookback_days: number;
  total_reviews: number;
  status_breakdown: Record<string, number>;
  total_findings: number;
  hitl_approved: number;
  hitl_rejected: number;
  hitl_approval_rate: number;
  avg_latency_ms: number;
  daily_volume: Array<{ date: string; count: number }>;
}

export interface AnalyticsAIResponse {
  eval_summary: {
    total_runs: number;
    avg_faithfulness: number;
    avg_context_precision: number;
    avg_hallucination_rate: number;
    pass_rate: number;
  };
  per_model_breakdown: Array<{
    resolved_model_id: string;
    review_count: number;
    total_hallucination_flags: number;
    avg_latency_ms: number;
    total_estimated_cost_usd: number;
  }>;
}

export interface AnalyticsInfraResponse {
  cache: {
    hits: number;
    misses: number;
    hit_ratio: number;
  };
  latency: {
    p50_ms: number;
    p95_ms: number;
    sample_count: number;
  };
  total_estimated_cost_usd: number;
  active_tiers: Record<string, TierResolution>;
  github?: {
    auth_mode: "token" | "unauthenticated";
    rate_limit_active: boolean;
  };
  dependencies: Record<string, { status: string; pgvector?: string; error?: string }>;
}
