import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import { ExportButton } from "@/components/scans/ExportButton";

vi.mock("@/lib/api", () => ({
  API_BASE: "http://localhost:8000",
  api: {},
}));

const SCAN_ID = "019dc3cc-f62f-7b26-82b4-77eb62e28b5e";

function makeFetchOk(filename = "dpdp-scan-019dc3cc-2026-04-25.pdf") {
  return vi.fn().mockResolvedValue({
    ok: true,
    blob: () => Promise.resolve(new Blob(["%PDF-1.4"], { type: "application/pdf" })),
    headers: { get: (_: string) => `attachment; filename="${filename}"` },
  });
}

function makeFetchFail(status = 500, body = '{"detail":"PDF generation failed"}') {
  return vi.fn().mockResolvedValue({
    ok: false,
    status,
    statusText: "Internal Server Error",
    text: () => Promise.resolve(body),
  });
}

beforeEach(() => {
  global.URL.createObjectURL = vi.fn().mockReturnValue("blob:mock");
  global.URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ExportButton", () => {
  it("renders Export PDF button", () => {
    render(<ExportButton scanId={SCAN_ID} />);
    expect(screen.getByRole("button", { name: /export pdf/i })).toBeInTheDocument();
  });

  it("shows loading state while fetching", async () => {
    let resolveFetch!: (v: unknown) => void;
    global.fetch = vi.fn().mockReturnValue(
      new Promise((r) => { resolveFetch = r; })
    );
    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));
    await screen.findByText("Generating…");
    expect(screen.getByRole("button")).toBeDisabled();
    // resolve to clean up the pending promise
    resolveFetch({ ok: false, status: 500, statusText: "err", text: () => Promise.resolve("") });
  });

  it("triggers anchor click on success", async () => {
    global.fetch = makeFetchOk();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));

    await waitFor(() => expect(clickSpy).toHaveBeenCalledTimes(1));
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock");
  });

  it("button is re-enabled after successful download", async () => {
    global.fetch = makeFetchOk();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /export pdf/i })).not.toBeDisabled()
    );
  });

  it("shows error message when fetch returns non-ok", async () => {
    global.fetch = makeFetchFail();
    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));
    await screen.findByText(/500/);
    expect(screen.getByRole("button", { name: /export pdf/i })).not.toBeDisabled();
  });

  it("uses filename from Content-Disposition header", async () => {
    global.fetch = makeFetchOk("dpdp-scan-abcdef12-2026-04-25.pdf");
    let capturedFilename = "";
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement
    ) {
      capturedFilename = this.download;
    });

    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));

    await waitFor(() => expect(capturedFilename).toBe("dpdp-scan-abcdef12-2026-04-25.pdf"));
  });
});
