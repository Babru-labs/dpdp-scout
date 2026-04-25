# CLAUDE.md — DPDP Scout Frontend

## Stack

- **Next.js 16** (App Router, TypeScript strict mode)
- **Tailwind CSS** + **shadcn/ui 4.x** (base-nova style, neutral, CSS variables)
- **React Query (TanStack)** for all server state — no useState for fetching
- **Lucide React** for icons
- **API client**: `lib/api.ts` — one typed function per backend endpoint
- **Vitest + Testing Library** for smoke tests

## Commands

```bash
npm run dev        # http://localhost:3000
npm run build
npm run lint
npm run test       # vitest run (single pass)
npm run test:watch # vitest watch
```

## Design Constraints (non-negotiable)

- **Light mode only** — dark mode CSS block removed from globals.css
- **Border radius max 8px on cards** — `--radius: 0.5rem` in globals.css
- No purple gradients, no playful illustrations, no emojis in UI
- Mixed density: spacious hero sections, dense tables
- Authoritative tone — compliance tool for serious people

## API

Backend runs on `http://localhost:8000` (env: `NEXT_PUBLIC_API_URL`).
All endpoints are unauthenticated (single default org).

Key shapes — see `lib/api.ts` for full types:
- `GET    /api/health`
- `POST   /api/connections` + `GET /api/connections`
- `GET    /api/connections/{id}` — returns `ConnectionDetail` (includes `role_arn`, `created_at`, embedded `scans[]`)
- `DELETE /api/connections/{id}` — soft-delete, 204 No Content
- `POST   /api/connections/{id}/verify` — body: `{ role_arn }`
- `GET    /api/connections/{id}/cloudformation` (YAML download)
- `POST   /api/scans` + `GET /api/scans` + `GET /api/scans/{id}`
- `GET    /api/scans/{id}/pdf` — binary PDF download; handled directly with `fetch()` (not through `api` helper) because the response is `application/pdf`, not JSON

Scans are async: POST returns immediately, poll GET /api/scans/{id} every 5s
until status is "complete" or "failed". `ScanDetailView` handles polling via
React Query `refetchInterval`.

## State Management

- React Query for all server state (queries + mutations)
- `useState` / `useReducer` for local UI state (modal open, wizard step, etc.)
- No Zustand, no Redux

## What's Built — Dashboard is live

All pages are wired to the real API. Start both servers and the full flow works end-to-end.

### Pages
- `app/scans/page.tsx` — Scan list with useQuery + ScanTableSkeleton loading state
- `app/scans/[id]/page.tsx` — Thin server wrapper; delegates to ScanDetailView
- `app/connections/page.tsx` — Thin server wrapper; delegates to ConnectionsView
- `app/connections/[id]/page.tsx` — Thin server wrapper; delegates to ConnectionDetailView

### Components
- `components/layout/`: AppShell (sticky sidebar), Sidebar (with `aria-current`), PageHeader (`breadcrumb` accepts `React.ReactNode`)
- `components/scans/`: ScoreCard, GapsSection, GapsList, FindingsTable, ExportButton (fetches `/pdf` endpoint, creates blob URL, triggers `<a>` download; loading + error state), ScanTable + ScanTableSkeleton, ScanDetailView (client, useQuery + polling)
- `components/connections/`: ConnectionsView, ConnectionTable (rows clickable → `/connections/[id]`), ConnectionDetailView (detail page with info card + scan history), ConnectWizard (4-step modal; `ResumeData.startAtStep` controls which step opens first)
- `components/shared/EmptyState`: icon + title + description + optional CTA

### Accessibility
- `aria-current="page"` on active sidebar link
- `aria-label` + `aria-expanded` on icon-only buttons (overflow menu, copy)
- `h1` in PageHeader → `h2` in wizard steps → `h3` in EmptyState
- Global focus ring via `outline-ring/50` in globals.css

### Tests (`__tests__/`, 44 tests)
- `api.test.ts` — all API client functions (8 tests)
- `export-button.test.tsx` — ExportButton: render, loading state, success download, error display, filename from header (6 tests)
- `scans-list.test.tsx` — ScansPage renders, rows, empty state
- `scan-detail.test.tsx` — ScanDetailView: complete, running states, all 3 sections
- `connections.test.tsx` — ConnectionsView renders, rows, empty state
- `connect-wizard.test.tsx` — step transitions, validation, confirm dialog, resume flow
- `connection-detail.test.tsx` — ConnectionDetailView: info card, scan history, empty state, row navigation, delete (confirmed/cancelled), re-verify wizard open, error state (10 tests)

## End-to-end demo flow

```bash
# 1. Backend (from backend/ directory)
uvicorn app.api.main:app --reload --port 8000

# 2. Frontend
npm run dev

# 3. Full flow
# /connections → Add connection → Deploy CFN → Verify role → Run scan → /scans/[id]
```
