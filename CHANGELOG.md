# Changelog

Releases are git tags. Production runs a tag; staging runs `main`. Deploy steps: `deployments/PRODUCTION.md`.
Add an entry here in the same commit as the change, so a tag never ships something nobody wrote down.

## Unreleased

Package quotations, VAT-included prices, and the form's rate table (2026-12-13).

- **Packages**: a show can be sold by whole booth rather than per sqm, as INA2027 BAZAR (2x2 and
  4x2 shell scheme) and INA2027 BYB (a 2x3 booth, raw or shell) do. Quotation Settings holds the
  packages (code, name, stand, size, currency, price); a quotation picks one and a quantity, and
  a percent discount is then a share of the package cost. Migration 0052.
- **VAT included**: the settings name the currencies whose price already includes VAT, as the USD
  forms print "Booth price includes VAT". The quotation and its PDF say so instead of guessing.
  VAT is not added on such a currency by default, and a quotation asking for it is refused.
  Untaxed foreign currency quotations made before keep the line on the contract form.
- A package quotation takes the price typed for the company, keeps its booth, has no
  complimentary space, and prints its size as one booth times the quantity.
- **Application and Contract Form**: the booth section prints the whole rate table and the packages
  of the currency with the one this quotation used in bold, plus the Early Bird line, the Remarks,
  and the rate notes (the double deck's extra 50%).
- The quotation PDF prints a package cost and its discounts the same way.

Quotation PPh (2026-12-09).

- **PPh**: an IDR quotation takes PPh off the total, as the sales sheet does: the exhibitor
  withholds 10% of the cost (rent of the space), so total after tax = cost + VAT - PPh. The terms
  share that total. On for IDR and off for USD by default; each quotation can turn it off, and
  the rate is in Quotation Settings. The PDF prints a PPh row; a rounded price adjusts it too.
- The contract takes the quotation's PPh, and its total is after PPh. Quotations and contracts
  made before have no PPh. Migration 0051.

Application and Contract Form (2026-12-07).

- **Portal**: the exhibitor's Contract page is the Application and Contract Form. It is filled in
  from the lead, and the exhibitor checks the company details: address, city, post code, country,
  contact person (Mr./Ms., name, job title, phone), secondary email, website, intended exhibits,
  and tax ID. The company details are saved on the lead. The booth, prices, and terms come from
  the accepted quotation and are read-only.
- **Form PDF**: the form filled in, with the conditions of contract, for the exhibitor to print,
  sign, stamp, and upload as the signed copy. Staff download the same PDF from the Contract tab.
- The contract's contact person is filled in from the lead at Convert. "Email Notification OEM" is
  now **Secondary Email**. Migration 0050.

PICs, stand types, and sales signatures (2026-12-07).

- **PICs**: an exhibitor lead can have several PICs (Mr./Ms., name, phone, email, job title) on
  its new PICs tab. The main PIC is the lead's own contact, used by the portal, quotations, and
  emails; **Make Main** swaps another one in. Copy Leads carries the PICs.
- **PIC Exhibitor** (new menu, Exhibitor User): every PIC of the edition, searchable.
- **Stand types** by open sides: raw space and shell scheme, one / two / three side open, and
  island, each with its own rate per currency. Existing raw and shell rates are copied to the four
  types of their kind. A percent discount is a share of the raw space rate with the same sides.
- **Settings**: what raw space and shell scheme include (defaults from the Application and Contract
  Form), the smallest raw space and shell scheme (18 and 9 sqm for new settings, 0 = any size),
  and **terms from a date on** (e.g. 80/20 after 1 November, 100% after 1 February). A new
  quotation's terms follow its date.
- **My Signature**: each sales person saves their own name, title, and signature, and must before
  making a quotation; the PDF is signed by whoever made it. Migration 0049.

Quotation options (2026-12-06).

- **Discounts**: up to two, each a percentage of the raw space cost or a fixed amount. The first is
  named from a list (Discount, Early Bird Discount, Special Discount), the second takes any name.
- **VAT** can be typed in instead of computed.
- **Rounded Price**: the total after tax to show; the VAT and the cost follow, the change printed
  as Rounding. An accepted quotation's contract keeps that VAT and total.
- **Terms** can be fixed amounts: they are taken first and the percentage terms share the rest.
  The PDF prints each term's share of the total.
- **Quotation Name**, printed in the Subject line, and a **Sales Note** that is never printed.
- The PDF is named with the company first: `PT Maju Jaya - Quotation 112-PNJS-IIT-VII-2026.pdf`.
- **Order Forms** moves to the Exhibitor User menu group. Migration 0048.

Exhibitor details (2026-12-05).

- The exhibitor lead form has the fields of the old Add Exhibitor form: **Exhibitor Code** (unique
  per edition), **Address**, **City**, **Post Code**, **Country**, **Fax**, **Website**,
  **Job Title**, **Email Notification OEM**, and **Intended Exhibits**; Notes is now **Remarks**.
  Copy Leads carries them all except the code. Convert fills the contract's company address from
  the lead. Migration 0045.

Sidebar (2026-11-27).

- **Closed Leads** and **Copy Leads** move from Exhibitors to their own menu group, **Exhibitor User**.
- The sidebar is a tree: each group is a row with an icon and a chevron, its pages indented under a
  guide line without icons. The current page no longer carries a red stripe.

Module switch (2026-11-27).

- `EMS_DISABLED_MODULES` (comma-separated: `exhibitors`, `email_marketing`) switches a module off
  on one server: its permissions are held by nobody there, so its menus, the Overview exhibitor
  panel, and its API (403) disappear while the code and data stay. An unknown name stops the API
  at start. Production uses `exhibitors` to ship Email Marketing before the exhibitor features.

Email marketing opens, clicks and bounces (2026-11-26).

- Campaign Reporting shows **Opened** (estimate, from an image), **Clicked** (exact, through a
  redirect to the campaign's own links), and **Bounced** (hard or soft, read every 10 minutes
  from the campaign SMTP mailbox over IMAP, as cPanel provides). A hard bounce stops later
  campaigns to that address. No spam status with cPanel. Migration 0044; new settings
  `EMS_MARKETING_BOUNCE_CHECK` and `EMS_MARKETING_BOUNCE_IMAP_PORT` (defaults fine). Details in
  `EMAIL_MARKETING.md`.

Closed leads and returning exhibitors (2026-11-26).

- **Won stage**: an exhibitor can be marked **Won** once it took part (final, like Lost; both can
  be reopened). A Won lead keeps its booth, contract, payments, orders, and portal access.
  Migration 0043 widens the stage checks on `exhibitor_leads`.
- **Closed Leads** (new menu): Won and Lost leads. Exhibitor Leads, its list and board, shows the
  open stages: Lead, Opportunity, Exhibitor.
- **Copy Leads** (new menu): copy every lead of another edition into the chosen one, all as new
  Lead, so last year's companies can be invited again (`POST /exhibitor-leads/copy`; without
  `lead_ids` it copies all). Only the company and contact go across; an email already in the
  edition is skipped. The lead owner stays when they can still own leads there.
- **Convert always gives a link**: an email that already has a portal account from another edition
  now gets a password reset link instead of none.
- **Past order forms hidden in the portal**: once an exhibitor is in a later edition of the same
  exhibition, the older edition's Order Forms are hidden there (menu, home card, and API). The
  orders stay in the database and staff still see them.

Customer feedback, group C (2026-11-18).

- **WhatsApp button** on every portal page (bottom left): one number for every show, set on the
  server as `EMS_PORTAL_WHATSAPP` (international form, e.g. 6281234567890; empty hides it). The
  first message names the company, booth, edition, and the open form.
- **Badges & Visa**: an Indonesian company gives only the number of badges; an overseas company
  lists each holder (company, full name, job title). A visa letter lists each person (name,
  nationality, passport number and expiry, position) and needs a passport copy per person
  (attachment purpose `PASSPORT`, taken by every Badges & Visa form) before the order submits.
- **Tax ID: NPWP or KTP** on the contract, with a photo or scan of the card (private: the exhibitor
  and staff only). Signing in the portal needs the number and the card; staff uploading a signed
  copy do not. Desk: Tax ID Type and the card download on the Contract tab.
- **Order emails**: submitting an order emails the exhibitor ("Order received" with the items,
  total, and remarks), and alerts the lead's owner and the team inbox in `EMS_ORDER_ALERT_EMAIL`
  (an alert with the desk link, once per address).
  Sent through the shared email queue with the edition's email account.
- Migration 0040: tax ID type and card columns, the `PASSPORT` purpose, and the two email kinds.
  Existing contracts with a tax ID are marked NPWP.
- Both guides updated.

Exhibitions and editions can be deleted (2026-11-18), to clean up demo or mistaken records.

- **Delete Exhibition / Delete Edition** at the bottom of the desk detail pages, with a confirm.
  Allowed only while nothing links to the record: any booth, lead, quotation, contract, payment,
  order form, order, registration, gate, import, export, campaign link, role assignment and so on
  blocks it, and the message counts what is linked ("This edition still has 3 booths, 1 exhibitor
  lead."). An exhibition with editions cannot be deleted. Deleting the edition you have selected
  clears that choice.
- API: `DELETE /exhibitions/{id}?version=` and `DELETE /editions/{id}?version=`, 204, or 409
  `EXHIBITION_IN_USE` / `EDITION_IN_USE` / `VERSION_CONFLICT`. Audited.
- Migration 0039 drops the foreign key from `audit_logs.edition_id`, so a deleted edition's audit
  rows stay with its id.

Customer feedback on the guides (2026-11-16).

- **Submit, not Send**: the portal says Review and Submit, Submit Order, and status Submitted
  (Submitted Orders, Submitted filter). Submitting locks the order; staff reopen it with Return.
- **No extra items in the sample forms**: exhibitors write special requests in Notes / Remarks and
  order only from the list. Running the sample forms script turns extra items off on forms it
  already made. The "free with your booth" and "set by the organizer" labels are gone from the portal.
- **Up to five proof files per payment** (booth and order payments), added one by one or several at
  once, each downloadable and removable while the payment is pending. Migration 0038 moves an
  existing proof into the new list. API: `GET` and `DELETE .../payments/{id}/proof/{n}`; payments
  return `proof_names`.
- Both guides rebuilt: how to pay for the booth, the short order flow, Notes / Remarks, and where
  "I don't require this form" sits.

Exhibitor portal restyled after the old Online Exhibitor Manual (owner request 2026-11-15).

- **Look**: white menu bar with the PERAGA Expo logo and Home, Contract & Payments, Order Forms (a menu
  button on phones; the account menu holds Sign Out), page titles on a white band, white cards with
  grey title bars, dark footer, Plus Jakarta Sans throughout. Sign In and Set Your Password show an
  exhibition hall photo (free, Unsplash License) behind a frosted card with the PERAGA Expo logo.
- **PERAGA Expo branding only**, for every show: PERAGA red on actions, no show logos or colours.
  The portal's `/auth/me` now returns each exhibitor's `venue_name`.
- **Home** of an exhibition: a band with the show's name and dates, welcome with the next step, contract and payment status, order
  forms not filled / in progress / sent, and the show date. Contract and payments moved to their
  own page (`/e/{id}/contract`).
- **Order Forms**: a table (form, deadline, time left, status, Start / Continue / View Form) with
  search, filters, and a list or grid view; cards on phones. A form page has the deadline tile, a
  sidebar of every form, and catalog tables with a coloured head.
- Exhibitor guide (PDF) rebuilt with the new screens.

Sample order forms from the old portal.

- `backend/scripts/seed_sample_order_forms.py` loads the old portal's fourteen exhibitor forms into one
  edition through the desk API: titles, notes, 72 catalog items with their old prices, choices
  (contractors, forwarders, product categories), and free badges and parking passes by booth area.
  Running it again adds only what is missing. See FEATURES/13-exhibitor-order-forms.md.

Booth search and agreed price, Phase 1 of docs/EXHIBITOR_QUOTATIONS.md (migration 0035).

- **Choose Booth**: a search box replaces the list of radio buttons. Type a booth code or hall to find
  a free booth; staff with `booth.manage` can type a code that is not listed and add it (hall, area,
  price) in the same step.
- **Agreed price**: the lead keeps its own booth price. It starts at the booth's list price and staff
  can change it (Change Booth or Price on the lead); the lead page shows it, with the list price when
  they differ. Convert copies the agreed price into the contract.
- **Contract**: Booth Price is editable while the contract is Draft; the lead follows it. A signed
  contract stays locked (Reopen Contract first).

Quotations API, Phase 2 of docs/EXHIBITOR_QUOTATIONS.md (migration 0036). Screens follow in Phase 3.

- **Quotation settings** per edition (`booth.manage`): quotation code and starting number, company code,
  place, letter name and event line, rates per sqm by currency and stand type (raw space, shell
  scheme), shell scheme inclusions, discount label, VAT (12% of an 11/12 base), payment terms, signer.
- **Quotations** for a lead (`exhibitor_lead.update`, any stage but Lost): preview without taking a
  number, then create. Numbers like `113/PNJS/IIT/VII/2026` run per code and year from the starting
  number, shared by editions with the same code. The amounts follow the sales team's Excel sheet
  (area minus complimentary space, discount as a share of the raw space cost, VAT for IDR, terms with
  the rounding remainder in the last). A revision supersedes the quotation it replaces; an issued
  quotation can be cancelled with a reason. Every quotation stays in the lead's history.

Quotation screens and PDF, Phase 3 of docs/EXHIBITOR_QUOTATIONS.md. New dependency: reportlab
(rebuild the API image); new storage bucket `quotations` (created by `migrate` on deploy).

- **Exhibitors → Quotation Settings** (`booth.manage`): number, letter text, rates per sqm, discount and
  VAT, default terms, signer, and the signature image.
- **Lead → Quotations tab**: the history. **New Quotation**: recipient, stand type and currency, booth
  (search, or any code typed in), width x length or area, complimentary space, rates, discount, VAT,
  terms; the summary beside the form shows every line of the calculation and the number it would get,
  before **Create Quotation**. On a quotation: **Download PDF** (PNJS letterhead, laid out like the
  Excel sheet), **Revise**, **Cancel Quotation**.

Accepting a quotation, Phase 4 of docs/EXHIBITOR_QUOTATIONS.md (migration 0037).

- **Accept** on an issued quotation (a confirmation page says what changes). One accepted quotation per
  lead; accepting another supersedes it. The lead holds the quotation's booth when it can (Opportunity
  or Exhibitor) at the quoted price before discount and VAT; a booth held later takes that price too.
- **Contract**: VAT and terms of payment. The contract made at Convert, or a Draft contract when the
  quotation is accepted, takes the quotation's price, discount, VAT (on its tax base), and terms; the
  total includes VAT and payments count against it. Changing the price or discount of such a Draft
  recomputes the VAT. Shown on the desk's Contract tab and in the portal. Older contracts: no VAT.

Docs: FEATURES/14-exhibitor-quotations.md, known gaps F12 to F15 and W21, W22, and two PDF user guides
in Bahasa Indonesia with screenshots (docs/GUIDES.md): Panduan Portal Exhibitor (for exhibitors) and
Panduan Admin Exhibitor (for staff, with the booth search and quotation chapter).

Exhibitor order forms, Phases 1 to 7 of docs/EXHIBITOR_ORDER_FORMS.md. Staff set up the forms (menu
Exhibitors → Order Forms, permission `order_form.manage`); exhibitors fill and send them in the portal;
staff review them (menu Exhibitors → Orders, permission `exhibitor_order.review`).

- **Order Forms**: forms per edition with number, title, deadlines, instructions, and what the exhibitor
  fills in (catalog, extra items, questions, attachments). Published only when there is something to fill.
- **Catalog**: items with code, section, size, Regular / Surcharge / Onsite prices, and a picture.
  Import from Excel (template on the page; all rows or none, updates by code).
- **Copy from Edition**: copies every form and its catalog from an earlier edition, unpublished and
  without dates.
- **Portal: Order Forms** (from the exhibition page): list of published forms with deadlines and
  progress; each form shows the catalog at today's price (Regular, Surcharge, or Onsite from the
  edition's price dates), extra items without a price, attachments, and remarks. Save a draft, review,
  and send; prices are fixed when sent and the order gets a number (`<edition code>-O-0001`). Orders
  that cost money wait for the signed contract before staff confirm them. "I don't require this form".
- **Orders** (desk): queue of sent orders, starting with those waiting for review; flags for extra
  items to price, an unsigned contract, and a booth moved since the order was sent. On an order: set
  the price of extra items, Approve, Return to Exhibitor with a reason (sent back with the same
  number), or Cancel with a reason. Export a form's orders to Excel. The lead page has an Orders tab.
- **Questions**: forms can ask questions instead of, or next to, a catalog: e-directory listing,
  advertising details, social media promotion, stand service and contractor, exhibit details, freight
  forwarder, badges and visa, seminar, parking plate numbers. Staff set the choices (product categories,
  stand services, official contractors and forwarders, seminar dates) in the form's Settings; sending
  needs every required answer. Staff see the answers on the order and in the export.
- **Free by booth size**: a catalog item can come free with the booth, more for larger booths (e.g.
  parking passes, badges). Once per exhibitor across orders; more than that is charged.
- **Order payments**: approved orders that cost money are paid like the booth contract: staff record
  installments with proof and verify or reject them, never more than the order total. An order with
  pending or verified payments cannot be cancelled. The portal shows what is paid per order; the
  Overview has a "Service orders" row next to the contract money.

Migrations 0030 to 0034 (0034: `exhibitor_payments.order_id`; `contract_id` becomes nullable): new tables `order_forms`, `order_form_items`, `order_form_options`,
`order_form_allowances`,
`exhibitor_orders`, `exhibitor_order_lines`, `exhibitor_order_files`, `exhibitor_form_waivers`,
`exhibitor_order_counters`; unique `(id, edition_id)` on `exhibitor_leads`; permissions
`order_form.manage` and `exhibitor_order.review` for Super Admin and Exhibition Admin. New
`orders` bucket (`EMS_S3_BUCKET_ORDERS`), made by `ensure-buckets` in the migrate service.

Exhibitor sales and the exhibitor portal (FEATURES/11, docs/EXHIBITOR_LEADS_SALES_PIPELINE.md).
Migrations 0025 to 0029 (new tables `booths`, `exhibitor_leads`, `exhibitor_contracts`,
`exhibitor_payments`, `exhibitor_accounts`, `exhibitor_contract_counters`; new permissions for
Super Admin and Exhibition Admin). Run on deploy, then `python -m app.cli ensure-buckets` (the
migrate service does both) for the new `contracts` bucket.

- **Exhibitor Leads** (menu Exhibitors): leads separate from visitor leads, stages Lead,
  Opportunity, Exhibitor, Lost (with a reason, can be reopened). List, board, and lead page.
- **Booths**: booths per edition with price; an Opportunity holds one booth, one lead per booth.
- **Convert**: an Opportunity with a booth becomes an Exhibitor with a numbered Draft contract
  (`<edition code>-C-0001`) and a portal account. Staff copy the one-time invitation link and send
  it by any channel; it expires after 7 days and can be made again.
- **Contract**: the exhibitor fills PIC, address, and NPWP in the portal and uploads the signed
  PDF; the contract is then read-only. Staff can set a discount and upload the signed copy for
  the exhibitor.
- **Payments**: staff record installments against a signed contract, attach proof, and verify or
  reject each one. Never more than the contract total. The exhibitor sees the status in the portal.
- **Exhibitor portal** at `/exhibitor/`. In production set `EMS_PORTAL_BASE_URL` to give it its own
  subdomain (PRODUCTION.md 4c); old `/exhibitor/` links redirect there.
- **Overview**: "How are exhibitor sales going?" panel (leads per stage, booths held, money).
- **Portal accounts**: staff make a password reset link for an exhibitor who forgot the password
  (24 hours, signs out other sessions), and can disable or enable the account. The lead page
  shows the account status and last sign-in.
- **Lead Owner**: edition-wide users assign or reassign exhibitor leads (lead page, and on
  the new-lead form); the list filters by owner. Only active users who can edit exhibitor leads
  in that edition can own one.
- **Board**: drag an exhibitor lead to another stage, or use the card's Move to menu. Lead to
  Opportunity and reopening a Lost lead move at once; Lost asks for a reason, Exhibitor opens
  Convert (or Choose Booth first), and leaving Opportunity with a booth confirms the release.
- **Reopen Contract**: an Exhibition Admin can put a signed contract back to Draft with a reason,
  for example after a wrong PDF. Not possible while it has pending or verified payments.

## v1.3.0 (2026-10-28)

Migration 0024 (two columns on `teams`, runs on deploy).

- Campaign forms can live on their own address (`EMS_CAMPAIGN_BASE_URL`, e.g. `https://events.example.com/k7Qm2xPa9Lw4`). That address opens only the forms; old `/r/` links redirect there with their UTM. Without the setting nothing changes. Setup: PRODUCTION.md 4b.
- Dashboard overview (commit `ca0d9b0`): six KPI cards, response and buyer-type donuts, status bar chart, and a Date & Source table whose dates expand to sources; filters apply on Apply; changes compare with the previous period. Details: FEATURES/10.
- Teams (commit `ca0d9b0`): enable/disable a team, delete a team (user accounts and leads kept), add several Telemarketing Agents at once with search. Only active agents can join.
- E2E updated for the 2026-10-28 rules: status choices read "current to target", Answer + missed call moves to Retry No Answer, no Next Follow-up on the call form, multi-select team members.
- Docs: this changelog; the 2026-10-28 changes below recorded in FEATURES 01, 03, 07, 08, 12, DESIGN, and FRONTEND_RULES.

## v1.2.2 (2026-10-28)

Commit `a70acfa`. No migration.

**Design and branding**
- Forest green and red theme for the desk: green sidebar, pale green active item with a red accent, green buttons, titles, and panels (`frontend/apps/web/src/styles/app.css`). Scanner and campaign form unchanged.
- PERAGA Expo logo replaces the "EMS" text in the header.
- Table headers are bold.
- Fix: Overview stayed highlighted in the sidebar on other pages.

**Menu**
- Marketing: Campaigns is now **Form**, Campaign Dashboard is now **Form Dashboard** (same URLs).
- Removed from the menu: **Registrations**, **My Calls**, **Follow-ups**. Their old URLs redirect to Visitor Leads, so bookmarks still work.
- Visitor Leads opens straight on the leads list, without the Leads/Registrations tabs.
- Registering, logging a call, and adding a follow-up stay on the lead detail.

**Visitor Lead detail**
- New **Email** tab: sent, pending, failed, cancelled, and total counts, then each email with subject, recipient, From, time, status, and attempts. API `GET /visitor-leads/{id}/emails`.
- Removed the Registration status column and the repeated Registered/Registration badges; Registration ID stays.

**Board and status**
- Dragging a card or using its menu opens Log Call in a popup over the board; Save and Cancel return to the same board and filters.
- Next Follow-up removed from the call form. Follow-ups are added from the lead detail.
- Status rules: **Answer + missed call now goes to Retry No Answer** (was: stays Answer). Full table in FEATURES/07.
- Menu labels show current to target status, e.g. "Answer to Retry No Answer".

**Users**
- Change Password (typed twice) and Disable / Enable User on the user page.
- Changing the password or disabling a user ends that user's sessions. You cannot disable yourself.

**Known effects** (BACKEND_RULES/known-gaps.md B2, FRONTEND_RULES/known-gaps.md W15)
- Leads that already had Answer then a missed call still show Answer until their next call.
- There is no longer one page listing follow-ups due today or overdue; use the Next Follow-up filter.

## v1.2.1 (2026-10-27)

- Kanban cards in a CRM layout: name, company, email, phone, Lead Owner, Registration ID with last update, and a footer with calls, next follow-up (red when overdue), QR status, and a + menu (Move to, Log Call). The lead list API returns `call_attempts`.

## v1.2.0 (2026-10-27)

- Marketing menu with Campaigns and the Campaign Dashboard (form opens, registrations, conversion, funnel to gate check-in, UTM). Permission `campaign.view` (migration 0023).
- Dev nginx serves `/r/` from the campaign form dev server.

## v1.1.0 (2026-10-27)

- Campaign links per edition with a public bilingual form at `/r/{token}`, GTM per link, campaign and UTM stored on the lead (migration 0022).
- Roles ordered by number, highest access first (migration 0021). Minimum password length 8.

## v1.0.0 (2026-10-25)

- First production release: leads, import and round-robin assignment, telemarketing, registration and QR email, gate scanner, reports and exports, admin boundaries, staging and production setup.
