import { useCallback, useEffect, useState } from "react";
import {
  Terminal,
  Webhook,
  Copy,
  Check,
  RefreshCw,
  ArrowRight,
} from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import { safeArray } from "../utils/safe";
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
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* Local Project Watcher */}
        <section className="surface-panel space-y-4 p-6" data-tour="auto-agents-watcher">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-white/[0.08] bg-[#121620] text-[#2EE59D]">
              <Terminal className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold tracking-tight text-[#F3F5F8]">
                Local Project Watcher
              </h2>
              <p className="text-sm text-[#98A2B3]">
                Watches <code className="text-[#F3F5F8]">git diff HEAD</code> and auto-submits
                uncommitted changes to HITL Queue
              </p>
            </div>
          </div>

          <div className="rounded-lg border border-white/[0.08] bg-[#090B10] p-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                Run in your local repository
              </span>
              <button
                type="button"
                onClick={() => void copyText(cliCommand, "cli")}
                className="btn-secondary inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs"
              >
                {copiedCli ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#2EE59D]" />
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
            <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs leading-6 text-emerald-300">
              {cliCommand}
            </pre>
          </div>

          <ul className="list-disc space-y-1.5 pl-5 text-sm text-[#98A2B3]">
            <li>SHA-256 diff deduplication skips unchanged code automatically.</li>
            <li>Streams live AST, RAG, and Reflexion checks directly in your terminal.</li>
            <li>Verified patches appear below and inside the HITL Queue for sign-off.</li>
          </ul>
        </section>

        {/* GitHub Webhook Receiver */}
        <section className="surface-panel space-y-4 p-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-white/[0.08] bg-[#121620] text-[#38BDF8]">
              <Webhook className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold tracking-tight text-[#F3F5F8]">
                GitHub Pull Request Webhook
              </h2>
              <p className="text-sm text-[#98A2B3]">
                Auto-triggers reviews on <code className="text-[#F3F5F8]">opened</code>,{" "}
                <code className="text-[#F3F5F8]">synchronize</code>, and{" "}
                <code className="text-[#F3F5F8]">reopened</code>
              </p>
            </div>
          </div>

          <div className="rounded-lg border border-white/[0.08] bg-[#090B10] p-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                Payload URL
              </span>
              <button
                type="button"
                onClick={() => void copyText(webhookUrl, "hook")}
                className="btn-secondary inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs"
              >
                {copiedHook ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#2EE59D]" />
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
            <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs leading-6 text-[#F3F5F8]">
              {webhookUrl}
            </pre>
          </div>

          <ol className="list-decimal space-y-1.5 pl-5 text-sm text-[#98A2B3]">
            <li>
              Set Content type to <code className="text-[#F3F5F8]">application/json</code> in GitHub
              Repo Settings → Webhooks.
            </li>
            <li>
              Set <code className="text-[#F3F5F8]">GITHUB_WEBHOOK_SECRET</code> in backend env vars
              to enforce HMAC-SHA256 (<code className="text-[#F3F5F8]">X-Hub-Signature-256</code>).
            </li>
            <li>
              Select <strong className="text-[#F3F5F8]">Let me select individual events</strong> →
              check <strong className="text-[#F3F5F8]">Pull requests</strong>.
            </li>
          </ol>
        </section>
      </div>

      {/* Live Feed of Auto-Triggered Runs */}
      <section className="surface-panel space-y-4 p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold tracking-tight text-[#F3F5F8]">
              Autonomous Trigger Feed
            </h2>
            <p className="text-sm text-[#98A2B3]">
              Recent reviews launched by GitHub Webhooks or Local Project Watcher
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadRuns()}
            className="btn-secondary inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin text-[#38BDF8]" : ""}`} />
            Refresh
          </button>
        </div>

        {loading && runs.length === 0 ? (
          <CubeLoader size="sm" label="Loading autonomous runs..." />
        ) : runs.length === 0 ? (
          <div className="surface-card p-6 text-center text-sm text-[#98A2B3]">
            No webhook or local-watcher runs yet. Start{" "}
            <code className="text-[#F3F5F8]">watch_local.py</code> or send a GitHub PR webhook to
            see live runs here.
          </div>
        ) : (
          <div className="space-y-3">
            {runs.map((run) => (
              <div
                key={run.review_id}
                className="surface-card flex flex-wrap items-center justify-between gap-4 p-4"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-2.5 py-0.5 font-mono text-xs font-medium text-[#7DD3FC]">
                      {run.trigger_source}
                    </span>
                    <span className="font-mono text-sm font-medium text-[#F3F5F8]">
                      {run.repo_url}
                      {run.pr_number > 0 ? ` #${run.pr_number}` : ""}
                    </span>
                  </div>
                  <div className="tabular-nums mt-1 font-mono text-xs text-[#667085]">
                    status: {run.status} · {run.total_findings} findings ·{" "}
                    {run.hallucination_flags} stripped
                  </div>
                </div>
                <button
                  type="button"
                  onClick={onNavigateToHitl}
                  className="btn-primary inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs"
                >
                  Open in HITL Queue
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
