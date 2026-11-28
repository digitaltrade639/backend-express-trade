# Development Phases

## Phase 0: Setup and decisions
- [ ] Resolve the items in `04-open-questions.md` (stack confirmation, design concept, recipients)
- [x] Django project scaffold, DRF, PostgreSQL, env-based settings, linting, pytest, CI
- [x] Docker/compose for local dev (see `05-deployment-hostinger.md` for the server setup)
- [x] Custom user model and admin roles

## Phase 1: Catalogue core (done)
- [x] Models: Category (2-level tree), Product, Image, Spec, Variant, Document
- [x] Django admin: product CRUD with inlines, publish/unpublish actions, media upload
- [x] Public APIs: `GET /api/v1/categories/`, `GET /api/v1/products/` (filters: category, vertical, featured, search; ordering; pagination), `GET /api/v1/products/{slug}/`
- [x] Related products, SEO fields, auto slugs, image optimisation (WebP, max 1600px)
- [x] Commands: `seed_categories`, `import_products <csv>` (bulk load; images and PDFs attached in admin)
- [ ] Load the client's real products (up to 10 per category) once materials arrive; confirm the "agreed filters" (open question 4)

## Phase 2: Site content (done)
- [x] Banners for the hero carousel (desktop and mobile images, optimised to WebP): `GET /api/v1/banners/`
- [x] SiteSetting singleton (WhatsApp number, email, phone, address, Ambiance link, GA4 id) with ready-made `whatsapp_url` and `mailto_url`: `GET /api/v1/site-settings/`
- [x] Generic Page model for About, Ambiance and other pages, with SEO fields and an optional `redirect_url` for a subdomain: `GET /api/v1/pages/{slug}/`
- [x] Ambiance products via `GET /api/v1/products/?vertical=ambiance`
- [x] Static testimonials loaded with `import_testimonials <json>` (not in admin, per PRD 3.8): `GET /api/v1/testimonials/`
- [x] Visitor types: `GET /api/v1/visitor-types/` (enquiry endpoints will accept the value in Phase 3)
- [ ] Enter real content in admin: banners, About and Ambiance pages, WhatsApp number and email

## Phase 3: Enquiries, contact and careers (done)
- [x] `POST /api/v1/enquiries/product/` and `POST /api/v1/enquiries/contact/`: throttled (10/hour per IP), honeypot field `website`, validation (phone, future callback time, visitor type, published product only)
- [x] `POST /api/v1/careers/apply/` (multipart): resume must be PDF/DOC/DOCX, max 5 MB, content signature checked; stored outside the public media path under a random name
- [x] Emails: team notification (reply-to the visitor; resume attached for careers) and a visitor confirmation. Recipients come from site settings (enquiry, career, with fallbacks)
- [x] Saved first, emailed in a background thread; each email's outcome is recorded on the row. `python manage.py retry_failed_deliveries` finishes anything unsent (max 5 attempts)
- [x] Admin: enquiry and application lists, status and notes editable, submitted data read-only, delivery state shown, "resend" action, staff-only resume download
- [ ] Set the real recipient emails in admin (Site settings) and a Hostinger SMTP mailbox in `.env`
- [ ] Add the retry command to cron on the VPS (see `05-deployment-hostinger.md`)
- [ ] Admin role rules (viewer vs editor) are not enforced beyond Django's permissions; decide with open question 9

## Phase 4: Google Meet, manual link, no Google API (done)
- [x] `POST /api/v1/meetings/scheduled/` (preferred date and time required, in the future, within 90 days) and `POST /api/v1/meetings/instant/` (no time). Same throttle, honeypot and validation as the other forms; the type, status and link can never be set by the visitor
- [x] Team notification on every request; **instant requests are sent as `[URGENT]` with high-priority headers**. The visitor gets an acknowledgement
- [x] Admin: staff create a Meet link in their own Google account and paste it into the request. Only `https://meet.google.com/xxx-xxxx-xxx` links are accepted. Saving emails the link to the visitor, sets the status to "Link shared" and shows a WhatsApp share link with the link prefilled
- [x] Changing the link re-sends it; saving other fields does not. Clearing the link resets the status. "Resend the Meet link email" action
- [x] Failures are recorded on the row and `retry_failed_deliveries` retries both the request notification and the link email
- [ ] Decide who watches instant requests and how quickly (open question 7); consider a phone or WhatsApp alert for the team if email is too slow
- [ ] Set `DEFAULT_COUNTRY_CODE` if the client's visitors are not mainly in India (used to build WhatsApp links from 10-digit numbers; default 91)

## Phase 5: Newsletter (done)
- [x] Double opt-in: `POST /api/v1/newsletter/subscribe/` (email + explicit consent, honeypot, throttled) emails a confirmation link; the same response is returned for new and existing addresses so the list cannot be probed
- [x] `POST /api/v1/newsletter/confirm/{token}/` and `POST /api/v1/newsletter/unsubscribe/{token}/` (POST only so email link-scanners cannot trigger them). Every email carries the person's own unsubscribe link plus `List-Unsubscribe` one-click headers
- [x] Re-subscribing after an unsubscribe needs a fresh confirmation and invalidates old links
- [x] Campaigns (admin): pick a product (subject and message auto-fill) or write your own; tick "ready to send"; **Send a test email to me**; then **Send** to all confirmed subscribers. Nothing is sent automatically when a product is published
- [x] Safe sending: recipients are snapshotted, each email is claimed once (no duplicates even if cron and the sending thread overlap), unsubscribes during sending are respected, failures retry up to 5 times, capped per run (`NEWSLETTER_MAX_PER_RUN`, default 200) to respect SMTP limits. `python manage.py process_newsletter` (cron) resumes anything unfinished
- [x] Subscribers admin: view, delete (erasure), CSV export of confirmed addresses (spreadsheet-formula safe). Staff cannot add subscribers by hand
- [x] `python manage.py import_subscribers <file> --consent-confirmed` for a list the client already holds consent for
- [ ] Client to confirm the consent process and the physical address shown in email footers (site settings > address)
- [ ] Check the SMTP provider's hourly/daily sending limit and tune `NEWSLETTER_MAX_PER_RUN`; for large lists switch to a dedicated provider by adding a backend class (`NEWSLETTER_BACKEND`)
- [ ] Frontend must provide pages at `/newsletter/confirm/:token` and `/newsletter/unsubscribe/:token` (each calls the matching POST endpoint) and a `/products/:slug` page

## Phase 6: Hardening, QA and analytics support
- [ ] Security review: throttling, CORS, headers, file validation, permissions tests
- [ ] Performance: indexes, caching, query count tests
- [ ] Full PRD section 14 test pass (navigation, admin CRUD, forms, Meet, newsletter)
- [ ] Support the frontend GA4 events (no PII); documented event list

## Phase 7: Deployment and handover
- [ ] Hostinger VPS deployment per `05-deployment-hostinger.md`: DNS, SSL, backups, monitoring and logging
- [ ] Admin walkthrough with the Express Tradecom project manager
- [ ] Fix issues found in testing, then acceptance, then handover of code and admin access

## Dependencies on the client
Product materials, brand assets, design direction approval, recipient emails, WhatsApp number, GA4 access, newsletter service and consent process, domain and Hostinger VPS access (SSH), testimonials and career content.
