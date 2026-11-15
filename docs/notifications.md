# Notifications (Phase 6)

In-app notifications tell people when something may need their attention. They are delivered **in the app only**
(the notification centre, the bell, the dashboard) and pushed live over the [event stream](realtime.md). Nothing is
sent by e-mail, SMS or push, and notifications are not an emergency service.

## Triggers

| Kind | Raised when | Recipients | Severity |
| --- | --- | --- | --- |
| `threshold` | Readings measured in the last 24 hours fall outside the patient's highlight thresholds (manual entry, device batch, CSV import, simulated data). One notification per metric, direction and local day; later readings update its count and mark it unread again. Historical imports raise nothing. | patient + active care team | attention |
| `fall_like_event` | A fall-like event is recorded for review | patient + active care team | urgent |
| `unusual_change` | An unusual-change analysis flags days | patient + active care team | attention |
| `approval_requested` | An agent action waits for someone other than the requester | the bound approver | attention |
| `approval_decided` | A request was approved, rejected (by someone else) or expired | the requester | info |
| `report_shared` | A report was shared with you after the patient approved | the recipient | info |
| `document_processed` | Your upload finished processing or failed | the uploader | info / attention |

Wording rules: a fall-like event is never called a fall ("It is not a confirmed fall: a person needs to review
it"); threshold alerts say "This is a highlight, not a diagnosis"; unusual-change alerts say "Unusual is not the
same as unhealthy"; simulated data is labelled. Notifications carry counts, dates and thresholds, not raw series.

## Access

- A notification about a patient is created only for users who can read that patient's data
  (`access_control.can_access_patient`), and is **re-checked whenever notifications are listed or counted**: after
  a patient revokes access, the former member no longer sees them.
- Administrators never receive patient notifications.
- Triggers run inside the owning service's transaction, so a failed write raises nothing; live events are published
  only after the commit.

## Preferences

`GET/PUT /api/v1/notifications/preferences`: switch individual kinds off and turn live updates off. Defaults: all
on. Turning off `fall_like_event` notifications does not change the review workflow: events still wait on the
Fall-like events page.

## Retention and erasure

Read notifications older than 90 days are deleted at startup. Account erasure deletes the user's notifications and
every notification about them as a patient, plus their preferences.

## API

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/notifications?unread_only=&patient_id=&page=` | Your notifications (visible ones only), with `unread` count |
| GET | `/notifications/unread-count` | |
| POST | `/notifications/{id}/read`, `/notifications/{id}/unread`, `/notifications/read-all` | |
| GET / PUT | `/notifications/preferences` | `{disabled_kinds, live_updates}` |
