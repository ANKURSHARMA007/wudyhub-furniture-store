"""HTTP-level end-to-end checks for the storefront and admin flows.

All tests use an isolated SQLite database and mocked payment/message providers.
"""

import base64
import json
import os
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server as storefront


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, *_args):
        return self.payload


class StorefrontEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_database = storefront.DATABASE
        self.old_values = {
            name: getattr(storefront, name)
            for name in (
                "CASHFREE_ENV", "CASHFREE_BASE",
                "ADMIN_USERNAME", "ADMIN_PASSWORD", "PREFERENCES_SECRET", "PUBLIC_BASE_URL",
                "BREVO_API_KEY", "BREVO_SENDER_EMAIL", "BREVO_SENDER_NAME",
                "BREVO_EMAIL_FEEDBACK_LIST_ID", "BREVO_EMAIL_MARKETING_LIST_ID",
                "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID",
                "WHATSAPP_TEMPLATE_NAME", "WHATSAPP_TEMPLATE_LANGUAGE",
            )
        }
        storefront.DATABASE = Path(self.temp.name) / "e2e.sqlite3"
        storefront.ADMIN_USERNAME = "e2e-admin"
        storefront.ADMIN_PASSWORD = "e2e-admin-password"
        storefront.PREFERENCES_SECRET = "e2e-only-preferences-secret"
        storefront.PUBLIC_BASE_URL = "https://store.example.test"
        storefront.BREVO_API_KEY = ""
        storefront.BREVO_SENDER_EMAIL = ""
        storefront.BREVO_SENDER_NAME = ""
        storefront.BREVO_EMAIL_FEEDBACK_LIST_ID = ""
        storefront.BREVO_EMAIL_MARKETING_LIST_ID = ""
        storefront.WHATSAPP_ACCESS_TOKEN = ""
        storefront.WHATSAPP_PHONE_NUMBER_ID = ""
        storefront.WHATSAPP_TEMPLATE_NAME = ""
        storefront.initialize_database()
        with closing(storefront.database_connection()) as connection:
            with connection:
                connection.execute("UPDATE catalog_products SET stock_quantity = 100, reserved_quantity = 0")
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), storefront.StoreHandler)
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        storefront.DATABASE = self.old_database
        for name, value in self.old_values.items():
            setattr(storefront, name, value)
        self.temp.cleanup()

    def request(self, method, path, payload=None, authenticated=False, raw_body=None, extra_headers=None):
        headers = dict(extra_headers or {})
        if authenticated:
            token = base64.b64encode(b"e2e-admin:e2e-admin-password").decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        if method in ("POST", "PUT", "DELETE"):
            headers.setdefault("Origin", self.base)
        body = raw_body
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")
        req = Request(f"{self.base}{path}", data=body, headers=headers, method=method)
        try:
            with urlopen(req, timeout=3) as response:
                content = response.read()
                return response.status, self.decode(content), response.headers
        except HTTPError as error:
            content = error.read()
            return error.code, self.decode(content), error.headers

    @staticmethod
    def decode(content):
        if not content:
            return {}
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content.decode("utf-8", errors="replace")

    def paid_customer(self, consent=True):
        """Create a real app order over HTTP, then have mocked Cashfree confirm payment."""
        storefront.CASHFREE_ENV = "sandbox"
        storefront.CASHFREE_BASE = "https://cashfree.invalid/pg"
        payload = {
            "name": "E2E Customer", "email": "e2e.customer@example.com", "phone": "9876543210",
            "pinCode": "560001", "address": "12 Test Road", "city": "Bengaluru", "state": "Karnataka",
            "delivery": "standard", "items": [{"id": "home-library-bookshelf", "quantity": 1}],
            "emailFeedback": consent, "whatsappFeedback": consent,
            "emailMarketing": consent, "whatsappMarketing": consent,
        }
        with patch.dict(os.environ, {"CASHFREE_CLIENT_ID": "test-id", "CASHFREE_CLIENT_SECRET": "test-secret"}), \
                patch.object(storefront, "configured", return_value=True), \
                patch.object(storefront, "urlopen", return_value=FakeResponse({"payment_session_id": "fake-session"})):
            status, created, _ = self.request("POST", "/api/create-order", payload)
        self.assertEqual(status, 200, created)
        order_id = created["orderId"]

        def cashfree_status(request, timeout=20):
            self.assertEqual(request.full_url, f"https://cashfree.invalid/pg/orders/{order_id}")
            return FakeResponse({
                "order_id": order_id, "order_status": "PAID", "order_amount": created["amount"],
                "order_currency": "INR",
            })

        with patch.dict(os.environ, {"CASHFREE_CLIENT_ID": "test-id", "CASHFREE_CLIENT_SECRET": "test-secret"}), \
                patch.object(storefront, "configured", return_value=True), \
                patch.object(storefront, "urlopen", side_effect=cashfree_status):
            status, paid, _ = self.request("GET", f"/api/orders/{order_id}")
        self.assertEqual(status, 200, paid)
        self.assertEqual(paid["status"], "PAID")
        return order_id

    def test_customer_checkout_payment_inventory_delivery_and_admin_fulfillment(self):
        status, quote, _ = self.request("POST", "/api/delivery/quote", {"pinCode": "560001", "subtotal": 26000})
        self.assertEqual(status, 200)
        self.assertFalse(quote["serviceabilityConfirmed"])
        self.assertEqual(quote["options"][0]["fee"], 0)
        self.assertEqual(quote["options"][1]["fee"], 1299)
        self.assertEqual(self.request("POST", "/api/delivery/quote", {"pinCode": "123", "subtotal": 0})[0], 400)

        order_id = self.paid_customer()
        with closing(storefront.database_connection()) as connection:
            order = connection.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            customer = connection.execute("SELECT * FROM customers WHERE email_normalized = ?", ("e2e.customer@example.com",)).fetchone()
            stock = connection.execute("SELECT stock_quantity, reserved_quantity FROM catalog_products WHERE id = ?", ("home-library-bookshelf",)).fetchone()
        self.assertEqual(order["payment_status"], "PAID")
        self.assertEqual(order["inventory_status"], "committed")
        self.assertEqual(tuple(stock), (99, 0))
        self.assertEqual(customer["order_count"], 1)
        self.assertTrue(customer["email_feedback_opt_in"])
        self.assertTrue(customer["whatsapp_feedback_opt_in"])
        self.assertTrue(customer["email_marketing_opt_in"])
        self.assertTrue(customer["whatsapp_marketing_opt_in"])

        status, denied, headers = self.request("GET", "/api/admin/orders")
        self.assertEqual(status, 401)
        self.assertIn("Basic", headers.get("WWW-Authenticate", ""))
        status, result, _ = self.request("GET", "/api/admin/orders", authenticated=True)
        self.assertEqual(status, 200)
        saved_order = next(item for item in result["orders"] if item["order_id"] == order_id)
        self.assertEqual(saved_order["items"][0]["name"], "Home Library Bookshelf")

        status, updated, _ = self.request("PUT", f"/api/admin/orders/{order_id}", {
            "fulfillmentStatus": "shipped", "trackingNumber": "E2E-TRACK-1",
            "trackingUrl": "https://carrier.example.test/track/E2E-TRACK-1",
        }, authenticated=True)
        self.assertEqual(status, 200, updated)
        status, result, _ = self.request("GET", "/api/admin/orders", authenticated=True)
        self.assertEqual(status, 200)
        saved_order = next(item for item in result["orders"] if item["order_id"] == order_id)
        self.assertEqual(saved_order["fulfillment_status"], "shipped")
        self.assertEqual(saved_order["tracking_number"], "E2E-TRACK-1")

    def test_customer_newsletter_preferences_csv_consent_and_admin_dashboard(self):
        status, result, _ = self.request("POST", "/api/subscribe", {
            "email": "newsletter@example.com", "email_marketing_opt_in": True,
        })
        self.assertEqual(status, 200)
        self.assertTrue(result["saved"])
        self.assertEqual(self.request("POST", "/api/subscribe", {
            "email": "unconsented@example.com", "email_marketing_opt_in": False,
        })[0], 400)

        order_id = self.paid_customer()
        with closing(storefront.database_connection()) as connection:
            customer = connection.execute("SELECT id FROM customers WHERE email_normalized = ?", ("e2e.customer@example.com",)).fetchone()
        token = storefront.preferences_token(customer["id"])
        status, preferences, _ = self.request("GET", f"/api/preferences?token={token}")
        self.assertEqual(status, 200)
        self.assertTrue(preferences["email_marketing_opt_in"])
        status, saved, _ = self.request("POST", "/api/preferences", {
            "token": token, "email_feedback_opt_in": True, "whatsapp_feedback_opt_in": False,
            "email_marketing_opt_in": False, "whatsapp_marketing_opt_in": True,
        })
        self.assertEqual(status, 200)
        self.assertTrue(saved["saved"])
        self.assertEqual(self.request("GET", "/api/preferences?token=bad.token")[0], 401)
        with closing(storefront.database_connection()) as connection:
            customer = connection.execute("SELECT * FROM customers WHERE id = ?", (customer["id"],)).fetchone()
            changes = connection.execute("SELECT COUNT(*) FROM consent_log WHERE customer_id = ?", (customer["id"],)).fetchone()[0]
        self.assertFalse(customer["email_marketing_opt_in"])
        self.assertFalse(customer["whatsapp_feedback_opt_in"])
        self.assertGreaterEqual(changes, 6)

        csv_payload = {
            "csv": "full_name,email,phone,email_marketing_opt_in,consent_source,consent_date\n"
                   "Imported Customer,imported@example.com,9876543211,yes,web signup,2026-01-02\n"
                   "No Proof,no-proof@example.com,9876543212,yes,,\n"
        }
        status, imported, _ = self.request("POST", "/api/admin/import", csv_payload, authenticated=True)
        self.assertEqual(status, 200, imported)
        self.assertEqual(imported["imported"], 2)
        self.assertEqual(imported["optedIn"], 1)
        self.assertEqual(imported["skipped"], 1)
        status, overview, _ = self.request("GET", "/api/admin/overview", authenticated=True)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(overview["stats"]["customers"], 3)
        self.assertEqual(self.request("GET", "/admin")[0], 401)
        status, admin_html, _ = self.request("GET", "/admin", authenticated=True)
        self.assertEqual(status, 200)
        self.assertIn("Customer manager", admin_html)

    def test_admin_catalog_crud_public_pages_and_customer_product_discovery(self):
        status, root_html, _ = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("theme-toggle", root_html)
        status, category_html, _ = self.request("GET", "/catalog/bookshelves")
        self.assertEqual(status, 200)
        self.assertIn('src="/catalog-page.js"', category_html)
        status, product_html, _ = self.request("GET", "/product/home-library-bookshelf")
        self.assertEqual(status, 200)
        self.assertIn("catalog-content", product_html)
        status, catalog, _ = self.request("GET", "/api/catalog")
        self.assertEqual(status, 200)
        self.assertIn("home-library-bookshelf", [item["id"] for item in catalog["products"]])

        status, category, _ = self.request("POST", "/api/admin/categories", {
            "name": "E2E Living Room", "description": "Furniture for shared spaces", "position": 20,
        }, authenticated=True)
        self.assertEqual(status, 201, category)
        product_payload = {
            "name": "E2E Sideboard", "categoryId": category["id"], "shortDescription": "Walnut finish",
            "description": "Full product description for the customer page.", "price": 18400,
            "position": 1, "active": True, "featured": True, "isNew": False,
            "bestseller": False, "stockQuantity": 8,
            "images": [{"url": "/assets/products/everyday-storage-cabinet.svg", "alt": "Sideboard front"}],
            "specifications": [{"label": "Dimensions", "value": "120 × 40 × 80 cm"}, {"label": "Material", "value": "Engineered wood"}],
        }
        status, product, _ = self.request("POST", "/api/admin/products", product_payload, authenticated=True)
        self.assertEqual(status, 201, product)
        status, data, _ = self.request("GET", "/api/catalog")
        self.assertEqual(status, 200)
        created = next(item for item in data["products"] if item["id"] == product["id"])
        self.assertEqual(created["specifications"][0]["label"], "Dimensions")
        self.assertTrue(created["inStock"])
        self.assertEqual(self.request("GET", f"/catalog/{category['id']}")[0], 200)
        self.assertEqual(self.request("GET", f"/product/{product['id']}")[0], 200)

        product_payload.update({"price": 19000, "description": "Updated full details."})
        status, _, _ = self.request("PUT", f"/api/admin/products/{product['id']}", product_payload, authenticated=True)
        self.assertEqual(status, 200)
        status, data, _ = self.request("GET", "/api/catalog")
        changed = next(item for item in data["products"] if item["id"] == product["id"])
        self.assertEqual(changed["price"], 19000)
        self.assertEqual(changed["description"], "Updated full details.")
        self.assertEqual(self.request("DELETE", f"/api/admin/products/{product['id']}", authenticated=True)[0], 200)
        self.assertEqual(self.request("DELETE", f"/api/admin/categories/{category['id']}", authenticated=True)[0], 200)

        denied = self.request("POST", "/api/admin/categories", {"name": "Blocked Category"}, authenticated=True, extra_headers={"Origin": "https://attacker.invalid"})
        self.assertEqual(denied[0], 403)

    def test_admin_email_and_whatsapp_campaigns_use_only_opted_in_channels_and_purpose(self):
        self.paid_customer(consent=True)
        storefront.BREVO_API_KEY = "mock-api-key"
        storefront.BREVO_SENDER_EMAIL = "shop@example.test"
        storefront.BREVO_SENDER_NAME = "Wudyhub"
        storefront.BREVO_EMAIL_FEEDBACK_LIST_ID = "101"
        storefront.BREVO_EMAIL_MARKETING_LIST_ID = "102"
        storefront.WHATSAPP_ACCESS_TOKEN = "mock-whatsapp-token"
        storefront.WHATSAPP_PHONE_NUMBER_ID = "mock-phone-id"
        storefront.WHATSAPP_TEMPLATE_NAME = "approved_template"

        with patch.object(storefront.StoreHandler, "send_brevo_campaign", return_value=9876) as send_email:
            status, email_result, _ = self.request("POST", "/api/admin/campaign", {
                "channel": "email", "campaignType": "offers", "subject": "Weekend offer",
                "message": "A test offer for opted-in customers.",
            }, authenticated=True)
        self.assertEqual(status, 200, email_result)
        self.assertEqual(email_result["status"], "scheduled")
        self.assertEqual(email_result["recipients"], 1)
        self.assertEqual(send_email.call_args.args[1:], ("offers", "Weekend offer", "A test offer for opted-in customers.", "102"))

        with patch.object(storefront.StoreHandler, "send_whatsapp_template", return_value="wamid.e2e") as send_whatsapp:
            status, whatsapp_result, _ = self.request("POST", "/api/admin/campaign", {
                "channel": "whatsapp", "campaignType": "feedback", "message": "How is your new bookshelf working out?",
            }, authenticated=True)
        self.assertEqual(status, 200, whatsapp_result)
        self.assertEqual(whatsapp_result["sent"], 1)
        self.assertEqual(send_whatsapp.call_count, 1)

        # Revoke marketing consent. A later marketing campaign must not select this customer.
        with closing(storefront.database_connection()) as connection:
            customer = connection.execute("SELECT id FROM customers WHERE email_normalized = ?", ("e2e.customer@example.com",)).fetchone()
        token = storefront.preferences_token(customer["id"])
        self.request("POST", "/api/preferences", {
            "token": token, "email_feedback_opt_in": True, "whatsapp_feedback_opt_in": True,
            "email_marketing_opt_in": False, "whatsapp_marketing_opt_in": False,
        })
        with patch.object(storefront.StoreHandler, "send_brevo_campaign") as send_email:
            status, result, _ = self.request("POST", "/api/admin/campaign", {
                "channel": "email", "campaignType": "sale", "subject": "Sale",
                "message": "A sale message for opted-in customers.",
            }, authenticated=True)
        self.assertEqual(status, 400)
        self.assertIn("No customers are opted in", result["error"])
        send_email.assert_not_called()


if __name__ == "__main__":
    unittest.main()
