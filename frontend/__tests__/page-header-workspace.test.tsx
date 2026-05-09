import { render, screen, fireEvent } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { PageHeader } from "@/components/layout/PageHeader";
import { createWrapper } from "./helpers";

const { useAuthMock } = vi.hoisted(() => ({ useAuthMock: vi.fn() }));

vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => useAuthMock(),
}));

const SINGLE = [
  { org_id: "o1", org_name: "Solo Workspace", role: "admin" as const },
];
const MULTI = [
  ...SINGLE,
  { org_id: "o2", org_name: "Second Workspace", role: "viewer" as const },
];

beforeEach(() => vi.clearAllMocks());

function asUser(memberships: typeof SINGLE | typeof MULTI, activeOrgId: string) {
  const role = memberships.find((m) => m.org_id === activeOrgId)?.role ?? null;
  useAuthMock.mockReturnValue({
    user: { id: "u1", email: "u@example.com", name: null, is_active: true, is_superuser: false, is_verified: true },
    memberships,
    activeOrgId,
    currentRole: role,
    isLoading: false,
    isAuthenticated: true,
    setActiveOrg: vi.fn(),
    refetch: vi.fn(),
    logout: vi.fn(),
  });
}

describe("PageHeader workspace badge", () => {
  it("renders workspace name + role pill on every page", () => {
    asUser(SINGLE, "o1");
    render(<PageHeader title="Scans" />, { wrapper: createWrapper() });
    expect(screen.getByText("Solo Workspace")).toBeInTheDocument();
    expect(screen.getByText(/admin/i)).toBeInTheDocument();
  });

  it("single membership: badge has no dropdown affordance", () => {
    asUser(SINGLE, "o1");
    render(<PageHeader title="Scans" />, { wrapper: createWrapper() });
    // Disabled button (not interactive when only one workspace)
    const badge = screen.getByLabelText(/active workspace/i);
    expect(badge).toBeDisabled();
  });

  it("multiple memberships: clicking badge opens switcher list", () => {
    asUser(MULTI, "o1");
    render(<PageHeader title="Scans" />, { wrapper: createWrapper() });
    const badge = screen.getByLabelText(/switch workspace/i);
    expect(badge).not.toBeDisabled();
    fireEvent.click(badge);
    // Both memberships appear in the dropdown
    expect(screen.getByRole("listbox", { name: /switch workspace/i })).toBeInTheDocument();
    expect(screen.getAllByText("Solo Workspace").length).toBeGreaterThan(0);
    expect(screen.getByText("Second Workspace")).toBeInTheDocument();
  });

  it("clicking a different workspace row calls setActiveOrg", () => {
    const setActiveOrg = vi.fn();
    useAuthMock.mockReturnValue({
      user: { id: "u1", email: "u@example.com", name: null, is_active: true, is_superuser: false, is_verified: true },
      memberships: MULTI,
      activeOrgId: "o1",
      currentRole: "admin",
      isLoading: false,
      isAuthenticated: true,
      setActiveOrg,
      refetch: vi.fn(),
      logout: vi.fn(),
    });
    render(<PageHeader title="Scans" />, { wrapper: createWrapper() });
    fireEvent.click(screen.getByLabelText(/switch workspace/i));
    fireEvent.click(screen.getByText("Second Workspace"));
    expect(setActiveOrg).toHaveBeenCalledWith("o2");
  });

  it("hides itself when there is no active membership (e.g., signed-out shell)", () => {
    useAuthMock.mockReturnValue({
      user: null, memberships: [], activeOrgId: null, currentRole: null,
      isLoading: false, isAuthenticated: false,
      setActiveOrg: vi.fn(), refetch: vi.fn(), logout: vi.fn(),
    });
    render(<PageHeader title="Scans" />, { wrapper: createWrapper() });
    expect(screen.queryByLabelText(/workspace/i)).not.toBeInTheDocument();
  });
});
