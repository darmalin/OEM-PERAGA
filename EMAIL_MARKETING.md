# Email Marketing on staging

The Admin sidebar places Email Marketing between Marketing and Gate.

| Menu | Workflow |
|---|---|
| Email Templates | Build reusable emails with formatted headings and paragraphs, buttons, image URLs and dividers. Preview the layout while editing. External images render in the recipient's email client. |
| Email Marketing Leads | Store contacts, record consent, assign contacts to one or more groups, and see workspace and group totals. |
| Campaigns | Create a draft from a template and one contact group. Confirm the send. See status and the percentage accepted by SMTP. |
| Reporting | Choose a campaign and review pending, sent, failed and cancelled counts plus the delivery status of each recipient. |
| Setup | Manage workspaces and members. Create, assign and test a campaign SMTP account. |

Start in Setup. Create a workspace if needed, add an SMTP account, send a test to
its sender address and assign it to the workspace. Create a template and a contact
group, add consented leads, then create and queue a campaign.

Workspace grants use the EMS global role scope. Membership limits workspace data
access for non-Super Admins. Assign both `email_marketing.access` and
`email_marketing.workspace.read` for read access, plus
`email_marketing.workspace.manage` for changes and sends. SMTP credentials and
test actions require global `email_account.manage`. Campaign-only accounts cannot
become the transactional default, and authenticated campaign SMTP requires TLS.
Setup can also assign a suitable existing shared SMTP account.

## Change log
### 2026-12-02 · Block list management

- Added individual email blocks, Excel and CSV imports, and unblock actions in Reporting. Manual blocks apply to addresses even before they become contacts. Campaign queueing and delivery both check the workspace block list.
### 2026-12-02 · Lead import and export

- Added CSV and XLSX contact import, an optional target group, and a row validation summary. Existing contacts keep their consent and delivery status.
- Added CSV export for all contacts in a workspace or one selected group.

### 2026-12-02 · Template and reporting updates

- Added a visual editor, HTML source editing, linked images and text links. Image previews use public HTTPS URLs.
- Added editable HTML import of selectable PDF text, up to 10 MB and 25 pages. Import PDF is beside + Image and works from any selected block. The import retains supported text colors, sizes, bold, italic and hyperlinks. PDF graphics and exact layout require manual work in the editor.
- Added recipient personalization in body text and subject with `{NAME}` and `{email}`. A campaign picks one saved subject variant at queue time.
- Added period totals, CSV export, and the workspace's remaining daily quota. Quota resets at midnight UTC and counts queued recipients. The staging quota is 500 per workspace per day.
- Added a blocked-address table and suppression for permanent recipient rejection or hard bounce. Temporary delivery and SMTP configuration failures are reported separately.

### 2026-11-26 · Opens, clicks and bounces (migration 0044)

- Reporting shows **Opened**, **Clicked** and **Bounced** per campaign and per recipient.
- Opened comes from a 1x1 image in the email and is an estimate: Apple Mail loads images by
  itself (counted as opened), and readers who block images are not counted. A click also counts
  as an open.
- Clicked: links in the email go through `/api/v1/public/email-marketing/t/{token}/click/{n}`,
  which records the click and redirects to the campaign's own link number `n` only. The
  unsubscribe link is never tracked.
- Bounced: every 10 minutes the worker reads unread mail from `mailer-daemon`/`postmaster` in
  each campaign SMTP account's INBOX over IMAP (port 993, same host and login as the SMTP, as
  cPanel sets it up). A report that matches a campaign email is marked read; other mail is left
  alone. Hard (5.x.x) or soft (4.x.x); a hard bounce stops later campaigns to that address.
  Settings: `EMS_MARKETING_BOUNCE_CHECK`, `EMS_MARKETING_BOUNCE_IMAP_PORT`.
- No spam status: cPanel gets no complaint reports from Gmail, Yahoo or Outlook. That needs a
  sending provider with feedback (Amazon SES, Brevo, Mailgun).

### 2026-11-26 · Visitor EDM template

- Saved `VISITOR_EDM 1 (final)` in the staging workspace `test`. The template
  uses PDF artwork for visual fidelity and retains the six original links and
  April 2025 event dates. The footer uses the EMS recipient unsubscribe URL.
- Hosted the artwork in `frontend/apps/web/public/email-marketing/visitor-edm/`.
  The preview and sent email assemble the same artwork rows.

### 2026-11-26 · Migration 0042

- Replaced the initial Overview and Marketing Settings sidebar entries with the
  five menus above. Moved workspace management under Setup.
- Added the template editor, contact records and groups, campaign drafts, and
  recipient-level delivery reports.
- Added encrypted SMTP account management and workspace assignment. Integrated
  campaign sending with the existing EMS email queue, outbox and Celery worker.
- Added recipient snapshots, consent checks, unsubscribe links, and live send
  progress based on delivery job status.

### 2026-11-26 · Migration 0041

- Added the Email Marketing sidebar section between Marketing and Gate.
- Added workspace storage, optional country and exhibition links, membership,
  access permissions, and audit history for workspace changes.

## Staging verification

- Applied migrations through `0042` and verified staging API readiness.
- Passed 47 backend tests and 7 frontend navigation tests.
- Verified the five menus in a browser and ran a campaign through Celery to
  100% sent using an isolated test transport. Live provider delivery remains
  unverified and can be checked with **Send test** in Setup.

## Delivery and scope

Migrations `0041` and `0042` add workspace and campaign data. Drafts copy the
template content. Queueing snapshots subscribed group members and inserts email
jobs and outbox events in the same transaction. Celery sends at up to 30
campaign messages per minute per worker and checks consent again before sending.
The staging limit is 500 subscribed recipients per workspace per UTC day. Emails include a
workspace unsubscribe link. An SMTP success counts as Sent. The report
measures SMTP acceptance and queue outcomes.

A worker can retry on temporary SMTP errors. Delivery inherits the existing
at-least-once SMTP transport. A crash after SMTP accepts a message and before
EMS records the result can cause a duplicate attempt.

This staging release covers manual lead and group entry, immediate campaign
sending and delivery reporting. Bulk import, dynamic segments, scheduled and
recurring sends, expanded provider feedback, and Indonesian localization are pending.
