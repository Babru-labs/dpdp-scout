import { render, screen } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import ScansPage from "@/app/scans/page";
import { DEMO_SCAN_LIST } from "@/lib/fixtures";
import { createWrapper } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/scans",
}));

// ScansPage is now wrapped in <RequireAuth>; mock useAuth as authenticated
// (with the multi-tenancy-aware shape introduced in Prompt 3).
vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => ({
    user: { id: "u1", email: "test@example.com", name: "Test User", is_active: true, is_superuser: false, is_verified: true },
    memberships: [{ org_id: "o1", org_name: "Test Org", role: "admin" }],
    activeOrgId: "o1",
    isLoading: false,
    isAuthenticated: true,
    setActiveOrg: vi.fn(),
    refetch: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) =>
    <a href={href} {...props}>{children}</a>,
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

beforeEach(() => {
  vi.mocked(api.scans.list).mockResolvedValue(DEMO_SCAN_LIST);
});

describe("ScansPage", () => {
  it("renders without crashing", () => {
    const { container } = render(<ScansPage />, { wrapper: createWrapper() });
    expect(container.firstChild).toBeTruthy();
  });

  it("shows scan rows after loading", async () => {
    render(<ScansPage />, { wrapper: createWrapper() });
    const cell = await screen.findByText("Prod — ap-south-1");
    expect(cell).toBeInTheDocument();
  });

  it("renders a row for each scan", async () => {
    render(<ScansPage />, { wrapper: createWrapper() });
    await screen.findByText("Prod — ap-south-1");
    expect(screen.getByText("Staging — ap-south-1")).toBeInTheDocument();
    expect(screen.getByText("Dev — us-east-1")).toBeInTheDocument();
  });

  it("shows empty state when no scans returned", async () => {
    vi.mocked(api.scans.list).mockResolvedValueOnce([]);
    render(<ScansPage />, { wrapper: createWrapper() });
    const empty = await screen.findByText("No scans yet");
    expect(empty).toBeInTheDocument();
  });
});
