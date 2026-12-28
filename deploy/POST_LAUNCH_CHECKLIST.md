# CLOUD9 KENYA — Post-launch checklist

Saved from the user's Instagram reel reminder
(https://www.instagram.com/reel/Df2ElprRld2/ — @nicholas.kw.cheung,
"10 things to do after website goes live that gets you customers").

Remind the user before wrapping up the deployment.

- [ ] 1. Set up Google Search Console
- [ ] 2. Check `robots.txt` to make sure AI bots are not blocked by accident
- [ ] 3. Submit XML sitemap
- [ ] 4. Install Microsoft Clarity
- [ ] 5. Set up Bing Webmaster Tools
- [ ] 6. Set up Google Business Profile
- [ ] 7. Create a landing page for each service offered
- [ ] 8. Use the title pattern `<service> in <serving-area>`
- [ ] 9. Test loading speed with PageSpeed Insights
- [ ] 10. Create profiles on all relevant review sites

## Notes for this project

- Site now serves `/robots.txt`, `/sitemap.xml` (with product/category image
  entries), meta descriptions, canonical URLs, Open Graph/Twitter tags, and
  LocalBusiness/WebSite JSON-LD (plus Product JSON-LD on product pages).
  Still to do: submit the sitemap in Google Search Console and Bing Webmaster
  Tools after the custom domain is live, and add service-area landing pages
  later.
- Product categories now have clean landing pages at `/category/<slug>/`
  with `<Category> in Nairobi | CLOUD9 KENYA` titles, unique descriptions and
  empty categories hidden from navigation (old `/?category=<slug>` links 301
  redirect to them).
- `robots.txt` allows search and AI crawlers but disallows cart, checkout,
  account, admin, health and age-check URLs. Verified-ish search crawler user
  agents (Googlebot, Bingbot, DuckDuckBot, InspectionTool) can read public
  GET pages without the age gate; cart/order actions still require the age
  session. For strict verification, add reverse-DNS checks later.
- Analytics/Clarity scripts need to respect the app's CSP/security headers.
- Service-area landing pages depend on the final list of services and areas.
- LocalBusiness JSON-LD uses Nairobi locality/country and areaServed Nairobi
  (no street address); keep it updated if a real pickup address is published.

## Google Maps / local SEO tools (reel reminder)

Source: https://www.instagram.com/reel/DhBtXieRjtn/
(@parkerpeakceo — "Free seo tools for you! / Free SEO tools for Google Maps").
These build on checklist item 6 (Google Business Profile).

- [ ] Create and verify the Google Business Profile first — all three tools
  audit or research Google Maps listings, so they need a live profile.
- [ ] **PlePer** (free Chrome extension; paid monitoring optional) — shows
  competitors' primary/secondary categories, reviews, attributes and listing
  IDs on Google Maps; use it to choose an accurate primary category.
- [ ] **GMB Everywhere** (free Chrome extension; limited free actions per
  month) — competitor category view plus Basic Audit, Review Audit, Post
  Audit, Teleport rank check and Local Scan.
- [ ] **BrightLocal** (14-day free trial; `brightlocal.com` free standalone
  tools) — Local Search Grid, GBP audit, citation check, review link
  generator.

Notes for this project:
- CLOUD9 KENYA is a Nairobi delivery/pickup shop with no public storefront
  address, so the profile would likely be a service-area business (hide the
  address, list Nairobi and surrounding areas). Confirm with the owner.
- Google may reject or restrict profiles that sell adult products, smoking
  accessories or CBD; check the profile approval result before relying on it.
- Keep name, phone (WhatsApp `+254143438890`) and website (`https://cloud9ke.qd.je`)
  identical everywhere.
- Site-side SEO basics are live: LocalBusiness/WebSite/Product JSON-LD, meta
  descriptions, canonical/Open Graph tags, `robots.txt` and `sitemap.xml`.
  Submit the sitemap in Search Console/Bing Webmaster Tools after the custom
  domain is connected.

## Production verification — 2026-12-28

Verified live on `https://cloud9-kenya.onrender.com/` (code `b68a5bd`):

- [x] `/health/` returns `{"status": "ok"}`; Neon DB reachable (11 products,
      1 order, 2 users).
- [x] Storefront age gate works for normal browsers; search crawlers can read
      public pages; category landing pages and legacy 301 redirects work.
- [x] `/sitemap.xml` lists 7 categories, 48 product image entries;
      `/robots.txt` and public SEO metadata are live.
- [x] Admin/staff login, Control room and Django admin verified; no WhatsApp
      alerts-off warning is shown.
- [x] Green API WhatsApp test alert delivered successfully.
- [x] Security headers present (CSP now allows Cloudinary images), HTTPS
      redirect, `DEBUG=False`, secure cookies, `SITE_URL=https://cloud9ke.qd.je`.
- [x] Profile photo upload with placeholder Cloudinary config now shows a
      clean setup message instead of a 500 error.

Still blocked / owner action needed:

- [ ] Set a real `CLOUDINARY_URL` in Render → Environment (current value still
      has `<your_api_key>` / `<your_api_secret>` placeholders). Profile picture
      uploads will stay disabled until this is replaced.
- [ ] Set `EMAIL_HOST_PASSWORD` in Render → Environment to the Brevo SMTP key.
      It is currently missing, so password-reset emails will not send.
- [ ] Connect `cloud9ke.qd.je`: add it in Render → Settings → Custom Domains,
      then at DigitalPlat DNS add `A @ → 216.24.57.1` and
      `CNAME www → cloud9-kenya.onrender.com` (remove any `AAAA` records), and
      click Verify in Render. The Render API key available to this session is
      read-only, so it cannot add the domain or change env vars.
- [ ] Revoke the exposed GitHub PAT and the old Render API key used during
      deployment; the old Neon password is already rotated.
- [ ] After the custom domain is live, submit the sitemap in Search Console
      and Bing Webmaster Tools, install Clarity, run PageSpeed Insights, and
      continue with Google Business Profile / Google Maps tools above.
