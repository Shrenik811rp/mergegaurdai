import { useCallback, useEffect, useState } from "react";
import {
  Check,
  X,
  Download,
  ShieldCheck,
  AlertTriangle,
  RotateCcw,
} from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { safeArray, safeLower, safeString } from "../utils/safe";
import type { HitlDetailResponse, HitlQueueEntry } from "../types/api";

type FilterTab = "all" | "pending" | "approved" | "rejected";
type DetailTab = "findings" | "patch" | "diff" | "trace";

const CRITIQUE_CHIPS = [
  "Fix only the security bug, keep existing signatures",
  "Load secrets from os.environ instead of literals",
  "Add explicit error handling for edge cases",
];

function renderStatusPill(status: unknown) {
  const s = safeLower(status);
  if (s === "pending") {
    return (
      <span className="rounded-md border border-amber-500/30 bg-[#1E1910] px-2 py-0.5 text-[11px] font-medium text-amber-300">
        Pending
      </span>
    );
  }
  if (s === "approved") {
    return (
      <span className="rounded-md border border-[#2EE59D]/30 bg-[#0F1E1A] px-2 py-0.5 text-[11px] font-medium text-[#2EE59D]">
        Approved
      </span>
    );
  }
  return (
    <span className="rounded-md border border-rose-500/25 bg-[#1F1216] px-2 py-0.5 text-[11px] font-medium text-rose-300">
      Rejected
    </span>
  );
}

function renderDiffBadge(source: unknown, reason: unknown) {
  const s = safeLower(source, "github_api");
  const r = safeString(reason);
  if (s === "local_watcher") {
    return (
      <span className="rounded-md border border-[#38BDF8]/30 bg-[#0E1B24] px-2.5 py-0.5 text-xs font-medium text-[#7DD3FC]">
        Local Watcher Diff
      </span>
    );
  }
  if (s === "sample_fallback") {
    return (
      <span className="rounded-md border border-amber-500/30 bg-[#1E1910] px-2.5 py-0.5 text-xs font-medium text-amber-300">
        Demo Fallback Diff{r ? ` — ${r}` : ""}
      </span>
    );
  }
  return (
    <span className="rounded-md border border-[#2EE59D]/30 bg-[#0F1E1A] px-2.5 py-0.5 text-xs font-medium text-[#2EE59D]">
      Live GitHub Diff
    </span>
  );
}

export function HitlQueue() {
  const [filter, setFilter] = useState<FilterTab>("all");
  const [detailTab, setDetailTab] = useState<DetailTab>("findings");
  const [items, setItems] = useState<HitlQueueEntry[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<HitlDetailResponse | null>(null);
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [revising, setRevising] = useState(false);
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

  const handleDecision = async (decision: "approved" | "rejected" | "revise") => {
    if (!selectedId) return;
    if (decision === "revise" && !note.trim()) {
      setFeedback("Please enter a critique or instruction before asking the AI to revise.");
      return;
    }
    setSubmitting(true);
    if (decision === "revise") setRevising(true);
    setFeedback(null);
    try {
      const res = await apiClient.submitHitlDecision(selectedId, decision, note.trim());
      if (decision === "revise") {
        setFeedback(
          `AI revised the patch (Revision #${res.revision_count ?? 1}) and passed validation.`
        );
      } else {
        setFeedback(
          `Decision '${res.decision}' recorded (${res.review_status})${
            res.approval_token ? ` · token ${res.approval_token.slice(0, 12)}...` : ""
          }`
        );
      }
      setNote("");
      await loadQueue();
      const updated = await apiClient.getHitlDetail(selectedId);
      setDetail(updated);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to submit decision");
    } finally {
      setSubmitting(false);
      setRevising(false);
    }
  };

  const diffLines = safeString(detail?.pr_diff?.pr_payload?.diff_text).split("\n");
  const verifiedFindings = safeArray(
    detail?.verified_findings ?? detail?.agent_trace?.verified_findings
  );
  const strippedReasons = safeArray(
    detail?.hallucination_reasons ?? detail?.agent_trace?.hallucination_reasons
  );
  const proposedPatch = safeString(
    detail?.proposed_patch ?? detail?.agent_trace?.proposed_patch
  );
  const patchPassed = Boolean(
    detail?.patch_validation_passed ?? detail?.agent_trace?.patch_validation_passed
  );
  const toolTrace = safeArray(detail?.tool_call_trace ?? detail?.agent_trace?.tool_call_trace);
  const revisionHistory = safeArray(
    detail?.revision_history ?? detail?.agent_trace?.revision_history
  );
  const revisionCount = Number(detail?.revision_count ?? detail?.agent_trace?.revision_count ?? 0);
  const diffSource =
    detail?.diff_source ??
    detail?.agent_trace?.diff_source ??
    detail?.pr_diff?.pr_payload?.source ??
    "github_api";
  const fallbackReason =
    detail?.fallback_reason ??
    detail?.agent_trace?.fallback_reason ??
    detail?.pr_diff?.pr_payload?.fallback_reason ??
    null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-white/[0.08] bg-[#0B0D13] p-1">
          {(["all", "pending", "approved", "rejected"] as FilterTab[]).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setFilter(tab)}
              className={`rounded-md px-3.5 py-1.5 text-xs font-medium capitalize transition duration-150 ${
                filter === tab
                  ? "border border-white/[0.1] bg-[#1A202E] font-semibold text-[#F3F5F8]"
                  : "text-[#98A2B3] hover:text-[#F3F5F8]"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2.5">
          <a
            href={apiClient.auditExportUrl("json")}
            target="_blank"
            rel="noreferrer"
            className="btn-secondary px-3.5 py-1.5 text-xs"
          >
            <Download className="h-3.5 w-3.5" />
            Export JSON
          </a>
          <a
            href={apiClient.auditExportUrl("csv")}
            className="btn-secondary px-3.5 py-1.5 text-xs"
          >
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </a>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {/* Left Inbox List */}
        <div className="surface-panel space-y-2 p-3.5" data-tour="hitl-inbox">
          <div className="px-2 py-1 text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
            Approval Inbox ({items.length})
          </div>
          {loadingQueue ? (
            <CubeLoader size="sm" label="Loading HITL queue..." />
          ) : items.length === 0 ? (
            <p className="p-4 text-sm text-[#98A2B3]">No HITL items match this filter.</p>
          ) : (
            items.map((item) => {
              const selected = selectedId === item.hitl_item_id;
              return (
                <button
                  key={item.hitl_item_id}
                  type="button"
                  onClick={() => setSelectedId(item.hitl_item_id)}
                  className={`relative w-full rounded-lg border p-3 text-left transition ${
                    selected
                      ? "border-white/[0.12] bg-white/[0.06]"
                      : "border-white/[0.06] bg-[#0B0D13]/70 hover:border-white/[0.12] hover:bg-white/[0.03]"
                  }`}
                >
                  {selected && (
                    <span className="absolute left-0 top-2 bottom-2 w-[2px] rounded-full bg-[#2EE59D]" />
                  )}
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-[#F3F5F8]">
                      {item.pr_number > 0 ? `PR #${item.pr_number}` : "Local / Commit"}
                    </span>
                    {renderStatusPill(item.status)}
                  </div>
                  <div className="mt-1.5 truncate font-mono text-xs text-[#98A2B3]">
                    {item.repo_url}
                  </div>
                  <div className="tabular-nums mt-1 font-mono text-[11px] text-[#667085]">
                    {item.total_findings} findings · {item.hallucination_flags} stripped
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Right Detail + Inspection Tabs */}
        <div className="surface-panel space-y-4 p-5 lg:col-span-2">
          {loadingDetail ? (
            <CubeLoader size="md" label="Loading PR diff & audit context..." />
          ) : !detail ? (
            <div className="py-16 text-center text-sm text-[#98A2B3]">
              Select an item from the approval inbox to inspect findings, patch, and diff.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-[15px] font-semibold text-[#F3F5F8]">
                    {detail.review.repo_url}{" "}
                    {detail.review.pr_number > 0 ? `— PR #${detail.review.pr_number}` : ""}
                  </h3>
                  <p className="mt-0.5 font-mono text-xs text-[#667085]">
                    thread:{detail.hitl_item.thread_id} · status:{detail.hitl_item.status}
                  </p>
                </div>
                <div className="tabular-nums flex flex-wrap items-center gap-2 text-xs">
                  {renderDiffBadge(diffSource, fallbackReason)}
                  <span className="inline-flex items-center gap-1 rounded-md border border-[#2EE59D]/30 bg-[#0F1E1A] px-2.5 py-0.5 font-medium text-[#2EE59D]">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    {detail.review.total_findings} Verified
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-md border border-amber-500/30 bg-[#1E1910] px-2.5 py-0.5 font-medium text-amber-300">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    {detail.review.hallucination_flags} Stripped
                  </span>
                  {revisionCount > 0 && (
                    <span className="rounded-md border border-[#38BDF8]/30 bg-[#0E1B24] px-2.5 py-0.5 font-semibold text-[#7DD3FC]">
                      Revision #{revisionCount}
                    </span>
                  )}
                </div>
              </div>

              {/* Inspection Tabs */}
              <div className="inline-flex flex-wrap rounded-lg border border-white/[0.08] bg-[#0B0D13] p-1">
                <button
                  type="button"
                  onClick={() => setDetailTab("findings")}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                    detailTab === "findings"
                      ? "border border-white/[0.1] bg-[#1A202E] font-semibold text-[#F3F5F8]"
                      : "text-[#98A2B3] hover:text-[#F3F5F8]"
                  }`}
                >
                  Findings & Guard ({verifiedFindings.length})
                </button>
                <button
                  type="button"
                  onClick={() => setDetailTab("patch")}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                    detailTab === "patch"
                      ? "border border-white/[0.1] bg-[#1A202E] font-semibold text-[#F3F5F8]"
                      : "text-[#98A2B3] hover:text-[#F3F5F8]"
                  }`}
                >
                  Auto-Fix Patch
                </button>
                <button
                  type="button"
                  onClick={() => setDetailTab("diff")}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                    detailTab === "diff"
                      ? "border border-white/[0.1] bg-[#1A202E] font-semibold text-[#F3F5F8]"
                      : "text-[#98A2B3] hover:text-[#F3F5F8]"
                  }`}
                >
                  Unified Diff
                </button>
                <button
                  type="button"
                  onClick={() => setDetailTab("trace")}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                    detailTab === "trace"
                      ? "border border-white/[0.1] bg-[#1A202E] font-semibold text-[#F3F5F8]"
                      : "text-[#98A2B3] hover:text-[#F3F5F8]"
                  }`}
                >
                  Agent Trace ({toolTrace.length})
                </button>
              </div>

              {revising ? (
                <CubeLoader size="sm" label="AI is revising patch based on your critique..." />
              ) : (
                <>
                  {detailTab === "findings" && (
                    <div className="max-h-96 space-y-2.5 overflow-auto pr-1">
                      {strippedReasons.length > 0 && (
                        <div className="rounded-lg border border-amber-500/25 bg-[#1E1910] p-3.5 text-xs text-amber-200">
                          <div className="font-semibold text-amber-300">
                            Stripped Hallucinations ({strippedReasons.length})
                          </div>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 font-mono">
                            {strippedReasons.map((r, i) => (
                              <li key={i}>{safeString(r)}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {verifiedFindings.length === 0 ? (
                        <div className="surface-card p-4 text-sm text-[#98A2B3]">
                          No verified findings reported.
                        </div>
                      ) : (
                        verifiedFindings.map((f, idx) => (
                          <div key={idx} className="surface-card space-y-1.5 p-3.5">
                            <div className="flex flex-wrap items-center gap-2 text-xs">
                              <span className="rounded border border-white/[0.1] bg-[#090B10] px-2 py-0.5 font-semibold uppercase text-[#38BDF8]">
                                {safeString(f?.severity, "medium")}
                              </span>
                              <span className="font-mono text-[#F3F5F8]">
                                {safeString(f?.file ?? f?.file_path, "unknown")}:
                                {String(f?.line ?? f?.line_number ?? 0)}
                              </span>
                            </div>
                            <p className="text-sm text-[#F3F5F8]">
                              {safeString(f?.message ?? f?.description)}
                            </p>
                          </div>
                        ))
                      )}
                    </div>
                  )}

                  {detailTab === "patch" && (
                    <div className="space-y-2.5">
                      {patchPassed && (
                        <span className="inline-flex items-center gap-1.5 rounded-md border border-[#2EE59D]/30 bg-[#0F1E1A] px-2.5 py-1 text-xs font-semibold text-[#2EE59D]">
                          <ShieldCheck className="h-3.5 w-3.5" />
                          Verified by AST & Security Guard
                        </span>
                      )}
                      <pre className="max-h-80 overflow-auto rounded-lg border border-white/[0.08] bg-[#090B10] p-4 font-mono text-[13px] leading-6 text-[#2EE59D]">
                        {proposedPatch || "No patch generated."}
                      </pre>
                    </div>
                  )}

                  {detailTab === "diff" && (
                    <div className="max-h-96 overflow-auto rounded-lg border border-white/[0.08] bg-[#090B10] font-mono text-[13px] leading-6">
                      {diffLines.map((line, idx) => {
                        const cls = line.startsWith("+")
                          ? "bg-emerald-500/[0.10] text-emerald-300"
                          : line.startsWith("-")
                            ? "bg-rose-500/[0.10] text-rose-300"
                            : line.startsWith("@@")
                              ? "bg-sky-500/[0.08] text-sky-300"
                              : "text-[#98A2B3]";
                        return (
                          <div key={idx} className={`flex whitespace-pre px-3 py-0.5 ${cls}`}>
                            <span className="tabular-nums mr-4 w-9 shrink-0 select-none text-right text-[#667085]">
                              {idx + 1}
                            </span>
                            <span>{line || " "}</span>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {detailTab === "trace" && (
                    <div className="max-h-96 space-y-2.5 overflow-auto">
                      {toolTrace.map((tc, i) => (
                        <div
                          key={i}
                          className="rounded-lg border border-white/[0.07] bg-[#090B10] p-3 font-mono text-xs"
                        >
                          <div className="flex justify-between text-[#7DD3FC]">
                            <span>{safeString(tc?.tool_name, "tool")}</span>
                            <span className="text-[#667085]">
                              {Number(tc?.latency_ms ?? 0)} ms
                            </span>
                          </div>
                          <div className="mt-1 truncate text-[#2EE59D]">
                            {safeString(tc?.result_summary)}
                          </div>
                        </div>
                      ))}
                      {revisionHistory.map((rev, i) => (
                        <div
                          key={`rev-${i}`}
                          className="rounded-lg border border-[#38BDF8]/25 bg-[#0E1B24] p-3 text-xs text-[#F3F5F8]"
                        >
                          <div className="font-semibold">
                            Revision #{rev.revision} ({rev.trigger})
                          </div>
                          {rev.feedback && (
                            <div className="mt-1 text-[#98A2B3]">Feedback: {rev.feedback}</div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}

              {detail.hitl_item.status === "pending" && (
                <div
                  className="space-y-3 border-t border-white/[0.07] pt-4"
                  data-tour="hitl-actions"
                >
                  <div className="flex flex-wrap gap-1.5">
                    {CRITIQUE_CHIPS.map((chip) => (
                      <button
                        key={chip}
                        type="button"
                        onClick={() => setNote(chip)}
                        className="rounded-md border border-white/[0.08] bg-[#141822] px-2.5 py-1 text-xs text-[#98A2B3] hover:border-white/[0.18] hover:text-[#F3F5F8]"
                      >
                        {chip}
                      </button>
                    ))}
                  </div>
                  <textarea
                    rows={2}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Reviewer note or revision critique (required for Oppose & Ask AI to Revise)..."
                    className="glass-input w-full text-sm"
                  />
                  <div className="flex flex-wrap items-center gap-2.5">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleDecision("approved")}
                      className="btn-primary"
                    >
                      <Check className="h-3.5 w-3.5" />
                      Approve & Post
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleDecision("revise")}
                      className="btn-accent-outline"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Oppose & Ask AI to Revise
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleDecision("rejected")}
                      className="btn-danger"
                    >
                      <X className="h-3.5 w-3.5" />
                      Reject
                    </button>
                  </div>
                </div>
              )}

              {feedback && (
                <div className="rounded-lg border border-[#38BDF8]/30 bg-[#0E1B24] px-4 py-2.5 text-sm text-[#F3F5F8]">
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
