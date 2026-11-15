# Application and user experience (Phase 6)

Phase 6 joins the Phase 1–5 features into one application. It reuses the existing APIs, services, LangGraph
workflows, RAG pipeline and models; the new backend pieces are notifications, the live event stream and the care
overview.

## Navigation

The sidebar groups pages by purpose: **Overview** (Dashboard, Care centre, AI assistant), **Health** (monitoring,
unusual changes, activity recognition, fall-like events), **Records** (reports, documents, ask your documents),
**AI and models** (agent workflows, model performance and evaluation), **Account** (settings, administration).
Pages a role cannot use are not listed. The bell (unread count, live-connection dot) is in the sidebar on wide
screens and in the top bar on phones.

## Pages

| Page | Who | What |
| --- | --- | --- |
| Dashboard | patient | **Today**: unread alerts, approvals waiting, recent reports, a question box for the assistant; latest measurements (update live); insights; profile, care team, account activity |
| Dashboard | caregiver, professional | Patients from the care centre with something flagged; profile, people you support, account activity |
| Care centre `/care` | caregiver, professional | One card per patient, most in need of attention first: fall-like events waiting, readings outside thresholds in the last 24 h, unusual days, no recent data, unread alerts, consent; quick links to readings, fall-like events, reports and the assistant for that patient. Updates live. Each view is audited per patient. |
| AI assistant `/assistant` | everyone | Free-text requests routed to the Phase 5 agents; live step progress; answers can be limited to chosen documents; conversation history |
| Notifications `/notifications` | everyone | All / unread, mark read or unread, mark all read, settings |
| Health monitoring | patient, care team | Live indicator; new readings refresh the trend, table and overview |
| Reports | everyone | Generate (7 types), approve recording, share (patient approves), download Markdown / JSON, **print or save as PDF** (print styles hide the app chrome) |
| Documents | everyone | "Ask about this" (Phase 4 Q&A) and "Assistant" (agent answer limited to that document) on every processed document and in the viewer |

## Document library integration

`options.document_ids` on `POST /api/v1/agents/run` makes the request a document question answered only from those
documents. The document agent passes them to the Phase 4 answer pipeline, which combines them with the user's
visibility filter, so a document the user may not open contributes nothing (tested).

## Responsive design and accessibility

- The shell collapses to a top bar with a drawer below 1024 px; headings, filters and tables adapt (tables scroll
  inside their panel). The Playwright suite checks eight main pages at 390 × 844 for horizontal overflow.
- Live regions announce connection state and workflow steps; the bell's accessible name includes the unread count
  and connection state; icons that carry meaning have text alternatives; focus styles are unchanged from Phase 1.
- Respects `prefers-reduced-motion` (Phase 1 styles). Print styles produce a plain light report.

## What is not included

- No e-mail, SMS or push delivery, and no external notification channel (agents refuse them too).
- No token-by-token streaming of AI text (see [realtime.md](realtime.md)).
- No offline mode or native mobile app.
