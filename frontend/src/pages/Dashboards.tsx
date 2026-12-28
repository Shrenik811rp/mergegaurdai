import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { safeLower, safeString } from "../utils/safe";
import type {
  AnalyticsAIResponse,
  AnalyticsBIResponse,
  AnalyticsInfraResponse,
} from "../types/api";

type DashboardTab = "bi" | "ai" | "infra";

function KpiCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="surface-panel p-5 transition duration-150 hover:border-white/[0.14]">
      <div className="text-xs font-medium uppercase tracking-wider text-[#667085]">{label}</div>
      <div className="tabular-nums mt-2 text-3xl font-semibold tracking-tight text-[#F3F5F8]">
        {value}
      </div>
      {sub && <div className="tabular-nums mt-1.5 font-mono text-xs text-[#98A2B3]">{sub}</div>}
    </div>
  );
}

const TOOLTIP_STYLE = {
  backgroundColor: "#0F1219",
  borderColor: "rgba(255, 255, 255, 0.14)",
  borderRadius: "8px",
  color: "#F3F5F8",
  fontSize: "12px",
};

export function Dashboards() {
  const [tab, setTab] = useState<DashboardTab>("bi");
  const [bi, setBi] = useState<AnalyticsBIResponse | null>(null);
  const [ai, setAi] = useState<AnalyticsAIResponse | null>(null);
  const [infra, setInfra] = useState<AnalyticsInfraResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [biRes, aiRes, infraRes] = await Promise.all([
        apiClient.getAnalyticsBI(),
        apiClient.getAnalyticsAI(),
        apiClient.getAnalyticsInfra(),
      ]);
      setBi(biRes);
      setAi(aiRes);
      setInfra(infraRes);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div
          data-tour="dashboards-tabs"
          className="inline-flex rounded-lg border border-white/[0.08] bg-[#0B0D13] p-1"
        >
          <button
            type="button"
            onClick={() => setTab("bi")}
            className={`rounded-md px-4 py-1.5 text-sm transition duration-150 ${
              tab === "bi"
                ? "bg-[#191E2B] font-semibold text-[#F3F5F8] shadow-sm"
                : "font-medium text-[#98A2B3] hover:text-[#F3F5F8]"
            }`}
          >
            Engineering BI
          </button>
          <button
            type="button"
            onClick={() => setTab("ai")}
            className={`rounded-md px-4 py-1.5 text-sm transition duration-150 ${
              tab === "ai"
                ? "bg-[#191E2B] font-semibold text-[#F3F5F8] shadow-sm"
                : "font-medium text-[#98A2B3] hover:text-[#F3F5F8]"
            }`}
          >
            AI Evals & Hallucination Guard
          </button>
          <button
            type="button"
            onClick={() => setTab("infra")}
            className={`rounded-md px-4 py-1.5 text-sm transition duration-150 ${
              tab === "infra"
                ? "bg-[#191E2B] font-semibold text-[#F3F5F8] shadow-sm"
                : "font-medium text-[#98A2B3] hover:text-[#F3F5F8]"
            }`}
          >
            Infra & Cost Ops
          </button>
        </div>

        <button
          type="button"
          onClick={loadAll}
          disabled={loading}
          className="btn-secondary inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin text-[#38BDF8]" : ""}`} />
          Refresh
        </button>
      </div>

      {loading && !bi ? (
        <div className="surface-panel py-16">
          <CubeLoader size="md" label="Aggregating Postgres, MongoDB & Redis telemetry..." />
        </div>
      ) : (
        <>
          {tab === "bi" && bi && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <KpiCard
                  label="Total PR Reviews"
                  value={String(bi.total_reviews)}
                  sub={`Last ${bi.lookback_days} days`}
                />
                <KpiCard label="Findings Caught" value={String(bi.total_findings)} />
                <KpiCard
                  label="HITL Approval Rate"
                  value={`${(bi.hitl_approval_rate * 100).toFixed(1)}%`}
                  sub={`${bi.hitl_approved} approved / ${bi.hitl_rejected} rejected`}
                />
                <KpiCard label="Avg Turnaround" value={`${bi.avg_latency_ms} ms`} />
              </div>

              <div className="surface-panel p-6">
                <h3 className="mb-5 text-base font-semibold tracking-tight text-[#F3F5F8]">
                  Daily Review Volume
                </h3>
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={bi.daily_volume}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255, 255, 255, 0.06)" />
                      <XAxis dataKey="date" stroke="#667085" fontSize={12} />
                      <YAxis stroke="#667085" fontSize={12} allowDecimals={false} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar dataKey="count" name="Reviews" fill="#38BDF8" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {tab === "ai" && ai && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <KpiCard label="Eval Runs" value={String(ai.eval_summary.total_runs)} />
                <KpiCard
                  label="Avg Faithfulness"
                  value={ai.eval_summary.avg_faithfulness.toFixed(3)}
                />
                <KpiCard
                  label="Context Precision"
                  value={ai.eval_summary.avg_context_precision.toFixed(3)}
                />
                <KpiCard
                  label="Hallucination Rate"
                  value={`${(ai.eval_summary.avg_hallucination_rate * 100).toFixed(1)}%`}
                  sub={`Pass rate ${(ai.eval_summary.pass_rate * 100).toFixed(0)}%`}
                />
              </div>

              <div className="surface-panel p-6">
                <h3 className="mb-5 text-base font-semibold tracking-tight text-[#F3F5F8]">
                  Per-Model Latency & Hallucination Flags
                </h3>
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={ai.per_model_breakdown}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255, 255, 255, 0.06)" />
                      <XAxis dataKey="resolved_model_id" stroke="#667085" fontSize={12} />
                      <YAxis stroke="#667085" fontSize={12} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar
                        dataKey="avg_latency_ms"
                        name="Avg Latency (ms)"
                        fill="#2EE59D"
                        radius={[4, 4, 0, 0]}
                      />
                      <Bar
                        dataKey="total_hallucination_flags"
                        name="Hallucination Flags"
                        fill="#FB7185"
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {tab === "infra" && infra && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <KpiCard
                  label="Redis Cache Hit Ratio"
                  value={`${(infra.cache.hit_ratio * 100).toFixed(1)}%`}
                  sub={`${infra.cache.hits} hits / ${infra.cache.misses} misses`}
                />
                <KpiCard
                  label="P50 / P95 Latency"
                  value={`${infra.latency.p50_ms} / ${infra.latency.p95_ms} ms`}
                  sub={`${infra.latency.sample_count} samples`}
                />
                <KpiCard
                  label="Estimated LLM Spend"
                  value={`$${infra.total_estimated_cost_usd.toFixed(4)}`}
                />
                <KpiCard
                  label="Active Tiers Cached"
                  value={String(Object.keys(infra.active_tiers).length)}
                />
              </div>

              <div className="surface-panel p-6">
                <h3 className="mb-4 text-base font-semibold tracking-tight text-[#F3F5F8]">
                  Dependency Health
                </h3>
                <div className="flex flex-wrap gap-3">
                  {Object.entries(infra.dependencies ?? {}).map(([name, info]) => {
                    const statusText =
                      typeof info === "string"
                        ? info
                        : safeString(info?.status, "unhealthy");
                    const pgvText =
                      typeof info === "object" && info !== null && info.pgvector
                        ? safeString(info.pgvector)
                        : "";
                    const healthy =
                      safeLower(statusText) === "healthy" &&
                      (!pgvText || safeLower(pgvText) === "healthy");
                    return (
                      <div
                        key={name}
                        className={`rounded-md border px-3.5 py-2 font-mono text-xs ${
                          healthy
                            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                            : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                        }`}
                      >
                        <span className="font-semibold uppercase">{name}</span>:{" "}
                        {healthy ? "healthy" : statusText}
                        {pgvText ? ` (pgvector: ${pgvText})` : ""}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
