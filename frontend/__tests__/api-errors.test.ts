import { describe, it, expect } from "vitest";
import { ApiError } from "@/lib/api";
import {
  apiErrorMessage,
  authErrorMessage,
  mutationErrorMessage,
  queryErrorMessage,
  verifyConnectionErrorMessage,
} from "@/lib/api-errors";

// ---------------------------------------------------------------------------
// authErrorMessage — login/signup/reset surface (kept from PR #14)
// ---------------------------------------------------------------------------
describe("authErrorMessage", () => {
  it("401 → invalid credentials", () => {
    expect(authErrorMessage(new ApiError(401, "Unauthorized"))).toBe(
      "Invalid email or password.",
    );
  });

  it("400 → invalid credentials (fastapi-users LOGIN_BAD_CREDENTIALS)", () => {
    expect(authErrorMessage(new ApiError(400, "LOGIN_BAD_CREDENTIALS"))).toBe(
      "Invalid email or password.",
    );
  });

  it("422 → form fields message", () => {
    expect(authErrorMessage(new ApiError(422, "validation"))).toMatch(/form fields/i);
  });

  it("500 → server error message", () => {
    expect(authErrorMessage(new ApiError(500, "ISE"))).toMatch(/Server error \(500\)/i);
  });

  it("network failure (TypeError from fetch) → can't reach the server", () => {
    const err = new TypeError("Failed to fetch");
    expect(authErrorMessage(err)).toMatch(/Can't reach the server/i);
  });

  it("unknown error → unexpected error fallback", () => {
    expect(authErrorMessage("oops")).toMatch(/Unexpected error/i);
  });
});


// ---------------------------------------------------------------------------
// apiErrorMessage — generic core, takes an action verb
// ---------------------------------------------------------------------------
describe("apiErrorMessage", () => {
  it("400 interpolates the action", () => {
    expect(apiErrorMessage(new ApiError(400, "bad"), { action: "delete connection" }))
      .toMatch(/delete connection/);
  });

  it("401 → session-expired (action-agnostic)", () => {
    expect(apiErrorMessage(new ApiError(401, ""), { action: "save schedule" }))
      .toMatch(/session has expired/i);
  });

  it("403 → permission denied with action verb", () => {
    expect(apiErrorMessage(new ApiError(403, ""), { action: "change role" }))
      .toMatch(/don't have permission to change role/i);
  });

  it("404 → target not found with action verb", () => {
    const msg = apiErrorMessage(new ApiError(404, ""), { action: "delete invite" });
    expect(msg).toContain("delete invite");
    expect(msg).toContain("wasn't found");
  });

  it("422 → form-field message with action verb", () => {
    expect(apiErrorMessage(new ApiError(422, ""), { action: "create channel" }))
      .toMatch(/Couldn't create channel.*form fields/i);
  });

  it("5xx → server-error message with action + status", () => {
    expect(apiErrorMessage(new ApiError(503, "down"), { action: "start scan" }))
      .toMatch(/Couldn't start scan \(server error 503\)/);
  });

  it("network failure → 'can't reach the server' (no action interpolation)", () => {
    const err = new TypeError("network request failed");
    expect(apiErrorMessage(err, { action: "anything" }))
      .toMatch(/Can't reach the server/i);
  });

  it("unknown error → generic fallback with action verb", () => {
    expect(apiErrorMessage("oops", { action: "remove member" }))
      .toMatch(/Couldn't remove member/);
  });
});


// ---------------------------------------------------------------------------
// mutationErrorMessage — alias of apiErrorMessage (read-fluency wrapper)
// ---------------------------------------------------------------------------
describe("mutationErrorMessage", () => {
  it("returns the same copy as apiErrorMessage for the same input", () => {
    const err = new ApiError(403, "");
    expect(
      mutationErrorMessage(err, { action: "delete connection" }),
    ).toBe(
      apiErrorMessage(err, { action: "delete connection" }),
    );
  });
});


// ---------------------------------------------------------------------------
// queryErrorMessage — noun-based copy for list/load failures
// ---------------------------------------------------------------------------
describe("queryErrorMessage", () => {
  it("401 → session-expired", () => {
    expect(queryErrorMessage(new ApiError(401, ""), { resource: "connections" }))
      .toMatch(/session has expired/i);
  });

  it("403 → permission denied with noun", () => {
    expect(queryErrorMessage(new ApiError(403, ""), { resource: "the audit log" }))
      .toMatch(/permission to view the audit log/i);
  });

  it("5xx → load failure with noun + status", () => {
    expect(queryErrorMessage(new ApiError(500, ""), { resource: "notification channels" }))
      .toMatch(/Couldn't load notification channels.*server error 500/);
  });

  it("network failure → noun is capitalized in the second sentence", () => {
    const err = new TypeError("Failed to fetch");
    const msg = queryErrorMessage(err, { resource: "connections" });
    expect(msg).toMatch(/Can't reach the server/);
    expect(msg).toMatch(/Connections couldn't be loaded/);
  });

  it("non-special status → load failure with status", () => {
    expect(queryErrorMessage(new ApiError(418, ""), { resource: "scans" }))
      .toMatch(/Couldn't load scans \(418\)/);
  });

  it("unknown error → generic refresh-the-page fallback", () => {
    expect(queryErrorMessage("oops", { resource: "scans" }))
      .toMatch(/Couldn't load scans.*refreshing/);
  });
});


// ---------------------------------------------------------------------------
// verifyConnectionErrorMessage — AssumeRole-aware copy lifted from
// the (now-deleted) inline classifyError in Step3Verify.tsx
// ---------------------------------------------------------------------------
describe("verifyConnectionErrorMessage", () => {
  const externalId = "ext-id-123";

  it("'does not match' → ARN format guidance", () => {
    expect(verifyConnectionErrorMessage(
      new ApiError(400, "regex does not match"),
      { externalId },
    )).toMatch(/Role ARN format is invalid/);
  });

  it("AccessDenied → AssumeRole hint with externalId", () => {
    const err = new ApiError(400, "AccessDenied: ...");
    const msg = verifyConnectionErrorMessage(err, { externalId });
    expect(msg).toMatch(/couldn't assume that role/i);
    expect(msg).toContain(externalId);
  });

  it("NoSuchEntity → role-not-found hint", () => {
    expect(verifyConnectionErrorMessage(
      new ApiError(400, "NoSuchEntity: not found"),
      { externalId },
    )).toMatch(/couldn't find that role/i);
  });

  it("network failure → falls through to apiErrorMessage's network copy", () => {
    expect(verifyConnectionErrorMessage(
      new TypeError("Failed to fetch"),
      { externalId },
    )).toMatch(/Can't reach the server/i);
  });

  it("unknown ApiError body → generic verify fallback (action-attributed)", () => {
    expect(verifyConnectionErrorMessage(
      new ApiError(500, "totally novel error"),
      { externalId },
    )).toMatch(/verify the connection/);
  });
});
