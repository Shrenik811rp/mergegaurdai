import { useEffect, useState } from "react";
import { GitPullRequest, CheckSquare, FlaskConical, BarChart3, Menu, X } from "lucide-react";
import { apiClient } from "./api/client";
import { FullPagePreloader } from "./components/CubeLoader";
import { DynamicModelSelector } from "./components/DynamicModelSelector";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Dashboards } from "./pages/Dashboards";
import { HitlQueue } from "./pages/HitlQueue";
import { PromptLab } from "./pages/PromptLab";
import { ReviewWorkspace } from "./pages/ReviewWorkspace";
import { safeLower, safeString } from "./utils/safe";
import type { CapabilityTier, HealthDependencyInfo, HealthReadyResponse } from "./types/api";

type NavPage = "workspace" | "hitl" | "prompts" | "dashboards";

const NAV_ITEMS: Array<{
  id: NavPage;
  label: string;
  subtitle: string;
  shortcut: string;
  icon: typeof GitPullRequest;
}> = [
  {
    id: "workspace",
    label: "Review Workspace",
    subtitle: "LangGraph PR pipeline & cited RAG",
    shortcut: "1",
    icon: GitPullRequest,
  },
  {
    id: "hitl",
    label: "HITL Queue",
    subtitle: "Human approval gate & audit log",
    shortcut: "2",
    icon: CheckSquare,
  },
  {
    id: "prompts",
    label: "Prompt Lab",
    subtitle: "Versioned YAML/Jinja2 templates",
    shortcut: "3",
    icon: FlaskConical,
  },
  {
    id: "dashboards",
    label: "Dashboards",
    subtitle: "Engineering BI, AI Evals & Infra Ops",
    shortcut: "4",
    icon: BarChart3,
  },
];

function BrandMark() {
  return (
    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#7C5CFF] to-[#5C8DF6] shadow-[0_0_20px_rgba(124,92,255,0.4)]">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path
          d="M7 16.5V7.5L12 12.5L17 7.5V16.5"
          stroke="#FFFFFF"
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </div>
  );
}

export function App() {
  const [page, setPage] = useState<NavPage>("workspace");
  const [selectedTier, setSelectedTier] = useState<CapabilityTier>("tier:lightweight");
  const [booting, setBooting] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthReadyResponse | null>(null);

  useEffect(() => {
    let active = true;
    void apiClient
      .getHealthReady()
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {
        if (active) setHealth(null);
      })
      .finally(() => {
        if (active) setBooting(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      const tag = (ev.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const match = NAV_ITEMS.find((item) => item.shortcut === ev.key);
      if (match) setPage(match.id);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const currentNav = NAV_ITEMS.find((n) => n.id === page) ?? NAV_ITEMS[0];
  const topStatus = safeLower(health?.status);
  const depEntries = Object.entries(health?.dependencies ?? {}) as Array<
    [string, string | HealthDependencyInfo]
  >;

  const isDepHealthy = (dep: string | HealthDependencyInfo): boolean => {
    if (typeof dep === "string") {
      const s = safeLower(dep);
      return s === "healthy" || s === "ready" || s === "ok";
    }
    const statusOk = safeLower(dep?.status) === "healthy";
    const pgvectorOk =
      dep?.pgvector === undefined || safeLower(dep.pgvector) === "healthy";
    return statusOk && pgvectorOk;
  };

  const formatDepStatus = (dep: string | HealthDependencyInfo): string =>
    isDepHealthy(dep) ? "healthy" : safeString(typeof dep === "string" ? dep : dep?.status, "unhealthy");

  const isReady =
    (topStatus === "ready" || topStatus === "healthy" || topStatus === "ok") &&
    depEntries.every(([, dep]) => isDepHealthy(dep));
  const depCount = depEntries.length || 4;
  const depTooltip = health
    ? depEntries.map(([k, v]) => `${k}: ${formatDepStatus(v)}`).join(" | ")
    : "Backend unreachable";

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between border-b border-[#A79BFF]/12 px-5">
        <div className="flex items-center gap-3">
          <BrandMark />
          <div>
            <div className="flex items-center gap-2">
              <span className="text-base font-semibold tracking-tight text-white">MergeGuard</span>
              <span className="rounded-full border border-[#A79BFF]/20 bg-[#2E2758]/80 px-2 py-0.5 font-mono text-[11px] text-[#D8D0FF]">
                v0.1
              </span>
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded-lg p-1.5 text-[#A7A0C8] hover:bg-white/5 hover:text-white lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-2 p-4">
        <div className="px-3 pb-1 text-xs font-semibold uppercase tracking-wider text-[#A7A0C8]/70">
          Platform
        </div>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = page === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setPage(item.id);
                setMobileOpen(false);
              }}
              className={`group flex w-full items-center justify-between rounded-xl px-4 py-3 text-[15px] font-medium transition-all duration-150 ${
                active
                  ? "bg-[#7C5CFF] text-white shadow-[0_0_20px_rgba(124,92,255,0.4)]"
                  : "text-[#C4BCE8] hover:bg-[#241E46]/70 hover:text-white"
              }`}
            >
              <span className="flex items-center gap-3">
                <Icon
                  className={`h-4.5 w-4.5 ${
                    active ? "text-white" : "text-[#8B82B8] group-hover:text-[#D8D0FF]"
                  }`}
                />
                {item.label}
              </span>
              <kbd
                className={`rounded-md px-2 py-0.5 font-mono text-xs ${
                  active
                    ? "bg-white/15 text-white"
                    : "border border-[#A79BFF]/15 bg-[#1B1638]/80 text-[#A7A0C8]"
                }`}
              >
                {item.shortcut}
              </kbd>
            </button>
          );
        })}
      </nav>

      <div className="border-t border-[#A79BFF]/12 p-4">
        <div
          title={depTooltip}
          className="flex items-center justify-between rounded-2xl border border-[#A79BFF]/15 bg-[#1E1940]/70 p-3.5 text-sm backdrop-blur-md"
        >
          <span className="flex items-center gap-2.5 font-medium text-[#EDE9FE]">
            <span
              className={`h-2.5 w-2.5 rounded-full ${
                isReady
                  ? "animate-pulse bg-emerald-400 shadow-[0_0_8px_#34D399]"
                  : "bg-amber-400 shadow-[0_0_8px_#FBBF24]"
              }`}
            />
            System {isReady ? "Ready" : "Degraded"}
          </span>
          <span className="font-mono text-xs text-[#A7A0C8]">{depCount} deps</span>
        </div>
      </div>
    </div>
  );

  return (
    <ErrorBoundary scopeLabel="MergeGuard Application">
      <div className="midnight-canvas flex min-h-screen text-[15px] leading-relaxed text-[#EDE9FE]">
        <FullPagePreloader visible={booting} />

      {/* Desktop Left Rail */}
      <aside className="hidden w-[264px] shrink-0 border-r border-[#A79BFF]/12 bg-[#14102E]/70 backdrop-blur-xl lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="w-[272px] border-r border-[#A79BFF]/15 bg-[#14102E]/95 backdrop-blur-xl">
            {sidebarContent}
          </div>
          <div
            className="flex-1 bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-[#A79BFF]/10 bg-[#130F2A]/60 px-6 backdrop-blur-xl">
          <div className="flex items-center gap-3.5">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-xl border border-[#A79BFF]/20 bg-[#231D47]/70 p-2 text-[#D8D0FF] lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="text-xl font-semibold tracking-tight text-white">
                {currentNav.label}
              </h1>
              <p className="hidden text-sm text-[#A7A0C8] sm:block">{currentNav.subtitle}</p>
            </div>
          </div>

          <DynamicModelSelector selectedTier={selectedTier} onTierChange={setSelectedTier} />
        </header>

          <main className="mx-auto w-full max-w-[1480px] flex-1 p-6">
            <ErrorBoundary key={page} scopeLabel={currentNav.label}>
              {page === "workspace" && (
                <ReviewWorkspace
                  selectedTier={selectedTier}
                  onNavigateToHitl={() => setPage("hitl")}
                />
              )}
              {page === "hitl" && <HitlQueue />}
              {page === "prompts" && <PromptLab />}
              {page === "dashboards" && <Dashboards />}
            </ErrorBoundary>
          </main>
        </div>
      </div>
    </ErrorBoundary>
  );
}

export default App;
