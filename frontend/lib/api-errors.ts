import { ApiError } from "@/lib/api";

/**
 * Translate a thrown error from any API call into customer-facing copy.
 *
 * The key distinction:
 *
 *   - `ApiError` (any status) — server responded; the request reached
 *     the backend. Status codes drive the message.
 *   - `TypeError` from fetch — network never connected (DNS, CORS,
 *     server down, no internet). Tell the user explicitly so they
 *     don't waste time second-guessing themselves.
 *
 * Use the variants below for the common shapes:
 *   - apiErrorMessage (generic core, takes an action verb)
 *   - authErrorMessage (login/signup forms — tuned auth copy)
 *   - mutationErrorMessage (delete/save/etc. action verbs)
 *   - queryErrorMessage (list/load — uses a noun, not a verb)
 *   - verifyConnectionErrorMessage (AWS AssumeRole-specific signal)
 */

type ActionOpts = { action: string };
type ResourceOpts = { resource: string };

/**
 * Generic core. `action` is interpolated as a verb phrase, e.g.
 * "delete connection", "save schedule", "generate the report". Caller
 * supplies it lowercase.
 */
export function apiErrorMessage(err: unknown, { action }: ActionOpts): string {
  if (err instanceof ApiError) {
    if (err.status === 400) {
      return `Invalid request. Couldn't ${action}.`;
    }
    if (err.status === 401) {
      return "Your session has expired. Sign in again and retry.";
    }
    if (err.status === 403) {
      return `You don't have permission to ${action}.`;
    }
    if (err.status === 404) {
      return `Couldn't ${action} — the target wasn't found. Refresh and try again.`;
    }
    if (err.status === 422) {
      return `Couldn't ${action} — please check the form fields and try again.`;
    }
    if (err.status >= 500) {
      return `Couldn't ${action} (server error ${err.status}). Try again in a moment.`;
    }
    return `Couldn't ${action} (${err.status}). Try again.`;
  }
  if (err instanceof TypeError && /fetch|network/i.test(err.message)) {
    return "Can't reach the server. Check your connection or contact support.";
  }
  return `Couldn't ${action}. Try again.`;
}

/**
 * Login / signup / forgot-password / reset-password forms. Auth-specific
 * 400/401 copy — credentials, not action verbs.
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
    return `Sign in failed (${err.status}). Please try again.`;
  }
  if (err instanceof TypeError && /fetch|network/i.test(err.message)) {
    return "Can't reach the server. Check your connection or contact support.";
  }
  return "Unexpected error. Please try again.";
}

/**
 * Mutations — same as apiErrorMessage but kept as a named export so
 * call sites read fluently:
 *   `mutationErrorMessage(err, { action: "delete connection" })`
 */
export function mutationErrorMessage(err: unknown, opts: ActionOpts): string {
  return apiErrorMessage(err, opts);
}

/**
 * List/detail queries. Noun-based copy ("Couldn't load connections")
 * because there's no user action to attribute the failure to.
 */
export function queryErrorMessage(err: unknown, { resource }: ResourceOpts): string {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      return "Your session has expired. Sign in again to continue.";
    }
    if (err.status === 403) {
      return `You don't have permission to view ${resource}.`;
    }
    if (err.status >= 500) {
      return `Couldn't load ${resource} (server error ${err.status}). Try again in a moment.`;
    }
    return `Couldn't load ${resource} (${err.status}).`;
  }
  if (err instanceof TypeError && /fetch|network/i.test(err.message)) {
    return `Can't reach the server. ${capitalize(resource)} couldn't be loaded.`;
  }
  return `Couldn't load ${resource}. Try refreshing the page.`;
}

/**
 * AWS-AssumeRole signal extraction. Verify-connection wraps STS errors
 * inside the ApiError body, so we substring-match well-known phrases
 * to give the user actionable, AWS-aware copy. Falls through to
 * apiErrorMessage on anything we don't recognize.
 *
 * Was previously inline in Step3Verify.tsx as `classifyError`.
 */
export function verifyConnectionErrorMessage(
  err: unknown,
  { externalId }: { externalId: string },
): string {
  const raw =
    err instanceof ApiError ? err.body :
    err instanceof Error ? err.message :
    "";
  if (raw.includes("does not match")) {
    return "Role ARN format is invalid. Should look like arn:aws:iam::123456789012:role/YourRoleName";
  }
  if (
    raw.includes("AccessDenied") ||
    raw.includes("not authorized") ||
    raw.includes("Role assumption failed")
  ) {
    return `We couldn't assume that role. Make sure the CloudFormation stack deployed successfully and the External ID matches: ${externalId}`;
  }
  if (
    raw.includes("NoSuchEntity") ||
    raw.includes("not found") ||
    raw.includes("does not exist")
  ) {
    return "We couldn't find that role. Did the CloudFormation deployment complete?";
  }
  // Unrecognized AWS/STS error — fall back to the generic helper so
  // network failures still get good copy ("Can't reach the server")
  // instead of leaking the raw STS message.
  return apiErrorMessage(err, { action: "verify the connection" });
}

function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
