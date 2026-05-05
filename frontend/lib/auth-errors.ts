import { ApiError } from "@/lib/api";

/**
 * Translate a thrown error from an auth flow into a customer-facing
 * message. The key distinction:
 *
 *   - `ApiError` (any status) — server responded; the auth attempt
 *     itself reached the backend. Status codes drive the message.
 *   - `TypeError` from fetch — network never connected (DNS, CORS,
 *     server down, no internet). We tell the user that explicitly so
 *     they don't waste 10 minutes second-guessing their password.
 *
 * Use from login / signup / forgot-password / reset-password forms.
 */
export function authErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 400 || err.status === 401) {
      return "Invalid email or password.";
    }
    if (err.status === 422) {
      return "Please check the form fields and try again.";
    }
    if (err.status >= 500) {
      return `Server error (${err.status}). Please try again in a moment.`;
    }
    return `Login failed (${err.status}). Please try again.`;
  }
  // fetch() throws TypeError for network-level failures (DNS, CORS,
  // server unreachable). We sniff the message to be defensive across
  // browser variations of the wording.
  if (err instanceof TypeError && /fetch|network/i.test(err.message)) {
    return "Can't reach the server. Check your connection or contact support.";
  }
  return "Unexpected error. Please try again.";
}
