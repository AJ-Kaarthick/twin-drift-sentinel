import type {
  BenchmarkRunRequest,
  BenchmarkRunStatusResponse,
  BenchmarkSummaryResponse,
  DriftInjectRequest,
  DriftInjectResponse,
  StateSnapshotResponse,
  StreamStartRequest,
  TriageLabelRequest,
  TriageLabelResponse,
  TriageQueueResponse,
} from "../types/api";

const rawBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
export const API_BASE_URL = rawBase.replace(/\/+$/, "");
export const API_V1_PREFIX = `${API_BASE_URL}/api/v1`;
export const SSE_EVENTS_URL = `${API_V1_PREFIX}/stream/events`;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_V1_PREFIX}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // Keep fallback status detail.
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export const sentinelApi = {
  getSnapshot: (): Promise<StateSnapshotResponse> =>
    requestJson<StateSnapshotResponse>("/state/snapshot"),

  startStream: (payload: StreamStartRequest): Promise<StateSnapshotResponse> =>
    requestJson<StateSnapshotResponse>("/stream/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  pauseStream: (): Promise<StateSnapshotResponse> =>
    requestJson<StateSnapshotResponse>("/stream/pause", { method: "POST" }),

  resetStream: (): Promise<StateSnapshotResponse> =>
    requestJson<StateSnapshotResponse>("/stream/reset", { method: "POST" }),

  injectDrift: (payload: DriftInjectRequest): Promise<DriftInjectResponse> =>
    requestJson<DriftInjectResponse>("/stream/inject-drift", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getTriageQueue: (): Promise<TriageQueueResponse> =>
    requestJson<TriageQueueResponse>("/triage/queue"),

  submitTriageLabel: (
    itemId: string,
    payload: TriageLabelRequest,
  ): Promise<TriageLabelResponse> =>
    requestJson<TriageLabelResponse>(`/triage/${encodeURIComponent(itemId)}/label`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getBenchmarkSummary: (): Promise<BenchmarkSummaryResponse> =>
    requestJson<BenchmarkSummaryResponse>("/benchmarks/summary"),

  runBenchmarks: (payload: BenchmarkRunRequest = {}): Promise<BenchmarkRunStatusResponse> =>
    requestJson<BenchmarkRunStatusResponse>("/benchmarks/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getBenchmarkStatus: (): Promise<BenchmarkRunStatusResponse> =>
    requestJson<BenchmarkRunStatusResponse>("/benchmarks/status"),
};
