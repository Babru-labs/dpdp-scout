import { render, screen } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { ConnectionsView } from "@/components/connections/ConnectionsView";
import { DEMO_CONNECTION_LIST } from "@/lib/fixtures";
import { createWrapper } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/connections",
}));

vi.mock("@/lib/api", () => ({
  API_BASE: "http://localhost:8000",
  api: {
    scans: { list: vi.fn(), get: vi.fn(), start: vi.fn() },
    connections: {
      list: vi.fn(), create: vi.fn(), verify: vi.fn(), get: vi.fn(), delete: vi.fn(),
      cloudformationUrl: (id: string) => `http://localhost:8000/api/connections/${id}/cloudformation`,
    },
    health: vi.fn(),
  },
}));

import { api } from "@/lib/api";

beforeEach(() => {
  vi.mocked(api.connections.list).mockResolvedValue(DEMO_CONNECTION_LIST);
});

describe("ConnectionsView", () => {
  it("renders without crashing", () => {
    const { container } = render(<ConnectionsView />, { wrapper: createWrapper() });
    expect(container.firstChild).toBeTruthy();
  });

  it("shows connections after loading", async () => {
    render(<ConnectionsView />, { wrapper: createWrapper() });
    const row = await screen.findByText("Prod — ap-south-1");
    expect(row).toBeInTheDocument();
  });

  it("renders all four fixture connections", async () => {
    render(<ConnectionsView />, { wrapper: createWrapper() });
    await screen.findByText("Prod — ap-south-1");
    expect(screen.getByText("Staging — ap-south-1")).toBeInTheDocument();
    expect(screen.getByText("Dev — us-east-1")).toBeInTheDocument();
    expect(screen.getByText("Legacy — ap-south-1")).toBeInTheDocument();
  });

  it("shows empty state when no connections returned", async () => {
    vi.mocked(api.connections.list).mockResolvedValueOnce([]);
    render(<ConnectionsView />, { wrapper: createWrapper() });
    const empty = await screen.findByText("No AWS connections yet");
    expect(empty).toBeInTheDocument();
  });
});
