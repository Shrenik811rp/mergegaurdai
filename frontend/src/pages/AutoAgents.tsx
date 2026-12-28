import { useCallback, useEffect, useState } from "react";
import { Copy, Check, RefreshCw, ArrowRight } from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { formatRepoSlug, safeArray } from "../utils/safe";
import type { WebhookRecentRun } from "../types/api";

interface AutoAgentsProps {
  onNavigateToHitl: () => void;
}

export function AutoAgents({ onNavigateToHitl }: AutoAgentsProps) {
  const [runs, setRuns] = useState<WebhookRecentRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [copiedCli, setCopiedCli] = useState(false);
  const [copiedHook, setCopiedHook] = useState(false);

  const rawBase = apiClient.apiBaseUrl();
  const resolvedApiBase = rawBase.startsWith("http")
    ? rawBase
    : `${typeof window !== "undefined" ? window.location.origin : ""}${rawBase}`;
  const cliCommand = `python scripts/watch_local.py --repo . --api ${resolvedApiBase} --interval 5`;
  const webhookUrl = `${resolvedApiBase}/webhooks/github`;

  const loadRuns = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiClient.listRecentWebhooks();
      setRuns(safeArray<WebhookRecentRun>(res?.runs));
    } catch {
      setRuns([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadRuns();
    const timer = window.setInterval(() => {
      void loadRuns();
    }, 15000);
    return () => window.clearInterval(timer);
  }, [loadRuns]);

  const copyText = async (text: string, which: "cli" | "hook") => {
    try {
      await navigator.clipboard.writeText(text);
      if (which === "cli") {
        setCopiedCli(true);
        setTimeout(() => setCopiedCli(false), 1800);
      } else {
        setCopiedHook(true);
        setTimeout(() => setCopiedHook(false), 1800);
      }
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <div className="space-y-8">
      <div className="grid grid-cols-1 items-stretch gap-6 lg:grid-cols-2">
        {/* Local Project Watcher */}
        <section
          className="surface-panel flex flex-col space-y-5 p-7"
          data-tour="auto-agents-watcher"
        >
          <div className="border-b border-white/[0.08] pb-4">
            <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA]">
              Local Project Watcher
            </h2>
            <p className="mt-1.5 text-[15.5px] leading-relaxed text-[#B6BFCF]">
              Watches <code className="text-[#F5F7FA]">git diff HEAD</code> and auto-submits
              uncommitted changes to HITL Queue.
            </p>
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                Run in your local repository
              </span>
              <button
                type="button"
                onClick={() => void copyText(cliCommand, "cli")}
                className="btn-secondary h-8 min-h-[32px] shrink-0 px-3 py-1 text-[13px]"
              >
                {copiedCli ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#34D399]" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" />
                    Copy CLI
                  </>
                )}
              </button>
            </div>
            <pre className="scroll-code w-full overflow-x-auto whitespace-pre rounded-lg border border-white/[0.08] bg-[#0C0E13] px-4 py-3.5 font-mono text-[13.5px] leading-6 text-[#34D399]">
              {cliCommand}
            </pre>
          </div>

          <ul className="list-disc space-y-2 pl-5 text-[15.5px] leading-relaxed text-[#B6BFCF]">
            <li>SHA-256 diff deduplication skips unchanged code automatically.</li>
            <li>Streams live AST, RAG, and Reflexion checks directly in your terminal.</li>
            <li>Verified patches appear below and inside the HITL Queue for sign-off.</li>
          </ul>
        </section>

        {/* GitHub Webhook Receiver */}
        <section className="surface-panel flex flex-col space-y-5 p-7">
          <div className="border-b border-white/[0.08] pb-4">
            <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA]">
              GitHub Pull Request Webhook
            </h2>
            <p className="mt-1.5 text-[15.5px] leading-relaxed text-[#B6BFCF]">
              Auto-triggers reviews on <code className="text-[#F5F7FA]">opened</code>,{" "}
              <code className="text-[#F5F7FA]">synchronize</code>, and{" "}
              <code className="text-[#F5F7FA]">reopened</code>.
            </p>
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                Payload URL
              </span>
              <button
                type="button"
                onClick={() => void copyText(webhookUrl, "hook")}
                className="btn-secondary h-8 min-h-[32px] shrink-0 px-3 py-1 text-[13px]"
              >
                {copiedHook ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#34D399]" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" />
                    Copy URL
                  </>
                )}
              </button>
            </div>
            <pre className="scroll-code w-full overflow-x-auto whitespace-pre rounded-lg border border-white/[0.08] bg-[#0C0E13] px-4 py-3.5 font-mono text-[13.5px] leading-6 text-[#F5F7FA]">
              {webhookUrl}
            </pre>
          </div>

          <div className="space-y-2 text-[15.5px] leading-relaxed text-[#B6BFCF]">
            <div className="grid grid-cols-[20px_1fr] gap-x-2">
              <span className="tabular-nums font-mono text-[#8B95A7]">1.</span>
              <span>
                Set Content type to <code className="text-[#F5F7FA]">application/json</code> in
                GitHub Repo Settings → Webhooks.
              </span>
            </div>
            <div className="grid grid-cols-[20px_1fr] gap-x-2">
              <span className="tabular-nums font-mono text-[#8B95A7]">2.</span>
              <span>
                Set <code className="text-[#F5F7FA]">GITHUB_WEBHOOK_SECRET</code> in backend env
                vars to enforce HMAC-SHA256 (<code className="text-[#F5F7FA]">X-Hub-Signature-256</code>).
              </span>
            </div>
            <div className="grid grid-cols-[20px_1fr] gap-x-2">
              <span className="tabular-nums font-mono text-[#8B95A7]">3.</span>
              <span>
                Select <strong className="text-[#F5F7FA]">Let me select individual events</strong> →
                check <strong className="text-[#F5F7FA]">Pull requests</strong>.
              </span>
            </div>
          </div>
        </section>
      </div>

      {/* Live Feed of Auto-Triggered Runs */}
      <section className="surface-panel space-y-5 p-7">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.08] pb-5">
          <div>
            <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA]">
              Autonomous Trigger Feed
            </h2>
            <p className="mt-1 text-[15px] text-[#B6BFCF]">
              Recent reviews launched by GitHub Webhooks or Local Project Watcher
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadRuns()}
            className="btn-secondary h-10 min-h-[40px] px-3.5 py-2 text-[14px]"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin text-[#34D399]" : ""}`} />
            Refresh
          </button>
        </div>

        {loading && runs.length === 0 ? (
          <CubeLoader size="sm" label="Loading autonomous runs..." />
        ) : runs.length === 0 ? (
          <div className="py-8 text-center text-[15.5px] text-[#B6BFCF]">
            No webhook or local-watcher runs yet. Start{" "}
            <code className="text-[#F5F7FA]">watch_local.py</code> or send a GitHub PR webhook to
            see live runs here.
          </div>
        ) : (
          <div className="divide-y divide-white/[0.07]">
            {runs.map((run) => (
              <div
                key={run.review_id}
                className="flex flex-wrap items-center justify-between gap-4 py-4 first:pt-0 last:pb-0"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="rounded-md border border-white/[0.1] bg-[#141821] px-3 py-1 font-mono text-[13px] font-medium text-[#34D399]">
                      {run.trigger_source}
                    </span>
                    <span className="font-mono text-[15px] font-medium text-[#F5F7FA]">
                      {formatRepoSlug(run.repo_url)}
                      {run.pr_number > 0 ? ` #${run.pr_number}` : ""}
                    </span>
                  </div>
                  <div className="tabular-nums mt-1.5 font-mono text-[13.5px] text-[#8B95A7]">
                    status: {run.status} · {run.total_findings} findings ·{" "}
                    {run.hallucination_flags} stripped
                  </div>
                </div>
                <button
                  type="button"
                  onClick={onNavigateToHitl}
                  className="btn-primary h-10 min-h-[40px] px-4 py-2 text-[14px]"
                >
                  Open in HITL Queue
                  <ArrowRight className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
