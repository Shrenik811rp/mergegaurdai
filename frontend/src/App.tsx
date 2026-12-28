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
    <div className="flex h-7 w-7 items-center justify-center rounded-lg border border-[#2EE59D]/40 bg-[#0F1219] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="mg-brand-grad" x1="0" y1="0" x2="24" y2="24" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#2EE59D" />
            <stop offset="100%" stopColor="#38BDF8" />
          </linearGradient>
        </defs>
        <path
          d="M7 16.5V7.5L12 12.5L17 7.5V16.5"
          stroke="url(#mg-brand-grad)"
          strokeWidth="2.2"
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
      <div className="flex h-14 items-center justify-between border-b border-white/[0.07] px-4">
        <div className="flex items-center gap-2.5">
          <BrandMark />
          <div className="flex items-center gap-2">
            <span className="text-[15px] font-semibold tracking-tight text-[#F3F5F8]">
              MergeGuard
            </span>
            <span className="rounded-md border border-white/[0.08] bg-white/[0.05] px-1.5 py-0.5 font-mono text-[11px] text-[#98A2B3]">
              v0.1
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded-lg p-1.5 text-[#98A2B3] hover:bg-white/[0.04] hover:text-[#F3F5F8] lg:hidden"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 p-3">
        <div className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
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
              className={`group relative flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium transition-all duration-150 ${
                active
                  ? "border border-white/[0.09] bg-white/[0.07] text-[#F3F5F8]"
                  : "border border-transparent text-[#98A2B3] hover:bg-white/[0.04] hover:text-[#F3F5F8]"
              }`}
            >
              {active && (
                <span className="absolute left-0 top-1.5 bottom-1.5 w-[2.5px] rounded-full bg-gradient-to-b from-[#2EE59D] to-[#38BDF8]" />
              )}
              <span className="flex items-center gap-2.5">
                <Icon
                  className={`h-4 w-4 ${
                    active ? "text-[#2EE59D]" : "text-[#667085] group-hover:text-[#98A2B3]"
                  }`}
                />
                {item.label}
              </span>
              <kbd className="rounded border border-white/[0.08] bg-[#090B10] px-1.5 py-0.5 font-mono text-[11px] text-[#667085]">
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
      <div className="obsidian-canvas flex min-h-screen text-[14.5px] leading-relaxed text-[#F3F5F8]">
        <FullPagePreloader visible={booting} />
        <ProductTour
          open={tourOpen}
          booting={booting}
          onOpen={handleOpenTour}
          onClose={handleCloseTour}
          onSelectTab={setPage}
        />

        {/* Desktop Left Rail */}
        <aside className="hidden w-[248px] shrink-0 border-r border-white/[0.07] bg-[#0B0D13] lg:block">
          {sidebarContent}
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-40 flex lg:hidden">
            <div className="w-[260px] border-r border-white/[0.08] bg-[#0B0D13]">
              {sidebarContent}
            </div>
            <div
              className="flex-1 bg-black/70"
              onClick={() => setMobileOpen(false)}
            />
          </div>
        )}

        {/* Main Content */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-white/[0.07] bg-[#0B0D13]/90 px-5 backdrop-blur-md">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                className="rounded-lg border border-white/[0.1] bg-[#151924] p-1.5 text-[#98A2B3] hover:text-[#F3F5F8] lg:hidden"
              >
                <Menu className="h-4 w-4" />
              </button>
              <div>
                <h1 className="text-[15px] font-semibold tracking-tight text-[#F3F5F8]">
                  {currentNav.label}
                </h1>
                <p className="hidden text-xs text-[#667085] sm:block">{currentNav.subtitle}</p>
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => setTourOpen(true)}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                <Compass className="h-3.5 w-3.5 text-[#38BDF8]" />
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
