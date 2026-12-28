import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import {
  Play,
  Sparkles,
  ShieldAlert,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  Copy,
  Check,
  X,
  AlertCircle,
  Wrench,
  ShieldCheck,
  Plus,
  Upload,
  RotateCcw,
  Terminal,
} from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { InlineMarkdown } from "../components/InlineMarkdown";
import {
  formatLatency,
  formatRepoSlug,
  safeArray,
  safeLower,
  safeString,
} from "../utils/safe";
import type {
  CapabilityTier,
  RAGQueryResponse,
  RetrievedChunk,
  ReviewDetailResponse,
} from "../types/api";

interface ReviewWorkspaceProps {
  selectedTier: CapabilityTier;
  prefill?: { repoUrl: string; prNumber: string } | null;
  onClearPrefill?: () => void;
  onNavigateToHitl: () => void;
}

interface StreamLogEntry {
  ts: string;
  tag: string;
  message: string;
}

const WORKFLOW_STEPS = [
  { id: "fetch_pr_and_docs", label: "Fetch PR & Diff" },
  { id: "index_and_retrieve_rag", label: "Hybrid RAG Docs" },
  { id: "static_precheck", label: "Static AST Pre-Check" },
  { id: "llm_code_and_docs_review", label: "LLM Code & Docs Review" },
  { id: "hallucination_and_eval_guard", label: "Hallucination Guard" },
  { id: "generate_fix_patch", label: "Generate Fix Patch" },
  { id: "validate_fix_patch", label: "Validate Fix Patch (Reflexion)" },
  { id: "hitl_approval_gate", label: "HITL Approval Gate" },
];

const STARTER_PROMPTS = [
  "What triggers ERR_AUTH_401?",
  "Explain HITL approval_token policy",
  "What non-root Docker user is required?",
];

const EXAMPLE_PRESETS = [
  {
    label: "Sample Security PR (#42)",
    repoUrl: "sample://mergeguard/demo",
    prNumber: "42",
    fallback: true,
  },
  {
    label: "FastAPI Real PR (#17048)",
    repoUrl: "https://github.com/fastapi/fastapi/pull/17048",
    prNumber: "17048",
    fallback: false,
  },
  {
    label: "MergeGuard Commit Diff",
    repoUrl:
      "https://github.com/Shrenik811rp/mergegaurdai/commit/552e27d0212983cbe69879b54cb7b82149292746",
    prNumber: "",
    fallback: false,
  },
];

function severityBadge(severity: unknown) {
  const s = safeLower(severity, "medium");
  if (s === "critical" || s === "high") {
    return "border-rose-400/25 bg-[#201317] text-[#FDA4AF]";
  }
  if (s === "medium") {
    return "border-amber-400/25 bg-[#1E1910] text-amber-300";
  }
  return "border-white/[0.1] bg-[#171B24] text-[#B6BFCF]";
}

function renderDiffSourceBadge(source: unknown, reason: unknown) {
  const src = safeLower(source, "github_api");
  const reasonText = safeString(reason);
  if (src === "local_watcher") {
    return (
      <span className="rounded-md border border-white/[0.14] bg-[#171B24] px-3 py-1 text-[13px] font-medium text-[#B6BFCF]">
        Local Watcher Diff
      </span>
    );
  }
  if (src === "github_diff_fallback") {
    return (
      <span className="rounded-md border border-sky-400/30 bg-[#101C24] px-3 py-1 text-[13px] font-medium text-[#7DD3FC]">
        Live GitHub Diff (via .diff fallback)
      </span>
    );
  }
  if (src === "sample_fallback") {
    return (
      <span className="rounded-md border border-amber-400/30 bg-[#1E1910] px-3 py-1 text-[13px] font-medium text-amber-300">
        Demo Fallback Diff{reasonText ? ` — ${reasonText}` : ""}
      </span>
    );
  }
  return (
    <span className="rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#34D399]">
      Live GitHub Diff
    </span>
  );
}

export function ReviewWorkspace({
  selectedTier,
  prefill,
  onClearPrefill,
  onNavigateToHitl,
}: ReviewWorkspaceProps) {
  const [repoUrl, setRepoUrl] = useState("sample://mergeguard/demo");
  const [prNumberStr, setPrNumberStr] = useState("42");
  const [allowFallback, setAllowFallback] = useState(true);
  const [running, setRunning] = useState(false);
  const [reviewId, setReviewId] = useState<string | null>(null);
  const [completedNodes, setCompletedNodes] = useState<string[]>([]);
  const [activeNode, setActiveNode] = useState<string | null>(null);
  const [activeMessage, setActiveMessage] = useState<string>("");
  const [stageElapsedMs, setStageElapsedMs] = useState<number>(0);
  const [nodeSummaries, setNodeSummaries] = useState<Record<string, string>>({});
  const [nodeDetails, setNodeDetails] = useState<Record<string, Record<string, unknown>>>({});
  const [expandedStages, setExpandedStages] = useState<Record<string, boolean>>({});
  const [streamLogs, setStreamLogs] = useState<StreamLogEntry[]>([]);
  const [streamLogOpen, setStreamLogOpen] = useState(true);
  const [streamStatus, setStreamStatus] = useState<string>("idle");
  const [reviewDetail, setReviewDetail] = useState<ReviewDetailResponse | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewErrorCode, setReviewErrorCode] = useState<string | null>(null);
  const [reviewRetryAfterSec, setReviewRetryAfterSec] = useState<number | null>(null);
  const [prValidationHint, setPrValidationHint] = useState<string | null>(null);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const [copiedPatch, setCopiedPatch] = useState(false);
  const [toolTraceOpen, setToolTraceOpen] = useState(false);
  const [reviseNote, setReviseNote] = useState("");
  const [hitlSubmitting, setHitlSubmitting] = useState(false);
  const [hitlFeedback, setHitlFeedback] = useState<string | null>(null);

  const [ragQuery, setRagQuery] = useState(STARTER_PROMPTS[0]);
  const [ragLoading, setRagLoading] = useState(false);
  const [ragResult, setRagResult] = useState<RAGQueryResponse | null>(null);
  const [ragError, setRagError] = useState<string | null>(null);
  const [expandedChunk, setExpandedChunk] = useState<RetrievedChunk | null>(null);
  const [docCount, setDocCount] = useState<number | null>(null);
  const [ingestOpen, setIngestOpen] = useState(false);
  const [docKey, setDocKey] = useState("custom/RUNBOOK.md");
  const [docFileName, setDocFileName] = useState("RUNBOOK.md");
  const [docContent, setDocContent] = useState("");
  const [ingesting, setIngesting] = useState(false);
  const [ingestMsg, setIngestMsg] = useState<string | null>(null);
  const [ingestErr, setIngestErr] = useState<string | null>(null);

  const runStartRef = useRef<number>(0);
  const stageStartRef = useRef<number>(0);
  const logBoxRef = useRef<HTMLDivElement>(null);

  const refreshDocCount = useCallback(async () => {
    try {
      const res = await apiClient.listRagDocuments();
      setDocCount(res.count);
    } catch {
      // Ignore transient doc-count fetch errors
    }
  }, []);

  useEffect(() => {
    void refreshDocCount();
  }, [refreshDocCount]);

  useEffect(() => {
    if (!running || !activeNode) return;
    const id = window.setInterval(() => {
      setStageElapsedMs(Date.now() - stageStartRef.current);
    }, 100);
    return () => window.clearInterval(id);
  }, [running, activeNode]);

  useEffect(() => {
    if (logBoxRef.current) {
      logBoxRef.current.scrollTop = logBoxRef.current.scrollHeight;
    }
  }, [streamLogs]);

  const handleRepoUrlChange = useCallback((nextUrl: string) => {
    setRepoUrl(nextUrl);
    setPrValidationHint(null);
    const trimmed = nextUrl.trim();
    const pullMatch = trimmed.match(/\/pull\/(\d+)/);
    const commitMatch = trimmed.match(/\/commit\/([0-9a-fA-F]{7,40})/);
    if (pullMatch) {
      setPrNumberStr(pullMatch[1]);
      setAllowFallback(false);
    } else if (commitMatch) {
      setPrNumberStr("");
      setAllowFallback(false);
    } else if (trimmed.startsWith("sample://")) {
      setAllowFallback(true);
    } else if (trimmed.startsWith("http")) {
      setAllowFallback(false);
    }
  }, []);

  useEffect(() => {
    if (!prefill) return;
    setRepoUrl(prefill.repoUrl);
    setPrNumberStr(prefill.prNumber);
    setAllowFallback(prefill.repoUrl.startsWith("sample://"));
    onClearPrefill?.();
  }, [prefill, onClearPrefill]);

  const formatElapsedTag = () => {
    const sec = ((Date.now() - runStartRef.current) / 1000).toFixed(1);
    return `${sec.padStart(5, "0")}s`;
  };

  const isCommitUrl = /\/commit\/[0-9a-fA-F]{7,40}/.test(repoUrl.trim());
  const isPullUrl = /\/pull\/\d+/.test(repoUrl.trim());
  const isSampleUrl = repoUrl.trim().startsWith("sample://");

  const handleStartReview = async (overrides?: {
    repoUrl?: string;
    prNumberStr?: string;
    allowFallback?: boolean;
  }) => {
    const targetUrl = (overrides?.repoUrl ?? repoUrl).trim();
    const targetPrStr = (overrides?.prNumberStr ?? prNumberStr).trim();
    const targetFallback = overrides?.allowFallback ?? allowFallback;
    const targetIsCommit = /\/commit\/[0-9a-fA-F]{7,40}/.test(targetUrl);
    const targetIsPull = /\/pull\/\d+/.test(targetUrl);
    const targetIsSample = targetUrl.startsWith("sample://");

    if (!targetIsSample && !targetIsCommit && !targetIsPull && !targetPrStr) {
      setPrValidationHint(
        "Enter a PR # or paste a full /pull/<num> or /commit/<sha> GitHub URL."
      );
      return;
    }
    setPrValidationHint(null);

    runStartRef.current = Date.now();
    stageStartRef.current = Date.now();
    setRunning(true);
    setReviewError(null);
    setReviewErrorCode(null);
    setReviewRetryAfterSec(null);
    setHitlFeedback(null);
    setCompletedNodes([]);
    setActiveNode("fetch_pr_and_docs");
    setActiveMessage("Starting LangGraph review run...");
    setStageElapsedMs(0);
    setNodeSummaries({});
    setNodeDetails({});
    setExpandedStages({});
    setStreamLogs([{ ts: "00.0s", tag: "INIT", message: `Triggering review on ${targetUrl}` }]);
    setStreamLogOpen(true);
    setReviewDetail(null);
    setStreamStatus("starting");

    const parsedPr = targetPrStr ? Number.parseInt(targetPrStr, 10) : 0;
    try {
      const started = await apiClient.startReview({
        repo_url: targetUrl,
        pr_number: Number.isFinite(parsedPr) && parsedPr >= 0 ? parsedPr : 1,
        model_tier: selectedTier,
        use_sample_fallback: targetFallback,
      });
      setReviewId(started.review_id);
      setStreamStatus("streaming");

      const es = new EventSource(apiClient.reviewStreamUrl(started.review_id));

      es.addEventListener("node_started", (ev: MessageEvent) => {
        const parsed = JSON.parse(ev.data) as { node?: string; active_message?: string };
        if (parsed.node) {
          stageStartRef.current = Date.now();
          setStageElapsedMs(0);
          setActiveNode(parsed.node);
          setActiveMessage(safeString(parsed.active_message));
          setStreamLogs((prev) => [
            ...prev,
            {
              ts: formatElapsedTag(),
              tag: parsed.node!.toUpperCase(),
              message: safeString(parsed.active_message, `Running ${parsed.node}`),
            },
          ]);
        }
      });

      es.addEventListener("node_update", (ev: MessageEvent) => {
        const parsed = JSON.parse(ev.data) as {
          node?: string;
          summary?: string;
          details?: Record<string, unknown>;
        };
        if (parsed.node) {
          const nodeName = parsed.node;
          setCompletedNodes((prev) => (prev.includes(nodeName) ? prev : [...prev, nodeName]));
          if (parsed.summary) {
            setNodeSummaries((prev) => ({ ...prev, [nodeName]: parsed.summary! }));
            setStreamLogs((prev) => [
              ...prev,
              { ts: formatElapsedTag(), tag: "DONE", message: parsed.summary! },
            ]);
          }
          if (parsed.details) {
            setNodeDetails((prev) => ({ ...prev, [nodeName]: parsed.details! }));
          }
        }
      });

      es.addEventListener("hitl_paused", () => {
        setStreamStatus("paused_for_human");
        setActiveNode(null);
        setActiveMessage("");
        setCompletedNodes((prev) =>
          prev.includes("hitl_approval_gate") ? prev : [...prev, "hitl_approval_gate"]
        );
        setStreamLogs((prev) => [
          ...prev,
          { ts: formatElapsedTag(), tag: "HITL", message: "Paused for human approval" },
        ]);
        setRunning(false);
        es.close();
        void apiClient.getReviewDetail(started.review_id).then(setReviewDetail);
      });

      es.addEventListener("completed", () => {
        setStreamStatus("completed");
        setActiveNode(null);
        setRunning(false);
        es.close();
        void apiClient.getReviewDetail(started.review_id).then(setReviewDetail);
      });

      es.addEventListener("error", (ev: Event) => {
        let message = "Stream connection failed or review execution errored.";
        let errorCode: string | null = null;
        let retryAfterSec: number | null = null;
        if ("data" in ev && typeof (ev as MessageEvent).data === "string" && (ev as MessageEvent).data) {
          try {
            const parsed = JSON.parse((ev as MessageEvent).data) as {
              error?: string;
              error_code?: string;
              retry_after_sec?: number;
            };
            if (parsed.error) {
              message = parsed.error;
            }
            if (parsed.error_code) {
              errorCode = parsed.error_code;
            }
            if (typeof parsed.retry_after_sec === "number") {
              retryAfterSec = parsed.retry_after_sec;
            }
          } catch {
            // Keep default message
          }
        }
        setReviewError(message);
        setReviewErrorCode(errorCode);
        setReviewRetryAfterSec(retryAfterSec);
        setStreamLogs((prev) => [...prev, { ts: formatElapsedTag(), tag: "ERR", message }]);
        setStreamStatus("error");
        setActiveNode(null);
        setRunning(false);
        es.close();
      });
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Failed to start review");
      setStreamStatus("error");
      setActiveNode(null);
      setRunning(false);
    }
  };

  const handleCopyFix = async (idx: number, code: string) => {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedIndex(idx);
      setTimeout(() => setCopiedIndex((cur) => (cur === idx ? null : cur)), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  const handleCopyPatch = async (patch: string) => {
    try {
      await navigator.clipboard.writeText(patch);
      setCopiedPatch(true);
      setTimeout(() => setCopiedPatch(false), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  const handleWorkspaceHitlDecision = async (decision: "approved" | "rejected" | "revise") => {
    const pendingItem = safeArray(reviewDetail?.hitl_items).find(
      (h) => safeLower(h?.status) === "pending"
    );
    if (!pendingItem || !reviewId) return;
    if (decision === "revise" && !reviseNote.trim()) {
      setReviewError("Please enter a critique/instruction before asking the AI to revise.");
      return;
    }
    setHitlSubmitting(true);
    setHitlFeedback(null);
    setReviewError(null);
    try {
      const noteToSend =
        decision === "revise"
          ? reviseNote.trim()
          : `Submitted from Review Workspace (${decision})`;
      const res = await apiClient.submitHitlDecision(
        pendingItem.hitl_item_id,
        decision,
        noteToSend
      );
      if (decision === "revise") {
        setReviseNote("");
        setHitlFeedback(
          `AI revised the patch (Revision #${res.revision_count ?? 1}) and re-verified it.`
        );
      } else {
        setHitlFeedback(
          `PR review ${res.decision} (${res.review_status})${
            res.approval_token ? ` · token ${res.approval_token.slice(0, 12)}...` : ""
          }`
        );
        setStreamStatus(res.review_status);
      }
      const updated = await apiClient.getReviewDetail(reviewId);
      setReviewDetail(updated);
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Failed to submit HITL decision");
    } finally {
      setHitlSubmitting(false);
    }
  };

  const handleRagQuery = async (queryText?: string) => {
    const q = safeString(queryText ?? ragQuery).trim();
    if (!q) return;
    setRagQuery(q);
    setRagLoading(true);
    setRagError(null);
    setExpandedChunk(null);
    try {
      const res = await apiClient.queryRag(q, 5);
      setRagResult(res);
    } catch (err) {
      setRagError(err instanceof Error ? err.message : "RAG query failed");
    } finally {
      setRagLoading(false);
    }
  };

  const handleFileUpload = (ev: ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    setDocFileName(file.name);
    setDocKey(`custom/${file.name}`);
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setDocContent(reader.result);
      }
    };
    reader.readAsText(file);
  };

  const handleIngestDoc = async () => {
    if (!docKey.trim() || !docFileName.trim() || !docContent.trim()) {
      setIngestErr("Doc key, file name, and Markdown content are required.");
      return;
    }
    setIngesting(true);
    setIngestErr(null);
    setIngestMsg(null);
    try {
      const res = await apiClient.ingestRagDocument({
        doc_key: docKey.trim(),
        file_name: docFileName.trim(),
        content: docContent,
      });
      setIngestMsg(
        `Indexed ${res.chunk_count} chunks into Postgres pgvector + MongoDB (${res.status})`
      );
      await refreshDocCount();
    } catch (err) {
      setIngestErr(err instanceof Error ? err.message : "Document ingestion failed");
    } finally {
      setIngesting(false);
    }
  };

  const verifiedFindings = safeArray(reviewDetail?.agent_trace?.verified_findings);
  const toolCallTrace = safeArray(reviewDetail?.agent_trace?.tool_call_trace);
  const strippedReasons = safeArray(reviewDetail?.agent_trace?.hallucination_reasons);
  const proposedPatch = safeString(reviewDetail?.agent_trace?.proposed_patch);
  const patchPassed = Boolean(reviewDetail?.agent_trace?.patch_validation_passed);
  const patchRetries = Number(reviewDetail?.agent_trace?.patch_retry_count ?? 0);
  const revisionCount = Number(reviewDetail?.agent_trace?.revision_count ?? 0);
  const diffSource =
    reviewDetail?.agent_trace?.diff_source ??
    reviewDetail?.pr_diff?.pr_payload?.source ??
    "github_api";
  const fallbackReason =
    reviewDetail?.agent_trace?.fallback_reason ??
    reviewDetail?.pr_diff?.pr_payload?.fallback_reason ??
    null;
  const pendingHitl = safeArray(reviewDetail?.hitl_items).find(
    (h) => safeLower(h?.status) === "pending"
  );
  const changedFiles = safeArray(reviewDetail?.pr_diff?.pr_payload?.files);
  const ragCitations = safeArray(ragResult?.citations);

  const renderStageRow = (step: { id: string; label: string }) => {
    const done = completedNodes.includes(step.id);
    const isNext = running && activeNode === step.id;
    const isReadyForReview =
      step.id === "hitl_approval_gate" && streamStatus === "paused_for_human";
    const stepSummary = nodeSummaries[step.id];
    const details = nodeDetails[step.id];
    const isExpanded = Boolean(expandedStages[step.id]);

    return (
      <div
        key={step.id}
        onClick={() => {
          if (done || details) {
            setExpandedStages((prev) => ({ ...prev, [step.id]: !prev[step.id] }));
          }
        }}
        className={`rounded-lg px-5 py-4 transition-colors ${
          done || details ? "cursor-pointer" : ""
        } ${isNext || isReadyForReview ? "glass-card-active" : "surface-card"}`}
      >
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            {done && !isReadyForReview ? (
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-emerald-400/15 text-[#34D399]">
                <Check className="h-3.5 w-3.5" />
              </span>
            ) : isNext || isReadyForReview ? (
              <span className="h-2.5 w-2.5 shrink-0 animate-pulse rounded-full bg-[#34D399]" />
            ) : (
              <span className="h-2.5 w-2.5 shrink-0 rounded-full border border-white/25" />
            )}
            <span className="text-[16px] font-medium text-[#F5F7FA]">{step.label}</span>
            {step.id === "validate_fix_patch" && patchRetries > 0 && (
              <span className="rounded-md border border-amber-400/30 bg-[#1E1910] px-2.5 py-0.5 font-mono text-[13px] text-amber-300">
                {patchRetries} retry
              </span>
            )}
          </div>

          <div className="flex items-center gap-2.5">
            {isNext && (
              <span className="tabular-nums font-mono text-[13.5px] text-[#34D399]">
                {formatLatency(stageElapsedMs)}
              </span>
            )}
            {isReadyForReview ? (
              <span className="rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#34D399]">
                Ready for Review
              </span>
            ) : isNext ? (
              <span className="rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#6EE7B7]">
                Running
              </span>
            ) : done ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#0C0E13] px-3 py-1 text-[13px] font-medium text-[#B6BFCF]">
                Completed
                {details &&
                  (isExpanded ? (
                    <ChevronDown className="h-3.5 w-3.5" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5" />
                  ))}
              </span>
            ) : (
              <span className="rounded-md border border-white/[0.06] bg-[#0C0E13]/70 px-3 py-1 text-[13px] text-[#8B95A7]">
                Queued
              </span>
            )}
          </div>
        </div>

        {isNext && activeMessage && (
          <div className="mt-2 pl-8 text-[14.5px] leading-relaxed text-[#6EE7B7]">
            {activeMessage}
          </div>
        )}

        {!isNext && stepSummary && (
          <div className="mt-2 pl-8 text-[14.5px] leading-relaxed text-[#B6BFCF]">
            {stepSummary}
          </div>
        )}

        {isExpanded && details && (
          <div className="mt-3 ml-8 rounded-lg border border-white/[0.08] bg-[#0C0E13] p-4 font-mono text-[13.5px] leading-7 text-[#B6BFCF]">
            <pre className="overflow-x-auto whitespace-pre-wrap">
              {JSON.stringify(details, null, 2)}
            </pre>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-8">
      {/* Top PR Command Bar */}
      <section className="surface-panel space-y-5 p-6 sm:p-7" data-tour="pr-input">
        <div className="flex flex-wrap items-end gap-4">
          <div className="min-w-[260px] flex-1">
            <label
              htmlFor="pr-repo-url"
              className="mb-2 block text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]"
            >
              GitHub PR / Commit URL or Repo
            </label>
            <input
              id="pr-repo-url"
              name="repo_url"
              type="text"
              value={repoUrl}
              onChange={(e) => handleRepoUrlChange(e.target.value)}
              placeholder="https://github.com/owner/repo/pull/123 or sample://mergeguard/demo"
              className="glass-input h-12 w-full font-mono text-[15.5px]"
            />
          </div>
          <div className="w-36">
            <label
              htmlFor="pr-number"
              className="mb-2 block text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]"
            >
              {isCommitUrl ? "PR # (Optional)" : "PR #"}
            </label>
            <input
              id="pr-number"
              name="pr_number"
              type="text"
              inputMode="numeric"
              disabled={isCommitUrl}
              value={prNumberStr}
              onChange={(e) => {
                const digitsOnly = e.target.value.replace(/[^0-9]/g, "");
                setPrNumberStr(digitsOnly);
                setPrValidationHint(null);
              }}
              placeholder={isCommitUrl ? "N/A (commit)" : "e.g. 42"}
              className="glass-input tabular-nums h-12 w-full font-mono text-[15.5px] disabled:opacity-50"
            />
          </div>
          <button
            type="button"
            data-tour="run-review"
            onClick={() => void handleStartReview()}
            disabled={running}
            className="btn-primary h-12 px-6 text-[15.5px]"
          >
            <Play className="h-4 w-4" />
            {running ? "Streaming..." : "Run Review"}
          </button>
        </div>

        {prValidationHint && !isPullUrl && !isSampleUrl && !isCommitUrl && (
          <div className="rounded-lg border border-amber-400/30 bg-[#1E1910] px-4 py-2.5 text-[14px] text-amber-200">
            {prValidationHint}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-white/[0.07] pt-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#8B95A7]">
              Examples:
            </span>
            {EXAMPLE_PRESETS.map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => {
                  setRepoUrl(preset.repoUrl);
                  setPrNumberStr(preset.prNumber);
                  setAllowFallback(preset.fallback);
                }}
                className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.1] bg-[#141821] px-3 py-1.5 text-[13.5px] font-medium text-[#B6BFCF] transition hover:border-white/[0.2] hover:text-[#F5F7FA]"
              >
                <Sparkles className="h-3.5 w-3.5 text-[#34D399]" />
                {preset.label}
              </button>
            ))}
          </div>

          <label className="inline-flex cursor-pointer items-center gap-2.5 text-[14px] text-[#B6BFCF]">
            <input
              type="checkbox"
              checked={allowFallback}
              onChange={(e) => setAllowFallback(e.target.checked)}
              className="h-4 w-4 accent-[#34D399]"
            />
            Allow demo fallback if GitHub rate-limits
          </label>
        </div>

        {reviewError && (
          <div className="space-y-3 rounded-lg border border-rose-400/25 bg-[#201317] px-5 py-4 text-[15px] text-rose-200">
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 font-semibold text-[#F5F7FA]">
                  <span>Pipeline Error</span>
                  {reviewRetryAfterSec !== null && reviewRetryAfterSec > 0 && (
                    <span className="rounded-md border border-rose-400/30 bg-[#2B171D] px-2.5 py-0.5 font-mono text-[12.5px] text-rose-200">
                      resets in ~
                      {reviewRetryAfterSec >= 60
                        ? `${Math.max(1, Math.round(reviewRetryAfterSec / 60))} min`
                        : `${reviewRetryAfterSec}s`}
                    </span>
                  )}
                </div>
                <div className="mt-1 text-[14.5px] leading-relaxed text-rose-200/95">
                  {reviewError}
                </div>
              </div>
            </div>
            {reviewErrorCode === "github_rate_limited" && (
              <div className="flex flex-wrap items-center gap-3 pl-8">
                <button
                  type="button"
                  onClick={() => {
                    setAllowFallback(true);
                    void handleStartReview({ allowFallback: true });
                  }}
                  className="btn-secondary min-h-[38px] px-3.5 py-1.5 text-[14px]"
                >
                  Run with Demo Fallback
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setRepoUrl("sample://mergeguard/demo");
                    setPrNumberStr("42");
                    setAllowFallback(true);
                    void handleStartReview({
                      repoUrl: "sample://mergeguard/demo",
                      prNumberStr: "42",
                      allowFallback: true,
                    });
                  }}
                  className="btn-accent-outline min-h-[38px] px-3.5 py-1.5 text-[14px]"
                >
                  Try Sample PR (#42)
                </button>
              </div>
            )}
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-[1.25fr_1fr]">
        {/* Left Pane: Glass-Box Live Pipeline Progress */}
        <section className="surface-panel space-y-5 p-6 sm:p-8">
          <div data-tour="pipeline-header" className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] pb-5">
              <div>
                <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
                  Glass-Box LangGraph Pipeline
                </h2>
                <p className="mt-1 font-mono text-[13.5px] text-[#8B95A7]">
                  {reviewId ? `run:${reviewId.slice(0, 8)} · ${streamStatus}` : "Awaiting trigger"}
                </p>
              </div>
              {reviewDetail && (
                <div className="tabular-nums flex flex-wrap items-center gap-2.5">
                  {renderDiffSourceBadge(diffSource, fallbackReason)}
                  <span className="rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#34D399]">
                    {reviewDetail.review.total_findings} verified
                  </span>
                  <span className="rounded-md border border-amber-400/30 bg-[#1E1910] px-3 py-1 text-[13px] font-medium text-amber-300">
                    {reviewDetail.review.hallucination_flags} stripped
                  </span>
                </div>
              )}
            </div>
            {WORKFLOW_STEPS.slice(0, 3).map((step) => renderStageRow(step))}
          </div>

          <div className="space-y-3">
            {WORKFLOW_STEPS.slice(3).map((step) => renderStageRow(step))}
          </div>

          {/* Live Agent Stream Log */}
          {streamLogs.length > 0 && (
            <div className="rounded-lg border border-white/[0.08] bg-[#0C0E13]">
              <button
                type="button"
                onClick={() => setStreamLogOpen((p) => !p)}
                className="flex w-full items-center justify-between px-5 py-3.5 text-[14px] font-medium text-[#B6BFCF]"
              >
                <span className="flex items-center gap-2.5">
                  <Terminal className="h-4 w-4 text-[#34D399]" />
                  Live Agent Stream Log ({streamLogs.length})
                </span>
                {streamLogOpen ? (
                  <ChevronDown className="h-4 w-4" />
                ) : (
                  <ChevronRight className="h-4 w-4" />
                )}
              </button>
              {streamLogOpen && (
                <div
                  ref={logBoxRef}
                  className="max-h-52 space-y-1.5 overflow-y-auto border-t border-white/[0.07] p-5 font-mono text-[13.5px] leading-7"
                >
                  {streamLogs.map((entry, idx) => (
                    <div key={idx} className="flex gap-2.5">
                      <span className="tabular-nums shrink-0 text-[#8B95A7]">[{entry.ts}]</span>
                      <span className="shrink-0 font-semibold text-[#34D399]">{entry.tag}</span>
                      <span className="text-[#F5F7FA]">→ {entry.message}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {streamStatus === "paused_for_human" && (
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-emerald-400/30 bg-[#101E1A] p-5">
              <div className="flex items-center gap-3 text-[15.5px] text-[#F5F7FA]">
                <ShieldAlert className="h-5 w-5 shrink-0 text-[#34D399]" />
                <span>Paused at HITL gate. Approve, reject, or ask AI to revise below.</span>
              </div>
              <button
                type="button"
                onClick={onNavigateToHitl}
                className="btn-secondary min-h-[38px] px-3.5 py-2 text-[14px]"
              >
                Open Full Diff in HITL Queue
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          )}

          {changedFiles.length > 0 && (
            <div className="space-y-2.5 border-t border-white/[0.08] pt-5">
              <div className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                Changed Files
              </div>
              <div className="divide-y divide-white/[0.07] rounded-lg border border-white/[0.08] bg-[#0C0E13]">
                {changedFiles.map((f, idx) => (
                  <div
                    key={`${safeString(f?.filename, "file")}-${idx}`}
                    className="flex items-center justify-between px-4 py-2.5 font-mono text-[13.5px]"
                  >
                    <span className="text-[#F5F7FA]">{safeString(f?.filename, "unknown")}</span>
                    <span className="tabular-nums font-semibold text-[#34D399]">
                      +{Number(f?.additions ?? 0)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Right Pane: Cited Technical Docs RAG + Interactive Ingestion */}
        <section className="surface-panel space-y-5 p-6 sm:p-7" data-tour="rag-panel">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] pb-5">
            <div>
              <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
                Cited Technical Docs Q&A
              </h2>
              <p className="mt-1 text-[14.5px] text-[#9AA4B5]">
                Hybrid pgvector + tsvector RRF retrieval
                {docCount !== null ? ` · ${docCount} indexed docs` : ""}
              </p>
            </div>

            <button
              type="button"
              onClick={() => setIngestOpen((prev) => !prev)}
              className="btn-secondary min-h-[38px] px-3.5 py-2 text-[14px]"
            >
              <Plus className="h-4 w-4 text-[#34D399]" />
              Ingest Technical Doc
            </button>
          </div>

          {ingestOpen && (
            <div className="space-y-4 rounded-lg border border-white/[0.1] bg-[#0C0E13] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                  Ingest Markdown / Text into pgvector + MongoDB
                </span>
                <label className="btn-secondary min-h-[38px] cursor-pointer px-3.5 py-2 text-[14px]">
                  <Upload className="h-4 w-4" />
                  Upload .md / .txt
                  <input
                    type="file"
                    accept=".md,.txt,.markdown"
                    onChange={handleFileUpload}
                    className="hidden"
                  />
                </label>
              </div>

              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                <input
                  type="text"
                  value={docKey}
                  onChange={(e) => setDocKey(e.target.value)}
                  placeholder="Doc key (e.g. custom/RUNBOOK.md)"
                  className="glass-input font-mono text-[14px]"
                />
                <input
                  type="text"
                  value={docFileName}
                  onChange={(e) => setDocFileName(e.target.value)}
                  placeholder="File name (e.g. RUNBOOK.md)"
                  className="glass-input font-mono text-[14px]"
                />
              </div>

              <textarea
                rows={4}
                value={docContent}
                onChange={(e) => setDocContent(e.target.value)}
                placeholder="# Runbook&#10;Paste Markdown content here or upload a file above..."
                className="glass-input w-full font-mono text-[14px] leading-7"
              />

              <div className="flex flex-wrap items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={() => void handleIngestDoc()}
                  disabled={ingesting}
                  className="btn-primary min-h-[38px] px-4 py-2 text-[14px]"
                >
                  {ingesting ? "Indexing..." : "Ingest & Embed"}
                </button>
                {ingestMsg && <span className="text-[14px] text-[#34D399]">{ingestMsg}</span>}
                {ingestErr && <span className="text-[14px] text-rose-300">{ingestErr}</span>}
              </div>
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            {STARTER_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                onClick={() => void handleRagQuery(prompt)}
                className="rounded-md border border-white/[0.1] bg-[#141821] px-3.5 py-2 text-[14.5px] text-[#B6BFCF] transition hover:border-white/[0.2] hover:text-[#F5F7FA]"
              >
                {prompt}
              </button>
            ))}
          </div>

          <div className="flex gap-3">
            <label htmlFor="rag-docs-query" className="sr-only">
              Technical documentation question
            </label>
            <input
              id="rag-docs-query"
              name="rag_query"
              type="text"
              value={ragQuery}
              onChange={(e) => setRagQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void handleRagQuery();
              }}
              placeholder="Ask about API_SPEC.md, SECURITY_POLICY.md, or README.md..."
              className="glass-input flex-1 text-[15.5px]"
            />
            <button
              type="button"
              onClick={() => void handleRagQuery()}
              disabled={ragLoading}
              className="btn-accent-outline shrink-0"
            >
              Ask Docs
            </button>
          </div>

          {ragError && (
            <div className="rounded-lg border border-rose-400/25 bg-[#201317] px-4 py-3 text-[14.5px] text-rose-200">
              {ragError}
            </div>
          )}

          {ragLoading ? (
            <CubeLoader
              size="md"
              label="Querying hybrid pgvector + BM25 index..."
              className="mt-6"
            />
          ) : (
            ragResult && (
              <div className="space-y-4 pt-2">
                <div className="tabular-nums flex flex-wrap items-center gap-2.5">
                  <span
                    className={`rounded-md border px-3 py-1 text-[13px] font-medium ${
                      ragResult.grounding_passed
                        ? "border-emerald-400/30 bg-[#101E1A] text-[#34D399]"
                        : "border-rose-400/30 bg-[#201317] text-rose-300"
                    }`}
                  >
                    {ragResult.grounding_passed ? "GROUNDED" : "UNGROUNDED"}
                  </span>
                  <span className="rounded-md border border-white/[0.1] bg-[#141821] px-3 py-1 text-[13px] text-[#B6BFCF]">
                    {ragResult.cache_hit ? "Redis Cache Hit" : "Fresh Synthesis"}
                  </span>
                  <span className="font-mono text-[13px] text-[#8B95A7]">
                    {ragResult.latency_ms} ms
                  </span>
                </div>

                <div className="rounded-lg border border-white/[0.08] bg-[#0C0E13] p-5 text-[16px] leading-[1.7] text-[#F5F7FA]">
                  <InlineMarkdown text={ragResult.answer} />
                </div>

                <div className="space-y-3">
                  <div className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                    Citations (click to inspect snippet)
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {ragCitations.map((cit) => {
                      const active = expandedChunk?.chunk_id === cit.chunk_id;
                      return (
                        <button
                          key={cit.chunk_id}
                          type="button"
                          onClick={() => setExpandedChunk(active ? null : cit)}
                          className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 font-mono text-[13.5px] transition ${
                            active
                              ? "border-emerald-400/45 bg-[#101E1A] font-semibold text-[#6EE7B7]"
                              : "border-white/[0.1] bg-[#141821] text-[#B6BFCF] hover:border-white/[0.2] hover:text-[#F5F7FA]"
                          }`}
                        >
                          {active ? (
                            <ChevronDown className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" />
                          )}
                          {safeString(cit.citation_id)}
                        </button>
                      );
                    })}
                  </div>

                  {expandedChunk && (
                    <div className="rounded-lg border border-white/[0.12] bg-[#0C0E13] p-5">
                      <div className="mb-2 font-mono text-[13px] text-[#8B95A7]">
                        {expandedChunk.file_name} · lines {expandedChunk.start_line}–
                        {expandedChunk.end_line} · RRF {expandedChunk.rrf_score.toFixed(4)}
                      </div>
                      <pre className="whitespace-pre-wrap font-mono text-[14px] leading-[1.7] text-[#F5F7FA]">
                        {expandedChunk.content}
                      </pre>
                    </div>
                  )}
                </div>
              </div>
            )
          )}
        </section>
      </div>

      {/* Interactive Agent Results Panel */}
      {reviewDetail && (
        <section className="surface-panel space-y-6 p-6 sm:p-8">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.08] pb-6">
            <div>
              <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
                Agent Findings, Tool Trace & Self-Verified Fix Patch
              </h2>
              <p className="mt-1 text-[14.5px] text-[#9AA4B5]">
                <span className="font-mono text-[#B6BFCF]">
                  {formatRepoSlug(reviewDetail.review.repo_url)}
                </span>
                {" · "}Model:{" "}
                <span className="font-mono text-[#F5F7FA]">
                  {reviewDetail.review.resolved_model_id ||
                    reviewDetail.agent_trace?.resolved_model_id ||
                    selectedTier}
                </span>
                {revisionCount > 0 ? ` · Revision #${revisionCount}` : ""}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {pendingHitl && (
                <>
                  <button
                    type="button"
                    disabled={hitlSubmitting}
                    onClick={() => void handleWorkspaceHitlDecision("approved")}
                    className="btn-primary"
                  >
                    <Check className="h-4 w-4" />
                    Approve & Post Review
                  </button>
                  <button
                    type="button"
                    disabled={hitlSubmitting}
                    onClick={() => void handleWorkspaceHitlDecision("rejected")}
                    className="btn-danger"
                  >
                    <X className="h-4 w-4" />
                    Reject
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={onNavigateToHitl}
                className="btn-secondary"
              >
                Open Full Diff in HITL Queue →
              </button>
            </div>
          </div>

          {pendingHitl && (
            <div className="flex flex-wrap items-center gap-3.5 rounded-lg border border-white/[0.08] bg-[#0C0E13] p-4">
              <input
                type="text"
                value={reviseNote}
                onChange={(e) => setReviseNote(e.target.value)}
                placeholder="Oppose or instruct AI to revise (e.g., Fix only the security issue, keep signatures)..."
                className="glass-input min-w-[260px] flex-1 text-[15px]"
              />
              <button
                type="button"
                disabled={hitlSubmitting}
                onClick={() => void handleWorkspaceHitlDecision("revise")}
                className="btn-accent-outline"
              >
                <RotateCcw className="h-4 w-4" />
                Oppose & Ask AI to Revise
              </button>
            </div>
          )}

          {hitlFeedback && (
            <div className="rounded-lg border border-emerald-400/30 bg-[#101E1A] px-5 py-3.5 text-[15px] text-[#6EE7B7]">
              {hitlFeedback}
            </div>
          )}

          {strippedReasons.length > 0 && (
            <div className="rounded-lg border border-amber-400/25 bg-[#1E1910] p-5 text-[14.5px] text-amber-200">
              <div className="font-semibold text-amber-300">
                Hallucination Guard Stripped {strippedReasons.length} Item(s)
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-[13.5px] leading-6 text-amber-200/90">
                {strippedReasons.map((reason, idx) => (
                  <li key={idx}>
                    <InlineMarkdown text={safeString(reason)} />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {toolCallTrace.length > 0 && (
            <div className="border-b border-white/[0.08] pb-5">
              <button
                type="button"
                onClick={() => setToolTraceOpen((prev) => !prev)}
                className="flex w-full items-center justify-between py-2 text-left"
              >
                <span className="flex items-center gap-2.5 text-[15px] font-medium text-[#F5F7FA]">
                  <Wrench className="h-4 w-4 text-[#34D399]" />
                  Live LangChain / MCP Tool-Call Trace ({toolCallTrace.length} calls)
                </span>
                {toolTraceOpen ? (
                  <ChevronDown className="h-4 w-4 text-[#8B95A7]" />
                ) : (
                  <ChevronRight className="h-4 w-4 text-[#8B95A7]" />
                )}
              </button>
              {toolTraceOpen && (
                <div className="mt-3 divide-y divide-white/[0.07] rounded-lg border border-white/[0.08] bg-[#0C0E13]">
                  {toolCallTrace.map((tc, i) => {
                    const toolName = safeString(tc?.tool_name, "unknown_tool");
                    const latencyMs = Number(tc?.latency_ms ?? 0);
                    const resultSummary =
                      typeof tc?.result_summary === "string"
                        ? tc.result_summary
                        : JSON.stringify(tc?.result_summary ?? "");
                    return (
                      <div key={`${toolName}-${i}`} className="space-y-1.5 p-4 font-mono text-[13.5px]">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-[#F5F7FA]">{toolName}</span>
                          <span className="tabular-nums text-[#8B95A7]">{latencyMs} ms</span>
                        </div>
                        <div className="text-[#8B95A7]">args: {JSON.stringify(tc?.args ?? {})}</div>
                        <div className="truncate text-[#34D399]">result: {resultSummary}</div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {proposedPatch && (
            <div className="space-y-3 border-b border-white/[0.08] pb-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                    Auto-Generated Fix Patch
                  </span>
                  {patchPassed && (
                    <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-400/30 bg-[#101E1A] px-3 py-1 text-[13px] font-medium text-[#34D399]">
                      <ShieldCheck className="h-4 w-4" />
                      Verified by AST & Security Guard
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => void handleCopyPatch(proposedPatch)}
                  className="btn-secondary min-h-[38px] px-3.5 py-2 text-[14px]"
                >
                  {copiedPatch ? (
                    <>
                      <Check className="h-4 w-4 text-[#34D399]" />
                      Copied Patch
                    </>
                  ) : (
                    <>
                      <Copy className="h-4 w-4" />
                      Copy Patch
                    </>
                  )}
                </button>
              </div>
              <pre className="scroll-code overflow-x-auto whitespace-pre-wrap rounded-lg border border-white/[0.08] bg-[#0C0E13] p-5 font-mono text-[14px] leading-[1.7] text-[#34D399]">
                {proposedPatch}
              </pre>
            </div>
          )}

          {verifiedFindings.length === 0 ? (
            <div className="py-4 text-[15.5px] text-[#B6BFCF]">
              No verified findings were reported for this PR.
            </div>
          ) : (
            <div className="divide-y divide-white/[0.07]">
              {verifiedFindings.map((finding, idx) => {
                const filePath = safeString(finding?.file ?? finding?.file_path, "unknown");
                const lineNumber = finding?.line ?? finding?.line_number ?? null;
                const severity = safeString(finding?.severity, "medium");
                const category = safeString(
                  finding?.category ?? finding?.rule_id,
                  "code_review"
                );
                const message = safeString(finding?.message ?? finding?.description);
                const suggestedFix = safeString(finding?.suggested_fix ?? finding?.fix);
                const docCitation = safeString(finding?.doc_citation);
                return (
                  <div
                    key={`${filePath}-${String(lineNumber ?? idx)}-${idx}`}
                    className="space-y-3 py-5 first:pt-0 last:pb-0"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2.5">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <span
                          className={`rounded-md border px-3 py-1 text-[13px] font-medium uppercase ${severityBadge(
                            severity
                          )}`}
                        >
                          {severity}
                        </span>
                        <span className="rounded-md border border-white/[0.08] bg-[#141821] px-3 py-1 text-[13px] font-medium text-[#B6BFCF]">
                          {category}
                        </span>
                        <span className="font-mono text-[14px] text-[#F5F7FA]">
                          {lineNumber !== null ? `${filePath}:${lineNumber}` : filePath}
                        </span>
                      </div>

                      {docCitation && (
                        <span className="rounded-md border border-white/[0.1] bg-[#141821] px-3 py-1 font-mono text-[13px] text-[#B6BFCF]">
                          {docCitation}
                        </span>
                      )}
                    </div>

                    <p className="text-[15.5px] leading-[1.65] text-[#F5F7FA]">
                      <InlineMarkdown text={message} />
                    </p>

                    {suggestedFix && (
                      <div className="rounded-lg border border-white/[0.08] bg-[#0C0E13] p-4">
                        <div className="mb-2.5 flex items-center justify-between">
                          <span className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                            Suggested Code Fix
                          </span>
                          <button
                            type="button"
                            onClick={() => void handleCopyFix(idx, suggestedFix)}
                            className="btn-secondary min-h-[38px] px-3.5 py-1.5 text-[14px]"
                          >
                            {copiedIndex === idx ? (
                              <>
                                <Check className="h-3.5 w-3.5 text-[#34D399]" />
                                Copied
                              </>
                            ) : (
                              <>
                                <Copy className="h-3.5 w-3.5" />
                                Copy Fix
                              </>
                            )}
                          </button>
                        </div>
                        <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[14px] leading-[1.7] text-[#34D399]">
                          {suggestedFix}
                        </pre>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
