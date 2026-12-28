import { useCallback, useEffect, useState } from "react";
import { FileCode2, Save, Play, Sparkles } from "lucide-react";
import { apiClient } from "../api/client";
import { CubeLoader } from "../components/CubeLoader";
import type {
  CapabilityTier,
  PromptRenderResponse,
  PromptSummary,
  PromptTemplateSpec,
} from "../types/api";

const EXAMPLE_VARS: Record<string, string> = {
  repo: "mergeguard/demo",
  pr_number: "42",
  diff_text: "+ debug_key = 'sk-demo123456'\n+ if eval(token): return True",
  rag_context: "[SECURITY_POLICY.md §Secrets, chunk_0]: Never hardcode API keys or use eval().",
  static_findings: "[{\"rule_id\": \"HARDCODED_SECRET\", \"line_number\": 12}]",
  query: "What triggers ERR_AUTH_401?",
  context: "[API_SPEC.md §Errors, chunk_1]: Missing bearer token returns ERR_AUTH_401.",
};

export function PromptLab() {
  const [prompts, setPrompts] = useState<PromptSummary[]>([]);
  const [selectedName, setSelectedName] = useState<string>("");
  const [spec, setSpec] = useState<PromptTemplateSpec | null>(null);
  const [varsJson, setVarsJson] = useState<string>("{}");
  const [executeLlm, setExecuteLlm] = useState(false);
  const [rendered, setRendered] = useState<PromptRenderResponse | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [rendering, setRendering] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoadingList(true);
    try {
      const resp = await apiClient.listPrompts();
      setPrompts(resp.templates);
      if (resp.templates.length > 0 && !selectedName) {
        setSelectedName(resp.templates[0].name);
      }
    } finally {
      setLoadingList(false);
    }
  }, [selectedName]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (!selectedName) return;
    void apiClient.getPrompt(selectedName).then((loaded) => {
      setSpec(loaded);
      setRendered(null);
      setErrorMsg(null);
      const sampleVars: Record<string, string> = {};
      for (const v of loaded.required_variables) {
        sampleVars[v] = `<${v}>`;
      }
      setVarsJson(JSON.stringify(sampleVars, null, 2));
    });
  }, [selectedName]);

  const handleFillExamples = () => {
    if (!spec) return;
    const filled: Record<string, string> = {};
    for (const v of spec.required_variables) {
      filled[v] = EXAMPLE_VARS[v] ?? `Example value for ${v}`;
    }
    setVarsJson(JSON.stringify(filled, null, 2));
  };

  const handleSave = async () => {
    if (!spec) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await apiClient.savePrompt(spec);
      setStatusMsg(`Saved ${res.template.name} v${res.template.version}`);
      await loadList();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save template");
    }
  };

  const handleRender = async () => {
    if (!spec) return;
    setRendering(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const parsedVars = JSON.parse(varsJson) as Record<string, unknown>;
      const res = await apiClient.renderPrompt(
        spec.name,
        parsedVars,
        executeLlm,
        spec.default_tier
      );
      setRendered(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Render failed");
    } finally {
      setRendering(false);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-4">
      <div className="surface-panel space-y-2.5 p-4">
        <div className="px-2 py-1 text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
          Templates ({prompts.length})
        </div>
        {loadingList ? (
          <CubeLoader size="sm" label="Loading templates..." />
        ) : (
          prompts.map((p) => {
            const active = selectedName === p.name;
            return (
              <button
                key={`${p.name}-${p.version}`}
                type="button"
                onClick={() => setSelectedName(p.name)}
                className={`relative w-full overflow-hidden rounded-lg p-3.5 text-left transition ${
                  active ? "glass-card-active" : "surface-card"
                }`}
              >
                {active && (
                  <span
                    className="absolute bottom-2.5 left-0 top-2.5 w-[2px] rounded-full bg-[#2EE59D]"
                    aria-hidden="true"
                  />
                )}
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2 text-sm font-medium text-[#F3F5F8]">
                    <FileCode2
                      className={`h-4 w-4 ${active ? "text-[#38BDF8]" : "text-[#667085]"}`}
                    />
                    {p.name}
                  </span>
                  <span className="rounded-md border border-white/[0.08] bg-[#090B10] px-2 py-0.5 font-mono text-[11px] text-[#98A2B3]">
                    v{p.version}
                  </span>
                </div>
                <div className="mt-1.5 font-mono text-xs text-[#667085]">{p.default_tier}</div>
              </button>
            );
          })
        )}
      </div>

      <div className="surface-panel space-y-5 p-6 lg:col-span-3">
        {!spec ? (
          <CubeLoader size="md" label="Loading prompt specification..." />
        ) : (
          <>
            <div
              className="flex flex-wrap items-center justify-between gap-3"
              data-tour="prompt-lab-toolbar"
            >
              <div>
                <h2 className="text-lg font-semibold tracking-tight text-[#F3F5F8]">
                  {spec.name}{" "}
                  <span className="ml-1 rounded-md border border-white/[0.1] bg-[#121620] px-2.5 py-0.5 font-mono text-xs text-[#98A2B3]">
                    v{spec.version}
                  </span>
                </h2>
                <p className="mt-1 text-sm text-[#98A2B3]">{spec.description}</p>
              </div>
              <div className="flex items-center gap-3">
                <select
                  value={spec.default_tier}
                  onChange={(e) =>
                    setSpec({ ...spec, default_tier: e.target.value as CapabilityTier })
                  }
                  className="glass-input rounded-lg px-3.5 py-2 font-mono text-sm"
                >
                  <option value="tier:lightweight">tier:lightweight</option>
                  <option value="tier:balanced">tier:balanced</option>
                  <option value="tier:free-fallback">tier:free-fallback</option>
                </select>
                <button
                  type="button"
                  onClick={handleSave}
                  className="btn-primary inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm"
                >
                  <Save className="h-4 w-4" />
                  Save Version
                </button>
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              {spec.required_variables.map((v) => (
                <span
                  key={v}
                  className="rounded-md border border-[#38BDF8]/25 bg-[#38BDF8]/10 px-2.5 py-1 font-mono text-xs text-[#7DD3FC]"
                >
                  {`{{ ${v} }}`}
                </span>
              ))}
            </div>

            <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
              <div>
                <label className="mb-2 block text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                  System Prompt
                </label>
                <textarea
                  rows={7}
                  value={spec.system_prompt}
                  onChange={(e) => setSpec({ ...spec, system_prompt: e.target.value })}
                  className="glass-input w-full rounded-lg font-mono text-sm leading-6"
                />
              </div>
              <div>
                <label className="mb-2 block text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                  User Jinja2 Template
                </label>
                <textarea
                  rows={7}
                  value={spec.user_template}
                  onChange={(e) => setSpec({ ...spec, user_template: e.target.value })}
                  className="glass-input w-full rounded-lg font-mono text-sm leading-6"
                />
              </div>
            </div>

            <div className="border-t border-white/[0.07] pt-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                  Test Render Variables (JSON)
                </label>
                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={handleFillExamples}
                    className="btn-secondary inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs"
                  >
                    <Sparkles className="h-3.5 w-3.5 text-[#38BDF8]" />
                    Fill Example Variables
                  </button>
                  <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[#98A2B3]">
                    <input
                      type="checkbox"
                      checked={executeLlm}
                      onChange={(e) => setExecuteLlm(e.target.checked)}
                      className="h-4 w-4 accent-[#2EE59D]"
                    />
                    Run Live LLM
                  </label>
                  <button
                    type="button"
                    onClick={handleRender}
                    disabled={rendering}
                    className="btn-accent-outline inline-flex items-center gap-2 rounded-lg px-4 py-1.5 text-sm disabled:opacity-50"
                  >
                    <Play className="h-4 w-4" />
                    Test Render
                  </button>
                </div>
              </div>
              <textarea
                rows={4}
                value={varsJson}
                onChange={(e) => setVarsJson(e.target.value)}
                className="glass-input w-full rounded-lg font-mono text-sm leading-6"
              />
            </div>

            {statusMsg && (
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-300">
                {statusMsg}
              </div>
            )}
            {errorMsg && (
              <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
                {errorMsg}
              </div>
            )}

            {rendering ? (
              <CubeLoader
                size="sm"
                label={
                  executeLlm
                    ? "Running live LLM completion..."
                    : "Rendering Jinja2 StrictUndefined template..."
                }
              />
            ) : (
              rendered && (
                <div className="space-y-4">
                  <div className="space-y-2 rounded-lg border border-white/[0.1] bg-[#090B10] p-5 text-sm">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-[#38BDF8]">
                      Rendered Prompt Preview
                    </div>
                    <pre className="whitespace-pre-wrap font-mono text-[13px] leading-6 text-[#F3F5F8]">
                      {rendered.rendered_user}
                    </pre>
                  </div>
                  {rendered.llm_output && (
                    <div className="space-y-2 rounded-lg border border-emerald-500/30 bg-[#090B10] p-5 text-sm">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-[#2EE59D]">
                          Live LLM Output
                        </span>
                        {rendered.telemetry && (
                          <span className="font-mono text-xs text-[#667085]">
                            {JSON.stringify(rendered.telemetry)}
                          </span>
                        )}
                      </div>
                      <pre className="whitespace-pre-wrap font-mono text-[13px] leading-6 text-emerald-300">
                        {rendered.llm_output}
                      </pre>
                    </div>
                  )}
                </div>
              )
            )}
          </>
        )}
      </div>
    </div>
  );
}
