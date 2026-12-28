import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import {
  Play,
  Sparkles,
  ShieldAlert,
  BookOpen,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  Copy,
  Check,
  X,
  AlertCircle,
  Code2,
  Wrench,
  ShieldCheck,
  Plus,
  Upload,
  RotateCcw,
  Terminal,
} from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { safeArray, safeLower, safeString } from "../utils/safe";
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
    return "border-rose-400/30 bg-rose-500/15 text-rose-200";
  }
  if (s === "medium") {
    return "border-amber-400/30 bg-amber-500/15 text-amber-200";
  }
  return "border-[#A79BFF]/25 bg-[#2E2758]/80 text-[#D8D0FF]";
}

function renderDiffSourceBadge(source: unknown, reason: unknown) {
  const src = safeLower(source, "github_api");
  const reasonText = safeString(reason);
  if (src === "local_watcher") {
    return (
      <span className="rounded-full border border-[#8B6CFF]/40 bg-[#7C5CFF]/20 px-3 py-0.5 text-xs font-semibold text-[#D8D0FF]">
        Local Watcher Diff
      </span>
    );
  }
  if (src === "sample_fallback") {
    return (
      <span className="rounded-full border border-amber-400/30 bg-amber-500/15 px-3 py-0.5 text-xs font-semibold text-amber-200">
        Demo Fallback Diff{reasonText ? ` — ${reasonText}` : ""}
      </span>
    );
  }
  return (
    <span className="rounded-full border border-emerald-400/30 bg-emerald-500/15 px-3 py-0.5 text-xs font-semibold text-emerald-200">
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

  const handleStartReview = async () => {
    runStartRef.current = Date.now();
    stageStartRef.current = Date.now();
    setRunning(true);
    setReviewError(null);
    setHitlFeedback(null);
    setCompletedNodes([]);
    setActiveNode("fetch_pr_and_docs");
    setActiveMessage("Starting LangGraph review run...");
    setStageElapsedMs(0);
    setNodeSummaries({});
    setNodeDetails({});
    setExpandedStages({});
    setStreamLogs([{ ts: "00.0s", tag: "INIT", message: `Triggering review on ${repoUrl}` }]);
    setStreamLogOpen(true);
    setReviewDetail(null);
    setStreamStatus("starting");

    const parsedPr = prNumberStr.trim() ? Number.parseInt(prNumberStr.trim(), 10) : 0;
    try {
      const started = await apiClient.startReview({
        repo_url: repoUrl.trim(),
        pr_number: Number.isFinite(parsedPr) && parsedPr >= 0 ? parsedPr : 1,
        model_tier: selectedTier,
        use_sample_fallback: allowFallback,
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
        if ("data" in ev && typeof (ev as MessageEvent).data === "string" && (ev as MessageEvent).data) {
          try {
            const parsed = JSON.parse((ev as MessageEvent).data) as { error?: string };
            if (parsed.error) {
              message = parsed.error;
            }
          } catch {
            // Keep default message
          }
        }
        setReviewError(message);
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
        className={`rounded-2xl px-4 py-3 ${done || details ? "cursor-pointer" : ""} ${
          isNext || isReadyForReview ? "glass-card-active" : "glass-card"
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            {done && !isReadyForReview ? (
              <span className="h-3 w-3 shrink-0 rounded-full bg-[#8B6CFF] shadow-[0_0_8px_#8B6CFF]" />
            ) : isNext || isReadyForReview ? (
              <span className="h-3 w-3 shrink-0 animate-pulse rounded-full border-2 border-[#A78BFA]" />
            ) : (
              <span className="h-3 w-3 shrink-0 rounded-full border-2 border-[#5B5285]" />
            )}
            <span className="text-[15px] font-medium text-[#F5F3FF]">{step.label}</span>
            {step.id === "validate_fix_patch" && patchRetries > 0 && (
              <span className="rounded-full border border-amber-400/30 bg-amber-500/15 px-2.5 py-0.5 font-mono text-xs text-amber-200">
                {patchRetries} retry
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {isNext && (
              <span className="tabular-nums font-mono text-xs text-[#D8D0FF]">
                {(stageElapsedMs / 1000).toFixed(1)}s
              </span>
            )}
            {isReadyForReview ? (
              <span className="rounded-full bg-[#7C5CFF] px-3.5 py-1 text-xs font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)]">
                Ready for Review
              </span>
            ) : isNext ? (
              <span className="rounded-full bg-[#7C5CFF] px-3.5 py-1 text-xs font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)]">
                Running
              </span>
            ) : done ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-[#A79BFF]/15 bg-[#2E2758]/80 px-3 py-1 text-xs font-medium text-[#D8D0FF]">
                Completed
                {details &&
                  (isExpanded ? (
                    <ChevronDown className="h-3 w-3" />
                  ) : (
                    <ChevronRight className="h-3 w-3" />
                  ))}
              </span>
            ) : (
              <span className="rounded-full border border-[#A79BFF]/12 bg-[#241E46]/70 px-3.5 py-1 text-xs font-medium text-[#A7A0C8]">
                Queued
              </span>
            )}
          </div>
        </div>

        {isNext && activeMessage && (
          <div className="mt-1.5 pl-6 font-mono text-xs text-[#EDE9FE]">{activeMessage}</div>
        )}

        {!isNext && stepSummary && (
          <div className="mt-1.5 pl-6 font-mono text-xs text-[#C4BCE8]">{stepSummary}</div>
        )}

        {isExpanded && details && (
          <div className="mt-2.5 ml-6 rounded-xl border border-[#A79BFF]/15 bg-[#0B091C]/80 p-3 font-mono text-xs text-[#D8D0FF]">
            <pre className="overflow-x-auto whitespace-pre-wrap">
              {JSON.stringify(details, null, 2)}
            </pre>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-6">
      {/* Top PR Launcher */}
      <section className="glass-panel space-y-4 p-5" data-tour="pr-input">
        <div className="flex flex-wrap items-end gap-4">
          <div className="min-w-[260px] flex-1">
            <label
              htmlFor="pr-repo-url"
              className="mb-2 block text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]"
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
              className="glass-input w-full font-mono text-[15px]"
            />
          </div>
          <div className="w-32">
            <label
              htmlFor="pr-number"
              className="mb-2 block text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]"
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
              }}
              placeholder={isCommitUrl ? "N/A (commit)" : "e.g. 42"}
              className="glass-input tabular-nums w-full font-mono text-[15px] disabled:opacity-50"
            />
          </div>
          <button
            type="button"
            data-tour="run-review"
            onClick={handleStartReview}
            disabled={running}
            className="inline-flex items-center gap-2 rounded-full bg-[#7C5CFF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_0_20px_rgba(124,92,255,0.45)] transition duration-150 hover:bg-[#8B6CFF] active:scale-[0.98] disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {running ? "Streaming..." : "Run Review"}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]">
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
                className="inline-flex items-center gap-1.5 rounded-full border border-[#A79BFF]/20 bg-[#2E2758]/80 px-3 py-1 text-xs font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white"
              >
                <Sparkles className="h-3 w-3 text-[#A78BFA]" />
                {preset.label}
              </button>
            ))}
          </div>

          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[#C4BCE8]">
            <input
              type="checkbox"
              checked={allowFallback}
              onChange={(e) => setAllowFallback(e.target.checked)}
              className="h-4 w-4 accent-[#7C5CFF]"
            />
            Allow demo fallback if GitHub rate-limits
          </label>
        </div>

        {reviewError && (
          <div className="flex items-start gap-3 rounded-2xl border border-rose-400/35 bg-rose-500/15 px-4 py-3.5 text-sm text-rose-100 backdrop-blur-md">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
            <div>
              <div className="font-semibold text-rose-200">Pipeline Error</div>
              <div className="mt-0.5 font-mono text-xs text-rose-100/90">{reviewError}</div>
            </div>
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* Left Pane: Glass-Box Live Pipeline Progress */}
        <section className="glass-panel p-6">
          <div data-tour="pipeline-header" className="space-y-2.5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white">
                  Glass-Box LangGraph Pipeline
                </h2>
                <p className="mt-0.5 font-mono text-sm text-[#A7A0C8]">
                  {reviewId ? `run:${reviewId.slice(0, 8)} · ${streamStatus}` : "Awaiting trigger"}
                </p>
              </div>
              {reviewDetail && (
                <div className="tabular-nums flex flex-wrap items-center gap-2 text-xs">
                  {renderDiffSourceBadge(diffSource, fallbackReason)}
                  <span className="rounded-full border border-emerald-400/25 bg-emerald-500/15 px-3 py-1 font-medium text-emerald-200">
                    {reviewDetail.review.total_findings} verified
                  </span>
                  <span className="rounded-full border border-amber-400/25 bg-amber-500/15 px-3 py-1 font-medium text-amber-200">
                    {reviewDetail.review.hallucination_flags} stripped
                  </span>
                </div>
              )}
            </div>
            {WORKFLOW_STEPS.slice(0, 3).map((step) => renderStageRow(step))}
          </div>

          <div className="mt-2.5 space-y-2.5">
            {WORKFLOW_STEPS.slice(3).map((step) => renderStageRow(step))}
          </div>

          {/* Live Agent Stream Log */}
          {streamLogs.length > 0 && (
            <div className="mt-4 rounded-2xl border border-[#A79BFF]/15 bg-[#0B091C]/90">
              <button
                type="button"
                onClick={() => setStreamLogOpen((p) => !p)}
                className="flex w-full items-center justify-between px-4 py-2.5 text-xs font-semibold text-[#D8D0FF]"
              >
                <span className="flex items-center gap-2">
                  <Terminal className="h-3.5 w-3.5 text-[#A78BFA]" />
                  Live Agent Stream Log ({streamLogs.length})
                </span>
                {streamLogOpen ? (
                  <ChevronDown className="h-3.5 w-3.5" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5" />
                )}
              </button>
              {streamLogOpen && (
                <div
                  ref={logBoxRef}
                  className="max-h-40 space-y-1 overflow-y-auto border-t border-[#A79BFF]/12 px-4 py-2.5 font-mono text-xs"
                >
                  {streamLogs.map((entry, idx) => (
                    <div key={idx} className="flex gap-2">
                      <span className="tabular-nums shrink-0 text-[#7C74A8]">[{entry.ts}]</span>
                      <span className="shrink-0 font-semibold text-[#A78BFA]">{entry.tag}</span>
                      <span className="text-[#EDE9FE]">→ {entry.message}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {streamStatus === "paused_for_human" && (
            <div className="mt-5 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#8B6CFF]/40 bg-[#342B68]/70 p-4 shadow-[0_0_24px_rgba(124,92,255,0.18)]">
              <div className="flex items-center gap-3 text-[15px] text-[#EDE9FE]">
                <ShieldAlert className="h-5 w-5 shrink-0 text-[#A78BFA]" />
                <span>Paused at HITL gate. Approve, reject, or ask AI to revise below.</span>
              </div>
              <button
                type="button"
                onClick={onNavigateToHitl}
                className="inline-flex items-center gap-2 rounded-full bg-[#7C5CFF] px-4 py-2 text-sm font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)] transition hover:bg-[#8B6CFF] active:scale-[0.98]"
              >
                Open Full Diff in HITL Queue
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          )}

          {changedFiles.length > 0 && (
            <div className="mt-5 space-y-2.5 border-t border-[#A79BFF]/12 pt-4">
              <div className="text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]">
                Changed Files
              </div>
              {changedFiles.map((f, idx) => (
                <div
                  key={`${safeString(f?.filename, "file")}-${idx}`}
                  className="flex items-center justify-between rounded-xl border border-[#A79BFF]/12 bg-[#161233]/70 px-4 py-2.5 font-mono text-sm"
                >
                  <span className="text-[#F5F3FF]">{safeString(f?.filename, "unknown")}</span>
                  <span className="tabular-nums font-semibold text-emerald-300">
                    +{Number(f?.additions ?? 0)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Right Pane: Cited Technical Docs RAG + Interactive Ingestion */}
        <section className="glass-panel p-6" data-tour="rag-panel">
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#7C5CFF]/20 text-[#A78BFA]">
                <BookOpen className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-white">Cited Technical Docs Q&A</h2>
                <p className="text-sm text-[#A7A0C8]">
                  Hybrid pgvector + tsvector RRF retrieval
                  {docCount !== null ? ` · ${docCount} indexed docs` : ""}
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setIngestOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-full border border-[#A79BFF]/20 bg-[#2E2758]/80 px-3.5 py-1.5 text-sm font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white"
            >
              <Plus className="h-4 w-4 text-[#A78BFA]" />
              Ingest Technical Doc
            </button>
          </div>

          {ingestOpen && (
            <div className="mb-5 space-y-3 rounded-2xl border border-[#8B6CFF]/35 bg-[#161233]/85 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-[#A78BFA]">
                  Ingest Markdown / Text into pgvector + MongoDB
                </span>
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[#A79BFF]/20 bg-[#241E46]/80 px-3 py-1 text-xs font-medium text-[#D8D0FF] hover:border-[#8B6CFF]/60">
                  <Upload className="h-3.5 w-3.5" />
                  Upload .md / .txt
                  <input
                    type="file"
                    accept=".md,.txt,.markdown"
                    onChange={handleFileUpload}
                    className="hidden"
                  />
                </label>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <input
                  type="text"
                  value={docKey}
                  onChange={(e) => setDocKey(e.target.value)}
                  placeholder="Doc key (e.g. custom/RUNBOOK.md)"
                  className="glass-input font-mono text-sm"
                />
                <input
                  type="text"
                  value={docFileName}
                  onChange={(e) => setDocFileName(e.target.value)}
                  placeholder="File name (e.g. RUNBOOK.md)"
                  className="glass-input font-mono text-sm"
                />
              </div>

              <textarea
                rows={4}
                value={docContent}
                onChange={(e) => setDocContent(e.target.value)}
                placeholder="# Runbook&#10;Paste Markdown content here or upload a file above..."
                className="glass-input w-full font-mono text-sm leading-6"
              />

              <div className="flex items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={() => void handleIngestDoc()}
                  disabled={ingesting}
                  className="rounded-full bg-[#7C5CFF] px-4 py-2 text-sm font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)] transition hover:bg-[#8B6CFF] disabled:opacity-50"
                >
                  {ingesting ? "Indexing..." : "Ingest & Embed"}
                </button>
                {ingestMsg && <span className="text-sm text-emerald-300">{ingestMsg}</span>}
                {ingestErr && <span className="text-sm text-rose-300">{ingestErr}</span>}
              </div>
            </div>
          )}

          <div className="mb-4 flex flex-wrap gap-2">
            {STARTER_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                onClick={() => void handleRagQuery(prompt)}
                className="rounded-full border border-[#A79BFF]/15 bg-[#241E46]/70 px-3.5 py-1.5 text-sm text-[#D8D0FF] transition hover:border-[#8B6CFF]/50 hover:text-white"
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
              className="glass-input flex-1 text-[15px]"
            />
            <button
              type="button"
              onClick={() => void handleRagQuery()}
              disabled={ragLoading}
              className="rounded-full bg-[#7C5CFF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)] transition hover:bg-[#8B6CFF] active:scale-[0.98] disabled:opacity-50"
            >
              Ask Docs
            </button>
          </div>

          {ragError && (
            <div className="mt-4 rounded-xl border border-rose-400/30 bg-rose-500/15 px-4 py-3 text-sm text-rose-200">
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
              <div className="mt-5 space-y-4">
                <div className="tabular-nums flex flex-wrap items-center gap-2.5 text-sm">
                  <span
                    className={`rounded-full border px-3.5 py-1 font-semibold ${
                      ragResult.grounding_passed
                        ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"
                        : "border-rose-400/30 bg-rose-500/15 text-rose-200"
                    }`}
                  >
                    {ragResult.grounding_passed ? "GROUNDED" : "UNGROUNDED"}
                  </span>
                  <span className="rounded-full border border-[#A79BFF]/15 bg-[#2E2758]/80 px-3.5 py-1 text-[#D8D0FF]">
                    {ragResult.cache_hit ? "Redis Cache Hit" : "Fresh Synthesis"}
                  </span>
                  <span className="font-mono text-sm text-[#A7A0C8]">{ragResult.latency_ms} ms</span>
                </div>

                <div className="rounded-2xl border border-[#A79BFF]/15 bg-[#161233]/75 p-5 text-[15px] leading-relaxed text-[#EDE9FE]">
                  {ragResult.answer}
                </div>

                <div className="space-y-3">
                  <div className="text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]">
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
                          className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 font-mono text-xs transition ${
                            active
                              ? "bg-[#7C5CFF] font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.4)]"
                              : "border border-[#A79BFF]/20 bg-[#241E46]/75 text-[#D8D0FF] hover:border-[#8B6CFF]/60 hover:text-white"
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
                    <div className="rounded-2xl border border-[#8B6CFF]/35 bg-[#14102E]/90 p-4">
                      <div className="mb-2 font-mono text-xs text-[#A7A0C8]">
                        {expandedChunk.file_name} · lines {expandedChunk.start_line}–
                        {expandedChunk.end_line} · RRF {expandedChunk.rrf_score.toFixed(4)}
                      </div>
                      <pre className="whitespace-pre-wrap font-mono text-[13.5px] leading-6 text-[#F5F3FF]">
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
        <section className="glass-panel space-y-5 p-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#7C5CFF]/20 text-[#A78BFA]">
                <Code2 className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-white">
                  Agent Findings, Tool Trace & Self-Verified Fix Patch
                </h2>
                <p className="text-sm text-[#A7A0C8]">
                  Model:{" "}
                  <span className="font-mono text-[#D8D0FF]">
                    {reviewDetail.review.resolved_model_id ||
                      reviewDetail.agent_trace?.resolved_model_id ||
                      selectedTier}
                  </span>
                  {revisionCount > 0 ? ` · Revision #${revisionCount}` : ""}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {pendingHitl && (
                <>
                  <button
                    type="button"
                    disabled={hitlSubmitting}
                    onClick={() => void handleWorkspaceHitlDecision("approved")}
                    className="inline-flex items-center gap-2 rounded-full bg-[#7C5CFF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_0_20px_rgba(124,92,255,0.45)] transition hover:bg-[#8B6CFF] active:scale-[0.98] disabled:opacity-50"
                  >
                    <Check className="h-4 w-4" />
                    Approve & Post Review
                  </button>
                  <button
                    type="button"
                    disabled={hitlSubmitting}
                    onClick={() => void handleWorkspaceHitlDecision("rejected")}
                    className="inline-flex items-center gap-2 rounded-full border border-rose-400/30 bg-rose-500/20 px-5 py-2.5 text-sm font-semibold text-rose-200 transition hover:bg-rose-500/30 active:scale-[0.98] disabled:opacity-50"
                  >
                    <X className="h-4 w-4" />
                    Reject
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={onNavigateToHitl}
                className="inline-flex items-center gap-2 rounded-full border border-[#A79BFF]/20 bg-[#2E2758]/80 px-4 py-2.5 text-sm font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white"
              >
                Open Full Diff in HITL Queue →
              </button>
            </div>
          </div>

          {pendingHitl && (
            <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-[#A79BFF]/15 bg-[#161233]/75 p-4">
              <input
                type="text"
                value={reviseNote}
                onChange={(e) => setReviseNote(e.target.value)}
                placeholder="Oppose or instruct AI to revise (e.g., Fix only the security issue, keep signatures)..."
                className="glass-input min-w-[260px] flex-1 text-sm"
              />
              <button
                type="button"
                disabled={hitlSubmitting}
                onClick={() => void handleWorkspaceHitlDecision("revise")}
                className="inline-flex items-center gap-2 rounded-full border border-amber-400/30 bg-amber-500/15 px-4 py-2.5 text-sm font-semibold text-amber-200 transition hover:bg-amber-500/25 active:scale-[0.98] disabled:opacity-50"
              >
                <RotateCcw className="h-4 w-4" />
                Oppose & Ask AI to Revise
              </button>
            </div>
          )}

          {hitlFeedback && (
            <div className="rounded-xl border border-[#8B6CFF]/40 bg-[#7C5CFF]/15 px-4 py-3 text-sm text-[#EDE9FE]">
              {hitlFeedback}
            </div>
          )}

          {strippedReasons.length > 0 && (
            <div className="rounded-2xl border border-amber-400/25 bg-amber-500/10 p-4 text-sm text-amber-100">
              <div className="font-semibold text-amber-200">
                Hallucination Guard Stripped {strippedReasons.length} Item(s)
              </div>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 font-mono text-xs text-amber-100/90">
                {strippedReasons.map((reason, idx) => (
                  <li key={idx}>{safeString(reason)}</li>
                ))}
              </ul>
            </div>
          )}

          {toolCallTrace.length > 0 && (
            <div className="rounded-2xl border border-[#A79BFF]/15 bg-[#161233]/75">
              <button
                type="button"
                onClick={() => setToolTraceOpen((prev) => !prev)}
                className="flex w-full items-center justify-between px-5 py-3.5 text-left"
              >
                <span className="flex items-center gap-2.5 text-sm font-semibold text-white">
                  <Wrench className="h-4 w-4 text-[#A78BFA]" />
                  Live LangChain / MCP Tool-Call Trace ({toolCallTrace.length} calls)
                </span>
                {toolTraceOpen ? (
                  <ChevronDown className="h-4 w-4 text-[#A7A0C8]" />
                ) : (
                  <ChevronRight className="h-4 w-4 text-[#A7A0C8]" />
                )}
              </button>
              {toolTraceOpen && (
                <div className="space-y-2.5 border-t border-[#A79BFF]/12 p-4">
                  {toolCallTrace.map((tc, i) => {
                    const toolName = safeString(tc?.tool_name, "unknown_tool");
                    const latencyMs = Number(tc?.latency_ms ?? 0);
                    const resultSummary =
                      typeof tc?.result_summary === "string"
                        ? tc.result_summary
                        : JSON.stringify(tc?.result_summary ?? "");
                    return (
                      <div
                        key={`${toolName}-${i}`}
                        className="rounded-xl border border-[#A79BFF]/12 bg-[#0B091C]/80 p-3.5 font-mono text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-[#C4B5FD]">{toolName}</span>
                          <span className="tabular-nums rounded-full border border-[#A79BFF]/20 bg-[#2E2758]/80 px-2.5 py-0.5 text-[#D8D0FF]">
                            {latencyMs} ms
                          </span>
                        </div>
                        <div className="mt-1.5 text-[#A7A0C8]">
                          args: {JSON.stringify(tc?.args ?? {})}
                        </div>
                        <div className="mt-1 truncate text-emerald-200/90">
                          result: {resultSummary}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {proposedPatch && (
            <div className="rounded-2xl border border-[#A79BFF]/20 bg-[#0B091C]/90 p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="text-sm font-semibold text-white">
                    Auto-Generated Fix Patch
                  </span>
                  {patchPassed && (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-500/15 px-3 py-0.5 text-xs font-semibold text-emerald-200">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      Verified by AST & Security Guard
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => void handleCopyPatch(proposedPatch)}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/80 px-3.5 py-1 text-xs font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white"
                >
                  {copiedPatch ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-300" />
                      Copied Patch
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy Patch
                    </>
                  )}
                </button>
              </div>
              <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[13.5px] leading-6 text-emerald-200">
                {proposedPatch}
              </pre>
            </div>
          )}

          {verifiedFindings.length === 0 ? (
            <div className="glass-card p-5 text-sm text-[#A7A0C8]">
              No verified findings were reported for this PR.
            </div>
          ) : (
            <div className="space-y-4">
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
                    className="glass-card space-y-3 p-5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <span
                          className={`rounded-full border px-3 py-0.5 text-xs font-semibold uppercase ${severityBadge(
                            severity
                          )}`}
                        >
                          {severity}
                        </span>
                        <span className="rounded-full border border-[#A79BFF]/15 bg-[#241E46]/80 px-3 py-0.5 text-xs font-medium text-[#D8D0FF]">
                          {category}
                        </span>
                        <span className="font-mono text-sm text-white">
                          {lineNumber !== null ? `${filePath}:${lineNumber}` : filePath}
                        </span>
                      </div>

                      {docCitation && (
                        <span className="rounded-full border border-[#8B6CFF]/30 bg-[#7C5CFF]/15 px-3 py-0.5 font-mono text-xs text-[#D8D0FF]">
                          {docCitation}
                        </span>
                      )}
                    </div>

                    <p className="text-[15px] leading-relaxed text-[#EDE9FE]">{message}</p>

                    {suggestedFix && (
                      <div className="rounded-xl border border-[#A79BFF]/15 bg-[#0B091C]/90 p-4">
                        <div className="mb-2 flex items-center justify-between">
                          <span className="text-xs font-semibold uppercase tracking-wider text-[#A78BFA]">
                            Suggested Code Fix
                          </span>
                          <button
                            type="button"
                            onClick={() => void handleCopyFix(idx, suggestedFix)}
                            className="inline-flex items-center gap-1.5 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/80 px-3 py-1 text-xs font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white"
                          >
                            {copiedIndex === idx ? (
                              <>
                                <Check className="h-3.5 w-3.5 text-emerald-300" />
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
                        <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[13.5px] leading-6 text-emerald-200">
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
