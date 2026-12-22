# ChehreSaz Web (iPhone / PWA)

Separate static frontend for ChehreSaz. It talks only to the existing
`/api/v1` backend; the Android app, backend code, database and user
files are untouched. No service restart or nginx change is needed:
the files are served as static files under `/static/web/`.

- Home: announcement, search, category chips, trends, world cards
- Android promo banner with Bazaar + Myket links
- World create page (photo pick/change, coin cost, generation status)
- My images, custom prompt, profile, coin packs with Zibal payment,
  purchase history
- Mobile OTP login (same account/coins as the Android app)
- PWA manifest + iOS "Add to Home Screen" guide
