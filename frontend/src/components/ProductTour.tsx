import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Sparkles, X } from "lucide-react";

export type TourNavPage =
  | "workspace"
  | "hitl"
  | "prompts"
  | "dashboards"
  | "auto-agents"
  | "docs";

interface TourStep {
  target: string;
  tab: TourNavPage;
  title: string;
  description: string;
}

const TOUR_STORAGE_KEY = "mergeguard_tour_v1_done";

const TOUR_STEPS: TourStep[] = [
  {
    target: "model-selector",
    tab: "workspace",
    title: "Dynamic Multi-Model Router",
    description:
      "Discovers live models and pricing across Gemini, OpenAI, Claude, OpenRouter, and Ollama by capability tier—zero hardcoded model IDs.",
  },
  {
    target: "pr-input",
    tab: "workspace",
    title: "PR / Commit URL & Example Presets",
    description:
      "Paste any GitHub /pull/<num> or /commit/<sha> URL, or click an Example Preset like Sample Security PR (#42) to test end-to-end.",
  },
  {
    target: "run-review",
    tab: "workspace",
    title: "Run 8-Stage LangGraph Review",
    description:
      "Launches the StateGraph agent: diff fetch, hybrid RAG, AST pre-check, tool-calling review, hallucination guard, and Reflexion patch loop.",
  },
  {
    target: "pipeline-feed",
    tab: "workspace",
    title: "Glass-Box Live Activity Feed",
    description:
      "Watch every node stream live over SSE—including files changed, AST issues, tool calls, stripped hallucinations, and self-correction retries.",
  },
  {
    target: "rag-panel",
    tab: "workspace",
    title: "Cited Technical Docs Q&A & Upload",
    description:
      "Query ingested docs with hybrid pgvector + BM25 RRF search or upload custom Markdown rules to get grounded [filename §section, chunk_N] citations.",
  },
  {
    target: "hitl-actions",
    tab: "hitl",
    title: "HITL Queue & Oppose / Revise Loop",
    description:
      "Inspect verified vs. stripped findings, auto-fix patches, and unified diffs. Approve & Post, Reject, or Oppose & Ask AI to Revise.",
  },
  {
    target: "prompt-lab",
    tab: "prompts",
    title: "Prompt Lab & Live LLM Render",
    description:
      "Edit versioned Jinja2 templates, fill example variables with one click, and test live LLM output before saving to MongoDB.",
  },
  {
    target: "dashboards-tabs",
    tab: "dashboards",
    title: "3-in-1 Executive Dashboards",
    description:
      "Track Engineering BI turnaround, Ragas faithfulness & hallucination metrics, and Redis cache hit ratio + infra health.",
  },
  {
    target: "auto-agents",
    tab: "auto-agents",
    title: "Autonomous Watcher & Webhooks",
    description:
      "Run the local git-diff watcher CLI or wire GitHub pull_request webhooks so reviews trigger automatically without manual pasting.",
  },
  {
    target: "nav-docs",
    tab: "docs",
    title: "Docs & Guide Anytime",
    description:
      "Open this reference guide anytime for copyable example inputs, architecture details, and one-click tour replay.",
  },
];

interface ProductTourProps {
  open: boolean;
  booting: boolean;
  onClose: () => void;
  onOpen: () => void;
  onSelectTab: (tab: TourNavPage) => void;
}

interface RectBox {
  top: number;
  left: number;
  width: number;
  height: number;
}

export function ProductTour({
  open,
  booting,
  onClose,
  onOpen,
  onSelectTab,
}: ProductTourProps) {
  const [stepIdx, setStepIdx] = useState(0);
  const [rect, setRect] = useState<RectBox | null>(null);

  useEffect(() => {
    if (booting) return;
    try {
      const done = window.localStorage.getItem(TOUR_STORAGE_KEY);
      if (!done) {
        onOpen();
      }
    } catch {
      // Ignore storage restrictions
    }
  }, [booting, onOpen]);

  const finishTour = useCallback(() => {
    try {
      window.localStorage.setItem(TOUR_STORAGE_KEY, "1");
    } catch {
      // Ignore storage restrictions
    }
    setStepIdx(0);
    onClose();
  }, [onClose]);

  const step = TOUR_STEPS[stepIdx] ?? TOUR_STEPS[0];

  const measureTarget = useCallback(() => {
    const el = document.querySelector(`[data-tour="${step.target}"]`);
    if (!el) {
      setRect(null);
      return;
    }
    const r = el.getBoundingClientRect();
    setRect({
      top: r.top,
      left: r.left,
      width: r.width,
      height: r.height,
    });
  }, [step.target]);

  useEffect(() => {
    if (!open) return;
    onSelectTab(step.tab);

    let rafId = 0;
    const timer = window.setTimeout(() => {
      const el = document.querySelector(`[data-tour="${step.target}"]`);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
      }
      rafId = window.requestAnimationFrame(() => measureTarget());
    }, 120);

    window.addEventListener("resize", measureTarget);
    window.addEventListener("scroll", measureTarget, true);
    return () => {
      window.clearTimeout(timer);
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", measureTarget);
      window.removeEventListener("scroll", measureTarget, true);
    };
  }, [open, step.tab, step.target, onSelectTab, measureTarget]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        finishTour();
      } else if (ev.key === "ArrowRight") {
        if (stepIdx >= TOUR_STEPS.length - 1) finishTour();
        else setStepIdx((i) => i + 1);
      } else if (ev.key === "ArrowLeft") {
        setStepIdx((i) => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, stepIdx, finishTour]);

  if (!open) return null;

  const pad = 8;
  const cutout = rect
    ? {
        top: Math.max(4, rect.top - pad),
        left: Math.max(4, rect.left - pad),
        width: rect.width + pad * 2,
        height: rect.height + pad * 2,
      }
    : null;

  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const cardWidth = Math.min(390, vw - 32);

  let cardTop = vh / 2 - 120;
  let cardLeft = vw / 2 - cardWidth / 2;
  if (cutout) {
    const spaceBelow = vh - (cutout.top + cutout.height);
    cardTop =
      spaceBelow > 240
        ? cutout.top + cutout.height + 16
        : Math.max(16, cutout.top - 230);
    cardLeft = Math.min(Math.max(16, cutout.left), vw - cardWidth - 16);
  }

  const progressPct = Math.round(((stepIdx + 1) / TOUR_STEPS.length) * 100);
  const isLast = stepIdx === TOUR_STEPS.length - 1;

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Product Tour">
      {/* Crisp SVG Cutout Backdrop (zero blur so spotlighted target stays 100% sharp) */}
      <svg
        className="fixed inset-0 h-full w-full cursor-pointer"
        onClick={finishTour}
        aria-hidden="true"
      >
        <defs>
          <mask id="mergeguard-tour-mask">
            <rect x="0" y="0" width="100%" height="100%" fill="white" />
            {cutout && (
              <rect
                x={cutout.left}
                y={cutout.top}
                width={cutout.width}
                height={cutout.height}
                rx={16}
                ry={16}
                fill="black"
                className="transition-all duration-300 ease-out"
              />
            )}
          </mask>
        </defs>
        <rect
          x="0"
          y="0"
          width="100%"
          height="100%"
          fill="rgba(7, 5, 20, 0.74)"
          mask="url(#mergeguard-tour-mask)"
        />
      </svg>

      {/* Spotlight Highlight Ring */}
      {cutout && (
        <div
          className="pointer-events-none fixed rounded-2xl border-2 border-[#A78BFA] shadow-[0_0_0_4px_rgba(124,92,255,0.22),0_0_28px_rgba(124,92,255,0.45)] transition-all duration-300 ease-out"
          style={{
            top: cutout.top,
            left: cutout.left,
            width: cutout.width,
            height: cutout.height,
          }}
        />
      )}

      {/* Floating Glass Popover */}
      <div
        className="glass-panel fixed z-50 space-y-4 p-5 transition-all duration-200"
        style={{
          top: Math.min(Math.max(16, cardTop), vh - 250),
          left: cardLeft,
          width: cardWidth,
        }}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#7C5CFF]/25 px-3 py-1 text-xs font-semibold text-[#D8D0FF]">
            <Sparkles className="h-3.5 w-3.5 text-[#A78BFA]" />
            Step {stepIdx + 1} of {TOUR_STEPS.length}
          </span>
          <button
            type="button"
            onClick={finishTour}
            className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium text-[#A7A0C8] hover:bg-white/10 hover:text-white"
          >
            Skip Tour
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#1E1940]">
          <div
            className="h-full rounded-full bg-[#7C5CFF] transition-all duration-200"
            style={{ width: `${progressPct}%` }}
          />
        </div>

        <div>
          <h3 className="text-base font-semibold text-white">{step.title}</h3>
          <p className="mt-1.5 text-sm leading-relaxed text-[#D8D0FF]">{step.description}</p>
        </div>

        <div className="flex items-center justify-between pt-1">
          <button
            type="button"
            disabled={stepIdx === 0}
            onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
            className="inline-flex items-center gap-1.5 rounded-full border border-[#A79BFF]/20 bg-[#231D47]/80 px-3.5 py-1.5 text-xs font-medium text-[#D8D0FF] transition hover:border-[#8B6CFF]/60 hover:text-white disabled:opacity-40"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Previous
          </button>

          <button
            type="button"
            onClick={() => (isLast ? finishTour() : setStepIdx((i) => i + 1))}
            className="inline-flex items-center gap-1.5 rounded-full bg-[#7C5CFF] px-4 py-1.5 text-xs font-semibold text-white shadow-[0_0_16px_rgba(124,92,255,0.45)] transition hover:bg-[#8B6CFF]"
          >
            {isLast ? "Finish Tour" : "Next"}
            {!isLast && <ArrowRight className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>
    </div>
  );
}
