import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

interface ErrorBoundaryProps {
  children: ReactNode;
  scopeLabel?: string;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, errorMessage: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error?.message || "An unexpected rendering error occurred.",
    };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo): void {
    console.error("[MergeGuard ErrorBoundary]", error, errorInfo);
  }

  handleReload = (): void => {
    this.setState({ hasError: false, errorMessage: "" });
  };

  render(): ReactNode {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-[260px] items-center justify-center p-6">
          <div className="surface-panel max-w-lg space-y-4 border-rose-500/30 p-6 text-center">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-lg border border-rose-500/25 bg-[#1F1216] text-rose-300">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-[#F3F5F8]">
                {this.props.scopeLabel ? `${this.props.scopeLabel} Crashed` : "View Error"}
              </h2>
              <p className="mt-1.5 font-mono text-xs text-rose-200">{this.state.errorMessage}</p>
            </div>
            <button
              type="button"
              onClick={this.handleReload}
              className="btn-primary"
            >
              <RotateCcw className="h-4 w-4" />
              Reload View
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
