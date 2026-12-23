# Payments and delivery setup

The preview uses Cashfree Hosted Checkout. The browser asks this server to create an order; the Cashfree secret stays on the server. The server stores delivery details in a local SQLite database and checks the order status with Cashfree after the customer returns. Stock is reserved while payment is pending, committed after verified payment, and released when Cashfree confirms an expired or cancelled order. Keep `store.sqlite3` private; it contains customer contact and delivery details.

## Enable Cashfree sandbox checkout

1. Create a Cashfree merchant account and generate sandbox API keys in its dashboard.
2. Copy `.env.example` to `.env` and enter the sandbox client ID and secret.
3. Start the preview with `python3 server.py` and use Cashfree sandbox test payments.

Do not put the secret in `index.html`, `script.js`, or any other browser file. Do not send it in chat or commit `.env`.

## Go live later

Use production keys only after Cashfree has activated the merchant account. Set `CASHFREE_ENV=production`, set `PUBLIC_BASE_URL` to the public HTTPS store URL, and whitelist that domain in Cashfree. Configure Cashfree to send payment webhooks to `https://your-domain/api/cashfree/webhook`. The endpoint verifies Cashfree's signature and rechecks the order status before updating the local order record. Cashfree requires orders to be created server side and recommends confirming payment status through its server API before fulfilment.

## Delivery

The preview offers standard and express delivery. Its fees and delivery windows are sample values in `server.py`; edit the `DELIVERY` settings and free-delivery threshold to match your policy before accepting real orders. The PIN-code endpoint checks the six-digit format only. It does not yet query a courier for serviceability, live shipping rates, labels, or tracking. Connect your courier account or fulfil manually after confirming each address before treating delivery as guaranteed.

Products, categories, prices, visibility, stock levels, product images, and product specifications are stored in the local SQLite database. Sign in at `/admin` and use **Manage catalogue** or open `/admin/catalog` to add, edit, hide, or remove categories and products. Set the accurate stock-on-hand count for every product before selling; new and migrated products default to zero stock and remain unavailable until updated. Checkout validates current prices and stock on the server and reserves units atomically, preventing concurrent orders from selling the same last unit. Up to eight PNG, JPEG, or WebP images (5 MB each) and up to 30 named specifications per product are supported. Specifications such as dimensions, material, finish, and care instructions appear in product details. Keep the Cashfree webhook configured for reliable payment updates; reservations release when a payment order is verified as expired or cancelled. A paid order that cannot be matched to available stock is flagged for manual review. For a public launch, move catalogue and order records to a managed database with access control and backups rather than relying on the local preview database.

## Customer records, consent and campaigns

Paid orders and email newsletter signups are stored in `store.sqlite3`. Customers can grant separate email or WhatsApp permission for feedback and for offers/sales at checkout. The `/admin` customer manager is protected by `ADMIN_USERNAME` and `ADMIN_PASSWORD`; use its CSV importer for existing customers. Imported contacts remain opted out unless each permission has a matching `consent_source` and `consent_date`.

Customers can change their choices from a signed `/preferences?token=...` link. Set a long random `PREFERENCES_SECRET` and your public HTTPS site in `PUBLIC_BASE_URL` before sending campaigns. The local database is the source of truth for consent; campaigns select only the chosen channel and purpose. The manager requires a final confirmation before contacting anyone.

For email campaigns, create two separate contact lists in Brevo, one for feedback and one for marketing, then add their IDs to `BREVO_EMAIL_FEEDBACK_LIST_ID` and `BREVO_EMAIL_MARKETING_LIST_ID`. Create a text contact attribute named `PREFERENCES_URL`; verify your sender/domain. Campaigns synchronize only the eligible list members and use Brevo's email campaign API with unsubscribe support. Configure the Meta WhatsApp Cloud API token, phone number ID, and an approved template containing one body placeholder `{{1}}` for WhatsApp campaigns. Keep all provider keys in `.env`; never place them in browser code or send them in chat.

Provider APIs and policy references: [Brevo create campaign](https://developers.brevo.com/reference/create-email-campaign), [Brevo send campaign](https://developers.brevo.com/reference/send-email-campaign-now), [Meta WhatsApp Business Policy](https://whatsappbusiness.com/policy/).
