import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { WrongWorkspace } from "@/components/shared/WrongWorkspace";
import { createWrapper } from "./helpers";

const { useAuthMock } = vi.hoisted(() => ({ useAuthMock: vi.fn() }));

vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => useAuthMock(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    users: {
      checkResourceAccess: vi.fn(),
    },
  },
}));

import { api } from "@/lib/api";

beforeEach(() => {
  vi.clearAllMocks();
  useAuthMock.mockReturnValue({
    user: { id: "u1", email: "u@example.com" },
    memberships: [],
    activeOrgId: "active-org-1",
    currentRole: "admin",
    isLoading: false, isAuthenticated: true,
    setActiveOrg: vi.fn(), refetch: vi.fn(), logout: vi.fn(),
  });
});

describe("WrongWorkspace", () => {
  it("shows a loading state while checking access", async () => {
    let resolve!: (v: unknown) => void;
    vi.mocked(api.users.checkResourceAccess).mockReturnValue(
      new Promise((r) => { resolve = r; })
    );
    render(
      <WrongWorkspace resourceType="connection" resourceId="abc" />,
      { wrapper: createWrapper() }
    );
    expect(await screen.findByText(/checking access/i)).toBeInTheDocument();
    resolve({ accessible: false, org_id: null, org_name: null, role: null });
  });

  it("accessible in a DIFFERENT org: shows switch button with target org name", async () => {
    vi.mocked(api.users.checkResourceAccess).mockResolvedValue({
      accessible: true, org_id: "other-org", org_name: "Other Workspace", role: "admin",
    });
    render(
      <WrongWorkspace resourceType="connection" resourceId="abc" />,
      { wrapper: createWrapper() }
    );
    const switchBtn = await screen.findByRole("button", { name: /switch to other workspace/i });
    expect(switchBtn).toBeInTheDocument();
    expect(screen.getByText(/wrong workspace/i)).toBeInTheDocument();
    expect(screen.getByText(/this connection is in/i)).toBeInTheDocument();
    expect(screen.getByText("Other Workspace")).toBeInTheDocument();
  });

  it("clicking switch button calls setActiveOrg with the target org_id", async () => {
    const setActiveOrg = vi.fn();
    useAuthMock.mockReturnValue({
      user: { id: "u1", email: "u@example.com" },
      memberships: [],
      activeOrgId: "active-org-1",
      currentRole: "admin",
      isLoading: false, isAuthenticated: true,
      setActiveOrg, refetch: vi.fn(), logout: vi.fn(),
    });
    vi.mocked(api.users.checkResourceAccess).mockResolvedValue({
      accessible: true, org_id: "other-org", org_name: "Other Workspace", role: "viewer",
    });
    render(
      <WrongWorkspace resourceType="connection" resourceId="abc" />,
      { wrapper: createWrapper() }
    );
    const btn = await screen.findByRole("button", { name: /switch to other workspace/i });
    fireEvent.click(btn);
    expect(setActiveOrg).toHaveBeenCalledWith("other-org");
  });

  it("not accessible in any org: shows generic not-found message", async () => {
    vi.mocked(api.users.checkResourceAccess).mockResolvedValue({
      accessible: false, org_id: null, org_name: null, role: null,
    });
    render(
      <WrongWorkspace resourceType="connection" resourceId="abc" />,
      { wrapper: createWrapper() }
    );
    expect(await screen.findByText(/not found/i)).toBeInTheDocument();
    expect(screen.getByText(/connection.*doesn.*t exist/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /switch/i })).not.toBeInTheDocument();
  });

  it("uses the right label per resourceType", async () => {
    vi.mocked(api.users.checkResourceAccess).mockResolvedValue({
      accessible: false, org_id: null, org_name: null, role: null,
    });
    render(
      <WrongWorkspace resourceType="scan" resourceId="abc" />,
      { wrapper: createWrapper() }
    );
    await waitFor(() => {
      expect(screen.getByText(/scan.*doesn.*t exist/i)).toBeInTheDocument();
    });
  });

  it("accessible in the ACTIVE org (edge case) falls through to not-found", async () => {
    vi.mocked(api.users.checkResourceAccess).mockResolvedValue({
      accessible: true, org_id: "active-org-1", org_name: "Same Workspace", role: "admin",
    });
    render(
      <WrongWorkspace resourceType="connection" resourceId="abc" />,
      { wrapper: createWrapper() }
    );
    expect(await screen.findByText(/not found/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /switch/i })).not.toBeInTheDocument();
  });
});
