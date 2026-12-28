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
    return { label: "FALLBACK", dot: "bg-amber-400 shadow-[0_0_8px_#FBBF24]" };
  }
  if (model.status === "VERIFIED") {
    return { label: "VERIFIED", dot: "bg-emerald-400 shadow-[0_0_8px_#34D399]" };
  }
  if (model.status === "RATE_LIMITED") {
    return { label: "COOLDOWN", dot: "bg-rose-400 shadow-[0_0_8px_#FB7185]" };
  }
  return { label: model.status, dot: "bg-[#A7A0C8]" };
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
    <div className="relative flex shrink-0 items-center gap-2.5" ref={popoverRef}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="flex items-center gap-2.5 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/70 px-4 py-2 text-sm backdrop-blur-md transition duration-150 hover:border-[#8B6CFF]/60 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8B6CFF]/50"
      >
        <span className={`h-2.5 w-2.5 rounded-full ${activeStatus.dot}`} />
        <span className="font-semibold text-white">{activeMeta.short}</span>
        <span className="text-[#7C74A8]">/</span>
        <span className="max-w-[200px] truncate font-mono text-sm text-[#D8D0FF]">
          {activePrimary ? activePrimary.canonical_id : "offline-fallback"}
        </span>
        <ChevronDown className="h-4 w-4 text-[#A7A0C8]" />
      </button>

      <button
        type="button"
        onClick={handleRefresh}
        disabled={refreshing}
        title={`Refresh live models (Updated ${updatedLabel})`}
        className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-[#A79BFF]/20 bg-[#231D47]/70 text-[#D8D0FF] backdrop-blur-md transition duration-150 hover:border-[#8B6CFF]/60 hover:text-white active:scale-[0.98] disabled:opacity-50"
      >
        <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin text-[#8B6CFF]" : ""}`} />
      </button>

      {open && (
        <div className="glass-panel absolute right-0 top-12 z-40 w-[430px] rounded-2xl p-3">
          <div className="flex items-center justify-between px-3 py-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]">
              Capability Tiers
            </span>
            <span className="font-mono text-xs text-[#A7A0C8]">
              {models.length} models · {updatedLabel}
            </span>
          </div>

          <div className="space-y-2">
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
                  className={`flex w-full items-start justify-between rounded-xl px-3.5 py-3 text-left transition duration-150 ${
                    isSelected ? "glass-card-active" : "glass-card"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2.5">
                      <span className={`h-2.5 w-2.5 rounded-full ${st.dot}`} />
                      <span className="text-sm font-semibold text-white">{short}</span>
                      <span className="rounded-full bg-[#2E2758]/80 px-2.5 py-0.5 font-mono text-xs text-[#D8D0FF]">
                        {tier}
                      </span>
                    </div>
                    <div className="mt-1.5 truncate font-mono text-sm text-[#C4BCE8]">
                      {primary ? primary.canonical_id : desc}
                    </div>
                  </div>

                  <div className="ml-3 flex shrink-0 flex-col items-end gap-1">
                    {isSelected && <Check className="h-4 w-4 text-[#A78BFA]" />}
                    {primary && (
                      <span className="tabular-nums rounded-full border border-[#A79BFF]/15 bg-[#191438]/80 px-2.5 py-0.5 font-mono text-xs text-[#D8D0FF]">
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
            <div className="mt-3 rounded-xl border border-rose-400/30 bg-rose-500/15 px-3.5 py-2 text-sm text-rose-200">
              {error}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
