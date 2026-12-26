import { useCallback, useEffect, useState } from "react";
import { AlertCircle, ArrowRight, CheckCircle2, RefreshCw, ShieldAlert } from "lucide-react";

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
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Keep analyst focus locked onto their selected card even if SSE prepends/reorders items.
  useEffect(() => {
    if (pending.length === 0) {
      setSelectedItemId(null);
      return;
    }
    const stillPresent =
      selectedItemId !== null && pending.some((item) => item.id === selectedItemId);
    if (!stillPresent) {
      setSelectedItemId(pending[0].id);
    }
  }, [pending, selectedItemId]);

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

  // Analyst keyboard shortcuts: [A] Confirm Attack, [N] Mark Normal on focused card.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable) {
        return;
      }
      const focused =
        (selectedItemId ? pending.find((item) => item.id === selectedItemId) : undefined) ??
        pending[0];
      if (!focused || submittingId !== null) return;

      const key = event.key.toLowerCase();
      if (key === "a") {
        event.preventDefault();
        void handleVerdict(focused.id, "attack");
      } else if (key === "n") {
        event.preventDefault();
        void handleVerdict(focused.id, "normal");
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [pending, selectedItemId, submittingId, handleVerdict]);

  return (
    <div className="space-y-4">
      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] px-3.5 py-2.5 text-xs text-[var(--accent-rose-ink)]">
          <AlertCircle className="h-4 w-4 shrink-0 text-[var(--accent-rose)]" />
          <span>{error}</span>
        </div>
      )}

      {/* Two-Column Analyst Desk */}
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-12">
        {/* Left Column (8 cols): Active-Learning Queue */}
        <div className="space-y-3 xl:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <div>
              <h2 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                Active-Learning Triage Queue ({pending.length})
              </h2>
              <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
                Sorted by uncertainty · Press{" "}
                <kbd className="rounded border border-[var(--border-input)] bg-[var(--bg-surface)] px-1 font-mono text-[10px] text-[var(--ink-secondary)]">
                  A
                </kbd>{" "}
                or{" "}
                <kbd className="rounded border border-[var(--border-input)] bg-[var(--bg-surface)] px-1 font-mono text-[10px] text-[var(--ink-secondary)]">
                  N
                </kbd>{" "}
                to label the focused top card
              </p>
            </div>
            <button
              type="button"
              onClick={() => void fetchQueue()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--ink-secondary)] transition-all duration-150 hover:border-[var(--border-strong)] hover:bg-[var(--bg-recessed)] hover:text-[var(--ink-primary)] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>

          {pending.length === 0 ? (
            <div className="porcelain-card p-10 text-center">
              <p className="font-serif-editorial text-lg text-[var(--ink-primary)]">
                Queue is clear
              </p>
              <p className="mx-auto mt-1 max-w-md text-xs text-[var(--ink-muted)]">
                Start the live stream to surface high-uncertainty flows under the{" "}
                {(budgetRatio * 100).toFixed(1)}% token-bucket labeling budget.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {pending.map((item, idx) => {
                const isTop =
                  selectedItemId !== null ? item.id === selectedItemId : idx === 0;
                const maxDev = Math.max(
                  0.1,
                  ...item.top_deviations.map((d) => Math.abs(d.residual)),
                );
                const isBusy = submittingId === item.id;
                return (
                  <div
                    key={item.id}
                    onClick={() => setSelectedItemId(item.id)}
                    className={`porcelain-card p-5 transition-all duration-150 cursor-pointer ${
                      isTop ? "ring-2 ring-[var(--accent-indigo-border)]" : ""
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          {isTop && (
                            <span className="rounded-full bg-[var(--accent-indigo-soft)] px-2 py-0.5 font-mono text-[9px] font-semibold uppercase tracking-[0.06em] text-[var(--accent-indigo)]">
                              Next
                            </span>
                          )}
                          <span className="font-mono text-sm font-semibold text-[var(--ink-primary)]">
                            {item.id}
                          </span>
                          <span className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2 py-0.5 font-mono text-[10px] text-[var(--ink-secondary)]">
                            tick {item.tick} · flow #{item.flow_index}
                          </span>
                          <span className="rounded-full border border-[var(--accent-indigo-border)] bg-[var(--accent-indigo-soft)] px-2 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-[var(--accent-indigo)]">
                            unc {item.uncertainty.toFixed(3)}
                          </span>
                          {item.dbscan_outlier && (
                            <span className="rounded-full border border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] px-2 py-0.5 font-mono text-[10px] font-medium text-[var(--accent-rose)]">
                              DBSCAN outlier
                            </span>
                          )}
                          <span className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-2 py-0.5 font-mono text-[10px] text-[var(--ink-muted)]">
                            BMU({item.bmu[0]},{item.bmu[1]})
                          </span>
                        </div>

                        <div className="mt-2.5 flex flex-wrap gap-5 font-mono text-xs tabular-nums">
                          <span>
                            <span className="text-[var(--ink-muted)]">Unsup </span>
                            <span className="font-medium text-[var(--ink-primary)]">
                              {item.unsupervised_score.toFixed(3)}
                            </span>
                          </span>
                          <span>
                            <span className="text-[var(--ink-muted)]">Hybrid </span>
                            <span className="font-semibold text-[var(--accent-brass-ink)]">
                              {item.hybrid_score.toFixed(3)}
                            </span>
                          </span>
                          <span>
                            <span className="text-[var(--ink-muted)]">Residual </span>
                            <span className="font-medium text-[var(--ink-primary)]">
                              {item.residual_norm.toFixed(2)}
                            </span>
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleVerdict(item.id, "attack")}
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] px-3.5 py-1.5 text-xs font-semibold text-[var(--accent-rose-ink)] transition-all duration-150 hover:bg-[var(--accent-rose-soft-hover)] disabled:opacity-50"
                        >
                          <ShieldAlert className="h-3.5 w-3.5" />
                          Confirm Attack
                          {isTop && (
                            <kbd className="ml-0.5 rounded border border-[var(--accent-rose-border)] bg-[var(--bg-surface)] px-1.5 py-0.2 font-mono text-[10px] text-[var(--accent-rose-ink)]">
                              A
                            </kbd>
                          )}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleVerdict(item.id, "normal")}
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--accent-sage-border)] bg-[var(--accent-sage-soft)] px-3.5 py-1.5 text-xs font-semibold text-[var(--accent-sage-ink)] transition-all duration-150 hover:bg-[var(--accent-sage-soft-hover)] disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Mark Normal
                          {isTop && (
                            <kbd className="ml-0.5 rounded border border-[var(--accent-sage-border)] bg-[var(--bg-surface)] px-1.5 py-0.2 font-mono text-[10px] text-[var(--accent-sage-ink)]">
                              N
                            </kbd>
                          )}
                        </button>
                      </div>
                    </div>

                    {/* Centered Diverging Residual Deviation Bars */}
                    {item.top_deviations.length > 0 && (
                      <div className="mt-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3">
                        <div className="mb-2 flex items-center justify-between text-[10px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                          <span>Diverging Twin Residual (Observed − Expected)</span>
                          <span className="font-mono font-normal normal-case">
                            <span className="text-[var(--accent-indigo)]">← below</span>
                            <span className="mx-1.5 text-[var(--ink-separator)]">|</span>
                            <span className="text-[var(--accent-rose)]">above →</span>
                          </span>
                        </div>
                        <div className="space-y-2">
                          {item.top_deviations.map((dev) => {
                            const magPct = Math.min(
                              100,
                              Math.round((Math.abs(dev.residual) / maxDev) * 100),
                            );
                            const positive = dev.residual >= 0;
                            return (
                              <div
                                key={dev.feature}
                                className="grid grid-cols-12 items-center gap-2 text-[11px]"
                              >
                                <span className="col-span-3 truncate font-mono font-medium text-[var(--ink-primary)]">
                                  {dev.feature}
                                </span>
                                {/* Centered diverging track */}
                                <div className="col-span-7 flex h-2.5 items-center rounded-full bg-[var(--bg-recessed)]">
                                  <div className="flex h-full w-1/2 justify-end overflow-hidden rounded-l-full">
                                    {!positive && (
                                      <div
                                        className="h-full rounded-l-full bg-[var(--accent-indigo)]"
                                        style={{ width: `${magPct}%` }}
                                      />
                                    )}
                                  </div>
                                  <div className="h-3.5 w-px shrink-0 bg-[var(--ink-separator)]" />
                                  <div className="flex h-full w-1/2 justify-start overflow-hidden rounded-r-full">
                                    {positive && (
                                      <div
                                        className="h-full rounded-r-full bg-[var(--accent-rose)]"
                                        style={{ width: `${magPct}%` }}
                                      />
                                    )}
                                  </div>
                                </div>
                                <span
                                  className={`col-span-2 text-right font-mono font-medium tabular-nums ${
                                    positive
                                      ? "text-[var(--accent-rose)]"
                                      : "text-[var(--accent-indigo)]"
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

        {/* Right Column (4 cols, sticky): Impact & Verdict Ledger */}
        <div className="space-y-4 xl:sticky xl:top-24 xl:col-span-4">
          <div className="porcelain-card p-5">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ink-muted)]">
                Active Learning Impact
              </p>
              <span
                className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                  rfActive
                    ? "border-[var(--accent-sage-border)] bg-[var(--accent-sage-soft)] text-[var(--accent-sage)]"
                    : "border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--ink-muted)]"
                }`}
              >
                {rfActive ? `RF v${rfVersion} Active` : "RF Cold"}
              </span>
            </div>

            {lastModelUpdate ? (
              <div className="mt-3">
                <p className="text-[11px] text-[var(--ink-secondary)]">Recent FPR Shift</p>
                <div className="mt-1 flex items-baseline gap-2 font-serif-editorial text-3xl font-medium tabular-nums text-[var(--ink-primary)]">
                  <span className="text-[var(--accent-brass-ink)]">
                    {(lastModelUpdate.fpr_before * 100).toFixed(2)}%
                  </span>
                  <ArrowRight className="h-4 w-4 self-center text-[var(--ink-muted)]" />
                  <span
                    className={
                      lastModelUpdate.fpr_after <= lastModelUpdate.fpr_before
                        ? "text-[var(--accent-sage)]"
                        : "text-[var(--accent-rose)]"
                    }
                  >
                    {(lastModelUpdate.fpr_after * 100).toFixed(2)}%
                  </span>
                </div>
                <p className="mt-1 font-mono text-[11px] text-[var(--ink-muted)]">
                  last verdict: {lastModelUpdate.item_id} → {lastModelUpdate.label}
                </p>
              </div>
            ) : (
              <div className="mt-3">
                <p className="font-serif-editorial text-2xl font-medium text-[var(--ink-primary)]">
                  Awaiting verdict
                </p>
                <p className="mt-1 text-xs text-[var(--ink-muted)]">
                  Submit a label to measure immediate rolling FPR impact after RF retraining.
                </p>
              </div>
            )}

            <div className="mt-4 space-y-2 border-t border-[var(--border-subtle)] pt-3">
              <div className="flex items-center justify-between text-xs">
                <span className="text-[var(--ink-secondary)]">
                  {(budgetRatio * 100).toFixed(1)}% Token-Bucket Budget
                </span>
                <span className="font-mono font-semibold tabular-nums text-[var(--ink-primary)]">
                  {budgetUsedPct.toFixed(1)}%
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--bg-recessed)]">
                <div
                  className="h-full rounded-full bg-[var(--accent-indigo)] transition-all duration-200"
                  style={{ width: `${Math.min(100, budgetUsedPct)}%` }}
                />
              </div>
              <p className="font-mono text-[11px] tabular-nums text-[var(--ink-muted)]">
                {labeledCount} verified labels recorded
              </p>
            </div>
          </div>

          <div className="porcelain-card p-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-secondary)]">
                Verdict History ({history.length})
              </h2>
              <span className="font-mono text-[10px] text-[var(--ink-muted)]">SQLite WAL</span>
            </div>
            {history.length === 0 ? (
              <p className="py-6 text-center text-xs text-[var(--ink-muted)]">
                No verdicts recorded in this session yet.
              </p>
            ) : (
              <div className="max-h-[420px] divide-y divide-[var(--border-subtle)] overflow-y-auto pr-1">
                {history
                  .slice()
                  .reverse()
                  .map((rec) => (
                    <div key={rec.id} className="py-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-medium text-[var(--ink-primary)]">
                          {rec.id}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.05em] ${
                            rec.label === "attack"
                              ? "border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] text-[var(--accent-rose)]"
                              : "border-[var(--accent-sage-border)] bg-[var(--accent-sage-soft)] text-[var(--accent-sage)]"
                          }`}
                        >
                          {rec.label}
                        </span>
                      </div>
                      <p className="mt-1 font-mono text-[10px] tabular-nums text-[var(--ink-muted)]">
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
