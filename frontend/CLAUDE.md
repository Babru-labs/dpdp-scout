# CLAUDE.md — DPDP Scout Frontend

## Stack

- **Next.js 16** (App Router, TypeScript strict mode)
- **Tailwind CSS** + **shadcn/ui 4.x** (base-nova style, neutral, CSS variables)
- **React Query (TanStack)** for all server state — no useState for fetching
- **Lucide React** for icons
- **API client**: `lib/api.ts` — one typed function per backend endpoint

## Commands

```bash
npm run dev      # http://localhost:3000
npm run build
npm run lint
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
- `GET  /api/health`
- `POST /api/connections` + `GET /api/connections`
- `GET  /api/connections/{id}/verify`
- `GET  /api/connections/{id}/cloudformation` (YAML download)
- `POST /api/scans` + `GET /api/scans` + `GET /api/scans/{id}`

Scans are async: POST returns immediately, poll GET /api/scans/{id} every 5s
until status is "complete" or "failed".

## State Management

- React Query for all server state (queries + mutations)
- `useState` / `useReducer` for local UI state (modal open, wizard step, etc.)
- URL state (searchParams) for filters and selected scan
- No Zustand, no Redux

## Pages (build order)

1. `/scans/[id]` — scan detail (most demo value)
2. `/scans` — scan list
3. `/connections` — AWS connection wizard (most complex)

## What's Built

- Foundation: Next.js scaffold, shadcn/ui 4.4.x, React Query, Lucide
- `lib/api.ts`: typed API client for all 8 backend endpoints
- `lib/fixtures.ts`: hardcoded smoke test scan (score=77/B) — replace with API call in next step
- `app/scans/[id]/page.tsx`: full scan detail page (ScoreCard + GapsList + FindingsTable)
- `app/scans/page.tsx`: stub (scan list — step J)
- `components/layout/`: AppShell (sticky sidebar), Sidebar, PageHeader
- `components/scans/`: ScoreCard, GapsSection, GapsList, FindingsTable, ExportButton
- `components/shared/EmptyState`: reusable zero-data state with icon + CTA

## Not Yet Built

- `/scans` list page (step J)
- `/connections` page + ConnectWizard (step K)
- API wiring (replace fixtures with real React Query hooks)
