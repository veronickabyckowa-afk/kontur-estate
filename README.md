# КОНТУР / KONTUR Estate
Architecture-driven real estate platform · portfolio project · v2.0

Вымышленное агентство архитектурной недвижимости в Казани. 25 отдельных HTML-страниц, 9 объектов, интерактивная карта, сравнение, избранное, калькулятор ипотеки, галереи, планы, кабинет и CRM-панель.

## Public demo
[Open the browser demo](https://veronickabyckowa-afk.github.io/kontur-estate/).

GitHub Pages: Settings → Pages → Deploy from a branch → main → /docs → Save.
Static preview: `python -m http.server 8080 --directory docs`, open http://localhost:8080.
No real personal data: static mode stores demo records only in the current browser. The administrative view is intentionally public in demo mode and not a real security boundary.

## Full-stack mode
Copy .env.example to .env and replace both passwords (use random alphanumeric DB password for the URL). Set a private admin email.
```sh
docker compose up --build
```
Open http://localhost:8000/app/index.html. Swagger: http://localhost:8000/docs.
Register a buyer in the account page, sign in, create a lead while logged in, check history. Sign out and log into the admin panel with the configured administrator credentials. Admin rights enforced by API. Favorites and compare remain browser-local in both modes.

## Bitrix24
Create a dedicated incoming webhook with CRM scope and enter its base HTTPS URL in .env (never commit it). Start web and wait for /api/health to return ok, then run `docker compose --profile crm up -d worker`. The transactional outbox stores pending leads and the worker calls crm.lead.add. This is a one-way integration; CRM-side status sync is not implemented. For uncertain delivery outcomes, manual reconciliation is required. A real webhook has not been tested.

## Architecture
- docs/: GitHub Pages front end, semantic HTML, CSS Grid, vanilla JavaScript, Leaflet + OSM tiles, offline schematic fallback.
- backend/: FastAPI, PostgreSQL schema, seeded sample listings, PBKDF2 password hashes, hashed expiring bearer sessions, role authorization, CRM outbox.
- tests/: Node smoke test: local links, listing count, mortgage and comparison logic.

```sh
node tests/check.cjs
python -m compileall backend
```

## Data and imagery
All listings, prices and coordinates are synthetic. Remote Unsplash images are illustrative references, not property-specific photos; fallback artwork is local. Plans are SVG conceptual zoning diagrams, not measured drawings. External image and map service availability depends on network.

## Before production
Configure TLS, rate limiting, secret management, verified email, password recovery, retention/deletion policy, consent and security review, backup, monitoring, image licensing/credits and genuine measured floorplans. The demo is not a production real-estate service. Server requires an external host; GitHub Pages does not execute Python.
