# Architecture

## Project layout (Django)
```
backend-express-trade/
  config/            settings (base/dev/prod), urls, wsgi/asgi
  apps/
    catalog/         Category, Product, ProductImage, ProductSpec, ProductVariant, ProductDocument
    content/         Banner, Testimonial, SiteSetting (WhatsApp no., email), Page SEO
    enquiries/       ProductEnquiry, ContactEnquiry, MeetingRequest
    careers/         CareerApplication
    newsletter/      Subscriber, Campaign
    visitors/        VisitorType (choices) / preference endpoint
    common/          background.py (threads), email.py, newsletter provider adapter, shared helpers (e.g. resume validation)
    accounts/        admin users and roles
  docs/
```

## Data model (PostgreSQL)
- **Category**: name, slug, parent (self FK for subcategory), image, order, is_active, seo_title, seo_description.
- **Product**: name, slug, category (FK, leaf), vertical (`main` | `ambiance`), short_description, description (HTML/rich text), is_published, published_at, seo fields, created/updated.
- **ProductImage**: product, image, alt, order, is_primary.
- **ProductSpec**: product, group, key, value, order (supports the Specifications tab).
- **ProductVariant**: product, name, sku (optional), attributes (JSON).
- **ProductDocument**: product, title, file, type (datasheet, catalogue).
- **Banner**: title, image_desktop, image_mobile, link_url, order, is_active.
- **Testimonial**: author, company, designation, text, order (static; loaded by `import_testimonials`, no admin editing).
- **Page**: slug, title, subtitle, hero_image, body, redirect_url, is_published, SEO fields (About, Ambiance, other informational pages).
- **SiteSetting**: key/value singleton (WhatsApp number, contact email, enquiry recipients).
- **ProductEnquiry**: product (FK, SET_NULL) plus snapshot of product name, name, email, phone, preferred_contact, callback_at, visitor_type, message, status (new/contacted/closed), notes, created_at.
- **ContactEnquiry**: name, email, phone, message, status, notes.
- **MeetingRequest**: name, email, phone, type (`scheduled` | `instant`), preferred_at, status, meet_link (pasted by staff), link_sent_at, notes.
- **CareerApplication**: name, phone, email, message, resume (file), status.
- **Subscriber**: email, token, consent_at, confirmed_at (double opt-in), unsubscribed_at. **Campaign**: product FK (optional), subject, body, ready_to_send, status (draft/sending/sent/cancelled). **CampaignDelivery**: one row per recipient (sent_at, claim, attempts) so sending is resumable and never duplicates.

Visitor-type preference lives in a browser cookie or localStorage. The backend only records the visitor type submitted with enquiries.

## API (REST, `/api/v1/`)
Public:
- `GET categories/` (tree), `GET products/?category=&subcategory=&vertical=&search=&page=`, `GET products/{slug}/`
- `GET banners/`, `GET testimonials/`, `GET site-settings/`
- `POST enquiries/product/`, `POST enquiries/contact/`
- `POST meetings/scheduled/`, `POST meetings/instant/` (no link generation)
- `POST careers/apply/` (multipart)
- `POST newsletter/subscribe/`, `GET|POST newsletter/unsubscribe/{token}/`

Admin (token or session auth, role-gated): CRUD for `admin/products|categories|banners|media`, `admin/enquiries/*` (list, detail, patch status and notes), `admin/meetings/*`, `admin/careers/*`, `admin/newsletter/*`. The Django admin may cover the first release of these screens. A custom admin SPA is optional.

## Integrations
- **Google Meet**: no Google API or Calendar integration in this version. Meeting requests are stored and the team is emailed. A staff member creates a Meet link in their own Google account and pastes it into the request in admin; saving it emails the link to the visitor in a background thread (WhatsApp share link shown in admin). A Calendar API integration can be added later behind the same `meet_link` field.
- **Email**: SMTP (Hostinger mailbox or a transactional provider) for notifications to the configured recipients, plus visitor confirmations.
- **Newsletter**: provider chosen by the client (for example Mailchimp, Brevo or Hostinger Email Marketing). Sending goes through `settings.NEWSLETTER_BACKEND` (default: one SMTP email per subscriber); a Mailchimp/Brevo backend can be swapped in later. Includes consent, unsubscribe links and a new-product trigger from the admin publish action.
- **Background work**: a thread pool (`apps/common/background.py`, `run_in_background`) runs email, Meet and newsletter sends after the DB commit. Each request is saved first and the outcome is recorded on the row (`email_sent_at`, `meet_link`, `last_error`). A management command retries anything unsent. No Celery or Redis.
- **Files**: local disk on the VPS. Product media in `MEDIA_ROOT`, served by nginx. Resumes in `PRIVATE_MEDIA_ROOT`, never served by nginx, only downloadable by authenticated staff through a Django view. Image resizing and WebP on upload.

## Security checklist
DRF throttling on public POSTs, honeypot or reCAPTCHA, input validation and sanitising of rich text, resume validation (extension, MIME, size, optional AV scan), resumes stored outside the public media path, admin 2FA (optional), audit trail for enquiry status changes, secrets in the server `.env` (mode 600, not in git).
