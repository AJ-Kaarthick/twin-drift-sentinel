import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TriageQueueTab } from "../components/TriageQueueTab";
import { ApiError, sentinelApi } from "../lib/api";
import { useSentinelStore } from "../store/useSentinelStore";
import type { TriageQueueResponse } from "../types/api";

vi.mock("../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  return {
    ...actual,
    sentinelApi: {
      ...actual.sentinelApi,
      getTriageQueue: vi.fn(),
      submitTriageLabel: vi.fn(),
    },
  };
});

const mockedApi = vi.mocked(sentinelApi);

const INITIAL_QUEUE: TriageQueueResponse = {
  pending: [
    {
      id: "t10-f4499",
      tick: 10,
      flow_index: 4499,
      uncertainty: 0.94,
      unsupervised_score: 0.53,
      hybrid_score: 0.53,
      residual_norm: 3.12,
      dbscan_outlier: true,
      bmu: [4, 8],
      attack_cat: "Normal",
      top_deviations: [
        { feature: "sbytes", residual: 2.85 },
        { feature: "rate", residual: -1.1 },
      ],
    },
  ],
  history: [],
  labeled_count: 9,
  budget_ratio: 0.01,
  budget_used_pct: 90,
  rf_version: 0,
  rf_active: false,
};

describe("TriageQueueTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useSentinelStore.setState({
      triagePending: [],
      triageHistory: [],
      labeledCount: 0,
      lastModelUpdate: null,
      rfVersion: 0,
      rfActive: false,
    });
  });

  it("renders feature deviations and submits verdict updating impact banner", async () => {
    mockedApi.getTriageQueue
      .mockResolvedValueOnce(INITIAL_QUEUE)
      .mockResolvedValueOnce({
        ...INITIAL_QUEUE,
        pending: [],
        labeled_count: 10,
        rf_version: 1,
        rf_active: true,
        history: [
          {
            id: "t10-f4499",
            tick: 10,
            flow_index: 4499,
            label: "normal",
            uncertainty: 0.94,
            unsupervised_score: 0.53,
            fpr_before: 0.12,
            fpr_after: 0.06,
            created_at: "2026-12-26T12:00:00Z",
          },
        ],
      });
    mockedApi.submitTriageLabel.mockResolvedValueOnce({
      item_id: "t10-f4499",
      label: "normal",
      rf_version: 1,
      rf_active: true,
      labeled_count: 10,
      fpr_before: 0.12,
      fpr_after: 0.06,
    });

    const user = userEvent.setup();
    render(<TriageQueueTab />);

    expect(await screen.findByText("t10-f4499")).toBeInTheDocument();
    expect(screen.getByText("sbytes")).toBeInTheDocument();
    expect(screen.getByText("+2.85")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Mark Normal/i }));

    await waitFor(() => {
      expect(mockedApi.submitTriageLabel).toHaveBeenCalledWith("t10-f4499", {
        label: "normal",
      });
    });
    expect(await screen.findByText("12.00%")).toBeInTheDocument();
    expect(screen.getByText("6.00%")).toBeInTheDocument();
  });

  it("handles 404 gracefully when an item was already labeled", async () => {
    mockedApi.getTriageQueue.mockResolvedValueOnce(INITIAL_QUEUE);
    mockedApi.submitTriageLabel.mockRejectedValueOnce(new ApiError(404, "Not found"));

    const user = userEvent.setup();
    render(<TriageQueueTab />);

    expect(await screen.findByText("t10-f4499")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Confirm Attack/i }));

    expect(
      await screen.findByText(/no longer in the queue/i),
    ).toBeInTheDocument();
  });

  it("supports A and N keyboard shortcuts on the top pending card", async () => {
    mockedApi.getTriageQueue
      .mockResolvedValueOnce(INITIAL_QUEUE)
      .mockResolvedValueOnce({ ...INITIAL_QUEUE, pending: [] });
    mockedApi.submitTriageLabel.mockResolvedValueOnce({
      item_id: "t10-f4499",
      label: "attack",
      rf_version: 1,
      rf_active: false,
      labeled_count: 10,
      fpr_before: 0.1,
      fpr_after: 0.08,
    });

    const user = userEvent.setup();
    render(<TriageQueueTab />);

    expect(await screen.findByText("t10-f4499")).toBeInTheDocument();
    await user.keyboard("a");

    await waitFor(() => {
      expect(mockedApi.submitTriageLabel).toHaveBeenCalledWith("t10-f4499", {
        label: "attack",
      });
    });
  });

  it("keeps selectedItemId stable when higher-uncertainty item arrives and ignores key repeat", async () => {
    mockedApi.getTriageQueue
      .mockResolvedValueOnce(INITIAL_QUEUE)
      .mockResolvedValueOnce({ ...INITIAL_QUEUE, pending: [] });
    mockedApi.submitTriageLabel.mockResolvedValueOnce({
      item_id: "t10-f4499",
      label: "normal",
      rf_version: 1,
      rf_active: false,
      labeled_count: 10,
      fpr_before: 0.1,
      fpr_after: 0.09,
    });

    render(<TriageQueueTab />);
    expect(await screen.findByText("t10-f4499")).toBeInTheDocument();

    // Simulate a live SSE triage_enqueued event prepending a higher-uncertainty item.
    act(() => {
      useSentinelStore.getState().applyTriageEnqueued({
        tick: 11,
        items: [
          {
            id: "t11-f5001",
            tick: 11,
            flow_index: 5001,
            uncertainty: 0.99,
            unsupervised_score: 0.5,
            hybrid_score: 0.5,
            residual_norm: 4.0,
            dbscan_outlier: true,
            bmu: [1, 2],
            attack_cat: "Normal",
            top_deviations: [{ feature: "sbytes", residual: 3.1 }],
          },
        ],
      });
    });
    expect(await screen.findByText("t11-f5001")).toBeInTheDocument();

    // Repeated keydown MUST be ignored.
    fireEvent.keyDown(window, { key: "n", repeat: true });
    expect(mockedApi.submitTriageLabel).not.toHaveBeenCalled();

    // Non-repeated keydown labels the originally focused card (t10-f4499), NOT the prepended one.
    fireEvent.keyDown(window, { key: "n", repeat: false });
    await waitFor(() => {
      expect(mockedApi.submitTriageLabel).toHaveBeenCalledWith("t10-f4499", {
        label: "normal",
      });
    });
  });
});
