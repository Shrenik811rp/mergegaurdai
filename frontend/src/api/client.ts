import type {
  AnalyticsAIResponse,
  AnalyticsBIResponse,
  AnalyticsInfraResponse,
  HealthReadyResponse,
  HitlDecisionResponse,
  HitlDetailResponse,
  HitlQueueEntry,
  ModelsAvailableResponse,
  ModelsRefreshResponse,
  ModelsTiersResponse,
  PromptRenderResponse,
  PromptSummary,
  PromptTemplateSpec,
  RagDocumentsResponse,
  RagIngestRequest,
  RagIngestResponse,
  RAGQueryResponse,
  ReviewDetailResponse,
  ReviewStartRequest,
  ReviewStartResponse,
  ReviewSummary,
  WebhookRecentResponse,
} from "../types/api";

const RAW_API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api/v1")
  .trim()
  .replace(/\/+$/, "");
const API_BASE = RAW_API_BASE.endsWith("/api/v1") ? RAW_API_BASE : `${RAW_API_BASE}/api/v1`;
const HEALTH_BASE = API_BASE.slice(0, -"/api/v1".length);

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = (await resp.json()) as { detail?: unknown };
      if (errBody.detail) {
        detail = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }

  return (await resp.json()) as T;
}

export const apiClient = {
  apiBaseUrl(): string {
    return API_BASE;
  },

  getHealthReady(): Promise<HealthReadyResponse> {
    return requestJson<HealthReadyResponse>(`${HEALTH_BASE}/health/ready`);
  },

  getAvailableModels(): Promise<ModelsAvailableResponse> {
    return requestJson<ModelsAvailableResponse>(`${API_BASE}/models/available`);
  },

  getModelTiers(): Promise<ModelsTiersResponse> {
    return requestJson<ModelsTiersResponse>(`${API_BASE}/models/tiers`);
  },

  refreshModels(): Promise<ModelsRefreshResponse> {
    return requestJson<ModelsRefreshResponse>(`${API_BASE}/models/refresh`, {
      method: "POST",
    });
  },

  startReview(payload: ReviewStartRequest): Promise<ReviewStartResponse> {
    return requestJson<ReviewStartResponse>(`${API_BASE}/reviews/start`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listReviews(limit = 20): Promise<{ count: number; reviews: ReviewSummary[] }> {
    return requestJson<{ count: number; reviews: ReviewSummary[] }>(
      `${API_BASE}/reviews?limit=${limit}`
    );
  },

  getReviewDetail(reviewId: string): Promise<ReviewDetailResponse> {
    return requestJson<ReviewDetailResponse>(`${API_BASE}/reviews/${reviewId}`);
  },

  reviewStreamUrl(reviewId: string): string {
    return `${API_BASE}/reviews/${reviewId}/stream`;
  },

  queryRag(query: string, topK = 5): Promise<RAGQueryResponse> {
    return requestJson<RAGQueryResponse>(`${API_BASE}/rag/query`, {
      method: "POST",
      body: JSON.stringify({ query, top_k: topK }),
    });
  },

  ingestRagDocument(payload: RagIngestRequest): Promise<RagIngestResponse> {
    return requestJson<RagIngestResponse>(`${API_BASE}/rag/ingest`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listRagDocuments(): Promise<RagDocumentsResponse> {
    return requestJson<RagDocumentsResponse>(`${API_BASE}/rag/documents`);
  },

  listHitlQueue(status?: "pending" | "approved" | "rejected"): Promise<{
    count: number;
    items: HitlQueueEntry[];
  }> {
    const qs = status ? `?status=${status}` : "";
    return requestJson<{ count: number; items: HitlQueueEntry[] }>(`${API_BASE}/hitl/queue${qs}`);
  },

  getHitlDetail(itemId: string): Promise<HitlDetailResponse> {
    return requestJson<HitlDetailResponse>(`${API_BASE}/hitl/${itemId}`);
  },

  submitHitlDecision(
    itemId: string,
    decision: "approved" | "rejected" | "revise",
    reviewerNote: string
  ): Promise<HitlDecisionResponse> {
    return requestJson<HitlDecisionResponse>(`${API_BASE}/hitl/${itemId}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, reviewer_note: reviewerNote }),
    });
  },

  dismissHitlItem(itemId: string): Promise<{ dismissed: boolean; hitl_item_id: string }> {
    return requestJson<{ dismissed: boolean; hitl_item_id: string }>(
      `${API_BASE}/hitl/${itemId}`,
      { method: "DELETE" }
    );
  },

  listRecentWebhooks(): Promise<WebhookRecentResponse> {
    return requestJson<WebhookRecentResponse>(`${API_BASE}/webhooks/recent`);
  },

  auditExportUrl(format: "json" | "csv"): string {
    return `${API_BASE}/hitl/audit-export?format=${format}`;
  },

  listPrompts(): Promise<{ count: number; templates: PromptSummary[] }> {
    return requestJson<{ count: number; templates: PromptSummary[] }>(`${API_BASE}/prompts`);
  },

  getPrompt(name: string): Promise<PromptTemplateSpec> {
    return requestJson<PromptTemplateSpec>(`${API_BASE}/prompts/${name}`);
  },

  savePrompt(spec: PromptTemplateSpec): Promise<{ status: string; template: PromptTemplateSpec }> {
    return requestJson<{ status: string; template: PromptTemplateSpec }>(`${API_BASE}/prompts`, {
      method: "POST",
      body: JSON.stringify(spec),
    });
  },

  renderPrompt(
    name: string,
    variables: Record<string, unknown>,
    executeLlm = false,
    modelTier?: string
  ): Promise<PromptRenderResponse> {
    return requestJson<PromptRenderResponse>(`${API_BASE}/prompts/${name}/render`, {
      method: "POST",
      body: JSON.stringify({
        variables,
        execute_llm: executeLlm,
        model_tier: modelTier,
      }),
    });
  },

  getAnalyticsBI(lookbackDays = 30): Promise<AnalyticsBIResponse> {
    return requestJson<AnalyticsBIResponse>(
      `${API_BASE}/analytics/bi?lookback_days=${lookbackDays}`
    );
  },

  getAnalyticsAI(): Promise<AnalyticsAIResponse> {
    return requestJson<AnalyticsAIResponse>(`${API_BASE}/analytics/ai`);
  },

  getAnalyticsInfra(): Promise<AnalyticsInfraResponse> {
    return requestJson<AnalyticsInfraResponse>(`${API_BASE}/analytics/infra`);
  },
};
