import { useState } from "react";
import { Compass, Play, Copy, Check } from "lucide-react";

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
    <div className="space-y-10">
      {/* Top Jump Links + Tour Replay CTA */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div className="flex flex-wrap items-center gap-6 text-[14.5px] font-medium">
          <a href="#overview" className="text-[#B6BFCF] transition hover:text-[#F5F7FA]">
            Overview
          </a>
          <a href="#examples" className="text-[#B6BFCF] transition hover:text-[#F5F7FA]">
            Example Inputs
          </a>
          <a href="#pipeline" className="text-[#B6BFCF] transition hover:text-[#F5F7FA]">
            8-Stage Agent
          </a>
          <a href="#autonomous" className="text-[#B6BFCF] transition hover:text-[#F5F7FA]">
            Autonomous Modes
          </a>
          <a href="#faq" className="text-[#B6BFCF] transition hover:text-[#F5F7FA]">
            Architecture & FAQ
          </a>
        </div>

        <button
          type="button"
          onClick={onReplayTour}
          className="btn-primary min-h-[38px] px-4 py-2 text-[14.5px]"
        >
          <Compass className="h-4 w-4" />
          Replay Interactive Tour
        </button>
      </div>

      {/* Overview */}
      <section id="overview" className="space-y-3 border-b border-white/[0.08] pb-8">
        <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
          Quick Overview
        </h2>
        <p className="max-w-[78ch] text-[16px] leading-[1.75] text-[#C2C9D6]">
          MergeGuard AI is an autonomous, deterministic-guardrail PR review platform—not a raw
          chatbot. Every LLM finding is verified against real unified-diff hunk line numbers and
          retrieved documentation chunks, auto-fix patches are checked via a Python AST + security
          Reflexion loop, and GitHub writes are gated by durable PostgreSQL HITL approval tokens.
        </p>
      </section>

      {/* Example Inputs Reference */}
      <section id="examples" className="space-y-5 border-b border-white/[0.08] pb-10">
        <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
          Example Inputs Reference
        </h2>
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {EXAMPLE_CARDS.map((card) => (
            <div
              key={card.title}
              className="surface-panel flex flex-col justify-between space-y-5 p-7"
            >
              <div className="space-y-3">
                <h3 className="text-[17px] font-medium text-[#F5F7FA]">{card.title}</h3>
                <p className="text-[15px] leading-relaxed text-[#B6BFCF]">{card.note}</p>
                <pre className="scroll-code overflow-x-auto whitespace-pre rounded-lg border border-white/[0.08] bg-[#0C0E13] p-3.5 font-mono text-[13.5px] leading-6 text-[#F5F7FA]">
                  {card.repoUrl}
                </pre>
              </div>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => onTryInWorkspace(card.repoUrl, card.prNumber)}
                  className="btn-primary min-h-[40px] flex-1 px-4 py-2 text-[14.5px]"
                >
                  <Play className="h-4 w-4" />
                  Try in Workspace
                </button>
                <button
                  type="button"
                  onClick={() => void handleCopy(card.title, card.repoUrl)}
                  className="btn-secondary min-h-[40px] px-3.5 py-2 text-[14px]"
                >
                  {copiedId === card.title ? (
                    <Check className="h-4 w-4 text-[#34D399]" />
                  ) : (
                    <Copy className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 8-Stage Agent Workflow */}
      <section id="pipeline" className="space-y-5 border-b border-white/[0.08] pb-10">
        <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
          How the 8-Stage LangGraph Agent Works
        </h2>
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          {PIPELINE_STAGES.map(([title, desc]) => (
            <div key={title} className="surface-panel p-6">
              <div className="font-mono text-[16.5px] font-semibold text-[#F5F7FA]">{title}</div>
              <p className="mt-2 text-[15px] leading-relaxed text-[#B6BFCF]">{desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Autonomous Modes */}
      <section id="autonomous" className="space-y-5 border-b border-white/[0.08] pb-10">
        <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
          Autonomous Agent Modes
        </h2>
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          <div className="surface-panel space-y-2.5 p-7">
            <h3 className="text-[17px] font-medium text-[#F5F7FA]">Local Project Watcher</h3>
            <p className="text-[15.5px] leading-[1.65] text-[#B6BFCF]">
              Run <code className="text-[#F5F7FA]">scripts/watch_local.py</code> in any local git
              repo to poll <code className="text-[#F5F7FA]">git diff HEAD</code>, stream live checks
              to your terminal, and push verified patches into{" "}
              <strong className="text-[#F5F7FA]">HITL Queue</strong>.
            </p>
          </div>
          <div className="surface-panel space-y-2.5 p-7">
            <h3 className="text-[17px] font-medium text-[#F5F7FA]">GitHub Webhook</h3>
            <p className="text-[15.5px] leading-[1.65] text-[#B6BFCF]">
              Point a repository webhook to{" "}
              <code className="text-[#F5F7FA]">POST /api/v1/webhooks/github</code> with{" "}
              <code className="text-[#F5F7FA]">GITHUB_WEBHOOK_SECRET</code> to automatically review
              every opened or updated PR in the background.
            </p>
          </div>
        </div>
      </section>

      {/* Architecture & FAQ */}
      <section id="faq" className="space-y-5">
        <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
          Architecture, Stack & FAQ
        </h2>
        <div className="max-w-[78ch] divide-y divide-white/[0.08] border-y border-white/[0.08]">
          <div className="py-6">
            <h3 className="text-[17px] font-medium text-[#F5F7FA]">
              Why are there no hardcoded LLM model names?
            </h3>
            <p className="mt-2 text-[16px] leading-[1.75] text-[#C2C9D6]">
              MergeGuard discovers live models and pricing at runtime and routes by capability tier
              (<code className="text-[#F5F7FA]">tier:lightweight</code>,{" "}
              <code className="text-[#F5F7FA]">tier:balanced</code>,{" "}
              <code className="text-[#F5F7FA]">tier:free-fallback</code>). Static CI tests fail if
              raw vendor model IDs appear in application code.
            </p>
          </div>
          <div className="py-6">
            <h3 className="text-[17px] font-medium text-[#F5F7FA]">
              What if GitHub returns HTTP 403 rate limit?
            </h3>
            <p className="mt-2 text-[16px] leading-[1.75] text-[#C2C9D6]">
              Configure <code className="text-[#F5F7FA]">GITHUB_TOKEN</code> in your backend
              environment for 5,000 req/hr, or enable{" "}
              <strong className="text-[#F5F7FA]">Allow demo fallback</strong> in Review Workspace
              to test with the built-in Sample PR.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
