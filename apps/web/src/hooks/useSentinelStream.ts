import { useEffect } from "react";

import { SSE_EVENTS_URL } from "../lib/api";
import { useSentinelStore } from "../store/useSentinelStore";
import type {
  DriftEventPayload,
  ModelUpdatePayload,
  StateSnapshotResponse,
  TickTelemetry,
  TriageEnqueuedPayload,
} from "../types/api";

const RECONNECT_DELAY_MS = 2000;

/**
 * Maintains a single shared EventSource connection for the entire app shell.
 * Switching tabs never drops state or opens duplicate SSE streams.
 */
export function useSentinelStream(): void {
  useEffect(() => {
    let closed = false;
    let source: EventSource | null = null;
    let reconnectTimer: number | null = null;

    const store = useSentinelStore.getState;

    const connect = (isReconnect: boolean) => {
      if (closed) return;
      store().setConnectionStatus(isReconnect ? "reconnecting" : "connecting");

      const es = new EventSource(SSE_EVENTS_URL);
      source = es;

      es.addEventListener("open", () => {
        if (!closed) {
          store().setConnectionStatus("connected");
        }
      });

      es.addEventListener("snapshot", (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data) as StateSnapshotResponse;
          store().applySnapshot(data);
          store().setConnectionStatus("connected");
        } catch {
          // Ignore malformed frame.
        }
      });

      es.addEventListener("tick", (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data) as TickTelemetry;
          store().applyTick(data);
        } catch {
          // Ignore malformed frame.
        }
      });

      es.addEventListener("drift_alert", (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data) as DriftEventPayload;
          store().applyDriftAlert(data);
        } catch {
          // Ignore malformed frame.
        }
      });

      es.addEventListener("triage_enqueued", (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data) as TriageEnqueuedPayload;
          store().applyTriageEnqueued(data);
        } catch {
          // Ignore malformed frame.
        }
      });

      es.addEventListener("model_updated", (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data) as ModelUpdatePayload;
          store().applyModelUpdated(data);
        } catch {
          // Ignore malformed frame.
        }
      });

      es.addEventListener("error", () => {
        es.close();
        if (closed) return;
        store().setConnectionStatus("reconnecting");
        reconnectTimer = window.setTimeout(() => connect(true), RECONNECT_DELAY_MS);
      });
    };

    connect(false);

    return () => {
      closed = true;
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
      source?.close();
      store().setConnectionStatus("disconnected");
    };
  }, []);
}
