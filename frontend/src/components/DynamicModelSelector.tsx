import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, RefreshCw, Check } from "lucide-react";
import { apiClient } from "../api/client";
import type { CapabilityTier, DiscoveredModel, TierResolution } from "../types/api";

interface DynamicModelSelectorProps {
  selectedTier: CapabilityTier;
  onTierChange: (tier: CapabilityTier) => void;
}

const TIER_META: Array<{ tier: CapabilityTier; short: string; desc: string }> = [
  { tier: "tier:lightweight", short: "Lightweight", desc: "Fastest & lowest cost" },
  { tier: "tier:balanced", short: "Balanced", desc: "Deep reasoning & code review" },
  { tier: "tier:free-fallback", short: "Free Fallback", desc: "Zero-cost local / free route" },
];

function getStatusDot(model: DiscoveredModel | null): { label: string; dot: string } {
  if (!model) {
    return { label: "FALLBACK", dot: "bg-amber-400" };
  }
  if (model.status === "VERIFIED") {
    return { label: "VERIFIED", dot: "bg-[#2EE59D]" };
  }
  if (model.status === "RATE_LIMITED") {
    return { label: "COOLDOWN", dot: "bg-rose-400" };
  }
  return { label: model.status, dot: "bg-[#98A2B3]" };
}

export function DynamicModelSelector({
  selectedTier,
  onTierChange,
}: DynamicModelSelectorProps) {
  const [open, setOpen] = useState(false);
  const [tiers, setTiers] = useState<Partial<Record<CapabilityTier, TierResolution>>>({});
  const [models, setModels] = useState<DiscoveredModel[]>([]);
  const [updatedLabel, setUpdatedLabel] = useState<string>("—");
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const popoverRef = useRef<HTMLDivElement>(null);

  const loadModels = useCallback(async () => {
    try {
      setError(null);
      const [tiersResp, availResp] = await Promise.all([
        apiClient.getModelTiers(),
        apiClient.getAvailableModels(),
      ]);
      setTiers(tiersResp.tiers);
      setModels(availResp.models);
      setUpdatedLabel(new Date(tiersResp.discovered_at).toLocaleTimeString());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Discovery unavailable");
    }
  }, []);

  useEffect(() => {
    void loadModels();
  }, [loadModels]);

  useEffect(() => {
    const onDocClick = (ev: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      setError(null);
      const resp = await apiClient.refreshModels();
      setTiers(resp.tiers);
      const availResp = await apiClient.getAvailableModels();
      setModels(availResp.models);
      setUpdatedLabel("just now");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Refresh failed");
    } finally {
      setRefreshing(false);
    }
  };

  const activeMeta = TIER_META.find((t) => t.tier === selectedTier) ?? TIER_META[0];
  const activePrimary = tiers[selectedTier]?.primary ?? null;
  const activeStatus = getStatusDot(activePrimary);

  return (
    <div className="relative flex shrink-0 items-center gap-2" ref={popoverRef}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="flex items-center gap-2 rounded-lg border border-white/[0.1] bg-[#121620] px-3 py-1.5 text-xs transition duration-150 hover:border-white/[0.2] active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]/40"
      >
        <span className={`h-2 w-2 rounded-full ${activeStatus.dot}`} />
        <span className="font-semibold text-[#F3F5F8]">{activeMeta.short}</span>
        <span className="text-[#667085]">/</span>
        <span className="max-w-[190px] truncate font-mono text-xs text-[#98A2B3]">
          {activePrimary ? activePrimary.canonical_id : "offline-fallback"}
        </span>
        <ChevronDown className="h-3.5 w-3.5 text-[#667085]" />
      </button>

      <button
        type="button"
        onClick={handleRefresh}
        disabled={refreshing}
        title={`Refresh live models (Updated ${updatedLabel})`}
        className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-white/[0.1] bg-[#121620] text-[#98A2B3] transition duration-150 hover:border-white/[0.2] hover:text-[#F3F5F8] active:scale-[0.98] disabled:opacity-50"
      >
        <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin text-[#38BDF8]" : ""}`} />
      </button>

      {open && (
        <div className="absolute right-0 top-10 z-40 w-[410px] rounded-xl border border-white/[0.12] bg-[#0F1219] p-2.5 shadow-[0_20px_50px_rgba(0,0,0,0.75)]">
          <div className="flex items-center justify-between px-2.5 py-1.5">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
              Capability Tiers
            </span>
            <span className="font-mono text-[11px] text-[#667085]">
              {models.length} models · {updatedLabel}
            </span>
          </div>

          <div className="space-y-1.5">
            {TIER_META.map(({ tier, short, desc }) => {
              const primary = tiers[tier]?.primary ?? null;
              const st = getStatusDot(primary);
              const isSelected = selectedTier === tier;
              return (
                <button
                  key={tier}
                  type="button"
                  onClick={() => {
                    onTierChange(tier);
                    setOpen(false);
                  }}
                  className={`flex w-full items-start justify-between rounded-lg px-3 py-2.5 text-left transition duration-150 ${
                    isSelected ? "glass-card-active" : "glass-card"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className={`h-2 w-2 rounded-full ${st.dot}`} />
                      <span className="text-xs font-semibold text-[#F3F5F8]">{short}</span>
                      <span className="rounded border border-white/[0.08] bg-[#090B10] px-2 py-0.5 font-mono text-[11px] text-[#98A2B3]">
                        {tier}
                      </span>
                    </div>
                    <div className="mt-1 truncate font-mono text-xs text-[#98A2B3]">
                      {primary ? primary.canonical_id : desc}
                    </div>
                  </div>

                  <div className="ml-3 flex shrink-0 flex-col items-end gap-1">
                    {isSelected && <Check className="h-3.5 w-3.5 text-[#2EE59D]" />}
                    {primary && (
                      <span className="tabular-nums rounded border border-white/[0.08] bg-[#090B10] px-2 py-0.5 font-mono text-[11px] text-[#98A2B3]">
                        {Math.round(primary.context_window / 1000)}k ·{" "}
                        {primary.input_cost_per_1m !== null
                          ? `$${primary.input_cost_per_1m}/1M`
                          : "free"}
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>

          {error && (
            <div className="mt-2.5 rounded-lg border border-rose-500/25 bg-[#1F1216] px-3 py-2 text-xs text-rose-200">
              {error}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
