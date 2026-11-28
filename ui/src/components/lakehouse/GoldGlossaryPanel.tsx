import { useCallback, useEffect, useId, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Loader2,
  Pencil,
  Play,
  Plus,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  createGoldRule,
  createGoldView,
  deleteGoldRule,
  deleteGoldView,
  listGoldRules,
  listGoldViews,
  updateGoldRule,
  updateGoldView,
  type GoldRuleInfo,
  type GoldRuleType,
  type GoldViewInfo,
  type SilverTableInfo,
} from "../../api/dataClient";
import {
  draftGoldView,
  listModels,
  validateGoldViewSql,
  type GoldViewValidateResponse,
  type ModelOption,
} from "../../api/ragClient";

interface GoldGlossaryPanelProps {
  tables: SilverTableInfo[];
}

export function GoldGlossaryPanel({ tables }: GoldGlossaryPanelProps) {
  const modelSelectId = useId();
  const ruleNameId = useId();
  const ruleTypeId = useId();
  const ruleDefId = useId();
  const ruleHintId = useId();
  const ruleEnabledId = useId();
  const nlPromptId = useId();
  const viewNameId = useId();
  const viewDescId = useId();
  const viewSqlId = useId();
  const viewEnabledId = useId();

  const [rules, setRules] = useState<GoldRuleInfo[]>([]);
  const [views, setViews] = useState<GoldViewInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [models, setModels] = useState<ModelOption[]>([]);
  const [selectedModelId, setSelectedModelId] = useState("");

  // Rule form state
  const [editingRuleId, setEditingRuleId] = useState<string | null>(null);
  const [ruleName, setRuleName] = useState("");
  const [ruleType, setRuleType] = useState<GoldRuleType>("kpi_rule");
  const [targetTables, setTargetTables] = useState<string[]>([]);
  const [definitionText, setDefinitionText] = useState("");
  const [formulaHint, setFormulaHint] = useState("");
  const [ruleEnabled, setRuleEnabled] = useState(true);
  const [savingRule, setSavingRule] = useState(false);
  const [ruleStatus, setRuleStatus] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Gold View form state
  const [editingViewId, setEditingViewId] = useState<string | null>(null);
  const [nlPrompt, setNlPrompt] = useState("");
  const [draftingView, setDraftingView] = useState(false);
  const [viewName, setViewName] = useState("");
  const [viewDescription, setViewDescription] = useState("");
  const [viewSql, setViewSql] = useState("");
  const [viewEnabled, setViewEnabled] = useState(true);
  const [validatingView, setValidatingView] = useState(false);
  const [validationResult, setValidationResult] = useState<GoldViewValidateResponse | null>(null);
  const [savingView, setSavingView] = useState(false);
  const [viewStatus, setViewStatus] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const refreshAll = useCallback(async () => {
    setLoading(true);
    try {
      const [ruleRows, viewRows] = await Promise.all([listGoldRules(), listGoldViews()]);
      setRules(ruleRows);
      setViews(viewRows);
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load Gold Glossary & Views");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshAll();
    listModels()
      .then((res) => {
        setModels(res.models);
        if (res.default_model_id) {
          setSelectedModelId((prev) => prev || res.default_model_id || "");
        }
      })
      .catch(() => {
        // Optional AI helper
      });
  }, [refreshAll]);

  function resetRuleForm() {
    setEditingRuleId(null);
    setRuleName("");
    setRuleType("kpi_rule");
    setTargetTables([]);
    setDefinitionText("");
    setFormulaHint("");
    setRuleEnabled(true);
  }

  function startEditRule(rule: GoldRuleInfo) {
    setEditingRuleId(rule.id);
    setRuleName(rule.rule_name);
    setRuleType(rule.rule_type);
    setTargetTables(rule.target_tables ?? []);
    setDefinitionText(rule.definition_text);
    setFormulaHint(rule.formula_hint ?? "");
    setRuleEnabled(rule.enabled);
    setRuleStatus(null);
  }

  function toggleTargetTable(tableName: string) {
    setTargetTables((prev) =>
      prev.includes(tableName) ? prev.filter((t) => t !== tableName) : [...prev, tableName],
    );
  }

  async function handleSaveRule(e: React.FormEvent) {
    e.preventDefault();
    setSavingRule(true);
    setRuleStatus(null);
    const payload = {
      rule_name: ruleName.trim(),
      rule_type: ruleType,
      target_tables: targetTables,
      definition_text: definitionText.trim(),
      formula_hint: formulaHint.trim(),
      enabled: ruleEnabled,
    };

    try {
      if (editingRuleId) {
        await updateGoldRule(editingRuleId, payload);
        setRuleStatus({ kind: "ok", text: `Updated rule "${payload.rule_name}".` });
      } else {
        await createGoldRule(payload);
        setRuleStatus({ kind: "ok", text: `Added rule "${payload.rule_name}".` });
      }
      resetRuleForm();
      await refreshAll();
    } catch (err) {
      setRuleStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to save rule",
      });
    } finally {
      setSavingRule(false);
    }
  }

  async function handleToggleRule(rule: GoldRuleInfo) {
    try {
      await updateGoldRule(rule.id, { enabled: !rule.enabled });
      await refreshAll();
    } catch (err) {
      setRuleStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to toggle rule",
      });
    }
  }

  async function handleDeleteRule(rule: GoldRuleInfo) {
    try {
      await deleteGoldRule(rule.id);
      if (editingRuleId === rule.id) resetRuleForm();
      await refreshAll();
    } catch (err) {
      setRuleStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to delete rule",
      });
    }
  }

  function resetViewForm() {
    setEditingViewId(null);
    setViewName("");
    setViewDescription("");
    setViewSql("");
    setViewEnabled(true);
    setValidationResult(null);
  }

  function startEditView(view: GoldViewInfo) {
    setEditingViewId(view.id);
    setViewName(view.view_name);
    setViewDescription(view.description ?? "");
    setViewSql(view.sql_query);
    setViewEnabled(view.enabled);
    setValidationResult(null);
    setViewStatus(null);
  }

  async function handleDraftViewWithAi() {
    if (!selectedModelId || !nlPrompt.trim()) return;
    setDraftingView(true);
    setViewStatus(null);
    setValidationResult(null);
    try {
      const drafted = await draftGoldView(selectedModelId, nlPrompt.trim());
      setViewName(drafted.view_name);
      setViewDescription(drafted.description);
      setViewSql(drafted.sql_query);
      const dryRun = await validateGoldViewSql(drafted.sql_query);
      setValidationResult(dryRun);
      setViewStatus({
        kind: dryRun.valid ? "ok" : "err",
        text: dryRun.valid
          ? `Drafted & DuckDB-validated view "${drafted.view_name}" using ${selectedModelId}.`
          : `AI drafted SQL, but DuckDB returned: ${dryRun.error ?? "invalid SQL"}`,
      });
    } catch (err) {
      setViewStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "AI Gold view drafting failed",
      });
    } finally {
      setDraftingView(false);
    }
  }

  async function handleTestViewSql() {
    if (!viewSql.trim()) return;
    setValidatingView(true);
    setViewStatus(null);
    try {
      const res = await validateGoldViewSql(viewSql);
      setValidationResult(res);
      setViewStatus({
        kind: res.valid ? "ok" : "err",
        text: res.valid
          ? `DuckDB validation passed (${res.columns.length} columns, ${res.sample_rows.length} sample row(s)).`
          : res.error ?? "Validation failed",
      });
    } catch (err) {
      setViewStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "Validation request failed",
      });
    } finally {
      setValidatingView(false);
    }
  }

  async function handleSaveView(e: React.FormEvent) {
    e.preventDefault();
    if (!viewName.trim() || !viewSql.trim()) return;
    setSavingView(true);
    setViewStatus(null);
    try {
      const dryRun =
        validationResult && validationResult.sql_query === viewSql.trim().replace(/;+$/, "")
          ? validationResult
          : await validateGoldViewSql(viewSql);
      setValidationResult(dryRun);

      if (!dryRun.valid) {
        setViewStatus({
          kind: "err",
          text: `Fix SQL before saving: ${dryRun.error ?? "Invalid DuckDB SQL"}`,
        });
        setSavingView(false);
        return;
      }

      const payload = {
        view_name: viewName.trim(),
        description: viewDescription.trim(),
        sql_query: dryRun.sql_query,
        enabled: viewEnabled,
        columns_json: dryRun.columns,
        sample_rows_json: dryRun.sample_rows,
        last_error: null,
        clear_last_error: true,
        mark_validated: true,
      };

      if (editingViewId) {
        await updateGoldView(editingViewId, payload);
        setViewStatus({ kind: "ok", text: `Updated Gold view "${payload.view_name}".` });
      } else {
        await createGoldView(payload);
        setViewStatus({ kind: "ok", text: `Saved Gold view "${payload.view_name}".` });
      }
      resetViewForm();
      await refreshAll();
    } catch (err) {
      setViewStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to save Gold view",
      });
    } finally {
      setSavingView(false);
    }
  }

  async function handleToggleView(view: GoldViewInfo) {
    try {
      await updateGoldView(view.id, { enabled: !view.enabled });
      await refreshAll();
    } catch (err) {
      setViewStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to toggle Gold view",
      });
    }
  }

  async function handleDeleteView(view: GoldViewInfo) {
    try {
      await deleteGoldView(view.id);
      if (editingViewId === view.id) resetViewForm();
      await refreshAll();
    } catch (err) {
      setViewStatus({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to delete Gold view",
      });
    }
  }

  const configuredModels = models.filter((m) => m.configured);

  return (
    <div className="space-y-6">
      {/* Header + AI model bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
        <div className="flex items-center gap-2 text-xs text-slate-300">
          <BookOpen className="h-4 w-4 text-indigo-400" />
          <span>
            Define custom KPI rules, table join hints, and virtual DuckDB Gold SQL views. Active entries are injected into AI Chat automatically.
          </span>
        </div>
        {configuredModels.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor={modelSelectId} className="text-xs text-slate-400">
              AI Drafter Model:
            </label>
            <select
              id={modelSelectId}
              value={selectedModelId}
              onChange={(e) => setSelectedModelId(e.target.value)}
              className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100 focus:border-indigo-400 focus:outline-none"
            >
              {configuredModels.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {loadError && (
        <div role="alert" className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {loadError}
        </div>
      )}

      {/* Section 1: Business Rules & Join Hints */}
      <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/40 p-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              1. Business Rules, KPI Definitions &amp; Join Hints ({rules.length})
            </h3>
            <p className="text-xs text-slate-400">
              Tell AI Chat exact metric formulas (e.g., which columns define overbudget or realization).
            </p>
          </div>
        </div>

        {loading ? (
          <div className="flex items-center gap-2 py-4 text-xs text-slate-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading rules...
          </div>
        ) : rules.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-800 px-4 py-4 text-xs text-slate-400">
            No business rules yet. Add one below so AI Chat never has to guess ambiguous column meanings.
          </p>
        ) : (
          <div className="space-y-2">
            {rules.map((rule) => (
              <div
                key={rule.id}
                className={`rounded-lg border p-3 text-xs ${
                  rule.enabled
                    ? "border-slate-800 bg-slate-900/70"
                    : "border-slate-800/60 bg-slate-950/40 opacity-60"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-100">{rule.rule_name}</span>
                      <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[11px] text-indigo-300">
                        {rule.rule_type}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] ${
                          rule.enabled
                            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                            : "border-slate-700 bg-slate-800 text-slate-400"
                        }`}
                      >
                        {rule.enabled ? "Active" : "Disabled"}
                      </span>
                    </div>
                    <p className="text-slate-300">{rule.definition_text}</p>
                    {rule.formula_hint && (
                      <div className="font-mono text-[11px] text-cyan-300">
                        Formula hint: {rule.formula_hint}
                      </div>
                    )}
                    {rule.target_tables.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-0.5">
                        {rule.target_tables.map((t) => (
                          <span
                            key={t}
                            className="rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 font-mono text-[10px] text-slate-400"
                          >
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => void handleToggleRule(rule)}
                      className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                    >
                      {rule.enabled ? "Disable" : "Enable"}
                    </button>
                    <button
                      type="button"
                      onClick={() => startEditRule(rule)}
                      className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                    >
                      <Pencil className="h-3 w-3" /> Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteRule(rule)}
                      className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20"
                    >
                      <Trash2 className="h-3 w-3" /> Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        <form onSubmit={(e) => void handleSaveRule(e)} className="space-y-3 rounded-lg border border-slate-800 bg-slate-900/50 p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200">
              {editingRuleId ? "Edit Business Rule" : "Add Business Rule"}
            </span>
            {editingRuleId && (
              <button
                type="button"
                onClick={resetRuleForm}
                className="text-xs text-slate-400 hover:text-slate-200"
              >
                Cancel edit
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1">
              <label htmlFor={ruleNameId} className="text-xs font-medium text-slate-300">
                Rule Name
              </label>
              <input
                id={ruleNameId}
                name="rule_name"
                type="text"
                required
                value={ruleName}
                onChange={(e) => setRuleName(e.target.value)}
                placeholder="e.g. Overbudget Definition"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={ruleTypeId} className="text-xs font-medium text-slate-300">
                Rule Type
              </label>
              <select
                id={ruleTypeId}
                name="rule_type"
                value={ruleType}
                onChange={(e) => setRuleType(e.target.value as GoldRuleType)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 focus:border-indigo-400 focus:outline-none"
              >
                <option value="kpi_rule">kpi_rule (KPI / Calculation)</option>
                <option value="definition">definition (Column / Concept)</option>
                <option value="join_hint">join_hint (Cross-table Join)</option>
              </select>
            </div>
          </div>

          {tables.length > 0 && (
            <div className="space-y-1">
              <span className="text-xs font-medium text-slate-300">Target Tables (optional)</span>
              <div className="flex flex-wrap gap-2">
                {tables.map((t) => {
                  const checked = targetTables.includes(t.table_name);
                  return (
                    <label
                      key={t.table_name}
                      className={`inline-flex cursor-pointer items-center gap-1.5 rounded border px-2 py-1 text-[11px] ${
                        checked
                          ? "border-indigo-500/50 bg-indigo-500/15 text-indigo-200"
                          : "border-slate-700 bg-slate-950 text-slate-400"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleTargetTable(t.table_name)}
                        className="h-3.5 w-3.5 accent-indigo-500"
                      />
                      <span className="font-mono">{t.table_name}</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          <div className="flex flex-col gap-1">
            <label htmlFor={ruleDefId} className="text-xs font-medium text-slate-300">
              Business Definition / Rule
            </label>
            <textarea
              id={ruleDefId}
              name="definition_text"
              rows={2}
              required
              value={definitionText}
              onChange={(e) => setDefinitionText(e.target.value)}
              placeholder="e.g. An item is overbudget only when actual_actual_spend_usd exceeds planned_approved_cap_usd (not planned_base_allocation_usd)."
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1">
              <label htmlFor={ruleHintId} className="text-xs font-medium text-slate-300">
                SQL / Formula Hint (optional)
              </label>
              <input
                id={ruleHintId}
                name="formula_hint"
                type="text"
                value={formulaHint}
                onChange={(e) => setFormulaHint(e.target.value)}
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="e.g. actual_actual_spend_usd > planned_approved_cap_usd"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
              />
            </div>

            <div className="flex items-end pb-1">
              <label htmlFor={ruleEnabledId} className="inline-flex items-center gap-2 text-xs text-slate-300">
                <input
                  id={ruleEnabledId}
                  type="checkbox"
                  checked={ruleEnabled}
                  onChange={(e) => setRuleEnabled(e.target.checked)}
                  className="h-4 w-4 accent-indigo-500"
                />
                Enabled in AI Chat
              </label>
            </div>
          </div>

          {ruleStatus && (
            <div
              role="status"
              aria-live="polite"
              className={`rounded border px-3 py-1.5 text-xs ${
                ruleStatus.kind === "ok"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-rose-500/30 bg-rose-500/10 text-rose-300"
              }`}
            >
              {ruleStatus.text}
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingRule}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {savingRule ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              {editingRuleId ? "Update Rule" : "Add Rule"}
            </button>
          </div>
        </form>
      </div>

      {/* Section 2: Virtual Gold SQL Views */}
      <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/40 p-4">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">
            2. Virtual Gold SQL Views ({views.length})
          </h3>
          <p className="text-xs text-slate-400">
            Saved read-only DuckDB views registered live over your Silver Delta tables. Zero duplication, always in sync with re-ingests.
          </p>
        </div>

        {views.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-800 px-4 py-4 text-xs text-slate-400">
            No Gold SQL views yet. Describe a metric in plain language or write a custom DuckDB SELECT below.
          </p>
        ) : (
          <div className="space-y-2">
            {views.map((view) => (
              <div
                key={view.id}
                className={`rounded-lg border p-3 text-xs ${
                  view.enabled
                    ? "border-slate-800 bg-slate-900/70"
                    : "border-slate-800/60 bg-slate-950/40 opacity-60"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold text-indigo-200">{view.view_name}</span>
                      {view.last_error ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-[11px] text-rose-300">
                          <AlertTriangle className="h-3 w-3" /> SQL Error
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300">
                          <CheckCircle2 className="h-3 w-3" /> Healthy
                        </span>
                      )}
                      {!view.enabled && (
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-400">
                          Disabled
                        </span>
                      )}
                    </div>
                    {view.description && <p className="text-slate-300">{view.description}</p>}
                    {view.last_error && (
                      <p className="text-rose-400">Validation error: {view.last_error}</p>
                    )}
                    <pre className="mt-1 overflow-x-auto rounded border border-slate-800 bg-slate-950 p-2 font-mono text-[11px] text-slate-300">
                      {view.sql_query}
                    </pre>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => void handleToggleView(view)}
                      className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                    >
                      {view.enabled ? "Disable" : "Enable"}
                    </button>
                    <button
                      type="button"
                      onClick={() => startEditView(view)}
                      className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                    >
                      <Pencil className="h-3 w-3" /> Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteView(view)}
                      className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20"
                    >
                      <Trash2 className="h-3 w-3" /> Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        <form onSubmit={(e) => void handleSaveView(e)} className="space-y-3 rounded-lg border border-slate-800 bg-slate-900/50 p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200">
              {editingViewId ? "Edit Virtual Gold View" : "Create Virtual Gold View"}
            </span>
            {editingViewId && (
              <button
                type="button"
                onClick={resetViewForm}
                className="text-xs text-slate-400 hover:text-slate-200"
              >
                Cancel edit
              </button>
            )}
          </div>

          {configuredModels.length > 0 && (
            <div className="flex flex-wrap items-end gap-2 rounded border border-indigo-500/25 bg-indigo-500/5 p-2.5">
              <div className="min-w-[240px] flex-1 flex-col gap-1">
                <label htmlFor={nlPromptId} className="mb-1 block text-xs font-medium text-indigo-200">
                  Draft Gold SQL from Plain Language (optional)
                </label>
                <input
                  id={nlPromptId}
                  type="text"
                  value={nlPrompt}
                  onChange={(e) => setNlPrompt(e.target.value)}
                  placeholder="e.g. Overbudget department rows where actual spend exceeds approved cap"
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
                />
              </div>
              <button
                type="button"
                onClick={() => void handleDraftViewWithAi()}
                disabled={draftingView || !selectedModelId || !nlPrompt.trim()}
                className="inline-flex items-center gap-1.5 rounded-md border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-500/25 disabled:opacity-50"
              >
                {draftingView ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                {draftingView ? "Drafting..." : "Draft Gold SQL with AI"}
              </button>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1">
              <label htmlFor={viewNameId} className="text-xs font-medium text-slate-300">
                View Name (SQL identifier)
              </label>
              <input
                id={viewNameId}
                name="view_name"
                type="text"
                required
                value={viewName}
                onChange={(e) => setViewName(e.target.value)}
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="e.g. gold_dept_budget_vs_actual"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={viewDescId} className="text-xs font-medium text-slate-300">
                Description
              </label>
              <input
                id={viewDescId}
                name="view_description"
                type="text"
                value={viewDescription}
                onChange={(e) => setViewDescription(e.target.value)}
                placeholder="What this Gold view measures and when AI Chat should query it"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
              />
            </div>
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor={viewSqlId} className="text-xs font-medium text-slate-300">
              Read-Only DuckDB SELECT Query
            </label>
            <textarea
              id={viewSqlId}
              name="sql_query"
              rows={4}
              required
              value={viewSql}
              onChange={(e) => setViewSql(e.target.value)}
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              placeholder="SELECT department, line_item, planned_approved_cap_usd, actual_actual_spend_usd FROM ..."
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
            />
          </div>

          <label htmlFor={viewEnabledId} className="inline-flex items-center gap-2 text-xs text-slate-300">
            <input
              id={viewEnabledId}
              type="checkbox"
              checked={viewEnabled}
              onChange={(e) => setViewEnabled(e.target.checked)}
              className="h-4 w-4 accent-indigo-500"
            />
            Register &amp; expose view in AI Chat
          </label>

          {validationResult?.valid && validationResult.sample_rows.length > 0 && (
            <div className="space-y-1.5">
              <span className="text-xs font-medium text-emerald-300">
                DuckDB Dry-Run Preview ({validationResult.columns.length} columns)
              </span>
              <div tabIndex={0} role="region" aria-label="Gold view dry-run preview" className="table-wrapper max-h-52">
                <table className="lake-table text-left text-xs">
                  <thead>
                    <tr className="bg-slate-900 text-[11px] text-slate-400">
                      {validationResult.columns.map((c) => (
                        <th key={c.name} className="border-b border-slate-800 px-2.5 py-1.5 font-mono">
                          {c.name} <span className="text-slate-500">({c.type})</span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {validationResult.sample_rows.map((row, idx) => (
                      <tr key={idx}>
                        {validationResult.columns.map((c) => (
                          <td key={c.name} className="max-w-[180px] truncate px-2.5 py-1 text-slate-300">
                            {row[c.name] === null || row[c.name] === undefined
                              ? "—"
                              : String(row[c.name])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {viewStatus && (
            <div
              role="status"
              aria-live="polite"
              className={`rounded border px-3 py-1.5 text-xs ${
                viewStatus.kind === "ok"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-rose-500/30 bg-rose-500/10 text-rose-300"
              }`}
            >
              {viewStatus.text}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => void handleTestViewSql()}
              disabled={validatingView || !viewSql.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
            >
              {validatingView ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              Test / Preview in DuckDB
            </button>
            <button
              type="submit"
              disabled={savingView}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {savingView ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
              {editingViewId ? "Update Gold View" : "Save Gold View"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
