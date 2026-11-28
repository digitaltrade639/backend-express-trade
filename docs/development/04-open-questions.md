# Open Questions / Decisions Needed

1. **Backend stack**: the PRD says Python/Django, but the repo is named `backend-express-trade`. Confirm Django (assumed here), not Node/Express.
2. **Design direction**: three concepts were shown (01 Modern. Bold. Reliable., 02 Contemporary Lifestyle & Editorial, 03 Fresh. Modern. Impactful.). The concepts deck says "not final UI approval". Which one is selected? The PRD (section 8) says the direction is finalised. Affects the frontend only.
3. **Ambiance URL**: dedicated page or subdomain? To be decided at implementation (PRD 3.3).
4. **Filters**: which product filters are "agreed"? Needed for the filter API.
5. **Admin UI**: is Django admin acceptable, or does the client expect a custom admin panel?
6. **Enquiry, career and Meet recipients**: email addresses and workflow (email only, or also stored in admin)?
7. **Meet handling**: who monitors instant meeting requests and pastes the Meet link, and how quickly? (Google API integration is out of the current version.)
8. **Newsletter provider** and subscriber source, consent and unsubscribe process.
9. **Admin roles**: single admin, or editor and viewer? Is 2FA needed?
10. **Visitor type**: is it used only for analytics and enquiry context, or does it change displayed content?
11. **Concept deck mentions** "Brands", wishlist, search, FAQs, stats and client logos. Are these in scope? The PRD does not list them (search, wishlist, brands are not in the PRD).
12. **Hostinger plan**: confirm the client has (or will buy) a Hostinger **VPS** (KVM 1 or 2 is enough). Django cannot run on shared or Premium web hosting. The PRD says AWS "subject to the agreed hosting setup"; get written agreement on Hostinger. Also: where does the Nuxt frontend run (same VPS, Node via PM2, or static/SSR elsewhere), and which domain or subdomain serves the API?
