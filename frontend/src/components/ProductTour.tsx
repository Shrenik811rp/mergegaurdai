import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, X } from "lucide-react";

export type TourNavPage =
  | "workspace"
  | "hitl"
  | "prompts"
  | "dashboards"
  | "auto-agents"
  | "docs";

type Placement = "top" | "bottom" | "left" | "right";

interface TourStep {
  target: string;
  fallbackTarget?: string;
  tab: TourNavPage;
  placement: Placement;
  title: string;
  description: string;
}

const TOUR_STORAGE_KEY = "mergeguard_tour_v1_done";

const TOUR_STEPS: TourStep[] = [
  {
    target: "model-selector",
    tab: "workspace",
    placement: "bottom",
    title: "Dynamic Multi-Model Router",
    description:
      "Discovers live models and pricing across Gemini, OpenAI, Claude, OpenRouter, and Ollama by capability tier—zero hardcoded model IDs.",
  },
  {
    target: "pr-input",
    tab: "workspace",
    placement: "bottom",
    title: "PR / Commit URL & Example Presets",
    description:
      "Paste any GitHub /pull/<num> or /commit/<sha> URL, or click an Example Preset like Sample Security PR (#42) to test end-to-end.",
  },
  {
    target: "run-review",
    tab: "workspace",
    placement: "bottom",
    title: "Run 8-Stage LangGraph Review",
    description:
      "Launches the StateGraph agent: diff fetch, hybrid RAG, AST pre-check, tool-calling review, hallucination guard, and Reflexion patch loop.",
  },
  {
    target: "pipeline-header",
    tab: "workspace",
    placement: "right",
    title: "Glass-Box Live Activity Feed",
    description:
      "Watch every node stream live over SSE—including files changed, AST issues, tool calls, stripped hallucinations, and self-correction retries.",
  },
  {
    target: "rag-panel",
    tab: "workspace",
    placement: "left",
    title: "Cited Technical Docs Q&A & Upload",
    description:
      "Query ingested docs with hybrid pgvector + BM25 RRF search or upload custom Markdown rules to get grounded [filename §section, chunk_N] citations.",
  },
  {
    target: "hitl-actions",
    fallbackTarget: "hitl-inbox",
    tab: "hitl",
    placement: "top",
    title: "HITL Queue & Oppose / Revise Loop",
    description:
      "Inspect verified vs. stripped findings, auto-fix patches, and unified diffs. Approve & Post, Reject, or Oppose & Ask AI to Revise.",
  },
  {
    target: "prompt-lab-toolbar",
    tab: "prompts",
    placement: "bottom",
    title: "Prompt Lab & Live LLM Render",
    description:
      "Edit versioned Jinja2 templates, fill example variables with one click, and test live LLM output before saving to MongoDB.",
  },
  {
    target: "dashboards-tabs",
    tab: "dashboards",
    placement: "bottom",
    title: "3-in-1 Executive Dashboards",
    description:
      "Track Engineering BI turnaround, Ragas faithfulness & hallucination metrics, and Redis cache hit ratio + infra health.",
  },
  {
    target: "auto-agents-watcher",
    tab: "auto-agents",
    placement: "right",
    title: "Autonomous Watcher & Webhooks",
    description:
      "Run the local git-diff watcher CLI or wire GitHub pull_request webhooks so reviews trigger automatically without manual pasting.",
  },
  {
    target: "nav-docs",
    tab: "docs",
    placement: "right",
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

function findTourTarget(step: TourStep): Element | null {
  return (
    document.querySelector(`[data-tour="${step.target}"]`) ||
    (step.fallbackTarget
      ? document.querySelector(`[data-tour="${step.fallbackTarget}"]`)
      : null)
  );
}

function computePopoverPosition(
  cutout: RectBox | null,
  preferred: Placement,
  vw: number,
  vh: number,
  cardWidth: number,
  cardHeight: number
): { top: number; left: number } {
  if (!cutout) {
    return {
      top: Math.max(16, Math.round((vh - cardHeight) / 2)),
      left: Math.max(16, Math.round((vw - cardWidth) / 2)),
    };
  }

  const gap = 16;
  const margin = 16;
  const spaceBottom = vh - (cutout.top + cutout.height + gap);
  const spaceTop = cutout.top - gap;
  const spaceRight = vw - (cutout.left + cutout.width + gap);
  const spaceLeft = cutout.left - gap;

  const fits = (p: Placement): boolean => {
    if (p === "bottom") return spaceBottom >= cardHeight + margin;
    if (p === "top") return spaceTop >= cardHeight + margin;
    if (p === "right") return spaceRight >= cardWidth + margin;
    return spaceLeft >= cardWidth + margin;
  };

  let chosen: Placement = preferred;
  if (!fits(preferred)) {
    const candidates: Array<{ p: Placement; score: number }> = [
      { p: "bottom", score: spaceBottom - cardHeight },
      { p: "top", score: spaceTop - cardHeight },
      { p: "right", score: spaceRight - cardWidth },
      { p: "left", score: spaceLeft - cardWidth },
    ];
    candidates.sort((a, b) => b.score - a.score);
    chosen = candidates[0].p;
  }

  let top = margin;
  let left = margin;
  if (chosen === "bottom") {
    top = cutout.top + cutout.height + gap;
    left =
      cutout.left + cutout.width - cardWidth > margin && cutout.left > vw * 0.55
        ? cutout.left + cutout.width - cardWidth
        : cutout.left;
  } else if (chosen === "top") {
    top = cutout.top - cardHeight - gap;
    left = cutout.left;
  } else if (chosen === "right") {
    top = cutout.top;
    left = cutout.left + cutout.width + gap;
  } else {
    top = cutout.top;
    left = cutout.left - cardWidth - gap;
  }

  return {
    top: Math.min(Math.max(margin, top), vh - cardHeight - margin),
    left: Math.min(Math.max(margin, left), vw - cardWidth - margin),
  };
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

  useEffect(() => {
    if (!open) return;
    onSelectTab(step.tab);
    setRect(null);

    let resizeObs: ResizeObserver | null = null;
    let mutObs: MutationObserver | null = null;
    let cancelled = false;
    let scrolled = false;

    const updateMeasure = () => {
      if (cancelled) return;
      const el = findTourTarget(step);
      if (!el) return;
      if (!scrolled) {
        scrolled = true;
        el.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
      }
      const r = el.getBoundingClientRect();
      setRect({
        top: r.top,
        left: r.left,
        width: r.width,
        height: Math.min(r.height, window.innerHeight * 0.72),
      });
      if (!resizeObs && typeof ResizeObserver !== "undefined") {
        resizeObs = new ResizeObserver(() => updateMeasure());
        resizeObs.observe(el);
      }
    };

    const startTime = Date.now();
    const poll = window.setInterval(() => {
      updateMeasure();
      if (findTourTarget(step) || Date.now() - startTime > 2500) {
        window.clearInterval(poll);
      }
    }, 80);

    if (typeof MutationObserver !== "undefined") {
      mutObs = new MutationObserver(() => updateMeasure());
      mutObs.observe(document.body, { childList: true, subtree: true });
    }

    window.addEventListener("resize", updateMeasure);
    window.addEventListener("scroll", updateMeasure, true);
    updateMeasure();

    return () => {
      cancelled = true;
      window.clearInterval(poll);
      resizeObs?.disconnect();
      mutObs?.disconnect();
      window.removeEventListener("resize", updateMeasure);
      window.removeEventListener("scroll", updateMeasure, true);
    };
  }, [open, step, onSelectTab]);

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
  const cutout: RectBox | null = rect
    ? {
        top: Math.max(4, rect.top - pad),
        left: Math.max(4, rect.left - pad),
        width: rect.width + pad * 2,
        height: rect.height + pad * 2,
      }
    : null;

  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const cardWidth = Math.min(330, vw - 32);
  const cardHeight = 195;
  const pos = computePopoverPosition(cutout, step.placement, vw, vh, cardWidth, cardHeight);

  const progressPct = Math.round(((stepIdx + 1) / TOUR_STEPS.length) * 100);
  const isLast = stepIdx === TOUR_STEPS.length - 1;

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Product Tour">
      {/* Crisp SVG Cutout Backdrop (zero blur so spotlighted element is 100% sharp) */}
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
                rx={10}
                ry={10}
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
          fill="rgba(5, 6, 9, 0.78)"
          mask="url(#mergeguard-tour-mask)"
        />
      </svg>

      {/* Spotlight Highlight Ring */}
      {cutout && (
        <div
          className="pointer-events-none fixed rounded-[10px] border-[1.5px] border-[#34D399]/80 shadow-[0_0_0_3px_rgba(52,211,153,0.14)] transition-all duration-300 ease-out"
          style={{
            top: cutout.top,
            left: cutout.left,
            width: cutout.width,
            height: cutout.height,
          }}
        />
      )}

      {/* Compact Floating Tour Card (1-2pt smaller than main page prose) */}
      <div
        className="fixed z-50 space-y-3 rounded-xl border border-white/[0.16] bg-[#12151D] p-4 shadow-[0_20px_48px_rgba(0,0,0,0.75)] transition-all duration-200"
        style={{
          top: pos.top,
          left: pos.left,
          width: cardWidth,
        }}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="rounded border border-white/[0.1] bg-[#171B24] px-2 py-0.5 font-mono text-[11.5px] font-medium text-[#9AA4B5]">
            Step {stepIdx + 1} of {TOUR_STEPS.length}
          </span>
          <button
            type="button"
            onClick={finishTour}
            className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11.5px] font-medium text-[#9AA4B5] hover:bg-white/[0.06] hover:text-[#F5F7FA]"
          >
            Skip Tour
            <X className="h-3 w-3" />
          </button>
        </div>

        <div className="h-1 w-full overflow-hidden rounded-full bg-[#1C212E]">
          <div
            className="h-full rounded-full bg-[#34D399] transition-all duration-200"
            style={{ width: `${progressPct}%` }}
          />
        </div>

        <div>
          <h3 className="text-[14.5px] font-semibold text-[#F5F7FA]">{step.title}</h3>
          <p className="mt-1 text-[12.5px] leading-[1.55] text-[#B6BFCF]">{step.description}</p>
        </div>

        <div className="flex items-center justify-between pt-1">
          <button
            type="button"
            disabled={stepIdx === 0}
            onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-white/[0.12] bg-[#171B24] px-3 py-1.5 text-[12px] font-medium text-[#E6EAF2] transition hover:bg-[#1F2532] disabled:opacity-50"
          >
            <ArrowLeft className="h-3 w-3" />
            Previous
          </button>

          <button
            type="button"
            onClick={() => (isLast ? finishTour() : setStepIdx((i) => i + 1))}
            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg bg-[#F5F7FA] px-3 py-1.5 text-[12px] font-semibold text-[#0A0B0E] transition hover:bg-white"
          >
            {isLast ? "Finish Tour" : "Next"}
            {!isLast && <ArrowRight className="h-3 w-3" />}
          </button>
        </div>
      </div>
    </div>
  );
}
