import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import { ExportButton } from "@/components/scans/ExportButton";

// Use the REAL fetchBinary + ApiError from lib/api.ts so the existing
// global.fetch mocks below drive behaviour through the actual auth/cookie
// path. If we mocked @/lib/api wholesale we'd lose coverage of the helper
// that this PR introduces.
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual };
});

const SCAN_ID = "019dc3cc-f62f-7b26-82b4-77eb62e28b5e";

function makeFetchOk(filename = "dpdp-scan-019dc3cc-2026-04-25.pdf") {
  return vi.fn().mockResolvedValue(
    new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), {
      status: 200,
      headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": `attachment; filename="${filename}"`,
      },
    }),
  );
}

function makeFetchFail(status = 500, body = '{"detail":"PDF generation failed"}') {
  return vi.fn().mockResolvedValue(
    new Response(body, {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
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
    let resolveFetch!: (v: Response) => void;
    global.fetch = vi.fn().mockReturnValue(
      new Promise<Response>((r) => { resolveFetch = r; })
    );
    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));
    await screen.findByText("Generating…");
    expect(screen.getByRole("button")).toBeDisabled();
    // resolve to clean up the pending promise
    resolveFetch(new Response("err", { status: 500 }));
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

  it("calls fetchBinary with credentials: 'include' so the auth cookie ships", async () => {
    const fetchSpy = makeFetchOk();
    global.fetch = fetchSpy;
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));

    await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
    const init = fetchSpy.mock.calls[0][1] as RequestInit;
    expect(init.credentials).toBe("include");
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

  it("shows a session-expired message on 401", async () => {
    global.fetch = makeFetchFail(401, '{"detail":"Unauthorized"}');
    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/session has expired/i);
    expect(screen.getByRole("button", { name: /export pdf/i })).not.toBeDisabled();
  });

  it("shows a server-error message on 5xx", async () => {
    global.fetch = makeFetchFail(500);
    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/server error 500/i);
  });

  it("shows a connection-failure message when fetch itself rejects", async () => {
    // Real fetch throws TypeError on network failure (DNS, CORS, server down)
    global.fetch = vi.fn().mockRejectedValue(new TypeError("fetch failed"));
    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/can't reach the server/i);
  });

  it("error is announced via role='alert' (not just visually red)", async () => {
    global.fetch = makeFetchFail(500);
    render(<ExportButton scanId={SCAN_ID} />);
    fireEvent.click(screen.getByRole("button"));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
