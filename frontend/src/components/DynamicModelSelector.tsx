import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, RefreshCw, Check } from "lucide-react";
import { apiClient } from "../api/client";
import { formatModelLabel } from "../utils/safe";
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
    return { label: "VERIFIED", dot: "bg-[#34D399]" };
  }
  if (model.status === "RATE_LIMITED") {
    return { label: "COOLDOWN", dot: "bg-rose-400" };
  }
  return { label: model.status, dot: "bg-[#9AA4B5]" };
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
  const activeModel = formatModelLabel(activePrimary?.canonical_id, activePrimary?.provider);

  return (
    <div className="relative flex shrink-0 items-center gap-2.5" ref={popoverRef}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        title={activeModel.full}
        className="flex h-10 items-center gap-2.5 whitespace-nowrap rounded-lg border border-white/[0.12] bg-[#12151C] px-3.5 text-[14px] transition duration-150 hover:border-white/[0.22]"
      >
        <span className={`h-2 w-2 shrink-0 rounded-full ${activeStatus.dot}`} />
        <span className="font-semibold text-[#F5F7FA]">{activeMeta.short}</span>
        <span className="text-[#8B95A7]">/</span>
        <span className="max-w-[260px] truncate font-mono text-[13.5px] text-[#B6BFCF] xl:max-w-[320px]">
          {activeModel.display}
        </span>
        {activeModel.tag && (
          <span className="rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-[11px] text-[#9AA4B5]">
            {activeModel.tag}
          </span>
        )}
        <ChevronDown className="h-4 w-4 shrink-0 text-[#8B95A7]" />
      </button>

      <button
        type="button"
        onClick={handleRefresh}
        disabled={refreshing}
        title={`Refresh live models (Updated ${updatedLabel})`}
        className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-white/[0.12] bg-[#12151C] text-[#B6BFCF] transition duration-150 hover:border-white/[0.22] hover:text-[#F5F7FA] disabled:opacity-50"
      >
        <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin text-[#34D399]" : ""}`} />
      </button>

      {open && (
        <div className="absolute right-0 top-12 z-40 w-[460px] space-y-2.5 rounded-xl border border-white/[0.14] bg-[#12151C] p-4 shadow-[0_20px_48px_rgba(0,0,0,0.75)]">
          <div className="flex items-center justify-between px-1 pb-1">
            <span className="text-[12px] font-medium uppercase tracking-[0.06em] text-[#8B95A7]">
              Capability Tiers
            </span>
            <span className="font-mono text-[12.5px] text-[#8B95A7]">
              {models.length} models · {updatedLabel}
            </span>
          </div>

          <div className="space-y-2.5">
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
                  className={`flex w-full items-start justify-between rounded-lg px-4 py-3 text-left transition duration-150 ${
                    isSelected ? "glass-card-active" : "glass-card"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2.5">
                      <span className={`h-2 w-2 rounded-full ${st.dot}`} />
                      <span className="text-[15px] font-semibold text-[#F5F7FA]">{short}</span>
                      <span className="rounded-md border border-white/[0.08] bg-[#0B0D12] px-2 py-0.5 font-mono text-[12px] text-[#B6BFCF]">
                        {tier}
                      </span>
                    </div>
                    <div className="mt-1.5 truncate font-mono text-[13.5px] text-[#B6BFCF]">
                      {primary ? primary.canonical_id : desc}
                    </div>
                  </div>

                  <div className="ml-3 flex shrink-0 flex-col items-end gap-1.5">
                    {isSelected && <Check className="h-4 w-4 text-[#34D399]" />}
                    {primary && (
                      <span className="tabular-nums rounded-md border border-white/[0.08] bg-[#0B0D12] px-2 py-0.5 font-mono text-[12.5px] text-[#9AA4B5]">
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
            <div className="rounded-lg border border-rose-500/25 bg-[#201317] px-3.5 py-2.5 text-[13.5px] text-rose-200">
              {error}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
