import { useState } from "react";
import {
  Compass,
  Play,
  Copy,
  Check,
  ShieldCheck,
  Cpu,
  Database,
  Bot,
  HelpCircle,
} from "lucide-react";

interface DocumentationProps {
  onReplayTour: () => void;
  onTryInWorkspace: (repoUrl: string, prNumber: string) => void;
}

const EXAMPLE_CARDS = [
  {
    title: "Built-in Sample Security PR (#42)",
    repoUrl: "sample://mergeguard/demo",
    prNumber: "42",
    note: "Works offline with zero API keys—includes a hardcoded secret, eval() sink, and route drift.",
  },
  {
    title: "Real Public GitHub PR (FastAPI #17048)",
    repoUrl: "https://github.com/fastapi/fastapi/pull/17048",
    prNumber: "17048",
    note: "Fetches a real public pull request diff directly from the GitHub REST API.",
  },
  {
    title: "Real GitHub Commit Diff (MergeGuard)",
    repoUrl:
      "https://github.com/Shrenik811rp/mergegaurdai/commit/552e27d0212983cbe69879b54cb7b82149292746",
    prNumber: "",
    note: "Tests commit-level diff analysis (PR # automatically marked optional).",
  },
];

const PIPELINE_STAGES = [
  ["1. fetch_pr_and_docs", "Fetches GitHub PR/commit diff (or local watcher diff) and caches in Redis."],
  ["2. index_and_retrieve_rag", "Runs hybrid pgvector cosine + PostgreSQL tsvector RRF search for repo policies."],
  ["3. static_precheck", "Executes deterministic Python AST & regex security checks ($0 cost)."],
  ["4. llm_code_and_docs_review", "Runs up to 3 bounded LangChain @tool rounds using capability-tier routing."],
  ["5. hallucination_and_eval_guard", "Strips findings citing lines outside diff hunks or ungrounded doc citations."],
  ["6. generate_fix_patch", "Generates a concrete unified code-fix patch addressing verified findings."],
  ["7. validate_fix_patch (Reflexion)", "Validates patch syntax & security; retries up to 2 times on failure."],
  ["8. hitl_approval_gate", "Checkpoints state to Postgres via interrupt() for Approve, Revise, or Reject."],
];

export function Documentation({ onReplayTour, onTryInWorkspace }: DocumentationProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId((cur) => (cur === id ? null : cur)), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <div className="space-y-6">
      {/* Sticky Jump Bar + Tour Replay CTA */}
      <div className="glass-panel flex flex-wrap items-center justify-between gap-4 p-4">
        <div className="flex flex-wrap items-center gap-2 text-xs font-medium">
          <a href="#overview" className="rounded-full bg-[#241E46]/80 px-3.5 py-1.5 text-[#D8D0FF] hover:text-white">
            Overview
          </a>
          <a href="#examples" className="rounded-full bg-[#241E46]/80 px-3.5 py-1.5 text-[#D8D0FF] hover:text-white">
            Example Inputs
          </a>
          <a href="#pipeline" className="rounded-full bg-[#241E46]/80 px-3.5 py-1.5 text-[#D8D0FF] hover:text-white">
            8-Stage Agent
          </a>
          <a href="#autonomous" className="rounded-full bg-[#241E46]/80 px-3.5 py-1.5 text-[#D8D0FF] hover:text-white">
            Autonomous Modes
          </a>
          <a href="#faq" className="rounded-full bg-[#241E46]/80 px-3.5 py-1.5 text-[#D8D0FF] hover:text-white">
            Architecture & FAQ
          </a>
        </div>

        <button
          type="button"
          onClick={onReplayTour}
          className="inline-flex items-center gap-2 rounded-full bg-[#7C5CFF] px-4 py-2 text-sm font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.45)] transition hover:bg-[#8B6CFF]"
        >
          <Compass className="h-4 w-4" />
          Replay Interactive Tour
        </button>
      </div>

      {/* Overview */}
      <section id="overview" className="glass-panel space-y-3 p-6">
        <div className="flex items-center gap-2.5 text-white">
          <ShieldCheck className="h-5 w-5 text-[#A78BFA]" />
          <h2 className="text-lg font-semibold">Quick Overview</h2>
        </div>
        <p className="text-[15px] leading-relaxed text-[#D8D0FF]">
          MergeGuard AI is an autonomous, deterministic-guardrail PR review platform—not a raw
          chatbot. Every LLM finding is verified against real unified-diff hunk line numbers and
          retrieved documentation chunks, auto-fix patches are checked via a Python AST + security
          Reflexion loop, and GitHub writes are gated by durable PostgreSQL HITL approval tokens.
        </p>
      </section>

      {/* Example Inputs Reference */}
      <section id="examples" className="glass-panel space-y-4 p-6">
        <h2 className="text-lg font-semibold text-white">Example Inputs Reference</h2>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          {EXAMPLE_CARDS.map((card) => (
            <div key={card.title} className="glass-card flex flex-col justify-between space-y-4 p-4">
              <div className="space-y-2">
                <h3 className="text-sm font-semibold text-white">{card.title}</h3>
                <p className="text-xs leading-relaxed text-[#A7A0C8]">{card.note}</p>
                <div className="rounded-lg border border-[#A79BFF]/15 bg-[#0B091C]/80 p-2.5 font-mono text-xs text-[#EDE9FE] break-all">
                  {card.repoUrl}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => onTryInWorkspace(card.repoUrl, card.prNumber)}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-full bg-[#7C5CFF] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#8B6CFF]"
                >
                  <Play className="h-3.5 w-3.5" />
                  Try in Workspace
                </button>
                <button
                  type="button"
                  onClick={() => void handleCopy(card.title, card.repoUrl)}
                  className="inline-flex items-center gap-1 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/80 px-3 py-2 text-xs text-[#D8D0FF] hover:text-white"
                >
                  {copiedId === card.title ? (
                    <Check className="h-3.5 w-3.5 text-emerald-300" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" />
                  )}
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 8-Stage Agent Workflow */}
      <section id="pipeline" className="glass-panel space-y-4 p-6">
        <div className="flex items-center gap-2.5 text-white">
          <Cpu className="h-5 w-5 text-[#A78BFA]" />
          <h2 className="text-lg font-semibold">How the 8-Stage LangGraph Agent Works</h2>
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {PIPELINE_STAGES.map(([title, desc]) => (
            <div key={title} className="glass-card p-4">
              <div className="font-mono text-sm font-semibold text-[#C4B5FD]">{title}</div>
              <p className="mt-1 text-sm text-[#D8D0FF]">{desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Autonomous Modes */}
      <section id="autonomous" className="glass-panel space-y-4 p-6">
        <div className="flex items-center gap-2.5 text-white">
          <Bot className="h-5 w-5 text-[#A78BFA]" />
          <h2 className="text-lg font-semibold">Autonomous Agent Modes</h2>
        </div>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="glass-card space-y-2 p-4">
            <h3 className="text-sm font-semibold text-white">Local Project Watcher</h3>
            <p className="text-sm text-[#C4BCE8]">
              Run <code className="text-[#EDE9FE]">scripts/watch_local.py</code> in any local git
              repo to poll <code className="text-[#EDE9FE]">git diff HEAD</code>, stream live checks
              to your terminal, and push verified patches into <strong>HITL Queue</strong>.
            </p>
          </div>
          <div className="glass-card space-y-2 p-4">
            <h3 className="text-sm font-semibold text-white">GitHub Webhook</h3>
            <p className="text-sm text-[#C4BCE8]">
              Point a repository webhook to{" "}
              <code className="text-[#EDE9FE]">POST /api/v1/webhooks/github</code> with{" "}
              <code className="text-[#EDE9FE]">GITHUB_WEBHOOK_SECRET</code> to automatically review
              every opened or updated PR in the background.
            </p>
          </div>
        </div>
      </section>

      {/* Architecture & FAQ */}
      <section id="faq" className="glass-panel space-y-4 p-6">
        <div className="flex items-center gap-2.5 text-white">
          <Database className="h-5 w-5 text-[#A78BFA]" />
          <h2 className="text-lg font-semibold">Architecture, Stack & FAQ</h2>
        </div>
        <div className="space-y-3 text-sm text-[#D8D0FF]">
          <div className="glass-card p-4">
            <div className="flex items-center gap-2 font-semibold text-white">
              <HelpCircle className="h-4 w-4 text-[#A78BFA]" />
              Why are there no hardcoded LLM model names?
            </div>
            <p className="mt-1 text-[#C4BCE8]">
              MergeGuard discovers live models and pricing at runtime and routes by capability tier
              (<code className="text-white">tier:lightweight</code>,{" "}
              <code className="text-white">tier:balanced</code>,{" "}
              <code className="text-white">tier:free-fallback</code>). Static CI tests fail if raw
              vendor model IDs appear in application code.
            </p>
          </div>
          <div className="glass-card p-4">
            <div className="flex items-center gap-2 font-semibold text-white">
              <HelpCircle className="h-4 w-4 text-[#A78BFA]" />
              What if GitHub returns HTTP 403 rate limit?
            </div>
            <p className="mt-1 text-[#C4BCE8]">
              Configure <code className="text-white">GITHUB_TOKEN</code> in your backend environment
              for 5,000 req/hr, or enable <strong>Allow demo fallback</strong> in Review Workspace
              to test with the built-in Sample PR.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
