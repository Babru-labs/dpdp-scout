import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { Sidebar } from "@/components/layout/Sidebar";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/scans",
}));

const { mockSetActiveOrg, useAuth } = vi.hoisted(() => {
  const setActiveOrg = vi.fn();
  return {
    mockSetActiveOrg: setActiveOrg,
    useAuth: vi.fn(),
  };
});

vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => useAuth(),
}));

const baseUser = {
  id: "u1",
  email: "alice@example.com",
  name: "Alice",
  is_active: true,
  is_superuser: false,
  is_verified: true,
};

beforeEach(() => {
  vi.clearAllMocks();
  mockSetActiveOrg.mockClear();
});

describe("Sidebar workspace block", () => {
  it("renders org name + role when user has exactly one membership", () => {
    useAuth.mockReturnValue({
      user: baseUser,
      memberships: [{ org_id: "o1", org_name: "Acme Corp", role: "admin" }],
      activeOrgId: "o1",
      setActiveOrg: mockSetActiveOrg,
      logout: vi.fn(),
    });
    render(<Sidebar />);
    expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    expect(screen.getByText("admin")).toBeInTheDocument();
    // No switcher dropdown
    expect(screen.queryByLabelText("Active workspace")).toBeNull();
  });

  it("renders a workspace switcher dropdown when user has multiple memberships", () => {
    useAuth.mockReturnValue({
      user: baseUser,
      memberships: [
        { org_id: "o1", org_name: "Org Alpha", role: "admin" },
        { org_id: "o2", org_name: "Org Beta", role: "viewer" },
      ],
      activeOrgId: "o1",
      setActiveOrg: mockSetActiveOrg,
      logout: vi.fn(),
    });
    render(<Sidebar />);
    const select = screen.getByLabelText("Active workspace") as HTMLSelectElement;
    expect(select.value).toBe("o1");
    expect(screen.getByText("Org Alpha (admin)")).toBeInTheDocument();
    expect(screen.getByText("Org Beta (viewer)")).toBeInTheDocument();

    fireEvent.change(select, { target: { value: "o2" } });
    expect(mockSetActiveOrg).toHaveBeenCalledWith("o2");
  });

  it("renders a 'no workspace' helper when user has zero memberships", () => {
    useAuth.mockReturnValue({
      user: baseUser,
      memberships: [],
      activeOrgId: null,
      setActiveOrg: mockSetActiveOrg,
      logout: vi.fn(),
    });
    render(<Sidebar />);
    expect(
      screen.getByText(/haven't been added to any workspace yet/i)
    ).toBeInTheDocument();
  });
});
