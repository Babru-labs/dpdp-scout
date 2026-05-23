import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ScheduleSection } from "@/components/connections/ScheduleSection";
import type { Schedule } from "@/lib/api";
import { createWrapper } from "./helpers";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    api: {
      schedules: {
        get: vi.fn(),
        create: vi.fn(),
        update: vi.fn(),
        delete: vi.fn(),
        pause: vi.fn(),
        resume: vi.fn(),
      },
    },
  };
});

import { ApiError, api } from "@/lib/api";

beforeEach(() => {
  vi.clearAllMocks();
});

const ACTIVE_DAILY: Schedule = {
  id: "sched-1",
  connection_id: "conn-1",
  cadence: "daily",
  hour_utc: 2,
  day_of_week: null,
  day_of_month: null,
  sample_size: 20,
  paused: false,
  last_run_at: null,
  next_run_at: new Date(Date.now() + 3600_000).toISOString(),
  created_at: "2026-05-05T00:00:00Z",
  updated_at: "2026-05-05T00:00:00Z",
};

describe("ScheduleSection — empty state", () => {
  it("renders CTA when no schedule and connection is verified", () => {
    render(
      <ScheduleSection connectionId="conn-1" schedule={null} disabled={false} />,
      { wrapper: createWrapper() },
    );
    expect(screen.getByText("No schedule set")).toBeInTheDocument();
    const btn = screen.getByRole("button", { name: /add schedule/i });
    expect(btn).not.toBeDisabled();
  });

  it("disables CTA and shows hint when connection unverified", () => {
    render(
      <ScheduleSection connectionId="conn-1" schedule={null} disabled={true} />,
      { wrapper: createWrapper() },
    );
    expect(
      screen.getByText(/verify the connection first/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /add schedule/i })).toBeDisabled();
  });

  it("opens form when Add schedule clicked", () => {
    render(
      <ScheduleSection connectionId="conn-1" schedule={null} disabled={false} />,
      { wrapper: createWrapper() },
    );
    fireEvent.click(screen.getByRole("button", { name: /add schedule/i }));
    expect(screen.getByLabelText(/cadence/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /save schedule/i })).toBeInTheDocument();
  });
});

describe("ScheduleSection — existing schedule", () => {
  it("renders summary card with cadence + status", () => {
    render(
      <ScheduleSection
        connectionId="conn-1"
        schedule={ACTIVE_DAILY}
        disabled={false}
      />,
      { wrapper: createWrapper() },
    );
    expect(screen.getByText(/Daily at 02:00 UTC/i)).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByText("20 rows")).toBeInTheDocument();
  });

  it("Pause button calls api.schedules.pause", async () => {
    vi.mocked(api.schedules.pause).mockResolvedValue({ ...ACTIVE_DAILY, paused: true });
    render(
      <ScheduleSection
        connectionId="conn-1"
        schedule={ACTIVE_DAILY}
        disabled={false}
      />,
      { wrapper: createWrapper() },
    );
    fireEvent.click(screen.getByRole("button", { name: /^pause$/i }));
    await waitFor(() =>
      expect(api.schedules.pause).toHaveBeenCalledWith("conn-1"),
    );
  });

  it("Resume button shown for paused, calls api.schedules.resume", async () => {
    const paused = { ...ACTIVE_DAILY, paused: true };
    vi.mocked(api.schedules.resume).mockResolvedValue(ACTIVE_DAILY);
    render(
      <ScheduleSection
        connectionId="conn-1"
        schedule={paused}
        disabled={false}
      />,
      { wrapper: createWrapper() },
    );
    // "Paused" appears in both the status pill and the "Next run" field
    expect(screen.getAllByText("Paused").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: /^resume$/i }));
    await waitFor(() =>
      expect(api.schedules.resume).toHaveBeenCalledWith("conn-1"),
    );
  });
});

describe("ScheduleSection — form cadence toggling", () => {
  it("shows day_of_week select when weekly is chosen", () => {
    render(
      <ScheduleSection connectionId="conn-1" schedule={null} disabled={false} />,
      { wrapper: createWrapper() },
    );
    fireEvent.click(screen.getByRole("button", { name: /add schedule/i }));
    fireEvent.change(screen.getByLabelText(/cadence/i), {
      target: { value: "weekly" },
    });
    expect(screen.getByLabelText(/day of week/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/day of month/i)).not.toBeInTheDocument();
  });

  it("shows day_of_month select when monthly is chosen", () => {
    render(
      <ScheduleSection connectionId="conn-1" schedule={null} disabled={false} />,
      { wrapper: createWrapper() },
    );
    fireEvent.click(screen.getByRole("button", { name: /add schedule/i }));
    fireEvent.change(screen.getByLabelText(/cadence/i), {
      target: { value: "monthly" },
    });
    expect(screen.getByLabelText(/day of month/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/day of week/i)).not.toBeInTheDocument();
  });

  it("Save calls api.schedules.create with the right payload", async () => {
    vi.mocked(api.schedules.create).mockResolvedValue(ACTIVE_DAILY);
    render(
      <ScheduleSection connectionId="conn-1" schedule={null} disabled={false} />,
      { wrapper: createWrapper() },
    );
    fireEvent.click(screen.getByRole("button", { name: /add schedule/i }));
    // Defaults: daily, hour_utc=2, sample_size=20
    fireEvent.click(screen.getByRole("button", { name: /save schedule/i }));
    await waitFor(() =>
      expect(api.schedules.create).toHaveBeenCalledWith("conn-1", {
        cadence: "daily",
        hour_utc: 2,
        day_of_week: null,
        day_of_month: null,
        sample_size: 20,
      }),
    );
  });

  it("Save on 500 surfaces a server-error message via InlineError", async () => {
    vi.mocked(api.schedules.create).mockRejectedValue(
      new ApiError(500, '{"detail":"DB down"}'),
    );
    render(
      <ScheduleSection connectionId="conn-1" schedule={null} disabled={false} />,
      { wrapper: createWrapper() },
    );
    fireEvent.click(screen.getByRole("button", { name: /add schedule/i }));
    fireEvent.click(screen.getByRole("button", { name: /save schedule/i }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/save schedule/i);
    expect(alert).toHaveTextContent(/server error 500/i);
  });
});
