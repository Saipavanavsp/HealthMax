# Next.js Instant Navigation validation fix (`/dashboard`)

Date: 2026-11-19. Next.js 16.4.6 (Turbopack), React 19.3, `cacheComponents: true`, `partialPrefetching: true`.

## Original warning

In the development server's devtools overlay, on `/dashboard` (`frontend/app/(app)/dashboard/page.tsx`), for both
a full page load and a client navigation:

> Next.js could not validate that a segment in your UI has instant navigation.
> This segment was dropped from rendering. Issues that would prevent instant navigation will go undetected.

The overlay suggested two fixes: "Render the dropped segment" or "Set `export const instant = false`". The second
one is not allowed for this task.

Reproduced before any change with a Playwright probe and a synthetic account. The probe reads the overlay's shadow DOM
and found the warning on both the page load and the navigation from `/monitoring` to `/dashboard`.

## Root cause

`AppShell` (`frontend/components/app-shell.tsx`), the client component used by the `(app)` route-group layout, gated
on the client-side session:

```tsx
if (status !== "authenticated" || !user) {
  return <div role="status">Checking your session…</div>;   // {children} not rendered
}
```

The session is restored in the browser from the HttpOnly refresh cookie. On the server `status` is always
`"loading"`, so the server render, including Next's instant-validation render, never contained the page segment.

How Next.js 16.4.6 detects this:

- `OuterLayoutRouter` (`next/dist/esm/client/components/layout-router.js`) wraps each segment in
  `RenderValidationBoundaryAtThisLevel`, inside the segment's template.
- The boundary records its id in `boundaryState.renderedIds` when it renders on the server
  (`next/dist/esm/server/app-render/instant-validation/boundary-impl.js`).
- `dynamic-rendering-validation.ts` raises `createUnrenderedSegmentError` for every required id that was never
  rendered.

The layout never rendered `{children}`, so the boundary never ran and the segment counted as dropped. Nothing in the
page itself was wrong: no uncached data, no missing Suspense, no redirect.

## Approaches rejected

| Approach | Why not |
| --- | --- |
| `export const instant = false` | Forbidden; it skips validation instead of fixing it. |
| Always render `{children}` in the shell | Pages would mount and call the API before a session exists (one 401 per query, and the page would be visible before authentication). |
| `<Activity mode="hidden">{children}</Activity>` | Tried; the warning remained. React's server renderer outputs nothing for hidden Activity (`react-dom-server` `REACT_ACTIVITY_TYPE`: children are rendered only when `mode !== "hidden"`), so the boundary still never rendered. Reverted. |
| An auth gate in `template.tsx` | The validation boundary sits inside the template, so a gate there drops the segment the same way. |
| Client component dashboard, server-side auth | Outside the allowed scope and a larger architectural change. |

## Fix

The only file changed is `frontend/components/app-shell.tsx`.

1. React import: added `Suspense` and `use`.
2. New helper above `AppShell`:

   ```tsx
   const neverSettles = new Promise<never>(() => {});

   function ServerRenderOnly({ children }: { children: React.ReactNode }) {
     if (typeof window !== "undefined") use(neverSettles);
     return children;
   }
   ```

3. The not-authenticated branch keeps the placeholder and the redirect to `/login`, and also renders the segment:

   ```tsx
   <>
     <div className="flex min-h-dvh items-center justify-center text-sm text-muted" role="status">
       Checking your session…
     </div>
     <div hidden>
       <Suspense fallback={null}>
         <ServerRenderOnly>{children}</ServerRenderOnly>
       </Suspense>
     </div>
   </>
   ```

How it behaves:

- **Server (SSR, prerender and instant validation):** the segment renders, so its validation boundary is recorded.
  There is no session on the server, and all page data comes from authenticated client API calls (TanStack Query in
  effects), so the only output is the page's loading skeleton inside a `hidden` element.
- **Browser, hydration:** `ServerRenderOnly` suspends on a promise that never settles. React keeps the dehydrated server
  HTML (hidden) and does not mount the subtree, so the page runs no effects, opens no streams and makes no requests.
- **Browser, after authentication:** `AppShell` renders the normal shell with `<main>{children}</main>`. The
  suspended subtree is discarded and the page mounts normally.
- **Browser, signed out:** the shell keeps redirecting to `/login`, as before. The suspended subtree shows its `null`
  fallback.

Authentication, role filtering of the navigation, the page-level role checks and the backend authorization are
unchanged.

## Before and after

| Check | Before | After |
| --- | --- | --- |
| `/dashboard` page load: "could not validate… dropped from rendering" | present | absent |
| Client navigation `/monitoring` → `/dashboard` | present | absent |
| Anonymous `/dashboard` API calls | `POST /auth/refresh` | `POST /auth/refresh` (unchanged) |
| Anonymous server HTML | placeholder only | placeholder, plus hidden skeleton text "Loading your dashboard…" (no user data) |

## Test results (all against the local stack with synthetic accounts)

| Test | Result |
| --- | --- |
| `tsc --noEmit` | pass |
| `eslint .` | pass (no findings) |
| `vitest run` | 10 files, 64/64 pass |
| `next build` (production) | pass; 30 pages, `/dashboard` static (○) |
| Playwright E2E vs the production build (`next start`, port 3002) | **18/18 pass** (auth flow, monitoring, documents, ML, agents, notifications/live updates, professional dashboard and access revocation, anatomy, no-WebGL) |
| Playwright E2E vs `next dev` (port 3001) | 10 pass, 1 fail, 7 not run. The failure is `anatomy.spec.ts:109`, which rejects any console output and caught the dev-only log "Route /body is rendering with server caches disabled". Next prints that log only under `next dev` for requests with `cache-control: no-cache` (`isBypassingCachesInDev` in `app-render.js`), so it is unrelated to this change. The same test passes against the production build. |
| Instant-navigation probe, every top-level page × patient, caregiver, healthcare professional, admin | no warning on any page; no other instant-validation issue; no hydration or page errors |
| Nested and dynamic routes (`/agents/approvals`, `/agents/performance`, `/agents/runs/[id]`, `/assistant/history`, `/documents/search`, `/documents/[id]/view`, `/models/evaluation`, `/body/[part]`) × patient and professional | no warning; no errors |
| `/dashboard` client navigation, refresh, back/forward (all four roles) | correct URL and dashboard heading each time; no warning |
| Role restrictions | non-admins still get the admin page's access error; admin sees "Administration" |
| Unauthenticated `/dashboard`, `/admin`, `/monitoring` | redirect to `/login`; only `POST /auth/refresh` called; no dashboard content shown |

The test accounts were registered through the public API in the local development database. One synthetic
administrator was created with `python -m app.cli create-admin`, because admins cannot self-register. The password was
generated locally and never printed, and the scratch file holding it was deleted.

## Limitations

- During server rendering, each `(app)` page now renders its loading state into a hidden element. This adds a few
  hundred bytes of skeleton markup to the HTML. It contains no user data, because none exists on the server.
- The fix relies on React keeping a suspended subtree dehydrated during hydration, and on the `typeof window` check
  differing between server and browser. That is standard React 19 behaviour; suspending is not a hydration mismatch.
- Validation was observed in the development overlay; Next.js only runs instant validation in development. The
  production build and the E2E suite confirm that nothing regressed.
- `next start` warns that it "does not work with `output: standalone`". It still served the build for the E2E run;
  the Docker image uses `node .next/standalone/server.js` as before and was not rebuilt or redeployed.
- The development-only console log above will still fail `anatomy.spec.ts:109` if the E2E suite runs against
  `next dev`. The suite targets a production stack (port 3000) by default.

## Files inspected

`frontend/app/(app)/dashboard/page.tsx`, `frontend/app/(app)/layout.tsx`, `frontend/app/layout.tsx`,
`frontend/next.config.ts`, `frontend/components/app-shell.tsx`, `frontend/components/dashboard/dashboard-view.tsx`,
`frontend/components/providers/auth-provider.tsx`, `frontend/components/patient-scope.tsx`, `frontend/lib/api-client.ts`,
`frontend/lib/event-stream.ts`, the role-guarded views (settings, documents, admin, assistant, reports, knowledge,
search, fall detection), `node_modules/next/dist/docs/01-app/02-guides/instant-navigation.md`, and the Next.js runtime
sources listed under Root cause.

## Files modified

- `frontend/components/app-shell.tsx`: the fix.
- `docs/nextjs-instant-navigation-fix.md`: this report.

Nothing was committed, pushed or deployed.
