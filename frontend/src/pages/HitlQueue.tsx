import { useCallback, useEffect, useState } from "react";
import {
  Check,
  X,
  Download,
  ShieldCheck,
  AlertTriangle,
  RotateCcw,
  Trash2,
  ExternalLink,
} from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { InlineMarkdown } from "../components/InlineMarkdown";
import { formatRepoSlug, safeArray, safeLower, safeString } from "../utils/safe";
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
      <span className="rounded-md border border-amber-400/30 bg-[#1E1910] px-2.5 py-0.5 text-[12.5px] font-medium text-amber-300">
        Pending
      </span>
    );
  }
  if (s === "approved") {
    return (
      <span className="rounded-md border border-emerald-400/30 bg-[#101E1A] px-2.5 py-0.5 text-[12.5px] font-medium text-[#34D399]">
        Approved
      </span>
    );
  }
  return (
    <span className="rounded-md border border-rose-400/25 bg-[#201317] px-2.5 py-0.5 text-[12.5px] font-medium text-[#FDA4AF]">
      Rejected
    </span>
  );
}

function renderDiffBadge(source: unknown, reason: unknown) {
  const s = safeLower(source, "github_api");
  const r = safeString(reason);
  if (s === "local_watcher") {
    return (
      <span className="rounded-md border border-white/[0.14] bg-[#171B24] px-3 py-1 text-[13px] font-medium text-[#B6BFCF]">
        Local Watcher Diff
      </span>
    );
  }
  if (s === "github_diff_fallback") {
    return (
      <span className="rounded-md border border-sky-400/30 bg-[#101C24] px-3 py-1 text-[13px] font-medium text-[#7DD3FC]">
        Live GitHub Diff (via .diff fallback)
      </span>
    );
  }
  if (s === "sample_fallback") {
    return (
      <span className="rounded-md border border-amber-400/30 bg-[#1E1910] px-3 py-1 text-[13px] font-medium text-amber-300">
        Demo Fallback Diff{r ? ` — ${r}` : ""}
      </span>
    );
  }
  return (
    <span className="rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#34D399]">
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
  const [confirmDismissId, setConfirmDismissId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    setLoadingQueue(true);
    try {
      const resp = await apiClient.listHitlQueue(filter === "all" ? undefined : filter);
      const list = safeArray<HitlQueueEntry>(resp?.items);
      setItems(list);
      if (list.length > 0 && (!selectedId || !list.some((x) => x.hitl_item_id === selectedId))) {
        setSelectedId(list[0].hitl_item_id);
      } else if (list.length === 0) {
        setSelectedId(null);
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

  const handleDismiss = async (itemId: string) => {
    try {
      await apiClient.dismissHitlItem(itemId);
      setConfirmDismissId(null);
      if (selectedId === itemId) {
        setSelectedId(null);
        setDetail(null);
      }
      await loadQueue();
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to dismiss item");
    }
  };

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
  const nodeTrace = safeArray<string>(detail?.node_trace ?? detail?.agent_trace?.node_trace);
  const traceCount = detail?.trace_count ?? toolTrace.length + nodeTrace.length;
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
    <div>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div className="inline-flex rounded-lg border border-white/[0.08] bg-[#0D0F14] p-1">
          {(["all", "pending", "approved", "rejected"] as FilterTab[]).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setFilter(tab)}
              className={`rounded-md px-4 py-2 text-[14px] font-medium capitalize transition duration-150 ${
                filter === tab
                  ? "bg-[#171B24] font-semibold text-[#F5F7FA]"
                  : "text-[#9AA4B5] hover:text-[#F5F7FA]"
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
            className="btn-secondary h-10 min-h-[40px] px-3.5 py-2 text-[14px]"
          >
            <Download className="h-4 w-4" />
            Export JSON
          </a>
          <a
            href={apiClient.auditExportUrl("csv")}
            className="btn-secondary h-10 min-h-[40px] px-3.5 py-2 text-[14px]"
          >
            <Download className="h-4 w-4" />
            Export CSV
          </a>
        </div>
      </div>

      <div className="grid grid-cols-1 items-start gap-7 lg:grid-cols-[360px_1fr]">
        {/* Left Inbox List */}
        <div
          className="surface-panel max-h-[calc(100vh-220px)] space-y-2.5 overflow-y-auto p-4 lg:sticky lg:top-0"
          data-tour="hitl-inbox"
        >
          <div className="px-2 py-1 text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
            Approval Inbox ({items.length})
          </div>
          {loadingQueue ? (
            <CubeLoader size="sm" label="Loading HITL queue..." />
          ) : items.length === 0 ? (
            <p className="p-4 text-[15px] text-[#9AA4B5]">No HITL items match this filter.</p>
          ) : (
            items.map((item) => {
              const selected = selectedId === item.hitl_item_id;
              const canDismiss = item.status === "pending" || item.status === "rejected";
              const isConfirming = confirmDismissId === item.hitl_item_id;
              return (
                <div
                  key={item.hitl_item_id}
                  onClick={() => setSelectedId(item.hitl_item_id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedId(item.hitl_item_id);
                    }
                  }}
                  className={`relative w-full cursor-pointer space-y-2 rounded-lg p-4 text-left transition ${
                    selected ? "glass-card-active" : "surface-card"
                  }`}
                >
                  {selected && (
                    <span className="absolute bottom-3 left-0 top-3 w-[2.5px] rounded-r bg-[#34D399]" />
                  )}
                  <div className="flex items-center justify-between gap-2">
                    <span className="tabular-nums text-[16px] font-semibold text-[#F5F7FA]">
                      {item.pr_number > 0 ? `PR #${item.pr_number}` : "Local / Commit"}
                    </span>
                    {renderStatusPill(item.status)}
                  </div>
                  <div className="truncate font-mono text-[13.5px] text-[#9AA4B5]">
                    {formatRepoSlug(item.repo_url)}
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-0.5">
                    <span className="tabular-nums font-mono text-[13px] text-[#8B95A7]">
                      {item.total_findings} findings · {item.hallucination_flags} stripped
                    </span>
                    {canDismiss && !isConfirming && (
                      <button
                        type="button"
                        title="Dismiss stale item"
                        onClick={(e) => {
                          e.stopPropagation();
                          setConfirmDismissId(item.hitl_item_id);
                        }}
                        className="rounded p-1 text-[#8B95A7] opacity-60 transition hover:bg-white/[0.06] hover:text-rose-400 hover:opacity-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                    {isConfirming && (
                      <div
                        className="flex items-center gap-1.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <button
                          type="button"
                          onClick={() => void handleDismiss(item.hitl_item_id)}
                          className="rounded border border-rose-400/35 bg-[#201317] px-2 py-0.5 text-[12px] font-medium text-rose-300 hover:bg-[#2B171D]"
                        >
                          Dismiss?
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDismissId(null)}
                          className="rounded border border-white/[0.1] px-1.5 py-0.5 text-[12px] text-[#9AA4B5] hover:text-[#F5F7FA]"
                        >
                          Cancel
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Right Detail + Inspection Tabs */}
        <div className="surface-panel min-w-0 space-y-6 p-7">
          {loadingDetail ? (
            <CubeLoader size="md" label="Loading PR diff & audit context..." />
          ) : !detail ? (
            <div className="py-16 text-center text-[15.5px] text-[#9AA4B5]">
              Select an item from the approval inbox to inspect findings, patch, and diff.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h3 className="flex flex-wrap items-center gap-2 text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA]">
                    <span>
                      {formatRepoSlug(detail.review.repo_url)}
                      {detail.review.pr_number > 0 ? ` · PR #${detail.review.pr_number}` : ""}
                    </span>
                    {detail.review.repo_url.startsWith("http") && (
                      <a
                        href={detail.review.repo_url}
                        target="_blank"
                        rel="noreferrer"
                        title="Open on GitHub"
                        className="text-[#8B95A7] transition hover:text-[#F5F7FA]"
                      >
                        <ExternalLink className="h-4 w-4" />
                      </a>
                    )}
                  </h3>
                  <p className="tabular-nums mt-1 font-mono text-[13.5px] text-[#8B95A7]">
                    thread:{detail.hitl_item.thread_id} · status:{detail.hitl_item.status}
                  </p>
                </div>
                <div className="tabular-nums flex flex-wrap items-center gap-2.5">
                  {renderDiffBadge(diffSource, fallbackReason)}
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#34D399]">
                    <ShieldCheck className="h-4 w-4" />
                    {detail.review.total_findings} Verified
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-400/30 bg-[#1E1910] px-3 py-1 text-[13px] font-medium text-amber-300">
                    <AlertTriangle className="h-4 w-4" />
                    {detail.review.hallucination_flags} Stripped
                  </span>
                  {revisionCount > 0 && (
                    <span className="rounded-md border border-white/[0.12] bg-[#171B24] px-3 py-1 text-[13px] font-medium text-[#F5F7FA]">
                      Revision #{revisionCount}
                    </span>
                  )}
                </div>
              </div>

              {/* Flush Underline Inspection Tabs */}
              <div className="flex items-center gap-6 overflow-x-auto whitespace-nowrap border-b border-white/[0.08]">
                <button
                  type="button"
                  onClick={() => setDetailTab("findings")}
                  className={`-mb-px border-b-2 pb-3 text-[15px] font-medium transition ${
                    detailTab === "findings"
                      ? "border-[#34D399] text-[#F5F7FA]"
                      : "border-transparent text-[#9AA4B5] hover:text-[#F5F7FA]"
                  }`}
                >
                  Findings & Guard ({verifiedFindings.length})
                </button>
                <button
                  type="button"
                  onClick={() => setDetailTab("patch")}
                  className={`-mb-px border-b-2 pb-3 text-[15px] font-medium transition ${
                    detailTab === "patch"
                      ? "border-[#34D399] text-[#F5F7FA]"
                      : "border-transparent text-[#9AA4B5] hover:text-[#F5F7FA]"
                  }`}
                >
                  Auto-Fix Patch
                </button>
                <button
                  type="button"
                  onClick={() => setDetailTab("diff")}
                  className={`-mb-px border-b-2 pb-3 text-[15px] font-medium transition ${
                    detailTab === "diff"
                      ? "border-[#34D399] text-[#F5F7FA]"
                      : "border-transparent text-[#9AA4B5] hover:text-[#F5F7FA]"
                  }`}
                >
                  Unified Diff
                </button>
                <button
                  type="button"
                  onClick={() => setDetailTab("trace")}
                  className={`-mb-px border-b-2 pb-3 text-[15px] font-medium transition ${
                    detailTab === "trace"
                      ? "border-[#34D399] text-[#F5F7FA]"
                      : "border-transparent text-[#9AA4B5] hover:text-[#F5F7FA]"
                  }`}
                >
                  Agent Trace ({traceCount})
                </button>
              </div>

              {revising ? (
                <CubeLoader size="sm" label="AI is revising patch based on your critique..." />
              ) : (
                <>
                  {detailTab === "findings" && (
                    <div className="max-h-[440px] space-y-4 overflow-auto pr-1">
                      {strippedReasons.length > 0 && (
                        <div className="rounded-lg border border-amber-400/25 bg-[#1E1910] p-4 text-[14.5px] text-amber-200">
                          <div className="font-semibold text-amber-300">
                            Stripped Hallucinations ({strippedReasons.length})
                          </div>
                          <ul className="mt-2 list-disc space-y-1 pl-5 text-[13.5px] leading-6">
                            {strippedReasons.map((r, i) => (
                              <li key={i}>
                                <InlineMarkdown text={safeString(r)} />
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {verifiedFindings.length === 0 ? (
                        <div className="py-4 text-[15.5px] text-[#B6BFCF]">
                          No verified findings reported.
                        </div>
                      ) : (
                        <div className="divide-y divide-white/[0.07]">
                          {verifiedFindings.map((f, idx) => (
                            <div key={idx} className="space-y-2 py-4 first:pt-0 last:pb-0">
                              <div className="flex flex-wrap items-center gap-2.5 text-[13px]">
                                <span className="rounded-md border border-white/[0.1] bg-[#141821] px-2.5 py-0.5 font-medium uppercase text-[#B6BFCF]">
                                  {safeString(f?.severity, "medium")}
                                </span>
                                <span className="tabular-nums font-mono text-[14px] text-[#F5F7FA]">
                                  {safeString(f?.file ?? f?.file_path, "unknown")}:
                                  {String(f?.line ?? f?.line_number ?? 0)}
                                </span>
                              </div>
                              <p className="text-[15.5px] leading-relaxed text-[#B6BFCF]">
                                <InlineMarkdown text={safeString(f?.message ?? f?.description)} />
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {detailTab === "patch" && (
                    <div className="space-y-3">
                      {patchPassed && (
                        <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#34D399]">
                          <ShieldCheck className="h-4 w-4" />
                          Verified by AST & Security Guard
                        </span>
                      )}
                      <pre className="scroll-code max-h-96 overflow-auto rounded-lg border border-white/[0.08] bg-[#0C0E13] p-5 font-mono text-[14px] leading-[1.75] text-[#34D399]">
                        {proposedPatch || "No patch generated."}
                      </pre>
                    </div>
                  )}

                  {detailTab === "diff" && (
                    <div className="scroll-code max-h-[440px] overflow-x-auto overflow-y-auto rounded-lg border border-white/[0.08] bg-[#0C0E13] py-2 font-mono text-[14px] leading-[1.75]">
                      {diffLines.map((line, idx) => {
                        const cls = line.startsWith("+")
                          ? "bg-emerald-500/[0.10] text-emerald-300"
                          : line.startsWith("-")
                            ? "bg-rose-500/[0.10] text-rose-300"
                            : line.startsWith("@@")
                              ? "bg-white/[0.04] text-[#B6BFCF]"
                              : "text-[#9AA4B5]";
                        return (
                          <div key={idx} className={`flex min-w-max whitespace-pre px-4 py-0.5 ${cls}`}>
                            <span className="tabular-nums mr-3 w-12 shrink-0 select-none pr-3 text-right text-[#6B7487]">
                              {idx + 1}
                            </span>
                            <span>{line || " "}</span>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {detailTab === "trace" && (
                    <div className="max-h-96 divide-y divide-white/[0.07] overflow-auto rounded-lg border border-white/[0.08] bg-[#0C0E13]">
                      {nodeTrace.length > 0 && (
                        <div className="space-y-2 p-4">
                          <div className="text-[12.5px] font-medium uppercase tracking-[0.06em] text-[#8B95A7]">
                            Executed Graph Nodes ({nodeTrace.length})
                          </div>
                          <div className="flex flex-wrap gap-2">
                            {nodeTrace.map((node, i) => (
                              <span
                                key={`${node}-${i}`}
                                className="rounded-md border border-white/[0.09] bg-[#141821] px-2.5 py-1 font-mono text-[12.5px] text-[#B6BFCF]"
                              >
                                {i + 1}. {node}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                      {toolTrace.map((tc, i) => (
                        <div key={i} className="space-y-1.5 p-4 font-mono text-[13.5px]">
                          <div className="flex justify-between text-[#F5F7FA]">
                            <span>{safeString(tc?.tool_name, "tool")}</span>
                            <span className="tabular-nums text-[#8B95A7]">
                              {Number(tc?.latency_ms ?? 0)} ms
                            </span>
                          </div>
                          <div className="truncate text-[#34D399]">
                            {safeString(tc?.result_summary)}
                          </div>
                        </div>
                      ))}
                      {revisionHistory.map((rev, i) => (
                        <div
                          key={`rev-${i}`}
                          className="space-y-1 p-4 text-[14px] text-[#F5F7FA]"
                        >
                          <div className="font-semibold">
                            Revision #{rev.revision} ({rev.trigger})
                          </div>
                          {rev.feedback && (
                            <div className="text-[#B6BFCF]">
                              Feedback: <InlineMarkdown text={rev.feedback} />
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}

              {detail.hitl_item.status === "pending" && (
                <div
                  className="space-y-4 border-t border-white/[0.08] pt-6"
                  data-tour="hitl-actions"
                >
                  <div className="flex flex-wrap gap-2">
                    {CRITIQUE_CHIPS.map((chip) => (
                      <button
                        key={chip}
                        type="button"
                        onClick={() => setNote(chip)}
                        className="rounded-md border border-white/[0.09] bg-[#141821] px-3 py-1.5 text-[13px] text-[#B6BFCF] transition hover:border-white/[0.2] hover:text-[#F5F7FA]"
                      >
                        {chip}
                      </button>
                    ))}
                  </div>
                  <textarea
                    rows={3}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Reviewer note or revision critique (required for Oppose & Ask AI to Revise)..."
                    className="glass-input min-h-[96px] w-full text-[15px]"
                  />
                  <div className="flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleDecision("approved")}
                      className="btn-primary h-11 min-h-[44px]"
                    >
                      <Check className="h-4 w-4" />
                      Approve & Post
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleDecision("revise")}
                      className="btn-accent-outline h-11 min-h-[44px]"
                    >
                      <RotateCcw className="h-4 w-4" />
                      Oppose & Ask AI to Revise
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleDecision("rejected")}
                      className="btn-danger h-11 min-h-[44px]"
                    >
                      <X className="h-4 w-4" />
                      Reject
                    </button>
                  </div>
                </div>
              )}

              {feedback && (
                <div className="rounded-lg border border-emerald-400/30 bg-[#101E1A] px-5 py-3.5 text-[15px] text-[#F5F7FA]">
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
