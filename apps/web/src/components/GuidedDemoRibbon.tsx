import { Check, X } from "lucide-react";

import type { ActiveTab } from "../types/api";

interface Props {
  steps: {
    started: boolean;
    drifted: boolean;
    triaged: boolean;
    reviewedBenchmarks: boolean;
  };
  onNavigate: (tab: ActiveTab) => void;
  onDismiss: () => void;
}

export function GuidedDemoRibbon({ steps, onNavigate, onDismiss }: Props) {
  const items: Array<{ label: string; done: boolean; target: ActiveTab }> = [
    { label: "1. Start Stream", done: steps.started, target: "monitor" },
    { label: "2. Inject Traffic Drift", done: steps.drifted, target: "monitor" },
    { label: "3. Triage Alerts", done: steps.triaged, target: "triage" },
    { label: "4. Review Benchmarks", done: steps.reviewedBenchmarks, target: "benchmarks" },
  ];

  const completedCount = items.filter((i) => i.done).length;

  return (
    <div className="border-b border-[var(--border-subtle)] bg-[var(--bg-ribbon)] backdrop-blur-sm">
      <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-3 px-4 py-1.5 sm:px-6">
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="font-mono text-[10px] uppercase tracking-[0.09em] text-[var(--ink-muted)]">
            Walkthrough
          </span>
          <span className="h-3 w-px bg-[var(--divider-vertical)]" aria-hidden="true" />
          <div className="flex flex-wrap items-center gap-1.5">
            {items.map((item, idx) => (
              <div key={item.label} className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onNavigate(item.target)}
                  className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 transition-all duration-150 ${
                    item.done
                      ? "bg-[var(--accent-sage-soft)] text-[var(--accent-sage)] font-medium hover:opacity-90"
                      : "text-[var(--ink-secondary)] hover:bg-[var(--bg-recessed)] hover:text-[var(--ink-primary)]"
                  }`}
                >
                  <span
                    className={`inline-flex h-3.5 w-3.5 items-center justify-center rounded-full border ${
                      item.done
                        ? "border-[var(--accent-sage-border)] bg-[var(--accent-sage)] text-white"
                        : "border-[var(--border-strong)] bg-transparent"
                    }`}
                    aria-hidden="true"
                  >
                    {item.done && <Check className="h-2.5 w-2.5 stroke-[3]" />}
                  </span>
                  {item.label}
                </button>
                {idx < items.length - 1 && (
                  <span className="text-[var(--ink-separator)]" aria-hidden="true">
                    ·
                  </span>
                )}
              </div>
            ))}
          </div>
          <span className="ml-1 hidden rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2 py-0.2 font-mono text-[10px] tabular-nums text-[var(--ink-muted)] md:inline">
            {completedCount}/4
          </span>
        </div>

        <button
          type="button"
          onClick={onDismiss}
          className="rounded-full p-1 text-[var(--ink-muted)] transition-colors duration-150 hover:bg-[var(--bg-recessed)] hover:text-[var(--ink-primary)]"
          aria-label="Dismiss walkthrough ribbon"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
