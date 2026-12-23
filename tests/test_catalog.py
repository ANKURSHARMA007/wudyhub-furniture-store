import base64
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server as storefront


class CatalogApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_root = storefront.ROOT
        self.old_database = storefront.DATABASE
        self.old_username = storefront.ADMIN_USERNAME
        self.old_password = storefront.ADMIN_PASSWORD
        storefront.ROOT = Path(self.temp.name)
        storefront.DATABASE = storefront.ROOT / "test.sqlite3"
        storefront.ADMIN_USERNAME = "catalog-test"
        storefront.ADMIN_PASSWORD = "catalog-test-password"
        (storefront.ROOT / "assets").mkdir()
        shutil.copytree(
            self.old_root / "assets" / "products",
            storefront.ROOT / "assets" / "products",
        )
        shutil.copy2(self.old_root / "catalog-admin.html", storefront.ROOT / "catalog-admin.html")
        storefront.initialize_database()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), storefront.StoreHandler)
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        storefront.ROOT = self.old_root
        storefront.DATABASE = self.old_database
        storefront.ADMIN_USERNAME = self.old_username
        storefront.ADMIN_PASSWORD = self.old_password
        self.temp.cleanup()

    def request(self, method, path, payload=None, authenticated=True, origin=None):
        headers = {}
        if authenticated:
            credentials = base64.b64encode(b"catalog-test:catalog-test-password").decode("ascii")
            headers["Authorization"] = f"Basic {credentials}"
        if method in ("POST", "PUT", "DELETE"):
            headers["Origin"] = origin or self.base
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        request = Request(f"{self.base}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=3) as response:
                body = response.read()
                return response.status, self.decode_body(body)
        except HTTPError as error:
            body = error.read()
            return error.code, self.decode_body(body)

    @staticmethod
    def decode_body(body):
        if not body:
            return {}
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {"body": body.decode("utf-8", errors="replace")}

    def insert_order(self, order_id, payment_status, items):
        with storefront.database_connection() as connection:
            with connection:
                connection.execute("""
                    INSERT INTO orders
                    (order_id, customer_name, customer_email, customer_phone, pin_code, address,
                     city, state, items_json, delivery, subtotal, shipping, amount, payment_status, created_at)
                    VALUES (?, 'Customer Name', 'customer@example.com', '9876543210', '560001',
                            '12 Sample Road', 'Bengaluru', 'Karnataka', ?, 'standard', 8490, 599,
                            9089, ?, 1700000000)
                """, (order_id, json.dumps(items), payment_status))

    def test_seed_catalog_and_deletions_survive_reinitialization(self):
        status, data = self.request("GET", "/api/catalog", authenticated=False)
        self.assertEqual(status, 200)
        self.assertEqual(len(data["products"]), 8)
        self.assertEqual(data["products"][0]["price"], 8490)

        status, _ = self.request("DELETE", "/api/admin/products/home-library-bookshelf")
        self.assertEqual(status, 200)
        status, result = self.request("POST", "/api/admin/categories", {
            "name": "Temporary category", "description": "", "position": 10,
        })
        self.assertEqual(status, 201, result)
        storefront.initialize_database()

        _, data = self.request("GET", "/api/admin/catalog")
        self.assertNotIn("home-library-bookshelf", [product["id"] for product in data["products"]])
        self.assertIn("temporary-category", [category["id"] for category in data["categories"]])

    def test_category_product_crud_and_ordered_multiple_images(self):
        status, category = self.request("POST", "/api/admin/categories", {
            "name": "Kitchen & dining", "description": "Useful pieces", "position": 8,
        })
        self.assertEqual(status, 201, category)
        self.assertEqual(category["id"], "kitchen-dining")

        images = [
            {"url": "/assets/products/two-shelf-side-table.svg", "alt": "Side table front"},
            {"url": "/assets/products/open-storage-rack.svg", "alt": "Side table detail"},
        ]
        status, product = self.request("POST", "/api/admin/products", {
            "name": "Modular Stool", "categoryId": category["id"], "shortDescription": "Oak finish",
            "description": "A detailed description.", "price": 12500, "position": 0,
            "active": True, "featured": False, "isNew": True, "bestseller": False, "images": images,
            "stockQuantity": 5,
            "specifications": [
                {"label": "Dimensions", "value": "120 x 45 x 180 cm (W x D x H)"},
                {"label": "Material", "value": "Solid mango wood"},
            ],
        })
        self.assertEqual(status, 201, product)

        status, data = self.request("GET", "/api/admin/catalog")
        self.assertEqual(status, 200)
        created = next(item for item in data["products"] if item["id"] == product["id"])
        self.assertEqual([image["alt"] for image in created["images"]], ["Side table front", "Side table detail"])
        self.assertEqual(created["specifications"], [
            {"label": "Dimensions", "value": "120 x 45 x 180 cm (W x D x H)"},
            {"label": "Material", "value": "Solid mango wood"},
        ])
        self.assertEqual(created["stockQuantity"], 5)
        self.assertEqual(created["availableQuantity"], 5)
        self.assertTrue(created["isNew"])

        status, _ = self.request("PUT", f"/api/admin/products/{product['id']}", {
            "name": "Modular Stool", "categoryId": category["id"], "shortDescription": "Updated finish",
            "description": "Updated details.", "price": 13200, "position": 2,
            "active": True, "featured": True, "isNew": False, "bestseller": False, "images": images[::-1],
            "specifications": [{"label": "Finish", "value": "Natural oak"}],
            "stockQuantity": 4,
        })
        self.assertEqual(status, 200)
        _, public_data = self.request("GET", "/api/catalog", authenticated=False)
        updated = next(item for item in public_data["products"] if item["id"] == product["id"])
        self.assertEqual(updated["price"], 13200)
        self.assertEqual(updated["images"][0]["alt"], "Side table detail")
        self.assertEqual(updated["specifications"], [{"label": "Finish", "value": "Natural oak"}])
        self.assertTrue(updated["inStock"])

        status, error = self.request("PUT", f"/api/admin/products/{product['id']}", {
            "name": "Modular Stool", "categoryId": category["id"], "shortDescription": "Updated finish",
            "description": "Updated details.", "price": 13200, "position": 2,
            "active": True, "featured": True, "isNew": False, "bestseller": False, "images": images,
            "stockQuantity": -1,
        })
        self.assertEqual(status, 400)
        self.assertIn("Stock quantity", error["error"])

        status, error = self.request("DELETE", f"/api/admin/categories/{category['id']}")
        self.assertEqual(status, 409)
        self.assertIn("products", error["error"])
        status, _ = self.request("DELETE", f"/api/admin/products/{product['id']}")
        self.assertEqual(status, 200)
        status, _ = self.request("DELETE", f"/api/admin/categories/{category['id']}")
        self.assertEqual(status, 200)

    def test_product_specifications_require_complete_unique_pairs(self):
        status, category = self.request("POST", "/api/admin/categories", {
            "name": "Specification checks", "description": "", "position": 9,
        })
        self.assertEqual(status, 201)
        base_product = {
            "name": "Specification Sample", "categoryId": category["id"], "shortDescription": "",
            "description": "", "price": 1000, "position": 0, "active": True,
            "featured": False, "isNew": False, "bestseller": False, "images": [],
        }
        for specifications, message in (
            ([{"label": "Material", "value": ""}], "both a name and value"),
            ([{"label": "Material", "value": "Wood"}, {"label": "material", "value": "Metal"}], "unique"),
        ):
            status, error = self.request("POST", "/api/admin/products", {
                **base_product, "specifications": specifications,
            })
            self.assertEqual(status, 400)
            self.assertIn(message, error["error"])

    def test_existing_catalog_products_migrate_with_empty_specifications(self):
        storefront.DATABASE = Path(self.temp.name) / "legacy_catalog.sqlite3"
        with storefront.database_connection() as connection:
            with connection:
                connection.execute("""
                    CREATE TABLE catalog_categories (
                        id TEXT PRIMARY KEY, name TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0
                    )
                """)
                connection.execute("""
                    INSERT INTO catalog_categories VALUES ('bookshelves', 'Bookshelves', '', 0)
                """)
                connection.execute("""
                    CREATE TABLE catalog_products (
                        id TEXT PRIMARY KEY, name TEXT NOT NULL, category_id TEXT NOT NULL,
                        short_description TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
                        price INTEGER NOT NULL CHECK(price > 0), featured INTEGER NOT NULL DEFAULT 0,
                        is_new INTEGER NOT NULL DEFAULT 0, bestseller INTEGER NOT NULL DEFAULT 0,
                        active INTEGER NOT NULL DEFAULT 1, position INTEGER NOT NULL DEFAULT 0,
                        created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
                        FOREIGN KEY(category_id) REFERENCES catalog_categories(id) ON UPDATE CASCADE
                    )
                """)
                connection.execute("""
                    INSERT INTO catalog_products
                    VALUES ('legacy-shelf', 'Legacy Shelf', 'bookshelves', '', '', 1000, 0, 0, 0, 1, 0, 1, 1)
                """)

        storefront.initialize_database()
        status, data = self.request("GET", "/api/catalog", authenticated=False)
        self.assertEqual(status, 200)
        legacy = next(product for product in data["products"] if product["id"] == "legacy-shelf")
        self.assertEqual(legacy["specifications"], [])
        self.assertFalse(legacy["inStock"])
        status, admin_data = self.request("GET", "/api/admin/catalog")
        self.assertEqual(status, 200)
        migrated = next(product for product in admin_data["products"] if product["id"] == "legacy-shelf")
        self.assertEqual(migrated["stockQuantity"], 0)
        self.assertEqual(migrated["reservedQuantity"], 0)

    def test_inventory_is_reserved_then_committed_or_released_once(self):
        product_id = "home-library-bookshelf"
        with storefront.database_connection() as connection:
            with connection:
                connection.execute(
                    "UPDATE catalog_products SET stock_quantity = 3 WHERE id = ?", (product_id,)
                )

        def order(order_id, quantity):
            return {
                "order_id": order_id,
                "customer_name": "Inventory Customer",
                "customer_email": "inventory@example.com",
                "customer_phone": "9876543210",
                "pin_code": "560001",
                "address": "12 Sample Road",
                "city": "Bengaluru",
                "state": "Karnataka",
                "items_json": json.dumps([{
                    "id": product_id, "name": "Home Library Bookshelf",
                    "unitPrice": 8490, "quantity": quantity,
                }]),
                "delivery": "standard",
                "subtotal": 8490 * quantity,
                "shipping": 0,
                "amount": 8490 * quantity,
                "payment_status": "ACTIVE",
                "created_at": 1700000000,
            }

        items = [{"id": product_id, "quantity": 2}]
        storefront.save_order(order("ff_inventory_paid_123", 2), items)
        with storefront.database_connection() as connection:
            stock = connection.execute(
                "SELECT stock_quantity, reserved_quantity FROM catalog_products WHERE id = ?",
                (product_id,),
            ).fetchone()
        self.assertEqual(tuple(stock), (3, 2))
        _, catalog_data = self.request("GET", "/api/admin/catalog")
        managed_product = next(item for item in catalog_data["products"] if item["id"] == product_id)
        status, error = self.request("PUT", f"/api/admin/products/{product_id}", {
            "name": managed_product["name"], "categoryId": managed_product["categoryId"],
            "shortDescription": managed_product["shortDescription"], "description": managed_product["description"],
            "price": managed_product["price"], "position": managed_product["position"],
            "active": managed_product["active"], "featured": managed_product["featured"],
            "isNew": managed_product["isNew"], "bestseller": managed_product["bestseller"],
            "images": managed_product["images"], "specifications": managed_product["specifications"],
            "stockQuantity": 1,
        })
        self.assertEqual(status, 400)
        self.assertIn("reserved", error["error"])
        status, error = self.request("DELETE", f"/api/admin/products/{product_id}")
        self.assertEqual(status, 409)
        self.assertIn("reserved", error["error"])
        with self.assertRaises(storefront.InventoryUnavailable):
            storefront.save_order(order("ff_inventory_blocked_123", 2), items)

        storefront.update_order_status("ff_inventory_paid_123", "PAID")
        storefront.update_order_status("ff_inventory_paid_123", "PAID")
        with storefront.database_connection() as connection:
            stock = connection.execute(
                "SELECT stock_quantity, reserved_quantity FROM catalog_products WHERE id = ?",
                (product_id,),
            ).fetchone()
            saved = connection.execute(
                "SELECT inventory_status FROM orders WHERE order_id = ?",
                ("ff_inventory_paid_123",),
            ).fetchone()
        self.assertEqual(tuple(stock), (1, 0))
        self.assertEqual(saved["inventory_status"], "committed")

    def test_expired_reservations_release_and_late_payment_requires_review(self):
        product_id = "home-library-bookshelf"
        with storefront.database_connection() as connection:
            with connection:
                connection.execute(
                    "UPDATE catalog_products SET stock_quantity = 2 WHERE id = ?", (product_id,)
                )

        def create_reserved_order(order_id):
            items = [{"id": product_id, "quantity": 2}]
            order = {
                "order_id": order_id,
                "customer_name": "Inventory Customer",
                "customer_email": f"{order_id}@example.com",
                "customer_phone": "9876543210",
                "pin_code": "560001",
                "address": "12 Sample Road",
                "city": "Bengaluru",
                "state": "Karnataka",
                "items_json": json.dumps([{
                    "id": product_id, "name": "Home Library Bookshelf",
                    "unitPrice": 8490, "quantity": 2,
                }]),
                "delivery": "standard",
                "subtotal": 16980,
                "shipping": 0,
                "amount": 16980,
                "payment_status": "ACTIVE",
                "created_at": 1700000000,
            }
            storefront.save_order(order, items)

        create_reserved_order("ff_inventory_expired_123")
        storefront.update_order_status("ff_inventory_expired_123", "EXPIRED")
        create_reserved_order("ff_inventory_second_123")
        storefront.update_order_status("ff_inventory_expired_123", "PAID")
        with storefront.database_connection() as connection:
            stock = connection.execute(
                "SELECT stock_quantity, reserved_quantity FROM catalog_products WHERE id = ?",
                (product_id,),
            ).fetchone()
            saved = connection.execute(
                "SELECT payment_status, inventory_status FROM orders WHERE order_id = ?",
                ("ff_inventory_expired_123",),
            ).fetchone()
        self.assertEqual(tuple(stock), (2, 2))
        self.assertEqual(saved["payment_status"], "PAID")
        self.assertEqual(saved["inventory_status"], "needs_review")

    def test_legacy_pending_order_deducts_stock_when_payment_is_verified(self):
        product_id = "home-library-bookshelf"
        with storefront.database_connection() as connection:
            with connection:
                connection.execute(
                    "UPDATE catalog_products SET stock_quantity = 2 WHERE id = ?", (product_id,)
                )
        self.insert_order("ff_legacy_pending_123", "ACTIVE", [{"id": product_id, "quantity": 1}])

        storefront.update_order_status("ff_legacy_pending_123", "PAID")
        storefront.update_order_status("ff_legacy_pending_123", "PAID")

        with storefront.database_connection() as connection:
            stock = connection.execute(
                "SELECT stock_quantity, reserved_quantity FROM catalog_products WHERE id = ?",
                (product_id,),
            ).fetchone()
            saved = connection.execute(
                "SELECT inventory_status FROM orders WHERE order_id = ?",
                ("ff_legacy_pending_123",),
            ).fetchone()
        self.assertEqual(tuple(stock), (1, 0))
        self.assertEqual(saved["inventory_status"], "committed")

    def test_checkout_rejects_reserved_stock_before_starting_another_payment(self):
        product_id = "home-library-bookshelf"
        with storefront.database_connection() as connection:
            with connection:
                connection.execute(
                    "UPDATE catalog_products SET stock_quantity = 1 WHERE id = ?", (product_id,)
                )

        class FakeCashfreeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            @staticmethod
            def read():
                return b'{"payment_session_id":"session_test"}'

        payload = {
            "name": "Checkout Customer",
            "email": "checkout@example.com",
            "phone": "9876543210",
            "pinCode": "560001",
            "address": "12 Sample Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "delivery": "standard",
            "items": [{"id": product_id, "quantity": 1}],
        }
        with patch.object(storefront, "configured", return_value=True), \
                patch.dict(os.environ, {
                    "CASHFREE_CLIENT_ID": "test-client",
                    "CASHFREE_CLIENT_SECRET": "test-secret",
                }), \
                patch.object(storefront, "urlopen", return_value=FakeCashfreeResponse()) as cashfree_request:
            status, created = self.request("POST", "/api/create-order", payload)
            self.assertEqual(status, 200, created)
            status, error = self.request("POST", "/api/create-order", payload)

        self.assertEqual(status, 409)
        self.assertIn("0 unit(s)", error["error"])
        self.assertEqual(cashfree_request.call_count, 1)
        with storefront.database_connection() as connection:
            stock = connection.execute(
                "SELECT stock_quantity, reserved_quantity FROM catalog_products WHERE id = ?",
                (product_id,),
            ).fetchone()
            order = connection.execute(
                "SELECT inventory_status FROM orders WHERE order_id = ?", (created["orderId"],)
            ).fetchone()
        self.assertEqual(tuple(stock), (1, 1))
        self.assertEqual(order["inventory_status"], "reserved")

    def test_admin_auth_origin_and_uploaded_image_lifecycle(self):
        status, _ = self.request("GET", "/admin/catalog", authenticated=False)
        self.assertEqual(status, 401)
        status, _ = self.request("GET", "/admin/catalog")
        self.assertEqual(status, 200)
        status, _ = self.request("GET", "/api/admin/catalog", authenticated=False)
        self.assertEqual(status, 401)
        status, error = self.request(
            "POST", "/api/admin/categories", {"name": "Blocked"}, origin="https://attacker.invalid",
        )
        self.assertEqual(status, 403)
        self.assertIn("blocked", error["error"])

        png = base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDAT\x08\xd7c\xf8\x0f"
            b"\x00\x01\x01\x01\x00\x18\xdd\x8d\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        ).decode("ascii")
        status, uploaded = self.request("POST", "/api/admin/product-images", {
            "type": "image/png", "data": png,
        })
        self.assertEqual(status, 201, uploaded)
        image_path = storefront.ROOT / uploaded["url"].lstrip("/")
        self.assertTrue(image_path.is_file())

        status, category = self.request("POST", "/api/admin/categories", {
            "name": "Uploads", "description": "", "position": 10,
        })
        self.assertEqual(status, 201)
        status, product = self.request("POST", "/api/admin/products", {
            "name": "Uploaded sample", "categoryId": category["id"], "shortDescription": "",
            "description": "", "price": 1, "position": 0, "active": True,
            "featured": False, "isNew": False, "bestseller": False,
            "images": [{"url": uploaded["url"], "alt": "Uploaded sample"}],
        })
        self.assertEqual(status, 201)
        status, _ = self.request("DELETE", f"/api/admin/products/{product['id']}")
        self.assertEqual(status, 200)
        self.assertFalse(image_path.exists())

        status, error = self.request("POST", "/api/admin/product-images", {
            "type": "image/svg+xml", "data": "PHN2Zy8+",
        })
        self.assertEqual(status, 400)
        self.assertIn("PNG, JPEG, or WebP", error["error"])

    def test_orders_are_protected_and_paid_fulfilment_updates_persist(self):
        self.insert_order("ff_paid_test_123", "PAID", [
            {"id": "home-library-bookshelf", "name": "Home Library Bookshelf", "unitPrice": 8490, "quantity": 1},
        ])
        self.insert_order("ff_pending_test_123", "ACTIVE", [
            {"id": "home-library-bookshelf", "quantity": 1},
        ])

        status, _ = self.request("GET", "/api/admin/orders", authenticated=False)
        self.assertEqual(status, 401)
        status, result = self.request("GET", "/api/admin/orders?limit=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(result["orders"]), 2)
        paid = next(order for order in result["orders"] if order["order_id"] == "ff_paid_test_123")
        self.assertEqual(paid["items"][0]["name"], "Home Library Bookshelf")
        self.assertNotIn("items_json", paid)
        self.assertEqual(paid["fulfillment_status"], "unfulfilled")

        status, error = self.request("PUT", "/api/admin/orders/ff_pending_test_123", {
            "fulfillmentStatus": "processing", "trackingNumber": "", "trackingUrl": "",
        })
        self.assertEqual(status, 409)
        self.assertIn("paid", error["error"])

        status, error = self.request("PUT", "/api/admin/orders/ff_paid_test_123", {
            "fulfillmentStatus": "shipped", "trackingNumber": "TRACK-123",
            "trackingUrl": "javascript:alert(1)",
        })
        self.assertEqual(status, 400)
        self.assertIn("HTTPS", error["error"])
        status, error = self.request("PUT", "/api/admin/orders/ff_paid_test_123", {
            "fulfillmentStatus": "unknown", "trackingNumber": "", "trackingUrl": "",
        })
        self.assertEqual(status, 400)
        self.assertIn("fulfilment status", error["error"])

        status, updated = self.request("PUT", "/api/admin/orders/ff_paid_test_123", {
            "fulfillmentStatus": "shipped", "trackingNumber": "TRACK-123",
            "trackingUrl": "https://carrier.example/track/TRACK-123",
        })
        self.assertEqual(status, 200, updated)
        status, result = self.request("GET", "/api/admin/orders?limit=100")
        self.assertEqual(status, 200)
        paid = next(order for order in result["orders"] if order["order_id"] == "ff_paid_test_123")
        self.assertEqual(paid["fulfillment_status"], "shipped")
        self.assertEqual(paid["tracking_number"], "TRACK-123")
        self.assertEqual(paid["tracking_url"], "https://carrier.example/track/TRACK-123")

    def test_order_migration_preserves_existing_order_and_snapshots_catalog_items(self):
        storefront.DATABASE = Path(self.temp.name) / "legacy.sqlite3"
        with storefront.database_connection() as connection:
            with connection:
                connection.execute("""
                    CREATE TABLE orders (
                        order_id TEXT PRIMARY KEY, customer_name TEXT NOT NULL, customer_email TEXT NOT NULL,
                        customer_phone TEXT NOT NULL, pin_code TEXT NOT NULL, address TEXT NOT NULL,
                        city TEXT NOT NULL, state TEXT NOT NULL, items_json TEXT NOT NULL, delivery TEXT NOT NULL,
                        subtotal INTEGER NOT NULL, shipping INTEGER NOT NULL, amount INTEGER NOT NULL,
                        payment_status TEXT NOT NULL, created_at INTEGER NOT NULL
                    )
                """)
                connection.execute("""
                    INSERT INTO orders VALUES ('legacy-order-123', 'Legacy Customer', 'legacy@example.com',
                        '9876543210', '560001', 'Legacy Address', 'Bengaluru', 'Karnataka',
                        '[{"id":"home-library-bookshelf","quantity":1}]', 'standard', 8490, 599, 9089, 'PAID', 100)
                """)
        storefront.initialize_database()
        status, result = self.request("GET", "/api/admin/orders")
        self.assertEqual(status, 200)
        order = result["orders"][0]
        self.assertEqual(order["order_id"], "legacy-order-123")
        self.assertEqual(order["fulfillment_status"], "unfulfilled")
        self.assertEqual(order["items"][0]["name"], "Home Library Bookshelf")


if __name__ == "__main__":
    unittest.main()
