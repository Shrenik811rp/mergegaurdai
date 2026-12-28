import type { CSSProperties } from "react";
import "./CubeLoader.css";

interface CubeLoaderProps {
  size?: "sm" | "md" | "lg";
  label?: string;
  sublabel?: string;
  className?: string;
}

const SIZE_MAP: Record<"sm" | "md" | "lg", string> = {
  sm: "20px",
  md: "28px",
  lg: "32px",
};

export function CubeLoader({
  size = "md",
  label,
  sublabel,
  className = "",
}: CubeLoaderProps) {
  const style = { "--size": SIZE_MAP[size] } as CSSProperties;

  return (
    <div
      className={`flex flex-col items-center justify-center gap-6 py-4 ${className}`}
      role="status"
      aria-live="polite"
    >
      <div className="relative pt-8">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-4 mx-auto h-16 w-16 rounded-full bg-[#38BDF8]/15 blur-xl"
        />
        <div className="boxes relative" style={style}>
          <div className="box">
            <div />
            <div />
            <div />
            <div />
          </div>
          <div className="box">
            <div />
            <div />
            <div />
            <div />
          </div>
          <div className="box">
            <div />
            <div />
            <div />
            <div />
          </div>
          <div className="box">
            <div />
            <div />
            <div />
            <div />
          </div>
        </div>
      </div>

      {(label || sublabel) && (
        <div className="text-center">
          {label && <p className="text-sm font-medium text-[#F3F5F8]">{label}</p>}
          {sublabel && <p className="mt-1 font-mono text-xs text-[#98A2B3]">{sublabel}</p>}
        </div>
      )}
    </div>
  );
}

interface FullPagePreloaderProps {
  visible: boolean;
  label?: string;
  sublabel?: string;
}

export function FullPagePreloader({
  visible,
  label = "Initializing MergeGuard AI",
  sublabel = "Checking backend readiness & discovering live model tiers...",
}: FullPagePreloaderProps) {
  if (!visible) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#07080C]/92 backdrop-blur-sm transition-opacity duration-200">
      <div className="surface-panel px-12 py-10">
        <CubeLoader size="lg" label={label} sublabel={sublabel} />
      </div>
    </div>
  );
}
