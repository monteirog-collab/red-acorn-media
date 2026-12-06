# Red Acorn landing page

Static site, no build step. Cloudflare Pages deploys this `site/` folder on every push.

- `index.html` landing page with sign-up
- `thanks.html` shown after submitting, `confirmed.html` the double opt-in redirect target
- `signup.js` set `FORM_URL` to the Brevo form endpoint
- `impressum.html`, `privacy.html` legal pages (placeholders to fill before launch)
- Fonts are self-hosted (no Google Fonts, for GDPR)
