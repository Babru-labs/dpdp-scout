import { render, screen } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { ScanDetailView } from "@/components/scans/ScanDetailView";
import { DEMO_SCAN } from "@/lib/fixtures";
import { createWrapper } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/scans/019dc3cc",
}));

vi.mock("@/lib/api", () => ({
  API_BASE: "http://localhost:8000",
  api: {
    scans: { list: vi.fn(), get: vi.fn(), start: vi.fn() },
    connections: {
      list: vi.fn(), create: vi.fn(), verify: vi.fn(),
      cloudformationUrl: (id: string) => `http://localhost:8000/api/connections/${id}/cloudformation`,
    },
    health: vi.fn(),
  },
}));

import { api } from "@/lib/api";

const SCAN_ID = "019dc3cc-f62f-7b26-82b4-77eb62e28b5e";

beforeEach(() => {
  vi.mocked(api.scans.get).mockResolvedValue(DEMO_SCAN);
});

describe("ScanDetailView", () => {
  it("renders without crashing", () => {
    const { container } = render(<ScanDetailView scanId={SCAN_ID} />, {
      wrapper: createWrapper(),
    });
    expect(container.firstChild).toBeTruthy();
  });

  it("shows score after data loads", async () => {
    render(<ScanDetailView scanId={SCAN_ID} />, { wrapper: createWrapper() });
    const score = await screen.findByText("77");
    expect(score).toBeInTheDocument();
  });

  it("renders all three sections: ScoreCard, Gaps, Findings", async () => {
    render(<ScanDetailView scanId={SCAN_ID} />, { wrapper: createWrapper() });
    await screen.findByText("77");
    expect(screen.getByText("Compliance Gaps")).toBeInTheDocument();
    expect(screen.getByText("PII Findings")).toBeInTheDocument();
  });

  it("shows running state for in-progress scans", async () => {
    vi.mocked(api.scans.get).mockResolvedValueOnce({
      scan_id: SCAN_ID, status: "running",
      triggered_by: "manual", triggered_by_user_email: "alice@example.com",
    });
    render(<ScanDetailView scanId={SCAN_ID} />, { wrapper: createWrapper() });
    const msg = await screen.findByText("Scan in progress");
    expect(msg).toBeInTheDocument();
  });
});
