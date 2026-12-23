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

## Deployment note

GitHub can hold the source and test history. GitHub Pages only serves static files; this site needs its Python server for checkout, customer records, inventory, admin APIs, and messaging. For a working online test environment, deploy the Python server to a Python-capable host and configure its secrets and database separately. Do not commit `.env` or `store.sqlite3`.
