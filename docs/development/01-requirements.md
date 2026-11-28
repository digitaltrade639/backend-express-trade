# Requirements (derived from PRD)

## Functional
| ID | Requirement | PRD ref |
|---|---|---|
| FR-1 | Products organised by category, subcategory; with description, images, specifications, variants, documents | 3.1 |
| FR-2 | Browse and filter by category, subcategory and agreed filters, without a visitor account | 3.1 |
| FR-3 | Initial seed of up to 10 products per category from client PDFs and images, shown as HTML (not an embedded PDF) | 3.1, 3.2 |
| FR-4 | Admin: add, edit, publish and unpublish products; upload images and documents; manage categories, specs and variants | 4 |
| FR-5 | Homepage hero carousel of about 4-5 banners, editable through admin | 3.4 |
| FR-6 | Visitor type selection: Customer, Retailer, Trader, Distributor, Premium Retailer. Remembered in the browser (consent), changeable | 3.5, 3.6 |
| FR-7 | Product enquiry (no login): name, email, WhatsApp/phone, product id, preferred contact (Call/Email/Google Meet), optional callback date and time, visitor type. Confirmation is shown and the enquiry is routed to the agreed recipient | 5.1 |
| FR-8 | General contact enquiry form, stored and forwarded | 5.2 |
| FR-9 | Floating WhatsApp button and email link (configurable number and address) | 5.3 |
| FR-10 | Google Meet: scheduled request (visitor gives details and a preferred time; team reviews) | 5.4 |
| FR-11 | Google Meet: instant request (visitor gives details and asks for an immediate meeting; team is notified) | 5.4 |
| FR-11a | **Manual Meet links (current version):** no Google API or Calendar integration. A staff member creates the Meet link in their own Google account and pastes it into the enquiry or meeting request in admin. The link is then sent to the visitor by email or WhatsApp. | 5.4 (descoped) |
| FR-12 | Admin views enquiries with product context; update status and follow-up notes | 4 |
| FR-13 | Career form: name, contact, email, message, resume upload; viewable in admin or sent to the designated recipient | 3.7 |
| FR-14 | Testimonials: static content (seeded, no admin CRUD) | 3.8 |
| FR-15 | Newsletter: subscribe with consent, unsubscribe, and a send flow when a new product is added | 6 |
| FR-16 | Ambiance vertical page: content and products as agreed, with links and redirect from the main site | 3.3 |
| FR-17 | Admin authentication with restricted access | 4, 11 |
| FR-18 | SEO fields per page and product: title, meta description, slug, image alt | 11 |
| FR-19 | GA4 events (frontend): page views, product views, category navigation, downloads, enquiry submits, and call/email/WhatsApp/meeting clicks | 7 |

## Non-functional
- **Privacy**: no names, emails, phones or enquiry text sent to GA4; cookie or consent handling for the visitor-type preference and newsletter.
- **Security**: HTTPS, CSRF/CORS configured, rate limiting and a honeypot or CAPTCHA on public forms, strict resume validation (type: pdf/doc/docx; size cap; content-type sniffing; filename sanitising), admin roles, secrets in environment variables.
- **Performance**: pagination, DB indexes, image optimisation (resized and WebP), caching of catalogue reads.
- **Responsive and cross-device** is a frontend concern; the API must support it (image variants).
- **Handover**: admin walkthrough; deployment docs.

## Acceptance testing (PRD section 14)
Category and subcategory navigation, admin product CRUD, Ambiance navigation, both enquiry forms, WhatsApp and email options, career form and resume upload, Meet workflow, newsletter workflow, analytics events.
