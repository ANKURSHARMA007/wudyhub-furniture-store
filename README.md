# Wudyhub furniture store preview

A furniture storefront preview with category and product pages, a SQLite-backed catalogue and customer list, Cashfree checkout integration, inventory tracking, and an authenticated admin area.

## Run locally

1. Copy `.env.example` to `.env` and set a private local admin username/password.
2. Add Cashfree sandbox credentials to `.env` to test checkout. Keep provider secrets in `.env` only.
3. Start the Python server:

   ```sh
   python3 server.py
   ```

4. Open `http://localhost:4173`. The customer manager is at `/admin`; catalogue management is at `/admin/catalog`.

## Tests

Run the automated HTTP integration and end-to-end checks with:

```sh
python3 -m unittest discover -s tests -v
```

These tests use a temporary database and mock external payment, email, and WhatsApp providers. The browser checklist is in [tests/E2E-TEST-PLAN.md](tests/E2E-TEST-PLAN.md).

## Deploy on Render

This repository includes a `render.yaml` Blueprint for a free demo deployment. In the Render dashboard, create a new Blueprint and connect this GitHub repository. Render will prompt you for the admin username and password; use unique credentials and keep all provider secrets in Render's environment settings.

The demo uses Cashfree sandbox mode. Add sandbox credentials in Render's environment settings to test checkout. Never use production payment credentials with this free demo.

Render's free web services spin down when idle and have ephemeral filesystems. This app stores its SQLite database locally, so orders, customers, inventory, and catalog changes can be lost after a restart, spin-down, or redeploy. Use this setup only for a demo with test data. For real customer data, move to a persistent database or a paid Render service with a persistent disk. Do not commit `.env` or `store.sqlite3`.
