import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { TeamView } from "@/components/team/TeamView";
import { createWrapper } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/settings/team",
}));

const { useAuthMock } = vi.hoisted(() => ({ useAuthMock: vi.fn() }));

vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => useAuthMock(),
}));

// Spread the real module so ApiError is available for the
// api-errors helper's `instanceof ApiError` checks.
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    api: {
      team: {
        listMembers: vi.fn(),
        changeRole: vi.fn(),
        removeMember: vi.fn(),
      },
      invites: {
        list: vi.fn(),
        create: vi.fn(),
        revoke: vi.fn(),
        resend: vi.fn(),
      },
    },
  };
});

import { ApiError, api } from "@/lib/api";

const ME = {
  id: "u-self",
  email: "self@example.com",
  name: "Self",
  is_active: true,
  is_superuser: false,
  is_verified: true,
};

const MEMBERS = [
  { user_id: "u-self", email: "self@example.com", name: "Self", role: "admin" as const, joined_at: "2026-01-01" },
  { user_id: "u-other", email: "other@example.com", name: "Other", role: "viewer" as const, joined_at: "2026-01-02" },
];

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.team.listMembers).mockResolvedValue(MEMBERS);
  vi.mocked(api.invites.list).mockResolvedValue([]);
});

function asAdmin() {
  useAuthMock.mockReturnValue({
    user: ME, currentRole: "admin", memberships: [], activeOrgId: "o1",
    isLoading: false, isAuthenticated: true, setActiveOrg: vi.fn(),
    refetch: vi.fn(), logout: vi.fn(),
  });
}
function asViewer() {
  useAuthMock.mockReturnValue({
    user: ME, currentRole: "viewer", memberships: [], activeOrgId: "o1",
    isLoading: false, isAuthenticated: true, setActiveOrg: vi.fn(),
    refetch: vi.fn(), logout: vi.fn(),
  });
}


describe("TeamView — admin", () => {
  it("renders the invite form", async () => {
    asAdmin();
    render(<TeamView />, { wrapper: createWrapper() });
    expect(
      await screen.findByRole("button", { name: /send invite/i }),
    ).toBeInTheDocument();
  });

  it("shows role dropdown for each member", async () => {
    asAdmin();
    render(<TeamView />, { wrapper: createWrapper() });
    const dropdowns = await screen.findAllByLabelText(/Role for/i);
    expect(dropdowns).toHaveLength(2);
  });

  it("shows the (you) badge on the current user's row", async () => {
    asAdmin();
    render(<TeamView />, { wrapper: createWrapper() });
    expect(await screen.findByText(/\(you\)/i)).toBeInTheDocument();
  });

  it("changing a role calls api.team.changeRole", async () => {
    asAdmin();
    vi.mocked(api.team.changeRole).mockResolvedValue({ user_id: "u-other", role: "member" });
    render(<TeamView />, { wrapper: createWrapper() });
    const otherDropdown = await screen.findByLabelText(/Role for other@example.com/i);
    fireEvent.change(otherDropdown, { target: { value: "member" } });
    await waitFor(() =>
      expect(api.team.changeRole).toHaveBeenCalledWith("u-other", "member"),
    );
  });

  it("change-role on 403 surfaces the permission-denied message via InlineError", async () => {
    asAdmin();
    vi.mocked(api.team.changeRole).mockRejectedValue(
      new ApiError(403, '{"detail":"Forbidden"}'),
    );
    render(<TeamView />, { wrapper: createWrapper() });
    const dropdown = await screen.findByLabelText(/Role for other@example.com/i);
    fireEvent.change(dropdown, { target: { value: "member" } });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/permission to change role/i);
  });
});


describe("TeamView — viewer", () => {
  it("hides the invite form", async () => {
    asViewer();
    render(<TeamView />, { wrapper: createWrapper() });
    await screen.findByText(/Members/i);
    expect(
      screen.queryByRole("button", { name: /send invite/i }),
    ).not.toBeInTheDocument();
  });

  it("renders roles as plain text, not dropdowns", async () => {
    asViewer();
    render(<TeamView />, { wrapper: createWrapper() });
    // Wait for the rows to land, then assert
    expect(await screen.findByText("Admin")).toBeInTheDocument();
    expect(screen.getByText("Viewer")).toBeInTheDocument();
    expect(screen.queryByLabelText(/Role for/i)).not.toBeInTheDocument();
  });

  it("hides the Remove button", async () => {
    asViewer();
    render(<TeamView />, { wrapper: createWrapper() });
    await screen.findByText(/Members/i);
    expect(screen.queryByRole("button", { name: /remove/i })).not.toBeInTheDocument();
  });
});
