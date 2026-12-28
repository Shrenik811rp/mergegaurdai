import { useCallback, useEffect, useState } from "react";
import { FileCode2, Save, Play, Sparkles, ChevronDown } from "lucide-react";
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

  const sysLines = spec ? spec.system_prompt.split("\n").length : 0;
  const userLines = spec ? spec.user_template.split("\n").length : 0;

  return (
    <div className="grid grid-cols-1 gap-7 lg:grid-cols-[300px_1fr]">
      <div className="surface-panel space-y-2.5 p-4">
        <div className="px-2 py-1 text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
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
                className={`relative w-full overflow-hidden rounded-lg p-5 text-left transition ${
                  active ? "glass-card-active" : "surface-card"
                }`}
              >
                {active && (
                  <span
                    className="absolute bottom-3 left-0 top-3 w-[2.5px] rounded-r bg-[#34D399]"
                    aria-hidden="true"
                  />
                )}
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2.5 text-[16px] font-medium text-[#F5F7FA]">
                    <FileCode2
                      className={`h-4 w-4 ${active ? "text-[#34D399]" : "text-[#8B95A7]"}`}
                    />
                    {p.name}
                  </span>
                  <span className="tabular-nums rounded-md border border-white/[0.08] bg-[#0C0E13] px-2.5 py-0.5 font-mono text-[13px] text-[#B6BFCF]">
                    v{p.version}
                  </span>
                </div>
                <div className="mt-2 font-mono text-[13.5px] text-[#8B95A7]">
                  {p.default_tier}
                </div>
              </button>
            );
          })
        )}
      </div>

      <div className="surface-panel min-w-0 space-y-6 p-7">
        {!spec ? (
          <CubeLoader size="md" label="Loading prompt specification..." />
        ) : (
          <>
            <div
              className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.08] pb-5"
              data-tour="prompt-lab-toolbar"
            >
              <div>
                <h2 className="text-[19px] font-semibold tracking-[-0.015em] text-[#F5F7FA] sm:text-[20px]">
                  {spec.name}{" "}
                  <span className="tabular-nums ml-1.5 rounded-md border border-white/[0.1] bg-[#141821] px-2.5 py-0.5 font-mono text-[13px] text-[#B6BFCF]">
                    v{spec.version}
                  </span>
                </h2>
                <p className="mt-1 text-[15.5px] text-[#B6BFCF]">{spec.description}</p>
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <div className="relative">
                  <select
                    value={spec.default_tier}
                    onChange={(e) =>
                      setSpec({ ...spec, default_tier: e.target.value as CapabilityTier })
                    }
                    className="dark-select h-10 min-w-[164px] px-3.5 py-1.5 font-mono text-[13.5px]"
                  >
                    <option value="tier:lightweight">tier:lightweight</option>
                    <option value="tier:balanced">tier:balanced</option>
                    <option value="tier:free-fallback">tier:free-fallback</option>
                  </select>
                  <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8B95A7]" />
                </div>
                <button
                  type="button"
                  onClick={handleSave}
                  className="btn-primary h-10 min-h-[40px] shrink-0 whitespace-nowrap px-4 py-2 text-[14.5px]"
                >
                  <Save className="h-4 w-4" />
                  Save Version
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="mr-1 text-[12px] font-medium uppercase tracking-[0.06em] text-[#8B95A7]">
                Variables
              </span>
              {spec.required_variables.map((v) => (
                <span
                  key={v}
                  className="whitespace-nowrap rounded-md border border-white/[0.09] bg-[#0C0E13] px-2.5 py-1 font-mono text-[12.5px] text-[#B6BFCF]"
                >
                  {`{{ ${v} }}`}
                </span>
              ))}
            </div>

            <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <label className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                    System Prompt
                  </label>
                  <span className="tabular-nums font-mono text-[12px] text-[#8B95A7]">
                    {sysLines} lines
                  </span>
                </div>
                <textarea
                  value={spec.system_prompt}
                  onChange={(e) => setSpec({ ...spec, system_prompt: e.target.value })}
                  className="glass-input scroll-code min-h-[340px] w-full resize-y rounded-lg p-4 font-mono text-[14px] leading-[1.65] lg:min-h-[380px]"
                />
              </div>
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <label className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                    User Jinja2 Template
                  </label>
                  <span className="tabular-nums font-mono text-[12px] text-[#8B95A7]">
                    {userLines} lines
                  </span>
                </div>
                <textarea
                  value={spec.user_template}
                  onChange={(e) => setSpec({ ...spec, user_template: e.target.value })}
                  className="glass-input scroll-code min-h-[340px] w-full resize-y rounded-lg p-4 font-mono text-[14px] leading-[1.65] lg:min-h-[380px]"
                />
              </div>
            </div>

            <div className="space-y-4 border-t border-white/[0.08] pt-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <label className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                  Test Render Variables (JSON)
                </label>
                <div className="flex flex-wrap items-center gap-3.5">
                  <button
                    type="button"
                    onClick={handleFillExamples}
                    className="btn-secondary h-10 min-h-[40px] px-3.5 py-2 text-[14px]"
                  >
                    <Sparkles className="h-4 w-4 text-[#34D399]" />
                    Fill Example Variables
                  </button>
                  <label className="inline-flex cursor-pointer items-center gap-2.5 text-[15px] text-[#B6BFCF]">
                    <input
                      type="checkbox"
                      checked={executeLlm}
                      onChange={(e) => setExecuteLlm(e.target.checked)}
                      className="h-4 w-4 accent-[#34D399]"
                    />
                    Run Live LLM
                  </label>
                  <button
                    type="button"
                    onClick={handleRender}
                    disabled={rendering}
                    className="btn-accent-outline h-10 min-h-[40px] text-[14.5px]"
                  >
                    <Play className="h-4 w-4" />
                    Test Render
                  </button>
                </div>
              </div>
              <textarea
                value={varsJson}
                onChange={(e) => setVarsJson(e.target.value)}
                className="glass-input scroll-code min-h-[180px] w-full resize-y rounded-lg p-4 font-mono text-[13.5px] leading-[1.6]"
              />
            </div>

            {statusMsg && (
              <div className="rounded-lg border border-emerald-400/30 bg-[#101E1A] px-5 py-3.5 text-[15px] text-[#6EE7B7]">
                {statusMsg}
              </div>
            )}
            {errorMsg && (
              <div className="rounded-lg border border-rose-400/25 bg-[#201317] px-5 py-3.5 text-[15px] text-rose-200">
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
                  <div className="space-y-2.5 rounded-lg border border-white/[0.1] bg-[#0C0E13] p-5">
                    <div className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#9AA4B5]">
                      Rendered Prompt Preview
                    </div>
                    <pre className="scroll-code overflow-x-auto whitespace-pre-wrap font-mono text-[14px] leading-[1.7] text-[#F5F7FA]">
                      {rendered.rendered_user}
                    </pre>
                  </div>
                  {rendered.llm_output && (
                    <div className="space-y-2.5 rounded-lg border border-emerald-400/30 bg-[#0C0E13] p-5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[13px] font-medium uppercase tracking-[0.06em] text-[#34D399]">
                          Live LLM Output
                        </span>
                        {rendered.telemetry && (
                          <span className="font-mono text-[13px] text-[#8B95A7]">
                            {JSON.stringify(rendered.telemetry)}
                          </span>
                        )}
                      </div>
                      <pre className="scroll-code overflow-x-auto whitespace-pre-wrap font-mono text-[14px] leading-[1.7] text-[#6EE7B7]">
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
