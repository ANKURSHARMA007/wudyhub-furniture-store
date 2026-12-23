# Wudyhub end-to-end test cases

## Run the automated HTTP flows

From the project directory, run:

```sh
python3 -m unittest discover -s tests -v
```

`test_storefront_e2e.py` exercises real HTTP routes against a temporary SQLite database. Cashfree, Brevo, and WhatsApp calls are mocked; the suite does not charge a card, send an email, send a WhatsApp message, or modify `store.sqlite3`. `test_catalog.py` adds catalogue, image-upload, stock-reservation, and order-migration coverage.

The browser checks below cover visual behavior and third-party sandbox handoffs that the HTTP suite cannot reliably automate in this environment.

## Customer storefront

| ID | Scenario | Steps | Expected result |
| --- | --- | --- | --- |
| C-01 | Homepage and navigation | Open `/`; use Shop by category, room links, and header navigation. | Homepage renders; each category link opens its matching `/catalog/<category-id>` page. |
| C-02 | Category catalogue | Open each category page and `/catalog`. | Only active products appear in the correct category; product title, image, price, and specifications match the admin catalogue. Empty categories show a clear empty state. |
| C-03 | Product details | Open a product from a category page, search results, or featured carousel. | `/product/<product-id>` displays its gallery, short and full description, price, specifications, category breadcrumb, and related products. Thumbnails change the main image. |
| C-04 | Cart persistence | Add products from home, category, and detail pages. Change quantities, remove a line, refresh, and open the bag. | Bag count and subtotal stay in sync across pages and refreshes; `/?bag=1` opens the bag; quantity changes update the total. |
| C-05 | Browse and motion | Wait for the featured carousel to advance; use arrows and touch swipe; hover/focus it. Scroll through the page. | Slides advance and controls work; autoplay pauses during interaction; reveal and hover effects remain subtle. Reduced-motion preference disables nonessential motion. |
| C-06 | Device theme | Open with device appearance set to light, then dark. Change the device preference while the site is open. | With no manual choice, the store follows the device setting. Theme control switches theme and can return to device mode; a manual choice survives reload. |
| C-07 | Search and saved items | Search by product/category; save and unsave a product; refresh. | Search results link to product detail pages; saved items and count persist. |
| C-08 | Delivery quote | Enter a valid six-digit PIN; try an invalid PIN; compare standard and express options. | Valid PIN returns preview options and fees; invalid format is rejected; the page does not claim courier serviceability is confirmed. |
| C-09 | Consent choices | Open checkout and grant only one channel/purpose at a time. Complete a sandbox order. | Feedback and offers consent are separate and optional; order details persist; only checked permissions are recorded after payment is verified. |
| C-10 | Payment success | With Cashfree sandbox enabled, complete a successful sandbox payment and return to the site. | The server verifies payment status; the order becomes paid, stock is committed once, and the customer/order are visible to admin. |
| C-11 | Payment failure/cancel | Start sandbox checkout and cancel or use a failed test payment. | Order is not marked paid; reserved stock is released for an expired/failed order; no customer is counted as a paid customer. |
| C-12 | Newsletter | Submit a valid email with the opt-in checked; try without consent. | Confirmed signup is stored with email marketing consent; no-consent submission is rejected; duplicate signup does not create duplicate customer rows. |
| C-13 | Preference management | Open a customer preferences link; toggle each permission; submit; reload. Try an invalid token. | Choices persist independently and are logged; invalid links cannot read or change a customer record. |

## Admin flows

| ID | Scenario | Steps | Expected result |
| --- | --- | --- | --- |
| A-01 | Admin authentication | Open `/admin` and `/admin/catalog` without credentials, with invalid credentials, and with configured credentials. | Unauthenticated/invalid requests receive an authentication challenge; valid credentials open the customer and catalogue managers. |
| A-02 | Customer dashboard | Open customer manager and refresh after signup, paid checkout, and CSV import. | Counts and customer contact/consent/order data reflect the database; protected API data is not available without admin authentication. |
| A-03 | Customer CSV import | Import valid email/phone rows, invalid addresses, duplicates, and opt-in fields with/without source and date evidence. | Valid rows import; duplicate customer identity does not duplicate records; only opt-ins with consent source and date become eligible; invalid rows are counted/skipped. |
| A-04 | Category CRUD | Create, edit, and remove an unused category. Attempt to remove one that still has products. | Changes persist and appear on the storefront; a category containing products cannot be deleted until those products are moved or removed. |
| A-05 | Product CRUD | Create a product with description, price, stock, specs, and multiple images; edit it; deactivate/delete it. | Changes persist; public pages show active product details; inactive products are hidden; image order and alternative text are preserved. |
| A-06 | Inventory protection | Reserve stock through checkout; try lowering stock below reserved units; then expire or pay the order. | Admin cannot reduce stock below reservations; expiry releases reservations; successful payment commits inventory once; overselling is rejected. |
| A-07 | Order fulfillment | Open paid and unpaid orders. Update a paid order through processing, ready to ship, shipped, delivered, and on hold; enter tracking data. | Only paid orders can move through fulfillment; supported statuses and HTTPS tracking links persist and display to admin. |
| A-08 | Email campaign review | Select feedback vs offers/sales; inspect audience count; submit and confirm using mocked/staging Brevo. | Audience is limited to opted-in email contacts for the selected purpose; admin confirmation is required; campaign status and recipient count are recorded. |
| A-09 | WhatsApp campaign review | Select feedback vs marketing; use a mocked/staging approved template. | Only matching opted-in WhatsApp contacts are targeted; template/API failures are logged; campaign is not sent when credentials/template are missing. |
| A-10 | Consent revocation | Revoke a customer’s permission, then preview/send a later campaign. | The revoked customer is excluded from that channel/purpose; other independent permissions remain unchanged. |
| A-11 | Admin request security | Submit an admin write request without authentication and with a foreign Origin. | Request is rejected; no catalogue, order, or campaign data changes. |

## Safe test setup

- Use the automated suite’s temporary database for repeatable checks.
- Use only Cashfree sandbox credentials and test cards for a browser payment run.
- Mock Brevo and WhatsApp APIs or use provider test audiences and approved test templates; never select a real customer audience during testing.
- Before any live payment or campaign, confirm the configured provider mode, recipients, consent, and campaign content in the admin review step.
