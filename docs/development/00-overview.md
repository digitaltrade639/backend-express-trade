# Express Tradecom Website Revamp: Development Overview

Source documents: `docs/PRD- Express Tradecom Pvt Ltd-.pdf` (29 Oct 2026) and `docs/Express Tradecome Website Concepts.pdf` (3 visual concepts, not final approval).

## Scope
- Main Express Tradecom website and the **Ambiance** vertical page. 9Greens and Electrize are **out of scope**.
- Enquiry-led catalogue, **not** an online store: no prices, no cart, no customer login.
- Pages: Home, About, Categories/Listing, Product Detail, Product Enquiry, Ambiance, Contact, Career, Testimonials, other informational pages.

## Stack (PRD section 9)
| Layer | Choice |
|---|---|
| Frontend | Nuxt.js, TypeScript, Tailwind CSS (separate repo/app) |
| Backend (this repo) | Python + Django (Django REST Framework for the API) |
| Database | PostgreSQL |
| Hosting | **Hostinger VPS** (Ubuntu, nginx + gunicorn + PostgreSQL); client owns the domain, hosting and credentials. See `05-deployment-hostinger.md` |

> Note: the repo is named `backend-express-trade`. "Express" is the company name. The PRD specifies Django, so these docs assume Django. Confirm this before scaffolding.

## Backend responsibilities
1. Public read APIs: categories, subcategories, products, filters, banners, visitor types, testimonials (static).
2. Public write APIs: product enquiry, general contact enquiry, career application (resume upload), Google Meet request (scheduled and instant; staff paste a manually created Meet link, no Google API), newsletter subscribe and unsubscribe.
3. Authenticated admin API / Django admin: products, media, documents, banners, enquiries (status and notes), career applications, newsletter.
4. Integrations: email (SMTP), newsletter email service, GA4 (frontend only; no PII sent).
5. Security: admin auth and roles, rate limiting, spam protection, file validation, CORS, HTTPS.

## Explicitly excluded (need written approval)
9Greens/Electrize, CRM/ERP, advanced analytics and dashboards, round-robin or calendar routing, chatbot, dynamic testimonials, job listings or recruitment management, custom newsletter automation, catalogue digitisation beyond 10 products per category.

## Doc index
- `01-requirements.md`: functional requirements (FR) and non-functional requirements (NFR)
- `02-architecture.md`: project structure, data model, API surface
- `03-phases.md`: phased delivery plan with tasks
- `04-open-questions.md`: items needing client confirmation
- `05-deployment-hostinger.md`: Hostinger VPS deployment plan
