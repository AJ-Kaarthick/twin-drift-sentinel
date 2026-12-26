import { useCallback, useEffect, useState } from "react";
import { AlertCircle, ArrowRight, CheckCircle, RefreshCw, ShieldAlert } from "lucide-react";

import { ApiError, sentinelApi } from "../lib/api";
import { useSentinelStore } from "../store/useSentinelStore";
import type { TriageLabelRequest } from "../types/api";

export function TriageQueueTab() {
  const pending = useSentinelStore((s) => s.triagePending);
  const history = useSentinelStore((s) => s.triageHistory);
  const labeledCount = useSentinelStore((s) => s.labeledCount);
  const budgetRatio = useSentinelStore((s) => s.budgetRatio);
  const budgetUsedPct = useSentinelStore((s) => s.budgetUsedPct);
  const rfVersion = useSentinelStore((s) => s.rfVersion);
  const rfActive = useSentinelStore((s) => s.rfActive);
  const lastModelUpdate = useSentinelStore((s) => s.lastModelUpdate);
  const setTriageQueue = useSentinelStore((s) => s.setTriageQueue);
  const applyModelUpdated = useSentinelStore((s) => s.applyModelUpdated);
  const removePendingTriageItem = useSentinelStore((s) => s.removePendingTriageItem);

  const [loading, setLoading] = useState(false);
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fetchQueue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await sentinelApi.getTriageQueue();
      setTriageQueue(data.pending, data.history, {
        labeledCount: data.labeled_count,
        budgetRatio: data.budget_ratio,
        budgetUsedPct: data.budget_used_pct,
        rfVersion: data.rf_version,
        rfActive: data.rf_active,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load triage queue.");
    } finally {
      setLoading(false);
    }
  }, [setTriageQueue]);

  useEffect(() => {
    void fetchQueue();
  }, [fetchQueue]);

  const handleVerdict = useCallback(
    async (itemId: string, label: TriageLabelRequest["label"]) => {
      setSubmittingId(itemId);
      setError(null);
      try {
        const res = await sentinelApi.submitTriageLabel(itemId, { label });
        applyModelUpdated({
          item_id: res.item_id,
          label: res.label,
          rf_version: res.rf_version,
          rf_active: res.rf_active,
          labeled_count: res.labeled_count,
          fpr_before: res.fpr_before,
          fpr_after: res.fpr_after,
          blend_weight: res.rf_active ? Math.min(0.65, res.labeled_count / 40) : 0,
        });
        await fetchQueue();
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          removePendingTriageItem(itemId);
          setError(`Item ${itemId} is no longer in the queue (already labeled or expired).`);
        } else {
          setError(err instanceof ApiError ? err.detail : "Failed to submit verdict.");
        }
      } finally {
        setSubmittingId(null);
      }
    },
    [applyModelUpdated, fetchQueue, removePendingTriageItem],
  );

  // Analyst keyboard shortcuts: [A] Confirm Attack, [N] Mark Normal on top pending card.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable) {
        return;
      }
      const topItem = pending[0];
      if (!topItem || submittingId !== null) return;

      const key = event.key.toLowerCase();
      if (key === "a") {
        event.preventDefault();
        void handleVerdict(topItem.id, "attack");
      } else if (key === "n") {
        event.preventDefault();
        void handleVerdict(topItem.id, "normal");
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [pending, submittingId, handleVerdict]);

  return (
    <div className="space-y-4">
      {/* Active Learning Feedback Impact Banner */}
      <div className="rounded-xl border border-cyan-500/25 bg-gradient-to-r from-cyan-950/40 via-slate-900/90 to-slate-900/90 p-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
              Active Learning Feedback Loop ({(budgetRatio * 100).toFixed(1)}% Budget)
            </p>
            <p className="mt-1 text-xs text-slate-300">
              {labeledCount} verified labels ·{" "}
              <span className="font-mono text-slate-100">
                RF Meta-Classifier: {rfActive ? `ACTIVE (v${rfVersion})` : "COLD START (<10 mixed labels)"}
              </span>{" "}
              · Budget used:{" "}
              <span className="font-mono tabular-nums text-cyan-300">
                {budgetUsedPct.toFixed(1)}%
              </span>
            </p>
          </div>
          <div className="flex items-center gap-3">
            {lastModelUpdate ? (
              <div className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-1.5 font-mono text-xs tabular-nums">
                <span className="text-slate-400">FPR:</span>
                <span className="text-amber-300">
                  {(lastModelUpdate.fpr_before * 100).toFixed(2)}%
                </span>
                <ArrowRight className="h-3.5 w-3.5 text-slate-500" />
                <span
                  className={
                    lastModelUpdate.fpr_after <= lastModelUpdate.fpr_before
                      ? "text-emerald-300"
                      : "text-rose-300"
                  }
                >
                  {(lastModelUpdate.fpr_after * 100).toFixed(2)}%
                </span>
                <span className="ml-1 text-[10px] text-slate-500">
                  ({lastModelUpdate.item_id} → {lastModelUpdate.label})
                </span>
              </div>
            ) : (
              <span className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-1.5 text-[11px] text-slate-500">
                Submit a verdict to measure live FPR impact
              </span>
            )}
            <button
              type="button"
              onClick={() => void fetchQueue()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-700 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {/* Pending Queue */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="space-y-3 xl:col-span-8">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Pending Analyst Triage ({pending.length})
            </h2>
            <span className="font-mono text-[11px] text-slate-500">
              Sorted by uncertainty score
            </span>
          </div>

          {pending.length === 0 ? (
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center text-xs text-slate-500">
              No uncertain flows queued right now. Start the stream to enqueue high-uncertainty
              candidates under the 1% token-bucket budget.
            </div>
          ) : (
            <div className="space-y-3">
              {pending.map((item, idx) => {
                const isTop = idx === 0;
                const maxDev = Math.max(
                  0.1,
                  ...item.top_deviations.map((d) => Math.abs(d.residual)),
                );
                const isBusy = submittingId === item.id;
                return (
                  <div
                    key={item.id}
                    className="rounded-xl border border-slate-800 bg-slate-900/80 p-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-sm font-semibold text-slate-100">
                            {item.id}
                          </span>
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                            tick {item.tick} · flow #{item.flow_index}
                          </span>
                          {item.dbscan_outlier && (
                            <span className="rounded border border-rose-500/40 bg-rose-500/10 px-1.5 py-0.5 font-mono text-[10px] text-rose-300">
                              DBSCAN outlier
                            </span>
                          )}
                          <span className="rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                            BMU({item.bmu[0]},{item.bmu[1]})
                          </span>
                        </div>
                        <div className="mt-2 flex flex-wrap gap-4 font-mono text-xs tabular-nums">
                          <span>
                            <span className="text-slate-500">Uncertainty </span>
                            <span className="text-cyan-300">{item.uncertainty.toFixed(3)}</span>
                          </span>
                          <span>
                            <span className="text-slate-500">Unsup </span>
                            <span className="text-slate-200">
                              {item.unsupervised_score.toFixed(3)}
                            </span>
                          </span>
                          <span>
                            <span className="text-slate-500">Hybrid </span>
                            <span className="text-amber-300">{item.hybrid_score.toFixed(3)}</span>
                          </span>
                          <span>
                            <span className="text-slate-500">Resid </span>
                            <span className="text-slate-200">{item.residual_norm.toFixed(2)}</span>
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleVerdict(item.id, "attack")}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/25 disabled:opacity-50"
                        >
                          <ShieldAlert className="h-3.5 w-3.5" />
                          Confirm Attack
                          {isTop && (
                            <kbd className="rounded border border-rose-400/40 bg-rose-950/70 px-1 py-0.2 font-mono text-[10px] text-rose-300">
                              A
                            </kbd>
                          )}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleVerdict(item.id, "normal")}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
                        >
                          <CheckCircle className="h-3.5 w-3.5" />
                          Mark Normal
                          {isTop && (
                            <kbd className="rounded border border-emerald-400/40 bg-emerald-950/70 px-1 py-0.2 font-mono text-[10px] text-emerald-300">
                              N
                            </kbd>
                          )}
                        </button>
                      </div>
                    </div>

                    {/* Top Feature Deviations Breakdown */}
                    {item.top_deviations.length > 0 && (
                      <div className="mt-3 rounded-lg border border-slate-800/80 bg-slate-950/60 p-2.5">
                        <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                          Top Behavioral Twin Residual Deviations (Observed − Expected)
                        </p>
                        <div className="space-y-1.5">
                          {item.top_deviations.map((dev) => {
                            const widthPct = Math.min(
                              100,
                              Math.round((Math.abs(dev.residual) / maxDev) * 100),
                            );
                            const positive = dev.residual >= 0;
                            return (
                              <div key={dev.feature} className="grid grid-cols-12 items-center gap-2 text-[11px]">
                                <span className="col-span-3 truncate font-mono text-slate-300">
                                  {dev.feature}
                                </span>
                                <div className="col-span-7 h-2 overflow-hidden rounded-full bg-slate-800">
                                  <div
                                    className={`h-full rounded-full ${
                                      positive ? "bg-rose-400" : "bg-cyan-400"
                                    }`}
                                    style={{ width: `${widthPct}%` }}
                                  />
                                </div>
                                <span
                                  className={`col-span-2 text-right font-mono tabular-nums ${
                                    positive ? "text-rose-300" : "text-cyan-300"
                                  }`}
                                >
                                  {positive ? "+" : ""}
                                  {dev.residual.toFixed(2)}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Verdict History Log */}
        <div className="xl:col-span-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-200">
              Verdict History ({history.length})
            </h2>
            {history.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-500">
                No verdicts recorded in this session yet.
              </p>
            ) : (
              <div className="max-h-[480px] divide-y divide-slate-800/80 overflow-y-auto pr-1">
                {history
                  .slice()
                  .reverse()
                  .map((rec) => (
                    <div key={rec.id} className="py-2 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-slate-200">{rec.id}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-medium uppercase ${
                            rec.label === "attack"
                              ? "bg-rose-500/15 text-rose-300"
                              : "bg-emerald-500/15 text-emerald-300"
                          }`}
                        >
                          {rec.label}
                        </span>
                      </div>
                      <p className="mt-0.5 font-mono text-[11px] tabular-nums text-slate-500">
                        tick {rec.tick} · unc={rec.uncertainty.toFixed(3)}
                        {rec.fpr_before !== null && rec.fpr_after !== null
                          ? ` · FPR ${(rec.fpr_before * 100).toFixed(1)}%→${(rec.fpr_after * 100).toFixed(1)}%`
                          : ""}
                      </p>
                    </div>
                  ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
