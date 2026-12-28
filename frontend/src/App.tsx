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
    <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/[0.12] bg-[#12151C]">
      <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path
          d="M7 16.5V7.5L12 12.5L17 7.5V16.5"
          stroke="#34D399"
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
      <div className="flex h-[68px] shrink-0 items-center justify-between border-b border-white/[0.07] px-5">
        <div className="flex items-center gap-3">
          <BrandMark />
          <div className="flex items-center gap-2">
            <span className="text-[16.5px] font-semibold tracking-tight text-[#F5F7FA]">
              MergeGuard
            </span>
            <span className="tabular-nums rounded-md border border-white/[0.08] bg-white/[0.04] px-2 py-0.5 font-mono text-[12px] text-[#9AA4B5]">
              v0.1
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded-lg p-1.5 text-[#9AA4B5] hover:bg-white/[0.04] hover:text-[#F5F7FA] lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1.5 px-4 py-6">
        <div className="px-3 pb-2 text-[12px] font-medium uppercase tracking-[0.06em] text-[#8B95A7]">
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
              className={`group relative flex w-full items-center justify-between rounded-lg border px-3.5 py-3 text-[15.5px] font-medium transition-colors duration-150 ${
                active
                  ? "border-white/[0.08] bg-white/[0.05] text-[#F5F7FA]"
                  : "border-transparent text-[#9AA4B5] hover:bg-white/[0.03] hover:text-[#F5F7FA]"
              }`}
            >
              {active && (
                <span className="absolute bottom-2 left-0 top-2 w-[2.5px] rounded-r bg-[#34D399]" />
              )}
              <span className="flex items-center gap-3">
                <Icon
                  className={`h-[18px] w-[18px] ${
                    active ? "text-[#34D399]" : "text-[#8B95A7] group-hover:text-[#B6BFCF]"
                  }`}
                />
                {item.label}
              </span>
              <kbd className="tabular-nums rounded border border-white/[0.08] bg-[#0A0B0E] px-1.5 py-0.5 font-mono text-[11px] text-[#8B95A7]">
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
      <div className="obsidian-canvas flex min-h-screen w-full text-[16px] leading-[1.6] text-[#F5F7FA] lg:h-screen lg:overflow-hidden">
        <FullPagePreloader visible={booting} />
        <ProductTour
          open={tourOpen}
          booting={booting}
          onOpen={handleOpenTour}
          onClose={handleCloseTour}
          onSelectTab={setPage}
        />

        {/* Desktop Left Rail */}
        <aside className="hidden h-full w-[260px] shrink-0 flex-col overflow-y-auto border-r border-white/[0.07] bg-[#0D0F14] lg:flex">
          {sidebarContent}
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-40 flex lg:hidden">
            <div className="w-[260px] border-r border-white/[0.08] bg-[#0D0F14]">
              {sidebarContent}
            </div>
            <div
              className="flex-1 bg-black/70"
              onClick={() => setMobileOpen(false)}
            />
          </div>
        )}

        {/* Main Content */}
        <div className="flex h-full min-w-0 flex-1 flex-col overflow-hidden">
          <header className="relative z-20 flex h-[68px] shrink-0 items-center justify-between gap-4 border-b border-white/[0.07] bg-[#0A0B0E] px-6 lg:px-10">
            <div className="flex items-center gap-3.5">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                className="rounded-lg border border-white/[0.1] bg-[#171B24] p-2 text-[#B6BFCF] hover:text-[#F5F7FA] lg:hidden"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div>
                <h1 className="text-[21px] font-semibold tracking-[-0.02em] text-[#F5F7FA] sm:text-[23px]">
                  {currentNav.label}
                </h1>
                <p className="hidden text-[13.5px] text-[#9AA4B5] sm:block">{currentNav.subtitle}</p>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-2.5">
              <button
                type="button"
                onClick={() => setTourOpen(true)}
                className="btn-secondary h-10 min-h-[40px] whitespace-nowrap px-3.5 py-2 text-[14px]"
              >
                <Compass className="h-4 w-4 text-[#34D399]" />
                <span className="hidden sm:inline">Guided Tour</span>
              </button>
              <div data-tour="model-selector">
                <DynamicModelSelector selectedTier={selectedTier} onTierChange={setSelectedTier} />
              </div>
            </div>
          </header>

          <main className="flex-1 overflow-x-hidden overflow-y-auto">
            <div className="mx-auto w-full max-w-[1440px] px-6 py-8 sm:px-10 lg:px-12 lg:py-9">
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
            </div>
          </main>
        </div>
      </div>
    </ErrorBoundary>
  );
}
