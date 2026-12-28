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
import {
  formatCost,
  formatDurationExact,
  formatLatency,
  formatShortDate,
  padDailySeries,
  safeLower,
  safeString,
} from "../utils/safe";
import type {
  AnalyticsAIResponse,
  AnalyticsBIResponse,
  AnalyticsInfraResponse,
} from "../types/api";

type DashboardTab = "bi" | "ai" | "infra";

function KpiCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="surface-panel flex min-h-[124px] flex-col justify-between p-6 transition duration-150 hover:border-white/[0.14]">
      <div className="text-[14px] font-medium text-[#9AA4B5]">{label}</div>
      <div className="tabular-nums mt-2 text-[32px] font-semibold leading-none tracking-tight text-[#F5F7FA]">
        {value}
      </div>
      {sub ? (
        <div className="tabular-nums mt-2.5 font-mono text-[13px] text-[#B6BFCF]">{sub}</div>
      ) : (
        <div className="mt-2.5 text-[13px] text-transparent" aria-hidden="true">
          —
        </div>
      )}
    </div>
  );
}

const TOOLTIP_STYLE = {
  backgroundColor: "#12151C",
  borderColor: "rgba(255, 255, 255, 0.14)",
  borderRadius: "8px",
  color: "#F5F7FA",
  fontSize: "13.5px",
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

  const paddedDaily = bi
    ? padDailySeries(bi.daily_volume ?? [], 10, (date) => ({ date, count: 0 }))
    : [];
  const pendingCount = bi ? Number(bi.status_breakdown?.paused_for_human ?? 0) : 0;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.08]">
        <div data-tour="dashboards-tabs" className="flex flex-wrap gap-6">
          <button
            type="button"
            onClick={() => setTab("bi")}
            className={`-mb-px border-b-2 px-1 pb-3 text-[15px] font-medium transition duration-150 ${
              tab === "bi"
                ? "border-[#34D399] text-[#F5F7FA]"
                : "border-transparent text-[#9AA4B5] hover:text-[#F5F7FA]"
            }`}
          >
            Engineering BI
          </button>
          <button
            type="button"
            onClick={() => setTab("ai")}
            className={`-mb-px border-b-2 px-1 pb-3 text-[15px] font-medium transition duration-150 ${
              tab === "ai"
                ? "border-[#34D399] text-[#F5F7FA]"
                : "border-transparent text-[#9AA4B5] hover:text-[#F5F7FA]"
            }`}
          >
            AI Evals & Hallucination Guard
          </button>
          <button
            type="button"
            onClick={() => setTab("infra")}
            className={`-mb-px border-b-2 px-1 pb-3 text-[15px] font-medium transition duration-150 ${
              tab === "infra"
                ? "border-[#34D399] text-[#F5F7FA]"
                : "border-transparent text-[#9AA4B5] hover:text-[#F5F7FA]"
            }`}
          >
            Infra & Cost Ops
          </button>
        </div>

        <button
          type="button"
          onClick={loadAll}
          disabled={loading}
          className="btn-secondary mb-2 h-10 min-h-[40px] px-3.5 py-2 text-[14px]"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin text-[#34D399]" : ""}`} />
          Refresh
        </button>
      </div>

      {loading && !bi ? (
        <div className="surface-panel py-20">
          <CubeLoader size="md" label="Aggregating Postgres, MongoDB & Redis telemetry..." />
        </div>
      ) : (
        <>
          {tab === "bi" && bi && (
            <div className="space-y-8">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">
                <KpiCard
                  label="Total PR Reviews"
                  value={String(bi.total_reviews)}
                  sub={`Last ${bi.lookback_days} days`}
                />
                <KpiCard label="Findings Caught" value={String(bi.total_findings)} />
                <KpiCard
                  label="HITL Approval Rate"
                  value={`${(bi.hitl_approval_rate * 100).toFixed(1)}%`}
                  sub={`${bi.hitl_approved} approved · ${bi.hitl_rejected} rejected · ${pendingCount} pending`}
                />
                <KpiCard
                  label="Avg Turnaround"
                  value={formatLatency(bi.avg_latency_ms)}
                  sub={`${formatDurationExact(bi.avg_latency_ms)} exact`}
                />
              </div>

              <div className="surface-panel p-7">
                <h3 className="mb-6 text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA]">
                  Daily Review Volume
                </h3>
                <div className="w-full">
                  <ResponsiveContainer width="100%" height={340}>
                    <BarChart data={paddedDaily}>
                      <CartesianGrid
                        stroke="rgba(255,255,255,0.06)"
                        strokeDasharray="3 3"
                        vertical={false}
                      />
                      <XAxis
                        dataKey="date"
                        tickFormatter={formatShortDate}
                        axisLine={false}
                        tickLine={false}
                        tick={{ fill: "#8B95A7", fontSize: 12.5 }}
                        dy={8}
                      />
                      <YAxis
                        allowDecimals={false}
                        axisLine={false}
                        tickLine={false}
                        tick={{ fill: "#8B95A7", fontSize: 12.5 }}
                        width={36}
                      />
                      <Tooltip
                        cursor={{ fill: "rgba(255,255,255,0.03)" }}
                        contentStyle={TOOLTIP_STYLE}
                      />
                      <Bar
                        dataKey="count"
                        name="Reviews"
                        fill="#34D399"
                        fillOpacity={0.9}
                        maxBarSize={44}
                        radius={[6, 6, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {tab === "ai" && ai && (
            <div className="space-y-8">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">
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

              <div className="surface-panel p-7">
                <h3 className="mb-6 text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA]">
                  Per-Model Latency & Hallucination Flags
                </h3>
                <div className="w-full">
                  <ResponsiveContainer width="100%" height={340}>
                    <BarChart data={ai.per_model_breakdown}>
                      <CartesianGrid
                        stroke="rgba(255,255,255,0.06)"
                        strokeDasharray="3 3"
                        vertical={false}
                      />
                      <XAxis
                        dataKey="resolved_model_id"
                        axisLine={false}
                        tickLine={false}
                        tick={{ fill: "#8B95A7", fontSize: 12.5 }}
                        dy={8}
                      />
                      <YAxis
                        axisLine={false}
                        tickLine={false}
                        tick={{ fill: "#8B95A7", fontSize: 12.5 }}
                        width={44}
                      />
                      <Tooltip
                        cursor={{ fill: "rgba(255,255,255,0.03)" }}
                        contentStyle={TOOLTIP_STYLE}
                      />
                      <Bar
                        dataKey="avg_latency_ms"
                        name="Avg Latency (ms)"
                        fill="#34D399"
                        fillOpacity={0.9}
                        maxBarSize={44}
                        radius={[6, 6, 0, 0]}
                      />
                      <Bar
                        dataKey="total_hallucination_flags"
                        name="Hallucination Flags"
                        fill="#FB7185"
                        fillOpacity={0.9}
                        maxBarSize={44}
                        radius={[6, 6, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {tab === "infra" && infra && (
            <div className="space-y-8">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">
                <KpiCard
                  label="Redis Cache Hit Ratio"
                  value={`${(infra.cache.hit_ratio * 100).toFixed(1)}%`}
                  sub={`${infra.cache.hits} hits / ${infra.cache.misses} misses`}
                />
                <KpiCard
                  label="P50 / P95 Latency"
                  value={`${formatLatency(infra.latency.p50_ms)} / ${formatLatency(infra.latency.p95_ms)}`}
                  sub={`${infra.latency.sample_count} samples`}
                />
                <KpiCard
                  label="Estimated LLM Spend"
                  value={formatCost(infra.total_estimated_cost_usd)}
                />
                <KpiCard
                  label="Active Tiers Cached"
                  value={String(Object.keys(infra.active_tiers).length)}
                />
              </div>

              <div className="surface-panel p-7">
                <h3 className="mb-5 text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA]">
                  Dependency Health
                </h3>
                <div className="flex flex-wrap gap-3">
                  {infra.github && (
                    <div
                      className={`rounded-md border px-4 py-2.5 font-mono text-[14px] ${
                        infra.github.auth_mode === "token" && !infra.github.rate_limit_active
                          ? "border-emerald-400/30 bg-[#101E1A] text-[#6EE7B7]"
                          : "border-amber-400/30 bg-[#1E1910] text-amber-300"
                      }`}
                    >
                      <span className="font-semibold uppercase">GITHUB API</span>:{" "}
                      {infra.github.auth_mode === "token"
                        ? "token"
                        : "unauthenticated (60/hr shared IP)"}
                      {infra.github.rate_limit_active ? " · cooldown active" : ""}
                    </div>
                  )}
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
                        className={`rounded-md border px-4 py-2.5 font-mono text-[14px] ${
                          healthy
                            ? "border-emerald-400/30 bg-[#101E1A] text-[#6EE7B7]"
                            : "border-rose-400/30 bg-[#201317] text-rose-300"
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
