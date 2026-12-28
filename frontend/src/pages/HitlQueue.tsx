import { useCallback, useEffect, useState } from "react";
import { Check, X, Download, ShieldCheck, AlertTriangle } from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { safeArray, safeLower, safeString } from "../utils/safe";
import type { HitlDetailResponse, HitlQueueEntry } from "../types/api";

type FilterTab = "all" | "pending" | "approved" | "rejected";

function renderStatusPill(status: unknown, selected: boolean) {
  const s = safeLower(status);
  if (s === "pending") {
    return (
      <span
        className={`rounded-full px-3.5 py-1 text-xs font-semibold ${
          selected
            ? "bg-[#7C5CFF] text-white shadow-[0_0_16px_rgba(124,92,255,0.45)]"
            : "border border-[#8B6CFF]/40 bg-[#7C5CFF]/20 text-[#D8D0FF]"
        }`}
      >
        PR ready for review
      </span>
    );
  }
  if (status === "approved") {
    return (
      <span className="rounded-full border border-emerald-400/25 bg-emerald-500/15 px-3.5 py-1 text-xs font-medium text-emerald-200">
        Approved
      </span>
    );
  }
  return (
    <span className="rounded-full border border-rose-400/25 bg-rose-500/15 px-3.5 py-1 text-xs font-medium text-rose-200">
      Rejected
    </span>
  );
}

export function HitlQueue() {
  const [filter, setFilter] = useState<FilterTab>("all");
  const [items, setItems] = useState<HitlQueueEntry[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<HitlDetailResponse | null>(null);
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    setLoadingQueue(true);
    try {
      const resp = await apiClient.listHitlQueue(filter === "all" ? undefined : filter);
      const list = safeArray<HitlQueueEntry>(resp?.items);
      setItems(list);
      if (list.length > 0 && !selectedId) {
        setSelectedId(list[0].hitl_item_id);
      }
    } finally {
      setLoadingQueue(false);
    }
  }, [filter, selectedId]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    setLoadingDetail(true);
    void apiClient
      .getHitlDetail(selectedId)
      .then(setDetail)
      .finally(() => setLoadingDetail(false));
  }, [selectedId]);

  const handleDecision = async (decision: "approved" | "rejected") => {
    if (!selectedId) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await apiClient.submitHitlDecision(selectedId, decision, note);
      setFeedback(
        `Decision '${res.decision}' recorded (${res.review_status})${
          res.approval_token ? ` · token ${res.approval_token.slice(0, 12)}...` : ""
        }`
      );
      setNote("");
      await loadQueue();
      const updated = await apiClient.getHitlDetail(selectedId);
      setDetail(updated);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to submit decision");
    } finally {
      setSubmitting(false);
    }
  };

  const diffLines = safeString(detail?.pr_diff?.pr_payload?.diff_text).split("\n");

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="inline-flex rounded-full border border-[#A79BFF]/15 bg-[#191438]/80 p-1.5 backdrop-blur-md">
          {(["all", "pending", "approved", "rejected"] as FilterTab[]).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setFilter(tab)}
              className={`rounded-full px-4 py-1.5 text-sm font-medium capitalize transition duration-150 ${
                filter === tab
                  ? "bg-[#7C5CFF] font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)]"
                  : "text-[#A7A0C8] hover:text-white"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3">
          <a
            href={apiClient.auditExportUrl("json")}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/70 px-4 py-2 text-sm font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white"
          >
            <Download className="h-4 w-4" />
            Export JSON
          </a>
          <a
            href={apiClient.auditExportUrl("csv")}
            className="inline-flex items-center gap-2 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/70 px-4 py-2 text-sm font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white"
          >
            <Download className="h-4 w-4" />
            Export CSV
          </a>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left Inbox List */}
        <div className="glass-panel space-y-3 p-4">
          <div className="px-2 py-1 text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]">
            Approval Inbox ({items.length})
          </div>
          {loadingQueue ? (
            <CubeLoader size="sm" label="Loading HITL queue..." />
          ) : items.length === 0 ? (
            <p className="p-4 text-sm text-[#A7A0C8]">No HITL items match this filter.</p>
          ) : (
            items.map((item) => {
              const selected = selectedId === item.hitl_item_id;
              return (
                <button
                  key={item.hitl_item_id}
                  type="button"
                  onClick={() => setSelectedId(item.hitl_item_id)}
                  className={`w-full rounded-2xl p-4 text-left ${
                    selected ? "glass-card-active" : "glass-card"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <span
                        className={`h-3 w-3 rounded-full ${
                          item.status === "pending"
                            ? "border-2 border-[#A78BFA]"
                            : item.status === "approved"
                              ? "bg-[#8B6CFF] shadow-[0_0_8px_#8B6CFF]"
                              : "border-2 border-rose-400"
                        }`}
                      />
                      <span className="text-[15px] font-medium text-[#F5F3FF]">
                        PR #{item.pr_number}
                      </span>
                    </div>
                    {renderStatusPill(item.status, selected)}
                  </div>
                  <div className="mt-2 truncate font-mono text-sm text-[#C4BCE8]">
                    {item.repo_url}
                  </div>
                  <div className="tabular-nums mt-1.5 font-mono text-xs text-[#A7A0C8]">
                    {item.total_findings} findings · {item.hallucination_flags} stripped
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Right Detail + Diff Viewer */}
        <div className="glass-panel space-y-5 p-6 lg:col-span-2">
          {loadingDetail ? (
            <CubeLoader size="md" label="Loading PR diff & audit context..." />
          ) : !detail ? (
            <div className="py-16 text-center text-[15px] text-[#A7A0C8]">
              Select an item from the approval inbox to inspect its unified diff.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold text-white">
                    {detail.review.repo_url} — PR #{detail.review.pr_number}
                  </h3>
                  <p className="mt-0.5 font-mono text-sm text-[#A7A0C8]">
                    thread:{detail.hitl_item.thread_id} · status:{detail.hitl_item.status}
                  </p>
                </div>
                <div className="tabular-nums flex items-center gap-2.5 text-sm">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/25 bg-emerald-500/15 px-3.5 py-1 font-medium text-emerald-200">
                    <ShieldCheck className="h-4 w-4" />
                    {detail.review.total_findings} Verified
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-400/25 bg-amber-500/15 px-3.5 py-1 font-medium text-amber-200">
                    <AlertTriangle className="h-4 w-4" />
                    {detail.review.hallucination_flags} Stripped
                  </span>
                </div>
              </div>

              {/* Unified Diff Viewer */}
              <div className="max-h-96 overflow-auto rounded-xl border border-[#A79BFF]/15 bg-[#0B091C]/90 font-mono text-[13.5px] leading-6">
                {diffLines.map((line, idx) => {
                  const cls = line.startsWith("+")
                    ? "bg-emerald-500/[0.12] text-emerald-300"
                    : line.startsWith("-")
                      ? "bg-rose-500/[0.12] text-rose-300"
                      : line.startsWith("@@")
                        ? "bg-[#7C5CFF]/[0.14] text-[#C4B5FD]"
                        : "text-[#A7A0C8]";
                  return (
                    <div key={idx} className={`flex whitespace-pre px-3 py-0.5 ${cls}`}>
                      <span className="tabular-nums mr-4 w-9 shrink-0 select-none text-right text-[#5B5285]">
                        {idx + 1}
                      </span>
                      <span>{line || " "}</span>
                    </div>
                  );
                })}
              </div>

              {detail.hitl_item.status === "pending" && (
                <div className="space-y-4 border-t border-[#A79BFF]/12 pt-5">
                  <textarea
                    rows={2}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Reviewer note (e.g., LGTM — verified diff lines)..."
                    className="glass-input w-full text-[15px]"
                  />
                  <div className="flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => handleDecision("approved")}
                      className="inline-flex items-center gap-2 rounded-full bg-[#7C5CFF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_0_20px_rgba(124,92,255,0.45)] transition hover:bg-[#8B6CFF] active:scale-[0.98] disabled:opacity-50"
                    >
                      <Check className="h-4 w-4" />
                      Approve & Post
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => handleDecision("rejected")}
                      className="inline-flex items-center gap-2 rounded-full border border-rose-400/30 bg-rose-500/20 px-5 py-2.5 text-sm font-semibold text-rose-200 transition hover:bg-rose-500/30 active:scale-[0.98] disabled:opacity-50"
                    >
                      <X className="h-4 w-4" />
                      Reject
                    </button>
                  </div>
                </div>
              )}

              {feedback && (
                <div className="rounded-xl border border-[#8B6CFF]/40 bg-[#7C5CFF]/15 px-4 py-3 text-sm text-[#EDE9FE]">
                  {feedback}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
