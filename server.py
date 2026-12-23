"""Local furniture store preview with server-side Cashfree order creation."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen
from contextlib import closing
import base64
import csv
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
import uuid


ROOT = Path(__file__).resolve().parent


def load_dotenv():
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$", raw_line)
        if match and match.group(1) not in os.environ:
            os.environ[match.group(1)] = match.group(2).strip("'\"")


load_dotenv()
PORT = int(os.environ.get("PORT", "4173"))
HOST = os.environ.get("HOST", "127.0.0.1")
API_VERSION = os.environ.get("CASHFREE_API_VERSION", "2026-01-01")
CASHFREE_ENV = "production" if os.environ.get("CASHFREE_ENV") == "production" else "sandbox"
CASHFREE_BASE = "https://api.cashfree.com/pg" if CASHFREE_ENV == "production" else "https://sandbox.cashfree.com/pg"
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
DATABASE = ROOT / "store.sqlite3"
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
PREFERENCES_SECRET = os.environ.get("PREFERENCES_SECRET", "")
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
BREVO_SENDER_EMAIL = os.environ.get("BREVO_SENDER_EMAIL", "")
BREVO_SENDER_NAME = os.environ.get("BREVO_SENDER_NAME", "")
BREVO_EMAIL_FEEDBACK_LIST_ID = os.environ.get("BREVO_EMAIL_FEEDBACK_LIST_ID", "")
BREVO_EMAIL_MARKETING_LIST_ID = os.environ.get("BREVO_EMAIL_MARKETING_LIST_ID", "")
WHATSAPP_ACCESS_TOKEN = os.environ.get("WHATSAPP_ACCESS_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_GRAPH_VERSION = os.environ.get("WHATSAPP_GRAPH_VERSION", "v27.0")
WHATSAPP_TEMPLATE_NAME = os.environ.get("WHATSAPP_TEMPLATE_NAME", "")
WHATSAPP_TEMPLATE_LANGUAGE = os.environ.get("WHATSAPP_TEMPLATE_LANGUAGE", "en")
FULFILLMENT_STATUSES = {
    "unfulfilled": "Unfulfilled",
    "processing": "Processing",
    "ready_to_ship": "Ready to ship",
    "shipped": "Shipped",
    "delivered": "Delivered",
    "on_hold": "On hold",
}
INITIAL_CATEGORIES = (
    ("bookshelves", "Bookshelves", "Give every book a home", 0),
    ("desks", "Study desks", "A better place to focus", 1),
    ("wardrobes", "Wardrobes", "Make space for your day", 2),
    ("tables", "Tables", "Small tables, big help", 3),
    ("storage", "TV units & storage", "Keep the everyday tidy", 4),
)
INITIAL_PRODUCTS = (
    ("home-library-bookshelf", "Home Library Bookshelf", "bookshelves", "6-tier · White", 8490, 1, 0, 1, 1, 0, "/assets/products/home-library-bookshelf.svg"),
    ("compact-study-desk", "Compact Study Desk", "desks", "Open storage · Oak", 6990, 1, 0, 0, 1, 1, "/assets/products/compact-study-desk.svg"),
    ("everyday-wardrobe", "Everyday Wardrobe", "wardrobes", "2-door · White & walnut", 14990, 1, 0, 0, 1, 2, "/assets/products/everyday-wardrobe.svg"),
    ("two-shelf-side-table", "Two-Shelf Side Table", "tables", "Compact storage · White", 2490, 1, 0, 0, 1, 3, "/assets/products/two-shelf-side-table.svg"),
    ("tree-bookshelf", "Tree Bookshelf", "bookshelves", "3-tier · White", 2990, 0, 1, 0, 1, 4, "/assets/products/tree-bookshelf.svg"),
    ("open-storage-rack", "Open Storage Rack", "storage", "3-tier · White", 4490, 0, 1, 0, 1, 5, "/assets/products/open-storage-rack.svg"),
    ("study-desk-with-hutch", "Study Desk with Hutch", "desks", "Compact · White", 8990, 0, 1, 0, 1, 6, "/assets/products/study-desk-hutch.svg"),
    ("everyday-storage-cabinet", "Everyday Storage Cabinet", "storage", "Closed storage · Walnut", 7490, 0, 1, 0, 1, 7, "/assets/products/everyday-storage-cabinet.svg"),
)
DELIVERY = {
    "standard": {"fee": 599, "label": "Standard delivery"},
    "express": {"fee": 1299, "label": "Express delivery"},
}
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}


def configured():
    return bool(os.environ.get("CASHFREE_CLIENT_ID") and os.environ.get("CASHFREE_CLIENT_SECRET"))


def database_connection():
    connection = sqlite3.connect(DATABASE, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with closing(database_connection()) as connection:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                customer_email TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                pin_code TEXT NOT NULL,
                address TEXT NOT NULL,
                city TEXT NOT NULL,
                state TEXT NOT NULL,
                items_json TEXT NOT NULL,
                delivery TEXT NOT NULL,
                subtotal INTEGER NOT NULL,
                shipping INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                payment_status TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                email_feedback_opt_in INTEGER NOT NULL DEFAULT 0,
                whatsapp_feedback_opt_in INTEGER NOT NULL DEFAULT 0,
                email_marketing_opt_in INTEGER NOT NULL DEFAULT 0,
                whatsapp_marketing_opt_in INTEGER NOT NULL DEFAULT 0
                )
            """)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(orders)")}
            for column in ("email_feedback_opt_in", "whatsapp_feedback_opt_in", "email_marketing_opt_in", "whatsapp_marketing_opt_in"):
                if column not in columns:
                    connection.execute(f"ALTER TABLE orders ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")
            for column, definition in (
                ("fulfillment_status", "TEXT NOT NULL DEFAULT 'unfulfilled'"),
                ("tracking_number", "TEXT"),
                ("tracking_url", "TEXT"),
                ("fulfillment_updated_at", "INTEGER"),
                ("inventory_status", "TEXT NOT NULL DEFAULT 'not_tracked'"),
            ):
                if column not in columns:
                    connection.execute(f"ALTER TABLE orders ADD COLUMN {column} {definition}")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS customers (
                    id INTEGER PRIMARY KEY,
                    lookup_key TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    email TEXT,
                    email_normalized TEXT,
                    phone TEXT,
                    email_feedback_opt_in INTEGER NOT NULL DEFAULT 0,
                    whatsapp_feedback_opt_in INTEGER NOT NULL DEFAULT 0,
                    email_marketing_opt_in INTEGER NOT NULL DEFAULT 0,
                    whatsapp_marketing_opt_in INTEGER NOT NULL DEFAULT 0,
                    consent_source TEXT NOT NULL DEFAULT 'unknown',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    last_order_at INTEGER,
                    order_count INTEGER NOT NULL DEFAULT 0
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS customers_email_index ON customers(email_normalized)")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS customer_orders (
                    id INTEGER PRIMARY KEY,
                    customer_id INTEGER NOT NULL,
                    order_id TEXT NOT NULL UNIQUE,
                    paid_at INTEGER NOT NULL,
                    FOREIGN KEY(customer_id) REFERENCES customers(id)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS consent_log (
                    id INTEGER PRIMARY KEY,
                    customer_id INTEGER NOT NULL,
                    channel TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    granted INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    changed_at INTEGER NOT NULL,
                    FOREIGN KEY(customer_id) REFERENCES customers(id)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS campaigns (
                    id INTEGER PRIMARY KEY,
                    channel TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    subject TEXT,
                    message TEXT NOT NULL,
                    recipient_count INTEGER NOT NULL,
                    sent_count INTEGER NOT NULL,
                    failed_count INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS campaign_messages (
                    id INTEGER PRIMARY KEY,
                    campaign_id INTEGER NOT NULL,
                    customer_id INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    provider_message_id TEXT,
                    error TEXT,
                    created_at INTEGER NOT NULL,
                    UNIQUE(campaign_id, customer_id),
                    FOREIGN KEY(campaign_id) REFERENCES campaigns(id),
                    FOREIGN KEY(customer_id) REFERENCES customers(id)
                )
            """)
            campaign_columns = {row["name"] for row in connection.execute("PRAGMA table_info(campaigns)")}
            if "provider_campaign_id" not in campaign_columns:
                connection.execute("ALTER TABLE campaigns ADD COLUMN provider_campaign_id TEXT")
            if "send_status" not in campaign_columns:
                connection.execute("ALTER TABLE campaigns ADD COLUMN send_status TEXT NOT NULL DEFAULT 'sent'")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS catalog_categories (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    position INTEGER NOT NULL DEFAULT 0
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS catalog_products (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category_id TEXT NOT NULL,
                    short_description TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    specifications_json TEXT NOT NULL DEFAULT '[]',
                    price INTEGER NOT NULL CHECK(price > 0),
                    stock_quantity INTEGER NOT NULL DEFAULT 0,
                    reserved_quantity INTEGER NOT NULL DEFAULT 0,
                    featured INTEGER NOT NULL DEFAULT 0,
                    is_new INTEGER NOT NULL DEFAULT 0,
                    bestseller INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    position INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY(category_id) REFERENCES catalog_categories(id) ON UPDATE CASCADE
                )
            """)
            catalog_product_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(catalog_products)")
            }
            if "specifications_json" not in catalog_product_columns:
                connection.execute(
                    "ALTER TABLE catalog_products ADD COLUMN specifications_json TEXT NOT NULL DEFAULT '[]'"
                )
            for column in ("stock_quantity", "reserved_quantity"):
                if column not in catalog_product_columns:
                    connection.execute(
                        f"ALTER TABLE catalog_products ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0"
                    )
            connection.execute("""
                CREATE TABLE IF NOT EXISTS catalog_product_images (
                    id INTEGER PRIMARY KEY,
                    product_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    alt_text TEXT NOT NULL DEFAULT '',
                    position INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(product_id, url),
                    FOREIGN KEY(product_id) REFERENCES catalog_products(id) ON DELETE CASCADE
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS catalog_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            seed_catalog = connection.execute(
                "SELECT 1 FROM catalog_meta WHERE key = 'initial-catalog-seeded'"
            ).fetchone() is None
            if seed_catalog:
                for category in INITIAL_CATEGORIES:
                    connection.execute(
                        "INSERT OR IGNORE INTO catalog_categories (id, name, description, position) VALUES (?, ?, ?, ?)",
                        category,
                    )
                now = int(time.time())
                for product in INITIAL_PRODUCTS:
                    product_id, name, category_id, short_description, price, featured, is_new, bestseller, active, position, image_url = product
                    connection.execute("""
                        INSERT OR IGNORE INTO catalog_products
                        (id, name, category_id, short_description, price, featured, is_new, bestseller, active, position, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (product_id, name, category_id, short_description, price, featured, is_new, bestseller, active, position, now, now))
                    connection.execute("""
                        INSERT OR IGNORE INTO catalog_product_images (product_id, url, alt_text, position)
                        VALUES (?, ?, ?, 0)
                    """, (product_id, image_url, f"{name} product illustration"))
                connection.execute(
                    "INSERT INTO catalog_meta (key, value) VALUES ('initial-catalog-seeded', 'true')"
                )
            paid_orders = connection.execute("SELECT * FROM orders WHERE payment_status = 'PAID'").fetchall()
            for order in paid_orders:
                upsert_paid_customer(connection, dict(order))
    try:
        DATABASE.chmod(0o600)
    except OSError:
        pass


def catalog_slug(value):
    normalized = value.strip().lower().encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    return slug[:60].rstrip("-")


def catalog_image_path(url):
    if not isinstance(url, str):
        raise ValueError("Each product image must have a local image URL.")
    if not re.fullmatch(r"/assets/(?:products/[a-z0-9-]+\.svg|product-uploads/[a-f0-9]{32}\.(?:png|jpg|webp))", url):
        raise ValueError("Product images must be uploaded to this store.")
    root = ROOT.resolve()
    image_path = (root / url.lstrip("/")).resolve()
    if root not in image_path.parents or not image_path.is_file():
        raise ValueError("One of the selected product images is no longer available.")
    return image_path


def catalog_images_from_payload(values, product_name):
    if not isinstance(values, list) or len(values) > 8:
        raise ValueError("Add up to eight product images.")
    images = []
    seen = set()
    for position, value in enumerate(values):
        if not isinstance(value, dict):
            raise ValueError("Each product image must include a URL and alt text.")
        url = value.get("url")
        catalog_image_path(url)
        if url in seen:
            raise ValueError("A product image cannot be added more than once.")
        seen.add(url)
        alt_text = value.get("alt", "")
        if not isinstance(alt_text, str):
            raise ValueError("Image descriptions must be text.")
        images.append((url, alt_text.strip()[:160] or f"{product_name} product image", position))
    return images


def catalog_payload(include_inactive=False):
    with closing(database_connection()) as connection:
        categories = connection.execute(
            "SELECT id, name, description, position FROM catalog_categories ORDER BY position, name"
        ).fetchall()
        query = """
            SELECT id, name, category_id, short_description, description, price,
                   specifications_json, stock_quantity, reserved_quantity,
                   featured, is_new, bestseller, active, position
            FROM catalog_products
        """
        if not include_inactive:
            query += " WHERE active = 1"
        query += " ORDER BY position, name"
        product_rows = connection.execute(query).fetchall()
        images_by_product = {}
        product_ids = [row["id"] for row in product_rows]
        if product_ids:
            placeholders = ",".join("?" for _ in product_ids)
            image_rows = connection.execute(
                f"SELECT product_id, url, alt_text, position FROM catalog_product_images WHERE product_id IN ({placeholders}) ORDER BY position, id",
                product_ids,
            ).fetchall()
            for image in image_rows:
                images_by_product.setdefault(image["product_id"], []).append({
                    "url": image["url"],
                    "alt": image["alt_text"],
                })
    products = []
    for row in product_rows:
        product = dict(row)
        product["categoryId"] = product.pop("category_id")
        product["shortDescription"] = product.pop("short_description")
        product["specifications"] = json.loads(product.pop("specifications_json"))
        stock_quantity = product.pop("stock_quantity")
        reserved_quantity = product.pop("reserved_quantity")
        available_quantity = max(0, stock_quantity - reserved_quantity)
        if include_inactive:
            product["stockQuantity"] = stock_quantity
            product["reservedQuantity"] = reserved_quantity
            product["availableQuantity"] = available_quantity
        else:
            product["inStock"] = available_quantity > 0
        for field in ("featured", "is_new", "bestseller", "active"):
            product[field] = bool(product[field])
        product["isNew"] = product.pop("is_new")
        product["images"] = images_by_product.get(product["id"], [])
        products.append(product)
    return {
        "categories": [dict(row) for row in categories],
        "products": products,
    }


def prune_unreferenced_product_images(urls):
    upload_prefix = "/assets/product-uploads/"
    for url in set(urls):
        if not isinstance(url, str) or not url.startswith(upload_prefix):
            continue
        with closing(database_connection()) as connection:
            referenced = connection.execute(
                "SELECT 1 FROM catalog_product_images WHERE url = ? LIMIT 1", (url,)
            ).fetchone()
        if referenced is None:
            try:
                catalog_image_path(url).unlink()
            except (FileNotFoundError, ValueError):
                pass


class InventoryUnavailable(Exception):
    pass


INVENTORY_RELEASE_STATUSES = frozenset({"EXPIRED", "TERMINATED", "CANCELLED", "FAILED"})


def save_order(order, items):
    with closing(database_connection()) as connection:
        with connection:
            for item in items:
                quantity = item["quantity"]
                result = connection.execute("""
                    UPDATE catalog_products
                    SET reserved_quantity = reserved_quantity + ?
                    WHERE id = ? AND active = 1
                        AND stock_quantity - reserved_quantity >= ?
                """, (quantity, item["id"], quantity))
                if result.rowcount != 1:
                    raise InventoryUnavailable
            order["inventory_status"] = "reserved"
            columns = ", ".join(order.keys())
            placeholders = ", ".join("?" for _ in order)
            connection.execute(f"INSERT INTO orders ({columns}) VALUES ({placeholders})", tuple(order.values()))
    try:
        DATABASE.chmod(0o600)
    except OSError:
        pass


def transition_order_inventory(connection, order, status):
    inventory_status = order["inventory_status"]
    should_commit = status == "PAID" and (
        inventory_status in ("reserved", "released")
        or inventory_status == "not_tracked" and order["payment_status"] != "PAID"
    )
    should_release = status in INVENTORY_RELEASE_STATUSES and inventory_status == "reserved"
    if not should_commit and not should_release:
        return inventory_status
    try:
        items = json.loads(order["items_json"])
    except json.JSONDecodeError:
        return "needs_review"
    if not isinstance(items, list):
        return "needs_review"
    connection.execute("SAVEPOINT inventory_transition")
    try:
        for item in items:
            if not isinstance(item, dict):
                raise InventoryUnavailable
            product_id = item.get("id")
            quantity = item.get("quantity")
            if not isinstance(product_id, str) or isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
                raise InventoryUnavailable
            if should_release:
                result = connection.execute("""
                    UPDATE catalog_products SET reserved_quantity = reserved_quantity - ?
                    WHERE id = ? AND reserved_quantity >= ?
                """, (quantity, product_id, quantity))
            elif inventory_status == "reserved":
                result = connection.execute("""
                    UPDATE catalog_products
                    SET stock_quantity = stock_quantity - ?, reserved_quantity = reserved_quantity - ?
                    WHERE id = ? AND stock_quantity >= ? AND reserved_quantity >= ?
                """, (quantity, quantity, product_id, quantity, quantity))
            else:
                result = connection.execute("""
                    UPDATE catalog_products SET stock_quantity = stock_quantity - ?
                    WHERE id = ? AND stock_quantity - reserved_quantity >= ?
                """, (quantity, product_id, quantity))
            if result.rowcount != 1:
                raise InventoryUnavailable
        connection.execute("RELEASE SAVEPOINT inventory_transition")
    except InventoryUnavailable:
        connection.execute("ROLLBACK TO SAVEPOINT inventory_transition")
        connection.execute("RELEASE SAVEPOINT inventory_transition")
        return "needs_review"
    return "released" if should_release else "committed"


def update_order_status(order_id, status):
    status = status.upper() if isinstance(status, str) else "UNKNOWN"
    with closing(database_connection()) as connection:
        with connection:
            order = connection.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            if order is None:
                return
            if order["payment_status"] == "PAID" and status != "PAID":
                return
            if order["payment_status"] in INVENTORY_RELEASE_STATUSES and status == "ACTIVE":
                return
            inventory_status = transition_order_inventory(connection, order, status)
            connection.execute(
                "UPDATE orders SET payment_status = ?, inventory_status = ? WHERE order_id = ?",
                (status, inventory_status, order_id),
            )
            if status == "PAID" and order["payment_status"] != "PAID":
                upsert_paid_customer(connection, dict(order))


def fetch_cashfree_order(order_id):
    request = Request(
        f"{CASHFREE_BASE}/orders/{order_id}",
        headers={
            "Accept": "application/json",
            "x-api-version": API_VERSION,
            "x-client-id": os.environ["CASHFREE_CLIENT_ID"],
            "x-client-secret": os.environ["CASHFREE_CLIENT_SECRET"],
        },
        method="GET",
    )
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


CONSENT_FIELDS = {
    ("email", "feedback"): "email_feedback_opt_in",
    ("whatsapp", "feedback"): "whatsapp_feedback_opt_in",
    ("email", "marketing"): "email_marketing_opt_in",
    ("whatsapp", "marketing"): "whatsapp_marketing_opt_in",
}


def upsert_paid_customer(connection, order):
    known_order = connection.execute("SELECT customer_id FROM customer_orders WHERE order_id = ?", (order.get("order_id"),)).fetchone()
    if known_order:
        return known_order["customer_id"]
    email = (order.get("customer_email") or "").strip()
    email_normalized = email.lower() or None
    phone = re.sub(r"\D", "", order.get("customer_phone") or "") or None
    lookup_key = f"email:{email_normalized}" if email_normalized else f"phone:{phone}"
    now = int(time.time())
    current = connection.execute("SELECT * FROM customers WHERE lookup_key = ?", (lookup_key,)).fetchone()
    if current is None:
        connection.execute("""
            INSERT INTO customers (lookup_key, full_name, email, email_normalized, phone, consent_source, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'checkout', ?, ?)
        """, (lookup_key, order.get("customer_name") or "", email or None, email_normalized, phone, now, now))
        current = connection.execute("SELECT * FROM customers WHERE lookup_key = ?", (lookup_key,)).fetchone()
    customer_id = current["id"]
    for (channel, purpose), field in CONSENT_FIELDS.items():
        if int(order.get(field, 0) or 0) and not current[field]:
            connection.execute(f"UPDATE customers SET {field} = 1, consent_source = 'checkout', updated_at = ? WHERE id = ?", (now, customer_id))
            connection.execute("INSERT INTO consent_log (customer_id, channel, purpose, granted, source, changed_at) VALUES (?, ?, ?, 1, 'checkout', ?)", (customer_id, channel, purpose, now))
    inserted = connection.execute("INSERT OR IGNORE INTO customer_orders (customer_id, order_id, paid_at) VALUES (?, ?, ?)", (customer_id, order.get("order_id"), now)).rowcount
    connection.execute("""
        UPDATE customers SET full_name = ?, email = ?, email_normalized = ?, phone = ?, updated_at = ?,
            last_order_at = CASE WHEN ? THEN ? ELSE last_order_at END,
            order_count = order_count + ?
        WHERE id = ?
    """, (order.get("customer_name") or "", email or None, email_normalized, phone, now, inserted, now, inserted, customer_id))
    return customer_id


def set_customer_preferences(connection, customer_id, values, source):
    now = int(time.time())
    row = connection.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if row is None:
        return False
    for (channel, purpose), field in CONSENT_FIELDS.items():
        if field not in values:
            continue
        granted = 1 if bool(values[field]) else 0
        if granted != int(row[field]):
            connection.execute(f"UPDATE customers SET {field} = ?, consent_source = ?, updated_at = ? WHERE id = ?", (granted, source, now, customer_id))
            connection.execute("INSERT INTO consent_log (customer_id, channel, purpose, granted, source, changed_at) VALUES (?, ?, ?, ?, ?, ?)", (customer_id, channel, purpose, granted, source, now))
    return True


def preferences_token(customer_id):
    if not PREFERENCES_SECRET:
        return ""
    payload = base64.urlsafe_b64encode(str(customer_id).encode("utf-8")).decode("ascii").rstrip("=")
    signature = hmac.new(PREFERENCES_SECRET.encode("utf-8"), payload.encode("ascii"), "sha256").hexdigest()
    return f"{payload}.{signature}"


def customer_id_from_token(token):
    if not PREFERENCES_SECRET or not isinstance(token, str) or "." not in token:
        return None
    payload, signature = token.rsplit(".", 1)
    expected = hmac.new(PREFERENCES_SECRET.encode("utf-8"), payload.encode("ascii"), "sha256").hexdigest()
    if not hmac.compare_digest(expected, signature):
        return None
    try:
        customer_id = int(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return customer_id if customer_id > 0 else None


class StoreHandler(BaseHTTPRequestHandler):
    server_version = "FurniturePreview/1.0"

    def send_json(self, status, data):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self):
        raw = self.read_raw_body()
        try:
            return json.loads(raw or b"{}")
        except json.JSONDecodeError as exc:
            raise ValueError("Please send valid JSON.") from exc

    def read_raw_body(self):
        return self.read_raw_body_limit(32000)

    def read_raw_body_limit(self, limit):
        length = int(self.headers.get("Content-Length", "0"))
        if length > limit:
            raise ValueError("Request body is too large.")
        return self.rfile.read(length)

    @staticmethod
    def clean_text(value, limit=160):
        return value.strip()[:limit] if isinstance(value, str) else ""

    @staticmethod
    def catalog_text(value, label, limit, required=False):
        if not isinstance(value, str):
            raise ValueError(f"{label} must be text.")
        cleaned = value.strip()
        if required and not cleaned:
            raise ValueError(f"{label} is required.")
        if len(cleaned) > limit:
            raise ValueError(f"{label} must be {limit} characters or fewer.")
        return cleaned

    @staticmethod
    def catalog_position(value, fallback=0):
        if value is None:
            return fallback
        if isinstance(value, bool):
            raise ValueError("Position must be a whole number between 0 and 9999.")
        if isinstance(value, int):
            position = value
        elif isinstance(value, str) and re.fullmatch(r"\d{1,4}", value.strip()):
            position = int(value)
        else:
            raise ValueError("Position must be a whole number between 0 and 9999.") from None
        if position < 0 or position > 9999:
            raise ValueError("Position must be a whole number between 0 and 9999.")
        return position

    @staticmethod
    def catalog_stock_quantity(value, fallback=0):
        if value is None:
            return fallback
        if isinstance(value, bool):
            raise ValueError("Stock quantity must be a whole number from 0 to 1,000,000.")
        if isinstance(value, int):
            quantity = value
        elif isinstance(value, str) and re.fullmatch(r"\d{1,7}", value.strip()):
            quantity = int(value)
        else:
            raise ValueError("Stock quantity must be a whole number from 0 to 1,000,000.")
        if quantity < 0 or quantity > 1_000_000:
            raise ValueError("Stock quantity must be a whole number from 0 to 1,000,000.")
        return quantity

    @staticmethod
    def catalog_flag(value, field):
        if isinstance(value, bool):
            return int(value)
        if value in (0, 1):
            return int(value)
        raise ValueError(f"{field} must be enabled or disabled.")

    def require_admin(self):
        if not ADMIN_USERNAME or not ADMIN_PASSWORD:
            self.send_json(503, {"error": "Set ADMIN_USERNAME and ADMIN_PASSWORD in .env before opening the admin panel."})
            return False
        authorization = self.headers.get("Authorization", "")
        try:
            scheme, encoded = authorization.split(" ", 1)
            supplied = base64.b64decode(encoded, validate=True).decode("utf-8") if scheme.lower() == "basic" else ""
            username, password = supplied.split(":", 1)
        except (ValueError, UnicodeDecodeError):
            username, password = "", ""
        if hmac.compare_digest(username, ADMIN_USERNAME) and hmac.compare_digest(password, ADMIN_PASSWORD):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Furniture admin", charset="UTF-8"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def admin_overview(self):
        with closing(database_connection()) as connection:
            total = connection.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
            rows = connection.execute("SELECT * FROM customers ORDER BY updated_at DESC LIMIT 500").fetchall()
            stats = {"customers": total}
            for field in CONSENT_FIELDS.values():
                stats[field] = connection.execute(f"SELECT COUNT(*) FROM customers WHERE {field} = 1").fetchone()[0]
            order_count = connection.execute("SELECT COUNT(*) FROM orders WHERE payment_status = 'PAID'").fetchone()[0]
            campaign_rows = connection.execute("SELECT id, channel, purpose, recipient_count, sent_count, failed_count, created_at, send_status FROM campaigns ORDER BY id DESC LIMIT 20").fetchall()
        return self.send_json(200, {
            "stats": {**stats, "paidOrders": order_count},
            "customers": [dict(row) for row in rows],
            "campaigns": [dict(row) for row in campaign_rows],
            "providers": {
                "email": bool(BREVO_API_KEY and BREVO_SENDER_EMAIL and BREVO_SENDER_NAME and BREVO_EMAIL_FEEDBACK_LIST_ID and BREVO_EMAIL_MARKETING_LIST_ID),
                "whatsapp": bool(WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_TEMPLATE_NAME),
                "preferences": bool(PREFERENCES_SECRET),
            },
        })

    def admin_catalog(self):
        return self.send_json(200, catalog_payload(include_inactive=True))

    def admin_orders(self, query):
        from urllib.parse import parse_qs
        raw_limit = parse_qs(query).get("limit", ["100"])[0]
        if not re.fullmatch(r"\d{1,3}", raw_limit):
            return self.send_json(400, {"error": "Order list limit must be a number from 1 to 100."})
        limit = int(raw_limit)
        if limit < 1 or limit > 100:
            return self.send_json(400, {"error": "Order list limit must be a number from 1 to 100."})
        with closing(database_connection()) as connection:
            rows = connection.execute(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            catalog_names = {
                row["id"]: row["name"]
                for row in connection.execute("SELECT id, name FROM catalog_products")
            }
        orders = []
        for row in rows:
            order = dict(row)
            try:
                raw_items = json.loads(order["items_json"])
            except json.JSONDecodeError:
                return self.send_json(500, {"error": f"Saved item data for order {order['order_id']} is invalid."})
            if not isinstance(raw_items, list):
                return self.send_json(500, {"error": f"Saved item data for order {order['order_id']} is invalid."})
            items = []
            for item in raw_items:
                if not isinstance(item, dict):
                    return self.send_json(500, {"error": f"Saved item data for order {order['order_id']} is invalid."})
                product_id = item.get("id")
                items.append({
                    "id": product_id,
                    "name": item.get("name") or catalog_names.get(product_id) or product_id or "Product",
                    "quantity": item.get("quantity"),
                    "unitPrice": item.get("unitPrice", item.get("price")),
                })
            order["items"] = items
            order.pop("items_json", None)
            order["fulfillment_label"] = FULFILLMENT_STATUSES.get(order["fulfillment_status"], "Unfulfilled")
            orders.append(order)
        return self.send_json(200, {"orders": orders, "limit": limit})

    def update_admin_order(self, order_id):
        body = self.read_json()
        if not isinstance(body, dict):
            raise ValueError("Send order updates as an object.")
        fulfillment_status = body.get("fulfillmentStatus")
        if not isinstance(fulfillment_status, str) or fulfillment_status not in FULFILLMENT_STATUSES:
            raise ValueError("Choose a valid fulfilment status.")
        tracking_number = self.catalog_text(body.get("trackingNumber", ""), "Tracking number", 100)
        tracking_url = self.catalog_text(body.get("trackingUrl", ""), "Tracking URL", 500)
        if tracking_url:
            parsed_url = urlparse(tracking_url)
            if parsed_url.scheme != "https" or not parsed_url.netloc or parsed_url.username or parsed_url.password:
                raise ValueError("Tracking URL must be a valid HTTPS link without embedded credentials.")
        now = int(time.time())
        with closing(database_connection()) as connection:
            order = connection.execute(
                "SELECT payment_status FROM orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            if order is None:
                return self.send_json(404, {"error": "Order not found."})
            if order["payment_status"] != "PAID":
                return self.send_json(409, {"error": "Only paid orders can be moved through fulfilment."})
            with connection:
                connection.execute("""
                    UPDATE orders SET fulfillment_status = ?, tracking_number = ?, tracking_url = ?,
                        fulfillment_updated_at = ? WHERE order_id = ?
                """, (fulfillment_status, tracking_number or None, tracking_url or None, now, order_id))
        return self.send_json(200, {
            "orderId": order_id,
            "fulfillmentStatus": fulfillment_status,
            "trackingNumber": tracking_number,
            "trackingUrl": tracking_url,
            "updatedAt": now,
        })

    def public_catalog(self):
        return self.send_json(200, catalog_payload())

    def create_category(self):
        body = self.read_json()
        if not isinstance(body, dict):
            raise ValueError("Send category details as an object.")
        name = self.catalog_text(body.get("name"), "Category name", 80, required=True)
        description = self.catalog_text(body.get("description", ""), "Category description", 180)
        category_id = catalog_slug(name)
        if not category_id:
            raise ValueError("Category name must include letters or numbers.")
        with closing(database_connection()) as connection:
            with connection:
                position = self.catalog_position(body.get("position"), connection.execute(
                    "SELECT COALESCE(MAX(position) + 1, 0) FROM catalog_categories"
                ).fetchone()[0])
                try:
                    connection.execute(
                        "INSERT INTO catalog_categories (id, name, description, position) VALUES (?, ?, ?, ?)",
                        (category_id, name, description, position),
                    )
                except sqlite3.IntegrityError:
                    return self.send_json(409, {"error": "A category with this name already exists."})
        return self.send_json(201, {"id": category_id})

    def update_category(self, category_id):
        body = self.read_json()
        if not isinstance(body, dict):
            raise ValueError("Send category details as an object.")
        with closing(database_connection()) as connection:
            current = connection.execute(
                "SELECT * FROM catalog_categories WHERE id = ?", (category_id,)
            ).fetchone()
            if current is None:
                return self.send_json(404, {"error": "Category not found."})
            name = self.catalog_text(body.get("name"), "Category name", 80, required=True)
            description = self.catalog_text(body.get("description", ""), "Category description", 180)
            position = self.catalog_position(body.get("position"), current["position"])
            with connection:
                connection.execute(
                    "UPDATE catalog_categories SET name = ?, description = ?, position = ? WHERE id = ?",
                    (name, description, position, category_id),
                )
        return self.send_json(200, {"id": category_id})

    def delete_category(self, category_id):
        with closing(database_connection()) as connection:
            if connection.execute(
                "SELECT 1 FROM catalog_categories WHERE id = ?", (category_id,)
            ).fetchone() is None:
                return self.send_json(404, {"error": "Category not found."})
            if connection.execute(
                "SELECT 1 FROM catalog_products WHERE category_id = ? LIMIT 1", (category_id,)
            ).fetchone():
                return self.send_json(409, {"error": "Move or remove this category’s products before deleting it."})
            with connection:
                connection.execute("DELETE FROM catalog_categories WHERE id = ?", (category_id,))
        return self.send_json(200, {"deleted": category_id})

    def product_fields(self, body, current=None):
        if not isinstance(body, dict):
            raise ValueError("Send product details as an object.")
        name = self.catalog_text(body.get("name"), "Product name", 120, required=True)
        category_id = body.get("categoryId")
        if not isinstance(category_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", category_id):
            raise ValueError("Choose a valid product category.")
        short_description = self.catalog_text(body.get("shortDescription", ""), "Short description", 180)
        description = self.catalog_text(body.get("description", ""), "Product description", 4000)
        raw_specifications = body.get(
            "specifications",
            json.loads(current["specifications_json"]) if current else [],
        )
        if not isinstance(raw_specifications, list) or len(raw_specifications) > 30:
            raise ValueError("Add up to 30 product specifications.")
        specifications = []
        seen_specifications = set()
        for item in raw_specifications:
            if not isinstance(item, dict):
                raise ValueError("Each product specification needs a name and value.")
            label = self.catalog_text(item.get("label"), "Specification name", 60)
            value = self.catalog_text(item.get("value"), "Specification value", 300)
            if not label and not value:
                continue
            if not label or not value:
                raise ValueError("Enter both a name and value for each product specification.")
            if label.casefold() in seen_specifications:
                raise ValueError("Product specification names must be unique.")
            seen_specifications.add(label.casefold())
            specifications.append({"label": label, "value": value})
        raw_price = body.get("price")
        if isinstance(raw_price, bool) or isinstance(raw_price, float) and not raw_price.is_integer():
            raise ValueError("Price must be a whole number of rupees.")
        try:
            price = int(raw_price)
        except (TypeError, ValueError):
            raise ValueError("Price must be a whole number of rupees.") from None
        if price < 1 or price > 100_000_000:
            raise ValueError("Price must be between ₹1 and ₹10,00,00,000.")
        position = self.catalog_position(body.get("position"), current["position"] if current else 0)
        featured = self.catalog_flag(body.get("featured", bool(current["featured"]) if current else False), "Featured")
        is_new = self.catalog_flag(body.get("isNew", bool(current["is_new"]) if current else False), "New arrival")
        bestseller = self.catalog_flag(body.get("bestseller", bool(current["bestseller"]) if current else False), "Bestseller")
        active = self.catalog_flag(body.get("active", bool(current["active"]) if current else True), "Visibility")
        stock_quantity = self.catalog_stock_quantity(
            body.get("stockQuantity"),
            current["stock_quantity"] if current else 0,
        )
        reserved_quantity = current["reserved_quantity"] if current else 0
        if stock_quantity < reserved_quantity:
            raise ValueError(f"Stock quantity cannot be lower than {reserved_quantity} units already reserved for checkout.")
        images = catalog_images_from_payload(body.get("images", []), name)
        return {
            "name": name,
            "category_id": category_id,
            "short_description": short_description,
            "description": description,
            "specifications_json": json.dumps(specifications, ensure_ascii=False),
            "price": price,
            "featured": featured,
            "is_new": is_new,
            "bestseller": bestseller,
            "active": active,
            "stock_quantity": stock_quantity,
            "position": position,
            "images": images,
        }

    def create_product(self):
        body = self.read_json()
        values = self.product_fields(body)
        product_id = catalog_slug(values["name"])
        if not product_id:
            raise ValueError("Product name must include letters or numbers.")
        with closing(database_connection()) as connection:
            if connection.execute(
                "SELECT 1 FROM catalog_categories WHERE id = ?", (values["category_id"],)
            ).fetchone() is None:
                raise ValueError("Choose an existing category.")
            if connection.execute(
                "SELECT 1 FROM catalog_products WHERE id = ?", (product_id,)
            ).fetchone():
                return self.send_json(409, {"error": "A product with this name already exists."})
            with connection:
                now = int(time.time())
                connection.execute("""
                    INSERT INTO catalog_products
                    (id, name, category_id, short_description, description, specifications_json, price, featured, is_new,
                     stock_quantity, bestseller, active, position, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    product_id, values["name"], values["category_id"], values["short_description"],
                    values["description"], values["specifications_json"], values["price"], values["featured"], values["is_new"],
                    values["stock_quantity"], values["bestseller"], values["active"], values["position"], now, now,
                ))
                connection.executemany(
                    "INSERT INTO catalog_product_images (product_id, url, alt_text, position) VALUES (?, ?, ?, ?)",
                    [(product_id, url, alt, position) for url, alt, position in values["images"]],
                )
        return self.send_json(201, {"id": product_id})

    def update_product(self, product_id):
        body = self.read_json()
        if not isinstance(body, dict):
            raise ValueError("Send product details as an object.")
        with closing(database_connection()) as connection:
            row = connection.execute(
                "SELECT * FROM catalog_products WHERE id = ?", (product_id,)
            ).fetchone()
            if row is None:
                return self.send_json(404, {"error": "Product not found."})
            current_images = [
                dict(image) for image in connection.execute(
                    "SELECT url, alt_text AS alt, position FROM catalog_product_images WHERE product_id = ? ORDER BY position, id",
                    (product_id,),
                ).fetchall()
            ]
            values = self.product_fields({**body, "images": body.get("images", current_images)}, row)
            if connection.execute(
                "SELECT 1 FROM catalog_categories WHERE id = ?", (values["category_id"],)
            ).fetchone() is None:
                raise ValueError("Choose an existing category.")
            with connection:
                connection.execute("""
                    UPDATE catalog_products SET name = ?, category_id = ?, short_description = ?,
                        description = ?, specifications_json = ?, price = ?, featured = ?, is_new = ?, bestseller = ?,
                        active = ?, stock_quantity = ?, position = ?, updated_at = ?
                    WHERE id = ? AND reserved_quantity <= ?
                """, (
                    values["name"], values["category_id"], values["short_description"],
                    values["description"], values["specifications_json"], values["price"], values["featured"], values["is_new"],
                    values["bestseller"], values["active"], values["stock_quantity"], values["position"],
                    int(time.time()), product_id, values["stock_quantity"],
                ))
                if connection.execute("SELECT changes()").fetchone()[0] != 1:
                    raise ValueError("Stock quantity cannot be lower than units already reserved for checkout.")
                connection.execute("DELETE FROM catalog_product_images WHERE product_id = ?", (product_id,))
                connection.executemany(
                    "INSERT INTO catalog_product_images (product_id, url, alt_text, position) VALUES (?, ?, ?, ?)",
                    [(product_id, url, alt, position) for url, alt, position in values["images"]],
                )
        prune_unreferenced_product_images([image["url"] for image in current_images])
        return self.send_json(200, {"id": product_id})

    def delete_product(self, product_id):
        with closing(database_connection()) as connection:
            images = connection.execute(
                "SELECT url FROM catalog_product_images WHERE product_id = ?", (product_id,)
            ).fetchall()
            if connection.execute(
                "SELECT 1 FROM catalog_products WHERE id = ?", (product_id,)
            ).fetchone() is None:
                return self.send_json(404, {"error": "Product not found."})
            product = connection.execute(
                "SELECT reserved_quantity FROM catalog_products WHERE id = ?", (product_id,)
            ).fetchone()
            if product["reserved_quantity"]:
                return self.send_json(409, {"error": "This product has units reserved for checkout and cannot be removed yet."})
            with connection:
                connection.execute("DELETE FROM catalog_products WHERE id = ?", (product_id,))
        prune_unreferenced_product_images([image["url"] for image in images])
        return self.send_json(200, {"deleted": product_id})

    def upload_product_image(self):
        try:
            body = json.loads(self.read_raw_body_limit(7_000_000) or b"{}")
        except json.JSONDecodeError as exc:
            raise ValueError("Please send valid image data.") from exc
        if not isinstance(body, dict):
            raise ValueError("Send one image as an object.")
        content_type = body.get("type")
        data = body.get("data")
        if content_type not in ("image/png", "image/jpeg", "image/webp") or not isinstance(data, str):
            raise ValueError("Choose a PNG, JPEG, or WebP image.")
        try:
            image_bytes = base64.b64decode(data, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise ValueError("The selected image could not be decoded.") from exc
        if not image_bytes or len(image_bytes) > 5_000_000:
            raise ValueError("Each image must be smaller than 5 MB.")
        signatures = {
            "image/png": image_bytes.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/jpeg": image_bytes.startswith(b"\xff\xd8\xff"),
            "image/webp": image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP",
        }
        if not signatures[content_type]:
            raise ValueError("The selected image does not match its file type.")
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[content_type]
        filename = f"{uuid.uuid4().hex}.{extension}"
        upload_dir = ROOT / "assets" / "product-uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        (upload_dir / filename).write_bytes(image_bytes)
        return self.send_json(201, {"url": f"/assets/product-uploads/{filename}"})

    def get_preferences(self, query):
        from urllib.parse import parse_qs
        token = parse_qs(query).get("token", [""])[0]
        customer_id = customer_id_from_token(token)
        if not customer_id:
            return self.send_json(401, {"error": "This preferences link is invalid. Contact the store for help."})
        with closing(database_connection()) as connection:
            row = connection.execute("SELECT full_name, email, phone, email_feedback_opt_in, whatsapp_feedback_opt_in, email_marketing_opt_in, whatsapp_marketing_opt_in FROM customers WHERE id = ?", (customer_id,)).fetchone()
        if not row:
            return self.send_json(404, {"error": "Customer record not found."})
        return self.send_json(200, dict(row))

    def update_preferences(self):
        body = self.read_json()
        customer_id = customer_id_from_token(body.get("token", ""))
        if not customer_id:
            return self.send_json(401, {"error": "This preferences link is invalid. Contact the store for help."})
        values = {field: bool(body.get(field, False)) for field in CONSENT_FIELDS.values()}
        with closing(database_connection()) as connection:
            with connection:
                exists = set_customer_preferences(connection, customer_id, values, "preferences page")
        if not exists:
            return self.send_json(404, {"error": "Customer record not found."})
        return self.send_json(200, {"saved": True, "message": "Your communication preferences have been updated."})

    def subscribe_email(self):
        body = self.read_json()
        email = self.clean_text(body.get("email"), 160).lower()
        name = self.clean_text(body.get("name"), 100) or email.split("@", 1)[0]
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or not body.get("email_marketing_opt_in"):
            return self.send_json(400, {"error": "Enter your email and confirm the email updates checkbox."})
        now = int(time.time())
        lookup_key = f"email:{email}"
        with closing(database_connection()) as connection:
            with connection:
                row = connection.execute("SELECT * FROM customers WHERE lookup_key = ?", (lookup_key,)).fetchone()
                if row is None:
                    connection.execute("INSERT INTO customers (lookup_key, full_name, email, email_normalized, consent_source, created_at, updated_at) VALUES (?, ?, ?, ?, 'website newsletter', ?, ?)", (lookup_key, name, email, email, now, now))
                    row = connection.execute("SELECT * FROM customers WHERE lookup_key = ?", (lookup_key,)).fetchone()
                if not row["email_marketing_opt_in"]:
                    connection.execute("UPDATE customers SET email_marketing_opt_in = 1, consent_source = 'website newsletter', updated_at = ? WHERE id = ?", (now, row["id"]))
                    connection.execute("INSERT INTO consent_log (customer_id, channel, purpose, granted, source, changed_at) VALUES (?, 'email', 'marketing', 1, 'website newsletter', ?)", (row["id"], now))
        return self.send_json(200, {"saved": True, "message": "You’re subscribed to email updates."})

    def import_customers(self):
        try:
            body = json.loads(self.read_raw_body_limit(500000) or b"{}")
        except json.JSONDecodeError:
            return self.send_json(400, {"error": "Please send a valid CSV upload."})
        csv_text = body.get("csv", "")
        if not isinstance(csv_text, str) or len(csv_text) > 450000:
            return self.send_json(400, {"error": "Choose a CSV file smaller than 450 KB."})
        reader = csv.DictReader(io.StringIO(csv_text))
        if not reader.fieldnames:
            return self.send_json(400, {"error": "The CSV needs a header row."})
        available_headers = set(header.strip().lower() for header in reader.fieldnames)
        if not {"email", "phone"}.intersection(available_headers):
            return self.send_json(400, {"error": "Add at least one `email` or `phone` column to your CSV."})
        imported = 0
        opted_in = 0
        skipped = 0
        now = int(time.time())
        with closing(database_connection()) as connection:
            with connection:
                for source_row in reader:
                    row = {str(key or "").strip().lower(): str(value or "").strip() for key, value in source_row.items()}
                    email = row.get("email", "").lower()
                    phone = re.sub(r"\D", "", row.get("phone", ""))
                    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
                        skipped += 1; continue
                    if not email and not phone:
                        skipped += 1; continue
                    lookup_key = f"email:{email}" if email else f"phone:{phone}"
                    name = row.get("full_name") or row.get("name") or email or phone
                    current = connection.execute("SELECT * FROM customers WHERE lookup_key = ?", (lookup_key,)).fetchone()
                    if current is None:
                        connection.execute("INSERT INTO customers (lookup_key, full_name, email, email_normalized, phone, consent_source, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'customer CSV import', ?, ?)", (lookup_key, name, email or None, email or None, phone or None, now, now))
                        current = connection.execute("SELECT * FROM customers WHERE lookup_key = ?", (lookup_key,)).fetchone()
                    connection.execute("UPDATE customers SET full_name = ?, email = COALESCE(?, email), email_normalized = COALESCE(?, email_normalized), phone = COALESCE(?, phone), updated_at = ? WHERE id = ?", (name, email or None, email or None, phone or None, now, current["id"]))
                    evidence = row.get("consent_source", "") and row.get("consent_date", "")
                    grants = {}
                    for field in CONSENT_FIELDS.values():
                        if row.get(field, "").lower() in ("1", "true", "yes", "opted-in"):
                            if evidence:
                                grants[field] = True
                            else:
                                skipped += 1
                    if grants:
                        set_customer_preferences(connection, current["id"], grants, f"CSV: {row['consent_source']} ({row['consent_date']})")
                        opted_in += 1
                    imported += 1
        return self.send_json(200, {"imported": imported, "optedIn": opted_in, "skipped": skipped})

    def send_campaign(self):
        body = self.read_json()
        channel = self.clean_text(body.get("channel"), 20).lower()
        campaign_type = self.clean_text(body.get("campaignType"), 20).lower()
        subject = self.clean_text(body.get("subject"), 160).replace("\r", " ").replace("\n", " ")
        message = self.clean_text(body.get("message"), 2000)
        if channel not in ("email", "whatsapp") or campaign_type not in ("feedback", "offers", "sale") or len(message) < 5:
            return self.send_json(400, {"error": "Choose a channel and campaign type, then enter a message of at least five characters."})
        if channel == "email" and (not BREVO_API_KEY or not BREVO_SENDER_EMAIL or not BREVO_SENDER_NAME):
            return self.send_json(503, {"error": "Configure Brevo API key, verified sender email and sender name before sending email campaigns."})
        email_list_id = BREVO_EMAIL_FEEDBACK_LIST_ID if campaign_type == "feedback" else BREVO_EMAIL_MARKETING_LIST_ID
        if channel == "email" and not email_list_id:
            return self.send_json(503, {"error": "Configure separate Brevo list IDs for feedback and marketing campaigns."})
        if channel == "whatsapp" and not (WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_TEMPLATE_NAME):
            return self.send_json(503, {"error": "Configure WhatsApp Cloud API credentials and an approved template before sending WhatsApp campaigns."})
        if not PREFERENCES_SECRET or not PUBLIC_BASE_URL.startswith("https://"):
            return self.send_json(503, {"error": "Set PREFERENCES_SECRET and your public HTTPS PUBLIC_BASE_URL so each campaign includes a working preferences link."})
        purpose = "feedback" if campaign_type == "feedback" else "marketing"
        consent_field = CONSENT_FIELDS[(channel, purpose)]
        contact_field = "email_normalized" if channel == "email" else "phone"
        with closing(database_connection()) as connection:
            recipients = connection.execute(
                f"SELECT * FROM customers WHERE {consent_field} = 1 AND {contact_field} IS NOT NULL AND {contact_field} != '' ORDER BY id LIMIT 501"
            ).fetchall()
        if not recipients:
            return self.send_json(400, {"error": f"No customers are opted in for {channel} {purpose} messages."})
        if len(recipients) > 500:
            return self.send_json(400, {"error": "This campaign has more than 500 opted-in recipients. Send smaller batches."})
        if channel == "email" and not subject:
            return self.send_json(400, {"error": "Add an email subject."})

        now = int(time.time())
        with closing(database_connection()) as connection:
            with connection:
                cursor = connection.execute(
                    "INSERT INTO campaigns (channel, purpose, subject, message, recipient_count, sent_count, failed_count, created_at) VALUES (?, ?, ?, ?, ?, 0, 0, ?)",
                    (channel, campaign_type, subject or None, message, len(recipients), now),
                )
                campaign_id = cursor.lastrowid
        if channel == "email":
            try:
                provider_id = self.send_brevo_campaign(recipients, campaign_type, subject, message, email_list_id)
            except (HTTPError, URLError, TimeoutError, RuntimeError, ValueError) as error:
                with closing(database_connection()) as connection:
                    with connection:
                        connection.execute("UPDATE campaigns SET failed_count = ?, send_status = 'failed' WHERE id = ?", (len(recipients), campaign_id))
                return self.send_json(502, {"error": str(error)[:500]})
            with closing(database_connection()) as connection:
                with connection:
                    connection.execute("UPDATE campaigns SET provider_campaign_id = ?, send_status = 'scheduled' WHERE id = ?", (str(provider_id), campaign_id))
                    for customer in recipients:
                        connection.execute("INSERT OR IGNORE INTO campaign_messages (campaign_id, customer_id, status, provider_message_id, created_at) VALUES (?, ?, 'scheduled', ?, ?)", (campaign_id, customer["id"], str(provider_id), int(time.time())))
            return self.send_json(200, {"campaignId": campaign_id, "providerCampaignId": provider_id, "recipients": len(recipients), "sent": 0, "failed": 0, "status": "scheduled"})

        sent = 0
        failed = 0
        for customer in recipients:
            token = preferences_token(customer["id"])
            preferences_url = f"{PUBLIC_BASE_URL}/preferences?token={token}"
            try:
                provider_id = self.send_whatsapp_template(customer, f"{message}\n\nManage your preferences: {preferences_url}"[:1024])
                status = "sent"
                error_text = None
                sent += 1
            except (HTTPError, URLError, TimeoutError, RuntimeError, ValueError) as error:
                provider_id = None
                status = "failed"
                error_text = str(error)[:400]
                failed += 1
            with closing(database_connection()) as connection:
                with connection:
                    connection.execute("INSERT OR IGNORE INTO campaign_messages (campaign_id, customer_id, status, provider_message_id, error, created_at) VALUES (?, ?, ?, ?, ?, ?)", (campaign_id, customer["id"], status, provider_id, error_text, int(time.time())))
        with closing(database_connection()) as connection:
            with connection:
                connection.execute("UPDATE campaigns SET sent_count = ?, failed_count = ? WHERE id = ?", (sent, failed, campaign_id))
        return self.send_json(200, {"campaignId": campaign_id, "recipients": len(recipients), "sent": sent, "failed": failed})

    def brevo_request(self, path, payload=None, method="POST"):
        request = Request(f"https://api.brevo.com/v3/{path}", data=json.dumps(payload).encode("utf-8") if payload is not None else None,
                          headers={"api-key": BREVO_API_KEY, "accept": "application/json", "content-type": "application/json"}, method=method)
        try:
            with urlopen(request, timeout=20) as response:
                content = response.read().decode("utf-8")
                return json.loads(content) if content else {}
        except HTTPError as error:
            detail = error.read(1200).decode("utf-8", errors="replace")
            raise RuntimeError(f"Brevo returned HTTP {error.code}: {detail}") from error

    def send_brevo_campaign(self, recipients, campaign_type, subject, message, list_id):
        list_number = int(list_id)
        # Rebuild the dedicated consent list so Brevo cannot retain stale or manually added recipients.
        removal = self.brevo_request(f"contacts/lists/{list_number}/contacts/remove", {"all": True})
        process_id = removal.get("processId")
        if process_id:
            deadline = time.time() + 25
            while time.time() < deadline:
                process = self.brevo_request(f"processes/{process_id}", method="GET")
                if process.get("status") == "completed":
                    break
                if process.get("status") in ("failed", "error"):
                    raise RuntimeError("Brevo could not clear the consent list; campaign was not sent.")
                time.sleep(0.5)
            else:
                raise RuntimeError("Brevo is still clearing the consent list; campaign was not sent. Please retry shortly.")
        for customer in recipients:
            preferences_url = f"{PUBLIC_BASE_URL}/preferences?token={preferences_token(customer['id'])}"
            self.brevo_request("contacts", {"email": customer["email_normalized"], "attributes": {"PREFERENCES_URL": preferences_url}, "listIds": [list_number], "updateEnabled": True})
        escaped_message = (message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")).replace("\n", "<br>")
        content = f"<html><body><main><p>{escaped_message}</p><p><a href=\"{{{{ contact.PREFERENCES_URL }}}}\">Manage email and WhatsApp preferences</a></p><p><a href=\"{{{{ unsubscribe }}}}\">Unsubscribe from email campaigns</a></p></main></body></html>"
        created = self.brevo_request("emailCampaigns", {
            "name": f"Form & Field {campaign_type} {int(time.time())}",
            "sender": {"name": BREVO_SENDER_NAME, "email": BREVO_SENDER_EMAIL},
            "subject": subject,
            "htmlContent": content,
            "recipients": {"listIds": [list_number]},
            "tag": f"store-{campaign_type}",
        })
        provider_id = created.get("id")
        if not provider_id:
            raise RuntimeError("Brevo created no campaign ID.")
        self.brevo_request(f"emailCampaigns/{provider_id}/sendNow", {})
        return provider_id

    def send_whatsapp_template(self, customer, message):
        phone = re.sub(r"\D", "", customer["phone"] or "")
        if len(phone) == 10:
            phone = f"91{phone}"
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": phone,
            "type": "template",
            "template": {
                "name": WHATSAPP_TEMPLATE_NAME,
                "language": {"code": WHATSAPP_TEMPLATE_LANGUAGE},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": message}]}],
            },
        }
        url = f"https://graph.facebook.com/{WHATSAPP_GRAPH_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"
        request = Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}", "content-type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            detail = error.read(1200).decode("utf-8", errors="replace")
            raise RuntimeError(f"WhatsApp API returned HTTP {error.code}: {detail}") from error
        messages = result.get("messages", [])
        return messages[0].get("id") if messages else None

    def do_GET(self):
        parsed = urlparse(self.path)
        if re.fullmatch(r"/catalog(?:/[a-z0-9]+(?:-[a-z0-9]+)*)?", parsed.path):
            return self.serve_file("/catalog.html")
        if re.fullmatch(r"/product/[a-z0-9]+(?:-[a-z0-9]+)*", parsed.path):
            return self.serve_file("/catalog.html")
        if parsed.path in ("/admin", "/admin.html"):
            if not self.require_admin(): return
            return self.serve_file("/admin.html")
        if parsed.path in ("/admin/catalog", "/admin/catalog.html", "/catalog-admin.html"):
            if not self.require_admin(): return
            return self.serve_file("/catalog-admin.html")
        if parsed.path in ("/preferences", "/preferences.html"):
            return self.serve_file("/preferences.html")
        if parsed.path == "/api/preferences":
            return self.get_preferences(parsed.query)
        if parsed.path == "/api/admin/overview":
            if not self.require_admin(): return
            return self.admin_overview()
        if parsed.path == "/api/admin/catalog":
            if not self.require_admin(): return
            return self.admin_catalog()
        if parsed.path == "/api/admin/orders":
            if not self.require_admin(): return
            return self.admin_orders(parsed.query)
        if parsed.path == "/api/catalog":
            return self.public_catalog()
        if parsed.path == "/api/config":
            return self.send_json(200, {
                "gateway": "Cashfree",
                "mode": CASHFREE_ENV,
                "configured": configured(),
                "deliveryProviderConnected": False,
            })
        match = re.fullmatch(r"/api/orders/([A-Za-z0-9_-]{3,45})", parsed.path)
        if match:
            return self.get_order_status(match.group(1))
        if parsed.path.startswith("/api/"):
            return self.send_json(404, {"error": "API route not found."})
        return self.serve_file(parsed.path)

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if re.fullmatch(r"/catalog(?:/[a-z0-9]+(?:-[a-z0-9]+)*)?", parsed.path) or re.fullmatch(r"/product/[a-z0-9]+(?:-[a-z0-9]+)*", parsed.path):
            return self.serve_file("/catalog.html", head_only=True)
        if parsed.path in ("/admin", "/admin.html", "/admin/catalog", "/admin/catalog.html", "/catalog-admin.html"):
            if not self.require_admin(): return
        self.serve_file(parsed.path, head_only=True)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path.startswith("/api/admin/"):
                if not self.require_admin(): return
                origin = urlparse(self.headers.get("Origin", ""))
                if not origin.netloc or origin.netloc != self.headers.get("Host", ""):
                    return self.send_json(403, {"error": "This admin request was blocked. Reload the page and try again."})
                if parsed.path == "/api/admin/campaign": return self.send_campaign()
                if parsed.path == "/api/admin/import": return self.import_customers()
                if parsed.path == "/api/admin/categories": return self.create_category()
                if parsed.path == "/api/admin/products": return self.create_product()
                if parsed.path == "/api/admin/product-images": return self.upload_product_image()
            if parsed.path == "/api/preferences": return self.update_preferences()
            if parsed.path == "/api/subscribe": return self.subscribe_email()
            if parsed.path == "/api/cashfree/webhook":
                return self.cashfree_webhook()
            if parsed.path == "/api/delivery/quote":
                return self.delivery_quote()
            if parsed.path == "/api/create-order":
                return self.create_order()
            return self.send_json(404, {"error": "API route not found."})
        except ValueError as exc:
            return self.send_json(400, {"error": str(exc)})

    def do_PUT(self):
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/admin/"):
            return self.send_json(404, {"error": "API route not found."})
        if not self.require_admin(): return
        origin = urlparse(self.headers.get("Origin", ""))
        if not origin.netloc or origin.netloc != self.headers.get("Host", ""):
            return self.send_json(403, {"error": "This admin request was blocked. Reload the page and try again."})
        try:
            category_match = re.fullmatch(r"/api/admin/categories/([a-z0-9]+(?:-[a-z0-9]+)*)", parsed.path)
            if category_match:
                return self.update_category(category_match.group(1))
            product_match = re.fullmatch(r"/api/admin/products/([a-z0-9]+(?:-[a-z0-9]+)*)", parsed.path)
            if product_match:
                return self.update_product(product_match.group(1))
            order_match = re.fullmatch(r"/api/admin/orders/([A-Za-z0-9_-]{3,45})", parsed.path)
            if order_match:
                return self.update_admin_order(order_match.group(1))
            return self.send_json(404, {"error": "API route not found."})
        except ValueError as exc:
            return self.send_json(400, {"error": str(exc)})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/admin/"):
            return self.send_json(404, {"error": "API route not found."})
        if not self.require_admin(): return
        origin = urlparse(self.headers.get("Origin", ""))
        if not origin.netloc or origin.netloc != self.headers.get("Host", ""):
            return self.send_json(403, {"error": "This admin request was blocked. Reload the page and try again."})
        category_match = re.fullmatch(r"/api/admin/categories/([a-z0-9]+(?:-[a-z0-9]+)*)", parsed.path)
        if category_match:
            return self.delete_category(category_match.group(1))
        product_match = re.fullmatch(r"/api/admin/products/([a-z0-9]+(?:-[a-z0-9]+)*)", parsed.path)
        if product_match:
            return self.delete_product(product_match.group(1))
        return self.send_json(404, {"error": "API route not found."})

    def delivery_quote(self):
        body = self.read_json()
        pin_code = self.clean_text(body.get("pinCode"), 6)
        if not re.fullmatch(r"\d{6}", pin_code):
            return self.send_json(400, {"error": "Enter a valid six-digit Indian PIN code."})
        subtotal = max(0, int(body.get("subtotal") or 0))
        options = [
            {"id": "standard", "label": "Standard delivery", "estimate": "7–12 business days", "fee": 0 if subtotal >= 25000 else DELIVERY["standard"]["fee"]},
            {"id": "express", "label": "Express delivery", "estimate": "4–7 business days", "fee": DELIVERY["express"]["fee"]},
        ]
        return self.send_json(200, {
            "pinCode": pin_code,
            "options": options,
            "serviceabilityConfirmed": False,
            "note": "PIN code format is valid. Final serviceability and delivery dates need confirmation from your courier partner.",
        })

    def create_order(self):
        if not configured():
            return self.send_json(503, {"error": "Cashfree keys are not configured yet. Add your sandbox keys to the local .env file to enable test checkout."})
        body = self.read_json()
        name = self.clean_text(body.get("name"), 80)
        email = self.clean_text(body.get("email"), 160)
        phone = re.sub(r"\D", "", self.clean_text(body.get("phone"), 20))
        pin_code = self.clean_text(body.get("pinCode"), 6)
        address = self.clean_text(body.get("address"), 300)
        city = self.clean_text(body.get("city"), 80)
        state = self.clean_text(body.get("state"), 80)
        delivery_id = self.clean_text(body.get("delivery"), 20)
        consent = {
            "email_feedback_opt_in": int(bool(body.get("emailFeedback"))),
            "whatsapp_feedback_opt_in": int(bool(body.get("whatsappFeedback"))),
            "email_marketing_opt_in": int(bool(body.get("emailMarketing"))),
            "whatsapp_marketing_opt_in": int(bool(body.get("whatsappMarketing"))),
        }
        items = body.get("items") if isinstance(body.get("items"), list) else []

        if not name or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or not re.fullmatch(r"\d{10}", phone) or not re.fullmatch(r"\d{6}", pin_code) or not address or not city or not state:
            return self.send_json(400, {"error": "Please provide a name, valid email and mobile number, six-digit PIN code, and full delivery address."})
        if delivery_id not in DELIVERY:
            return self.send_json(400, {"error": "Choose one of the listed delivery options."})
        if not items or len(items) > 20:
            return self.send_json(400, {"error": "Your bag is empty or contains too many line items."})

        with closing(database_connection()) as connection:
            catalog_prices = {
                row["id"]: {
                    "price": row["price"],
                    "name": row["name"],
                    "available": row["stock_quantity"] - row["reserved_quantity"],
                }
                for row in connection.execute(
                    "SELECT id, name, price, stock_quantity, reserved_quantity FROM catalog_products WHERE active = 1"
                )
            }
        subtotal = 0
        verified_items = []
        requested_quantities = {}
        for item in items:
            if not isinstance(item, dict):
                return self.send_json(400, {"error": "One of the products or quantities is no longer available."})
            product_id = self.clean_text(item.get("id"), 80)
            try:
                quantity = int(item.get("quantity"))
            except (TypeError, ValueError):
                quantity = 0
            if product_id not in catalog_prices or quantity < 1 or quantity > 10:
                return self.send_json(400, {"error": "One of the products or quantities is no longer available."})
            product = catalog_prices[product_id]
            requested_quantities[product_id] = requested_quantities.get(product_id, 0) + quantity
            if requested_quantities[product_id] > product["available"]:
                return self.send_json(409, {
                    "error": f"Only {max(0, product['available'])} unit(s) of {product['name']} are currently available."
                })
            subtotal += product["price"] * quantity
            verified_items.append({
                "id": product_id,
                "name": product["name"],
                "unitPrice": product["price"],
                "quantity": quantity,
            })

        shipping = 0 if delivery_id == "standard" and subtotal >= 25000 else DELIVERY[delivery_id]["fee"]
        order_amount = subtotal + shipping
        order_id = f"ff_{int(time.time() * 1000)}_{secrets.token_hex(5)}"
        forwarded_proto = self.headers.get("X-Forwarded-Proto", "http").split(",")[0].strip()
        request_origin = f"{forwarded_proto}://{self.headers.get('Host', f'localhost:{PORT}')}"
        if CASHFREE_ENV == "production" and not PUBLIC_BASE_URL.startswith("https://"):
            return self.send_json(503, {"error": "Set PUBLIC_BASE_URL to your HTTPS store domain before enabling production payments."})
        origin = PUBLIC_BASE_URL or request_origin
        cashfree_order = {
            "order_id": order_id,
            "order_amount": order_amount,
            "order_currency": "INR",
            "customer_details": {
                "customer_id": f"guest_{phone}",
                "customer_name": name,
                "customer_email": email,
                "customer_phone": phone,
            },
            "order_note": f"{DELIVERY[delivery_id]['label']}; PIN {pin_code}",
            "order_meta": {"return_url": f"{origin}/?order_id={order_id}"},
            "order_tags": {"item_count": str(sum(item["quantity"] for item in verified_items)), "delivery": delivery_id},
        }
        request = Request(
            f"{CASHFREE_BASE}/orders",
            data=json.dumps(cashfree_order).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "x-api-version": API_VERSION,
                "x-client-id": os.environ["CASHFREE_CLIENT_ID"],
                "x-client-secret": os.environ["CASHFREE_CLIENT_SECRET"],
                "x-idempotency-key": str(uuid.uuid4()),
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=20) as result_response:
                result = json.loads(result_response.read().decode("utf-8"))
        except HTTPError as exc:
            try:
                error_body = json.loads(exc.read().decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                error_body = {}
            return self.send_json(502, {"error": error_body.get("message", "Cashfree could not start checkout. Please try again.")})
        except (URLError, TimeoutError, json.JSONDecodeError):
            return self.send_json(502, {"error": "Could not reach Cashfree. Please try again in a moment."})
        if not result.get("payment_session_id"):
            return self.send_json(502, {"error": "Cashfree did not return a payment session. Please try again."})
        try:
            save_order({
                "order_id": order_id,
                "customer_name": name,
                "customer_email": email,
                "customer_phone": phone,
                "pin_code": pin_code,
                "address": address,
                "city": city,
                "state": state,
                "items_json": json.dumps(verified_items),
                "delivery": delivery_id,
                "subtotal": subtotal,
                "shipping": shipping,
                "amount": order_amount,
                "payment_status": "ACTIVE",
                "created_at": int(time.time()),
                **consent,
            }, verified_items)
        except InventoryUnavailable:
            return self.send_json(409, {"error": "Stock changed while checkout was starting. Review your bag and try again."})
        except sqlite3.Error:
            return self.send_json(500, {"error": "Could not save the order securely. Please contact the store before retrying payment."})
        return self.send_json(200, {
            "orderId": order_id,
            "paymentSessionId": result["payment_session_id"],
            "amount": order_amount,
            "mode": CASHFREE_ENV,
        })

    def get_order_status(self, order_id):
        if not configured():
            return self.send_json(503, {"error": "Cashfree keys are not configured."})
        request = Request(
            f"{CASHFREE_BASE}/orders/{order_id}",
            headers={
                "Accept": "application/json",
                "x-api-version": API_VERSION,
                "x-client-id": os.environ["CASHFREE_CLIENT_ID"],
                "x-client-secret": os.environ["CASHFREE_CLIENT_SECRET"],
            },
            method="GET",
        )
        try:
            with urlopen(request, timeout=20) as result_response:
                result = json.loads(result_response.read().decode("utf-8"))
        except HTTPError as exc:
            try:
                error_body = json.loads(exc.read().decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                error_body = {}
            return self.send_json(exc.code, {"error": error_body.get("message", "Unable to verify this order.")})
        except (URLError, TimeoutError, json.JSONDecodeError):
            return self.send_json(502, {"error": "Could not verify the payment with Cashfree."})
        status = result.get("order_status")
        if status:
            update_order_status(order_id, status)
        return self.send_json(200, {
            "orderId": result.get("order_id"),
            "status": result.get("order_status"),
            "amount": result.get("order_amount"),
            "currency": result.get("order_currency"),
        })

    def cashfree_webhook(self):
        if not configured():
            return self.send_json(503, {"error": "Cashfree keys are not configured."})
        try:
            raw_body = self.read_raw_body()
        except ValueError as exc:
            return self.send_json(413, {"error": str(exc)})
        timestamp = self.headers.get("x-webhook-timestamp", "")
        received_signature = self.headers.get("x-webhook-signature", "")
        secret = os.environ["CASHFREE_CLIENT_SECRET"].encode("utf-8")
        expected_signature = base64.b64encode(hmac.new(secret, timestamp.encode("utf-8") + raw_body, "sha256").digest()).decode("ascii")
        if not timestamp or not received_signature or not hmac.compare_digest(expected_signature, received_signature):
            return self.send_json(401, {"error": "Webhook signature verification failed."})
        try:
            event = json.loads(raw_body)
            order_id = event["data"]["order"]["order_id"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{3,45}", order_id):
                raise ValueError("Invalid order ID")
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return self.send_json(400, {"error": "Invalid Cashfree webhook payload."})
        # A signed event is recorded as a hint; the server fetches Cashfree's order
        # before changing the persisted state used for fulfilment.
        try:
            verified = fetch_cashfree_order(order_id)
            update_order_status(order_id, verified.get("order_status", "UNKNOWN"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
            return self.send_json(502, {"error": "Payment status could not be rechecked; Cashfree can retry this webhook."})
        return self.send_json(200, {"received": True})

    def serve_file(self, request_path, head_only=False):
        decoded = unquote(request_path)
        aliases = {
            "/": "index.html",
            "/preferences": "preferences.html",
            "/admin/catalog": "catalog-admin.html",
            "/admin/catalog.html": "catalog-admin.html",
        }
        relative = aliases.get(decoded, decoded.lstrip("/"))
        root = ROOT.resolve()
        file_path = (root / relative).resolve()
        if root not in file_path.parents:
            self.send_error(403)
            return
        if not file_path.is_file():
            self.send_error(404)
            return
        content = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME_TYPES.get(file_path.suffix.lower(), "application/octet-stream"))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if not head_only:
            self.wfile.write(content)

    def log_message(self, _format, *_args):
        # Avoid logging form submissions or potentially sensitive customer details.
        return


if __name__ == "__main__":
    initialize_database()
    server = ThreadingHTTPServer((HOST, PORT), StoreHandler)
    print(f"Furniture store preview listening on {HOST}:{PORT} ({CASHFREE_ENV} mode)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPreview server stopped.")
    finally:
        server.server_close()
