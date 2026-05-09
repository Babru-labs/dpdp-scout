import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { ConnectionDetailView } from "@/components/connections/ConnectionDetailView";
import { DEMO_CONNECTION_DETAIL } from "@/lib/fixtures";
import { createWrapper } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: vi.fn(),
  usePathname: () => "/connections/test-id",
}));

// Use the real ApiError class so the 404 detection branch in
// ConnectionDetailView can do `error instanceof ApiError`.
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    API_BASE: "http://localhost:8000",
    ApiError: actual.ApiError,
    api: {
      scans: { list: vi.fn(), get: vi.fn(), start: vi.fn() },
      connections: {
        list: vi.fn(),
        get: vi.fn(),
        create: vi.fn(),
        verify: vi.fn(),
        delete: vi.fn(),
        cloudformationUrl: (id: string) => `http://localhost:8000/api/connections/${id}/cloudformation`,
      },
      users: { checkResourceAccess: vi.fn() },
      health: vi.fn(),
    },
  };
});

const { useAuthMock } = vi.hoisted(() => ({ useAuthMock: vi.fn() }));
vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => useAuthMock(),
}));

import { ApiError, api } from "@/lib/api";
import { useRouter } from "next/navigation";

const mockPush = vi.fn();

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useRouter).mockReturnValue({ push: mockPush } as ReturnType<typeof useRouter>);
  vi.mocked(api.connections.get).mockResolvedValue(DEMO_CONNECTION_DETAIL);
  vi.mocked(api.connections.delete).mockResolvedValue(undefined);
  vi.mocked(api.scans.start).mockResolvedValue({ scan_id: "new-scan-id", status: "running", message: "ok" });
  // PageHeader's WorkspaceBadge needs an auth context. Default to a
  // single-membership user so it renders without dropdown noise.
  useAuthMock.mockReturnValue({
    user: { id: "u", email: "u@example.com", name: null, is_active: true, is_superuser: false, is_verified: true },
    memberships: [{ org_id: "active-org", org_name: "Active Org", role: "admin" as const }],
    activeOrgId: "active-org",
    currentRole: "admin",
    isLoading: false, isAuthenticated: true,
    setActiveOrg: vi.fn(), refetch: vi.fn(), logout: vi.fn(),
  });
});

const TEST_ID = DEMO_CONNECTION_DETAIL.connection_id;

describe("ConnectionDetailView", () => {
  it("renders without crashing", () => {
    const { container } = render(<ConnectionDetailView connectionId={TEST_ID} />, {
      wrapper: createWrapper(),
    });
    expect(container.firstChild).toBeTruthy();
  });

  it("shows connection name and status after loading", async () => {
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    expect(await screen.findByText("Prod — ap-south-1")).toBeInTheDocument();
    expect(screen.getByText("Verified")).toBeInTheDocument();
  });

  it("shows region, external ID, and role ARN", async () => {
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    await screen.findByText("Prod — ap-south-1");
    expect(screen.getByText("ap-south-1 — Mumbai")).toBeInTheDocument();
    expect(screen.getByText("arn:aws:iam::123456789012:role/DPDPScoutScanner")).toBeInTheDocument();
    expect(screen.getByText(DEMO_CONNECTION_DETAIL.external_id)).toBeInTheDocument();
  });

  it("shows scan history when scans exist", async () => {
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    await screen.findByText("Scan history");
    // Two scans in the fixture
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getAllByText("complete")).toHaveLength(2);
  });

  it("shows empty state when connection has no scans", async () => {
    vi.mocked(api.connections.get).mockResolvedValueOnce({
      ...DEMO_CONNECTION_DETAIL,
      scans: [],
    });
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    await screen.findByText("No scans yet");
  });

  it("clicking a scan row navigates to /scans/[id]", async () => {
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    await screen.findByText("Scan history");
    // Click the first scan row (score 77B)
    const row = screen.getByText("77").closest("tr")!;
    fireEvent.click(row);
    expect(mockPush).toHaveBeenCalledWith(`/scans/${DEMO_CONNECTION_DETAIL.scans[0].scan_id}`);
  });

  it("delete calls API then navigates to /connections", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    await screen.findByText("Prod — ap-south-1");

    // Open overflow menu
    fireEvent.click(screen.getByRole("button", { name: /more actions/i }));
    fireEvent.click(await screen.findByText("Delete"));

    await waitFor(() => {
      expect(api.connections.delete).toHaveBeenCalledWith(TEST_ID);
      expect(mockPush).toHaveBeenCalledWith("/connections");
    });
  });

  it("delete cancelled does not call API", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    await screen.findByText("Prod — ap-south-1");

    fireEvent.click(screen.getByRole("button", { name: /more actions/i }));
    fireEvent.click(await screen.findByText("Delete"));

    expect(api.connections.delete).not.toHaveBeenCalled();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("Re-verify button opens the wizard", async () => {
    render(<ConnectionDetailView connectionId={TEST_ID} />, { wrapper: createWrapper() });
    await screen.findByText("Prod — ap-south-1");
    fireEvent.click(screen.getByRole("button", { name: /re-verify/i }));
    expect(await screen.findByText("Paste the Role ARN from your CloudFormation stack outputs")).toBeInTheDocument();
  });

  it("404 → renders WrongWorkspace (smart cross-org check), not the generic error", async () => {
    vi.mocked(api.connections.get).mockRejectedValueOnce(new ApiError(404, '{"detail":"Not found"}'));
    vi.mocked(api.users.checkResourceAccess).mockResolvedValue({
      accessible: false, org_id: null, org_name: null, role: null,
    });
    render(<ConnectionDetailView connectionId="bad-id" />, { wrapper: createWrapper() });
    // WrongWorkspace's "Not found" copy mentions the resource type
    expect(await screen.findByText(/connection.*doesn.*t exist/i)).toBeInTheDocument();
  });

  it("404 + resource exists in another org → WrongWorkspace offers a switch button", async () => {
    vi.mocked(api.connections.get).mockRejectedValueOnce(new ApiError(404, '{"detail":"Not found"}'));
    vi.mocked(api.users.checkResourceAccess).mockResolvedValue({
      accessible: true, org_id: "other-org", org_name: "Other Workspace", role: "admin",
    });
    render(<ConnectionDetailView connectionId="bad-id" />, { wrapper: createWrapper() });
    expect(await screen.findByRole("button", { name: /switch to other workspace/i })).toBeInTheDocument();
  });

  it("non-404 errors fall through to the generic 'couldn't load' message", async () => {
    vi.mocked(api.connections.get).mockRejectedValueOnce(new ApiError(500, "boom"));
    render(<ConnectionDetailView connectionId="bad-id" />, { wrapper: createWrapper() });
    expect(await screen.findByText(/couldn.*t load connection/i)).toBeInTheDocument();
  });
});
