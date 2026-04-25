import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import { api, API_BASE } from "@/lib/api";

function mockFetch(body: unknown, status = 200) {
  return vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    })
  );
}

afterEach(() => vi.restoreAllMocks());

describe("api.connections", () => {
  it("create POSTs to /api/connections with name and region", async () => {
    const spy = mockFetch({ connection_id: "x", name: "Test", external_id: "y", region: "ap-south-1", cloudformation_url: "/cfn", launch_stack_url: null });
    await api.connections.create({ name: "Test", region: "ap-south-1" });
    expect(spy).toHaveBeenCalledWith(
      `${API_BASE}/api/connections`,
      expect.objectContaining({ method: "POST" })
    );
  });

  it("list GETs /api/connections", async () => {
    const spy = mockFetch([]);
    await api.connections.list();
    expect(spy).toHaveBeenCalledWith(`${API_BASE}/api/connections`, expect.any(Object));
  });

  it("verify POSTs to /api/connections/{id}/verify with role_arn", async () => {
    const spy = mockFetch({ verified: true, account_id: "1", assumed_role_arn: "arn:aws:sts::1:assumed-role/r/s" });
    await api.connections.verify("conn-id", { role_arn: "arn:aws:iam::123:role/Test" });
    expect(spy).toHaveBeenCalledWith(
      `${API_BASE}/api/connections/conn-id/verify`,
      expect.objectContaining({ method: "POST" })
    );
  });

  it("get GETs /api/connections/{id}", async () => {
    const spy = mockFetch({ connection_id: "x", name: "Test", external_id: "y", region: "ap-south-1", role_arn: null, status: "pending", verified_at: null, last_scanned_at: null, created_at: null, launch_stack_url: null, scans: [] });
    await api.connections.get("conn-id");
    expect(spy).toHaveBeenCalledWith(`${API_BASE}/api/connections/conn-id`, expect.any(Object));
  });

  it("delete DELETEs /api/connections/{id} and returns undefined", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 204 }));
    const result = await api.connections.delete("conn-id");
    expect(result).toBeUndefined();
  });

  it("cloudformationUrl returns the correct URL", () => {
    expect(api.connections.cloudformationUrl("abc")).toBe(`${API_BASE}/api/connections/abc/cloudformation`);
  });
});

describe("api.scans", () => {
  it("start POSTs to /api/scans with connection_id", async () => {
    const spy = mockFetch({ scan_id: "s", status: "running", message: "ok" });
    await api.scans.start({ connection_id: "conn-id" });
    expect(spy).toHaveBeenCalledWith(
      `${API_BASE}/api/scans`,
      expect.objectContaining({ method: "POST" })
    );
  });

  it("get GETs /api/scans/{id}", async () => {
    const spy = mockFetch({ scan_id: "s", status: "running" });
    await api.scans.get("scan-id");
    expect(spy).toHaveBeenCalledWith(`${API_BASE}/api/scans/scan-id`, expect.any(Object));
  });

  it("list GETs /api/scans", async () => {
    const spy = mockFetch([]);
    await api.scans.list();
    expect(spy).toHaveBeenCalledWith(`${API_BASE}/api/scans`, expect.any(Object));
  });

  it("throws on non-ok response", async () => {
    mockFetch({ detail: "Not found" }, 404);
    await expect(api.scans.get("bad-id")).rejects.toThrow("404");
  });
});
