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

## Phase 3: Enquiries, contact and careers
- [ ] ProductEnquiry and ContactEnquiry APIs, with spam protection and throttling
- [ ] Email notification to the recipient and a confirmation to the visitor
- [ ] Admin enquiry list with product context, status and notes
- [ ] Career application API, resume validation, private local storage (not publicly served), admin download view

## Phase 4: Google Meet (manual link, no Google API)
- [ ] Scheduled request: store, notify team, team confirms and the link is delivered by email or WhatsApp
- [ ] Instant request: store and notify the team immediately (high-priority email)
- [ ] Admin: staff paste a self-generated Meet link into the request; saving it emails the link to the visitor (WhatsApp share link shown in admin)
- [ ] Failure handling and retries, plus a manual fallback in admin

## Phase 5: Newsletter
- [ ] Subscriber model, consent, unsubscribe token
- [ ] Provider adapter; new-product announcement on publish (admin-triggered)
- [ ] Unsubscribe flow and compliance text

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
