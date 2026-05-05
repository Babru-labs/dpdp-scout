import { describe, it, expect } from "vitest";
import { ApiError } from "@/lib/api";
import { authErrorMessage } from "@/lib/auth-errors";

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
    expect(authErrorMessage(new ApiError(422, "validation"))).toMatch(
      /form fields/i,
    );
  });

  it("500 → server error message", () => {
    expect(authErrorMessage(new ApiError(500, "ISE"))).toMatch(
      /Server error \(500\)/i,
    );
  });

  it("network failure (TypeError from fetch) → can't reach the server", () => {
    const err = new TypeError("Failed to fetch");
    expect(authErrorMessage(err)).toMatch(/Can't reach the server/i);
  });

  it("unknown error → unexpected error fallback", () => {
    expect(authErrorMessage("oops")).toMatch(/Unexpected error/i);
  });
});
