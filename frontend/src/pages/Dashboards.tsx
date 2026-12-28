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
    <div className="glass-panel p-6 transition duration-150 hover:border-[#A79BFF]/30">
      <div className="text-sm font-medium text-[#A7A0C8]">{label}</div>
      <div className="tabular-nums mt-2 text-3xl font-bold tracking-tight text-white">
        {value}
      </div>
      {sub && <div className="tabular-nums mt-1.5 font-mono text-xs text-[#A7A0C8]">{sub}</div>}
    </div>
  );
}

const TOOLTIP_STYLE = {
  backgroundColor: "rgba(24, 20, 48, 0.92)",
  borderColor: "rgba(167, 155, 255, 0.25)",
  borderRadius: "12px",
  color: "#EDE9FE",
  fontSize: "13px",
  backdropFilter: "blur(12px)",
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
          className="inline-flex rounded-full border border-[#A79BFF]/15 bg-[#191438]/80 p-1.5 backdrop-blur-md"
        >
          <button
            type="button"
            onClick={() => setTab("bi")}
            className={`rounded-full px-4 py-1.5 text-sm transition duration-150 ${
              tab === "bi"
                ? "bg-[#7C5CFF] font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)]"
                : "font-medium text-[#A7A0C8] hover:text-white"
            }`}
          >
            Engineering BI
          </button>
          <button
            type="button"
            onClick={() => setTab("ai")}
            className={`rounded-full px-4 py-1.5 text-sm transition duration-150 ${
              tab === "ai"
                ? "bg-[#7C5CFF] font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)]"
                : "font-medium text-[#A7A0C8] hover:text-white"
            }`}
          >
            AI Evals & Hallucination Guard
          </button>
          <button
            type="button"
            onClick={() => setTab("infra")}
            className={`rounded-full px-4 py-1.5 text-sm transition duration-150 ${
              tab === "infra"
                ? "bg-[#7C5CFF] font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)]"
                : "font-medium text-[#A7A0C8] hover:text-white"
            }`}
          >
            Infra & Cost Ops
          </button>
        </div>

        <button
          type="button"
          onClick={loadAll}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/70 px-4 py-2 text-sm font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white active:scale-[0.98]"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin text-[#8B6CFF]" : ""}`} />
          Refresh
        </button>
      </div>

      {loading && !bi ? (
        <div className="glass-panel py-16">
          <CubeLoader size="md" label="Aggregating Postgres, MongoDB & Redis telemetry..." />
        </div>
      ) : (
        <>
          {tab === "bi" && bi && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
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

              <div className="glass-panel p-6">
                <h3 className="mb-5 text-lg font-semibold text-white">Daily Review Volume</h3>
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={bi.daily_volume}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(167, 155, 255, 0.1)" />
                      <XAxis dataKey="date" stroke="#A7A0C8" fontSize={12} />
                      <YAxis stroke="#A7A0C8" fontSize={12} allowDecimals={false} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar dataKey="count" name="Reviews" fill="#8B6CFF" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {tab === "ai" && ai && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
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

              <div className="glass-panel p-6">
                <h3 className="mb-5 text-lg font-semibold text-white">
                  Per-Model Latency & Hallucination Flags
                </h3>
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={ai.per_model_breakdown}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(167, 155, 255, 0.1)" />
                      <XAxis dataKey="resolved_model_id" stroke="#A7A0C8" fontSize={12} />
                      <YAxis stroke="#A7A0C8" fontSize={12} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar
                        dataKey="avg_latency_ms"
                        name="Avg Latency (ms)"
                        fill="#34D399"
                        radius={[6, 6, 0, 0]}
                      />
                      <Bar
                        dataKey="total_hallucination_flags"
                        name="Hallucination Flags"
                        fill="#FB7185"
                        radius={[6, 6, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {tab === "infra" && infra && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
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

              <div className="glass-panel p-6">
                <h3 className="mb-4 text-lg font-semibold text-white">Dependency Health</h3>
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
                        className={`rounded-full border px-4 py-2 font-mono text-sm ${
                          healthy
                            ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"
                            : "border-rose-400/30 bg-rose-500/15 text-rose-200"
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
