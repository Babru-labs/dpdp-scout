import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { NotificationsView } from "@/components/notifications/NotificationsView";
import type { NotificationChannel } from "@/lib/api";
import { createWrapper } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/settings/notifications",
}));

// AppShell pulls in the Sidebar which calls useAuth — provide a stub.
vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => ({
    user: {
      id: "u1",
      email: "test@example.com",
      name: "Test User",
      is_active: true,
      is_superuser: false,
      is_verified: true,
    },
    memberships: [{ org_id: "o1", org_name: "Test Org", role: "admin" }],
    activeOrgId: "o1",
    isLoading: false,
    isAuthenticated: true,
    setActiveOrg: vi.fn(),
    refetch: vi.fn(),
    logout: vi.fn(),
  }),
}));

// Spread the real module so ApiError is exposed (api-errors.ts uses
// `instanceof ApiError`); only the api.notifications calls are mocked.
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    api: {
      notifications: {
        listChannels: vi.fn(),
        createChannel: vi.fn(),
        updateChannel: vi.fn(),
        deleteChannel: vi.fn(),
        upsertPreference: vi.fn(),
        testChannel: vi.fn(),
      },
    },
  };
});

import { api } from "@/lib/api";

const SLACK_CHANNEL: NotificationChannel = {
  id: "ch-1",
  name: "#sec-alerts",
  channel_type: "slack",
  config: { webhook_url: "https://hooks.slack.com/services/T/B/****" },
  is_enabled: true,
  preferences: [
    { event_type: "scan.completed", is_enabled: true, config: {} },
    { event_type: "scan.failed", is_enabled: true, config: {} },
    { event_type: "compliance.score_changed", is_enabled: true, config: { threshold: 5 } },
  ],
  created_at: "2026-05-05T00:00:00Z",
  updated_at: "2026-05-05T00:00:00Z",
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe("NotificationsView — empty state", () => {
  it("renders the empty CTA when no channels", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([]);
    render(<NotificationsView />, { wrapper: createWrapper() });
    expect(
      await screen.findByText(/No notification channels/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /add your first channel/i }),
    ).toBeInTheDocument();
  });

  it("opens the form when 'Add channel' clicked", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([]);
    render(<NotificationsView />, { wrapper: createWrapper() });
    await screen.findByText(/No notification channels/i);
    fireEvent.click(
      screen.getByRole("button", { name: /add your first channel/i }),
    );
    expect(screen.getByLabelText(/Type/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Slack webhook URL/i)).toBeInTheDocument();
  });
});

describe("NotificationsView — channel form", () => {
  it("toggles between Slack and Email config inputs", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([]);
    render(<NotificationsView />, { wrapper: createWrapper() });
    await screen.findByText(/No notification channels/i);
    fireEvent.click(
      screen.getByRole("button", { name: /add your first channel/i }),
    );
    // Default = slack
    expect(screen.getByLabelText(/Slack webhook URL/i)).toBeInTheDocument();
    // Switch to email
    fireEvent.change(screen.getByLabelText(/Type/i), {
      target: { value: "email" },
    });
    expect(screen.getByLabelText(/Email address/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Slack webhook URL/i)).not.toBeInTheDocument();
  });

  it("calls createChannel with the right Slack payload", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([]);
    vi.mocked(api.notifications.createChannel).mockResolvedValue(SLACK_CHANNEL);
    render(<NotificationsView />, { wrapper: createWrapper() });
    await screen.findByText(/No notification channels/i);
    fireEvent.click(
      screen.getByRole("button", { name: /add your first channel/i }),
    );
    fireEvent.change(screen.getByLabelText(/Name/i), {
      target: { value: "#sec-alerts" },
    });
    fireEvent.change(screen.getByLabelText(/Slack webhook URL/i), {
      target: { value: "https://hooks.slack.com/services/T/B/abc" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create channel/i }));

    await waitFor(() =>
      expect(api.notifications.createChannel).toHaveBeenCalledWith({
        name: "#sec-alerts",
        channel_type: "slack",
        config: {
          webhook_url: "https://hooks.slack.com/services/T/B/abc",
        },
      }),
    );
  });
});

describe("NotificationsView — channel card", () => {
  it("renders a channel card with all three preferences", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([SLACK_CHANNEL]);
    render(<NotificationsView />, { wrapper: createWrapper() });
    expect(await screen.findByText("#sec-alerts")).toBeInTheDocument();
    expect(screen.getByLabelText(/Scan completed/i)).toBeChecked();
    expect(screen.getByLabelText(/Scan failed/i)).toBeChecked();
    expect(screen.getByLabelText(/Compliance score changed/i)).toBeChecked();
  });

  it("toggling a preference calls upsertPreference", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([SLACK_CHANNEL]);
    vi.mocked(api.notifications.upsertPreference).mockResolvedValue(
      SLACK_CHANNEL.preferences[0],
    );
    render(<NotificationsView />, { wrapper: createWrapper() });
    const cb = await screen.findByLabelText(/Scan completed/i);
    fireEvent.click(cb);
    await waitFor(() =>
      expect(api.notifications.upsertPreference).toHaveBeenCalledWith(
        "ch-1",
        "scan.completed",
        expect.objectContaining({ is_enabled: false }),
      ),
    );
  });

  it("Test button calls testChannel and shows 'Sent'", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([SLACK_CHANNEL]);
    vi.mocked(api.notifications.testChannel).mockResolvedValue(undefined);
    render(<NotificationsView />, { wrapper: createWrapper() });
    const btn = await screen.findByRole("button", { name: /^test$/i });
    fireEvent.click(btn);
    await waitFor(() =>
      expect(api.notifications.testChannel).toHaveBeenCalledWith("ch-1"),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /sent/i })).toBeInTheDocument(),
    );
  });

  it("Test button surfaces failure message via mutationErrorMessage", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.notifications.listChannels).mockResolvedValue([SLACK_CHANNEL]);
    vi.mocked(api.notifications.testChannel).mockRejectedValue(
      new ApiError(502, "Test send failed"),
    );
    render(<NotificationsView />, { wrapper: createWrapper() });
    const btn = await screen.findByRole("button", { name: /^test$/i });
    fireEvent.click(btn);
    // mutationErrorMessage on a 5xx → "Couldn't test channel (server error 502). …"
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/test channel/i);
    expect(alert).toHaveTextContent(/502/);
  });

  it("Test button surfaces network-failure message on TypeError", async () => {
    vi.mocked(api.notifications.listChannels).mockResolvedValue([SLACK_CHANNEL]);
    vi.mocked(api.notifications.testChannel).mockRejectedValue(
      new TypeError("Failed to fetch"),
    );
    render(<NotificationsView />, { wrapper: createWrapper() });
    const btn = await screen.findByRole("button", { name: /^test$/i });
    fireEvent.click(btn);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/Can't reach the server/i);
  });
});
