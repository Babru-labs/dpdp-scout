import { render, screen, fireEvent } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { ConnectWizard } from "@/components/connections/ConnectWizard/index";
import { createWrapper } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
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
  vi.mocked(api.connections.create).mockResolvedValue({
    connection_id: "test-conn-id",
    name: "Test Connection",
    external_id: "ext-id-abc123",
    region: "ap-south-1",
    cloudformation_url: "/api/connections/test-conn-id/cloudformation",
    launch_stack_url: null,
  });
  vi.mocked(api.connections.verify).mockResolvedValue({
    verified: true,
    account_id: "123456789012",
    assumed_role_arn: "arn:aws:sts::123456789012:assumed-role/DPDPScoutScanner/session",
  });
});

function renderWizard(onClose = vi.fn()) {
  return render(<ConnectWizard onClose={onClose} />, { wrapper: createWrapper() });
}

describe("ConnectWizard", () => {
  it("renders step 1 on open", () => {
    renderWizard();
    expect(screen.getByText("Name your connection")).toBeInTheDocument();
  });

  it("shows validation error when name is too short", async () => {
    renderWizard();
    const input = screen.getByPlaceholderText("Production AWS");
    fireEvent.change(input, { target: { value: "X" } });
    expect(await screen.findByText("Name must be at least 2 characters.")).toBeInTheDocument();
  });

  it("advances to step 2 after valid step 1 submission", async () => {
    renderWizard();
    fireEvent.change(screen.getByPlaceholderText("Production AWS"), {
      target: { value: "My Test Connection" },
    });
    fireEvent.click(screen.getByRole("button", { name: /continue/i }));
    await screen.findByText("Deploy CloudFormation in your AWS account");
  });

  it("closes immediately from step 1 with no connection created", () => {
    const onClose = vi.fn();
    renderWizard(onClose);
    fireEvent.click(screen.getByText("Cancel"));
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("shows confirm dialog when closing after connection is created", async () => {
    renderWizard();
    fireEvent.change(screen.getByPlaceholderText("Production AWS"), {
      target: { value: "My Test Connection" },
    });
    fireEvent.click(screen.getByRole("button", { name: /continue/i }));
    await screen.findByText("Deploy CloudFormation in your AWS account");
    fireEvent.click(screen.getByRole("button", { name: /close/i }));
    expect(await screen.findByText("Cancel setup?")).toBeInTheDocument();
  });

  it("starts at step 2 when resumeConnection is provided", () => {
    render(
      <ConnectWizard
        resumeConnection={{
          connectionId: "existing-id",
          externalId: "ext-id",
          name: "Existing Conn",
          region: "ap-south-1",
          launchStackUrl: null,
          cloudformationUrl: "/api/connections/existing-id/cloudformation",
        }}
        onClose={vi.fn()}
      />,
      { wrapper: createWrapper() }
    );
    expect(screen.getByText("Deploy CloudFormation in your AWS account")).toBeInTheDocument();
  });
});
