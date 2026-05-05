// Client-side Sentry init. Guarded by NEXT_PUBLIC_SENTRY_DSN so dev
// builds (where the env var is unset) become a true no-op — Sentry's
// SDK skips network setup when init() isn't called.
//
// Server-side errors are caught by the backend Python SDK (see
// backend/app/observability.py); we only need client-side here.
import * as Sentry from "@sentry/nextjs";

const dsn = process.env.NEXT_PUBLIC_SENTRY_DSN;

if (dsn) {
  Sentry.init({
    dsn,
    environment: process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT ?? "dev",
    release: process.env.NEXT_PUBLIC_SENTRY_RELEASE,
    // Performance — same 10% default as the backend; dial down if
    // free-tier caps bite.
    tracesSampleRate: 0.1,
    // No session replay — adds significant bundle size and we don't
    // need it yet.
    replaysSessionSampleRate: 0,
    replaysOnErrorSampleRate: 0,
  });
}
