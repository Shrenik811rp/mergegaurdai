import { useCallback, useEffect, useState } from "react";
import {
  GitPullRequest,
  CheckSquare,
  FlaskConical,
  BarChart3,
  Bot,
  BookOpenText,
  Compass,
  Menu,
  X,
} from "lucide-react";
import { apiClient } from "./api/client";
import { FullPagePreloader } from "./components/CubeLoader";
import { DynamicModelSelector } from "./components/DynamicModelSelector";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ProductTour, type TourNavPage } from "./components/ProductTour";
import { AutoAgents } from "./pages/AutoAgents";
import { Dashboards } from "./pages/Dashboards";
import { Documentation } from "./pages/Documentation";
import { HitlQueue } from "./pages/HitlQueue";
import { PromptLab } from "./pages/PromptLab";
import { ReviewWorkspace } from "./pages/ReviewWorkspace";
import type { CapabilityTier } from "./types/api";

const NAV_ITEMS: Array<{
  id: TourNavPage;
  label: string;
  subtitle: string;
  shortcut: string;
  icon: typeof GitPullRequest;
  tourId?: string;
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
    subtitle: "Human approval gate & AI revision loop",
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
  {
    id: "auto-agents",
    label: "Auto-Agents",
    subtitle: "Local watcher CLI & GitHub webhooks",
    shortcut: "5",
    icon: Bot,
  },
  {
    id: "docs",
    label: "Docs & Guide",
    subtitle: "Interactive examples, architecture & FAQ",
    shortcut: "6",
    icon: BookOpenText,
    tourId: "nav-docs",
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
  const [page, setPage] = useState<TourNavPage>("workspace");
  const [selectedTier, setSelectedTier] = useState<CapabilityTier>("tier:lightweight");
  const [booting, setBooting] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [workspacePrefill, setWorkspacePrefill] = useState<{
    repoUrl: string;
    prNumber: string;
  } | null>(null);

  useEffect(() => {
    let active = true;
    void apiClient
      .getHealthReady()
      .catch(() => null)
      .finally(() => {
        if (active) setBooting(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if (tourOpen) return;
      const tag = (ev.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const match = NAV_ITEMS.find((item) => item.shortcut === ev.key);
      if (match) setPage(match.id);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [tourOpen]);

  const handleOpenTour = useCallback(() => setTourOpen(true), []);
  const handleCloseTour = useCallback(() => setTourOpen(false), []);

  const currentNav = NAV_ITEMS.find((n) => n.id === page) ?? NAV_ITEMS[0];

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between border-b border-[#A79BFF]/12 px-5">
        <div className="flex items-center gap-3">
          <BrandMark />
          <div className="flex items-center gap-2">
            <span className="text-base font-semibold tracking-tight text-white">MergeGuard</span>
            <span className="rounded-full border border-[#A79BFF]/20 bg-[#2E2758]/80 px-2 py-0.5 font-mono text-[11px] text-[#D8D0FF]">
              v0.1
            </span>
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
              data-tour={item.tourId}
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
    </div>
  );

  return (
    <ErrorBoundary scopeLabel="MergeGuard Application">
      <div className="midnight-canvas flex min-h-screen text-[15px] leading-relaxed text-[#EDE9FE]">
        <FullPagePreloader visible={booting} />
        <ProductTour
          open={tourOpen}
          booting={booting}
          onOpen={handleOpenTour}
          onClose={handleCloseTour}
          onSelectTab={setPage}
        />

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
          <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-[#A79BFF]/10 bg-[#130F2A]/60 px-6 backdrop-blur-xl">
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

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setTourOpen(true)}
                className="inline-flex items-center gap-2 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/70 px-3.5 py-2 text-sm font-medium text-[#D8D0FF] backdrop-blur-md transition hover:border-[#8B6CFF]/60 hover:text-white active:scale-[0.98]"
              >
                <Compass className="h-4 w-4 text-[#A78BFA]" />
                <span className="hidden sm:inline">Guided Tour</span>
              </button>
              <div data-tour="model-selector">
                <DynamicModelSelector selectedTier={selectedTier} onTierChange={setSelectedTier} />
              </div>
            </div>
          </header>

          <main className="mx-auto w-full max-w-[1480px] flex-1 p-6">
            <ErrorBoundary key={page} scopeLabel={currentNav.label}>
              {page === "workspace" && (
                <ReviewWorkspace
                  selectedTier={selectedTier}
                  prefill={workspacePrefill}
                  onClearPrefill={() => setWorkspacePrefill(null)}
                  onNavigateToHitl={() => setPage("hitl")}
                />
              )}
              {page === "hitl" && <HitlQueue />}
              {page === "prompts" && <PromptLab />}
              {page === "dashboards" && <Dashboards />}
              {page === "auto-agents" && (
                <AutoAgents onNavigateToHitl={() => setPage("hitl")} />
              )}
              {page === "docs" && (
                <Documentation
                  onReplayTour={() => setTourOpen(true)}
                  onTryInWorkspace={(repoUrl, prNumber) => {
                    setWorkspacePrefill({ repoUrl, prNumber });
                    setPage("workspace");
                  }}
                />
              )}
            </ErrorBoundary>
          </main>
        </div>
      </div>
    </ErrorBoundary>
  );
}

export default App;
