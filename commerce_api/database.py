
import json
import sqlite3
import uuid

from pathlib import Path
from typing import Optional
from datetime import datetime, timezone, timedelta


# ==========================================
# DATABASE CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_PATH = DATA_DIR / "twiggy.db"


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_connection():
    """
    Create a SQLite connection.

    Row factory allows columns to be accessed
    using their names.
    """

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=10
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")

    return connection


# ==========================================
# DATABASE INITIALIZATION
# ==========================================

def initialize_database():
    """
    Create the required tables and indexes.

    Existing records are preserved when the
    application restarts.
    """

    with get_connection() as connection:

        # ======================================
        # USER PROFILES
        # ======================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS profiles (
                user_id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ======================================
        # CARTS
        # ======================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS carts (
                user_id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ======================================
        # CONVERSATIONS
        # ======================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                conversation_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT 'New chat',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                FOREIGN KEY (user_id)
                    REFERENCES profiles(user_id)
                    ON DELETE CASCADE
            )
        """)

        # ======================================
        # CONVERSATION MESSAGES
        # ======================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                message_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT,
                tool_calls TEXT,
                created_at TEXT NOT NULL,

                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(conversation_id)
                    ON DELETE CASCADE
            )
        """)

        # ======================================
        # ORDER PREVIEWS
        # ======================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS previews (
                preview_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                status TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES profiles(user_id)
            )
        """)

        # ======================================
        # ORDERS
        # ======================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                preview_id TEXT NOT NULL,
                status TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES profiles(user_id)
            )
        """)

        # ======================================
        # CART CHANGE PREVIEWS
        # ======================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS cart_change_previews (
                preview_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                status TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,

                FOREIGN KEY (user_id)
                    REFERENCES profiles(user_id)
            )
        """)

        # ======================================
        # INDEXES
        # ======================================

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_previews_user
            ON previews(user_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_orders_user
            ON orders(user_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_cart_change_previews_user
            ON cart_change_previews(user_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversations_user
            ON conversations(user_id, updated_at DESC)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, created_at)
        """)

        # One preview can produce only one order.
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_preview_id
            ON orders(preview_id)
        """)


# ==========================================
# JSON SERIALIZATION HELPERS
# ==========================================

def serialize(data: dict) -> str:
    """Convert Python data into JSON."""

    return json.dumps(
        data,
        ensure_ascii=False
    )


def deserialize(data: Optional[str]) -> Optional[dict]:
    """Convert stored JSON into Python data."""

    if data is None:
        return None

    return json.loads(data)


# ==========================================
# COMMON TIME HELPER
# ==========================================

def get_utc_now() -> datetime:
    """Return the current UTC time."""

    return datetime.now(timezone.utc)


# ==========================================
# USER PROFILE OPERATIONS
# ==========================================

def save_profile(profile: dict) -> dict:
    """Insert or update a user profile."""

    user_id = profile["user_id"]

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO profiles (user_id, data)
            VALUES (?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                data = excluded.data,
                updated_at = CURRENT_TIMESTAMP
        """, (
            user_id,
            serialize(profile)
        ))

    return profile


def get_profile(user_id: str) -> Optional[dict]:
    """Retrieve a user profile."""

    with get_connection() as connection:

        row = connection.execute("""
            SELECT data
            FROM profiles
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    return deserialize(row["data"]) if row else None


# ==========================================
# CART OPERATIONS
# ==========================================

def save_cart(cart: dict) -> dict:
    """Insert or update a user's cart."""

    user_id = cart["user_id"]

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO carts (user_id, data)
            VALUES (?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                data = excluded.data,
                updated_at = CURRENT_TIMESTAMP
        """, (
            user_id,
            serialize(cart)
        ))

    return cart


def get_cart(user_id: str) -> Optional[dict]:
    """Retrieve a user's cart."""

    with get_connection() as connection:

        row = connection.execute("""
            SELECT data
            FROM carts
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    return deserialize(row["data"]) if row else None


# ==========================================
# CONVERSATION OPERATIONS
# ==========================================

def create_conversation(
    user_id: str,
    title: str = "New chat"
) -> dict:
    """
    Create a new conversation for an existing user.
    """

    if not user_id:
        raise ValueError("User ID is required.")

    conversation_id = str(uuid.uuid4())
    now = get_utc_now().isoformat()

    title = (title or "New chat").strip() or "New chat"

    conversation = {
        "conversation_id": conversation_id,
        "user_id": user_id,
        "title": title[:60],
        "created_at": now,
        "updated_at": now
    }

    with get_connection() as connection:

        profile = connection.execute("""
            SELECT user_id
            FROM profiles
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        if profile is None:
            raise ValueError("User profile not found.")

        connection.execute("""
            INSERT INTO conversations (
                conversation_id,
                user_id,
                title,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            conversation_id,
            user_id,
            conversation["title"],
            now,
            now
        ))

    return conversation


def get_conversation(
    conversation_id: str,
    user_id: str
) -> Optional[dict]:
    """
    Retrieve a conversation only if it belongs
    to the authenticated user.
    """

    with get_connection() as connection:

        row = connection.execute("""
            SELECT
                conversation_id,
                user_id,
                title,
                created_at,
                updated_at
            FROM conversations
            WHERE conversation_id = ?
              AND user_id = ?
        """, (
            conversation_id,
            user_id
        )).fetchone()

    return dict(row) if row else None


def get_user_conversations(user_id: str) -> list:
    """
    Retrieve all conversations belonging to a user.

    Most recently updated conversations appear first.
    """

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT
                conversation_id,
                user_id,
                title,
                created_at,
                updated_at
            FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC
        """, (user_id,)).fetchall()

    return [
        dict(row)
        for row in rows
    ]


def save_message(
    conversation_id: str,
    user_id: str,
    role: str,
    content: Optional[str],
    tool_calls: Optional[list] = None
) -> dict:
    """
    Save a message in a conversation.

    Supported roles:
    - user
    - assistant
    - tool
    - system

    Only the conversation owner can save messages.
    """

    allowed_roles = {
        "user",
        "assistant",
        "tool",
        "system"
    }

    if role not in allowed_roles:
        raise ValueError("Invalid message role.")

    if not conversation_id or not user_id:
        raise ValueError(
            "Conversation ID and user ID are required."
        )

    if content is not None and not isinstance(content, str):
        raise ValueError(
            "Message content must be text."
        )

    if tool_calls is not None and not isinstance(tool_calls, list):
        raise ValueError(
            "Tool calls must be a list."
        )

    message_id = str(uuid.uuid4())
    now = get_utc_now().isoformat()

    tool_calls_json = (
        json.dumps(tool_calls, ensure_ascii=False)
        if tool_calls is not None
        else None
    )

    with get_connection() as connection:

        conversation = connection.execute("""
            SELECT conversation_id, title
            FROM conversations
            WHERE conversation_id = ?
              AND user_id = ?
        """, (
            conversation_id,
            user_id
        )).fetchone()

        if conversation is None:
            raise PermissionError(
                "Conversation not found or access denied."
            )

        connection.execute("""
            INSERT INTO messages (
                message_id,
                conversation_id,
                role,
                content,
                tool_calls,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            message_id,
            conversation_id,
            role,
            content,
            tool_calls_json,
            now
        ))

        # Set the title from the first user message.
        if role == "user" and conversation["title"] == "New chat":

            title = (content or "New chat").strip()

            title = title[:60] or "New chat"

            connection.execute("""
                UPDATE conversations
                SET title = ?,
                    updated_at = ?
                WHERE conversation_id = ?
                  AND user_id = ?
            """, (
                title,
                now,
                conversation_id,
                user_id
            ))

        else:

            connection.execute("""
                UPDATE conversations
                SET updated_at = ?
                WHERE conversation_id = ?
                  AND user_id = ?
            """, (
                now,
                conversation_id,
                user_id
            ))

    return {
        "message_id": message_id,
        "conversation_id": conversation_id,
        "role": role,
        "content": content,
        "tool_calls": tool_calls,
        "created_at": now
    }


def get_conversation_messages(
    conversation_id: str,
    user_id: str
) -> list:
    """
    Retrieve all messages from a conversation.

    Conversation ownership is checked before
    returning any messages.
    """

    with get_connection() as connection:

        conversation = connection.execute("""
            SELECT conversation_id
            FROM conversations
            WHERE conversation_id = ?
              AND user_id = ?
        """, (
            conversation_id,
            user_id
        )).fetchone()

        if conversation is None:
            raise PermissionError(
                "Conversation not found or access denied."
            )

        rows = connection.execute("""
            SELECT
                message_id,
                conversation_id,
                role,
                content,
                tool_calls,
                created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY created_at ASC, rowid ASC
        """, (conversation_id,)).fetchall()

    result = []

    for row in rows:

        tool_calls = (
            json.loads(row["tool_calls"])
            if row["tool_calls"]
            else None
        )

        result.append({
            "message_id": row["message_id"],
            "conversation_id": row["conversation_id"],
            "role": row["role"],
            "content": row["content"],
            "tool_calls": tool_calls,
            "created_at": row["created_at"]
        })

    return result


def delete_conversation(
    conversation_id: str,
    user_id: str
) -> bool:
    """
    Delete a conversation owned by the user.

    Associated messages are automatically deleted
    through ON DELETE CASCADE.
    """

    with get_connection() as connection:

        cursor = connection.execute("""
            DELETE FROM conversations
            WHERE conversation_id = ?
              AND user_id = ?
        """, (
            conversation_id,
            user_id
        ))

        if cursor.rowcount != 1:
            raise ValueError(
                "Conversation not found or already deleted."
            )

    return True


# ==========================================
# CART CHANGE PREVIEW HELPERS
# ==========================================

def _get_cart_state(cart: Optional[dict]) -> dict:
    """
    Return the important cart state used for
    stale-preview validation.

    Derived values such as total and item_count
    are intentionally excluded.
    """

    if not cart:
        return {
            "restaurant_id": None,
            "items": []
        }

    items = []

    for item in cart.get("items", []):

        items.append({
            "dish_id": item.get("dish_id"),
            "quantity": item.get("quantity")
        })

    return {
        "restaurant_id": cart.get("restaurant_id"),
        "items": sorted(
            items,
            key=lambda item: str(item["dish_id"])
        )
    }


# ==========================================
# CART CHANGE PREVIEW OPERATIONS
# ==========================================

def save_cart_change_preview(preview: dict) -> dict:
    """
    Save a proposed cart modification.

    This does NOT modify the actual cart.

    Each preview is unique and cannot overwrite
    an existing preview.
    """

    required_fields = [
        "preview_id",
        "user_id",
        "status",
        "original_cart",
        "proposed_cart"
    ]

    for field in required_fields:

        if field not in preview:
            raise ValueError(
                f"Missing cart preview field: {field}"
            )

    if preview["status"] != "awaiting_confirmation":
        raise ValueError(
            "A new cart preview must await confirmation."
        )

    created_at = preview.get(
        "created_at",
        get_utc_now().isoformat()
    )

    expires_at = preview.get("expires_at")

    if not expires_at:

        expires_at = (
            get_utc_now() + timedelta(minutes=5)
        ).isoformat()

    preview["created_at"] = created_at
    preview["expires_at"] = expires_at

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO cart_change_previews (
                preview_id,
                user_id,
                status,
                data,
                created_at,
                expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            preview["preview_id"],
            preview["user_id"],
            preview["status"],
            serialize(preview),
            created_at,
            expires_at
        ))

    return preview


def get_cart_change_preview(
    preview_id: str
) -> Optional[dict]:
    """Retrieve a cart change preview."""

    with get_connection() as connection:

        row = connection.execute("""
            SELECT data
            FROM cart_change_previews
            WHERE preview_id = ?
        """, (preview_id,)).fetchone()

    return deserialize(row["data"]) if row else None


def confirm_cart_change_preview(
    preview_id: str,
    user_id: str,
    dishes: list,
) -> dict:
    """
    Atomically apply a proposed cart modification.

    Validations:
    1. Preview exists.
    2. Preview belongs to the authenticated user.
    3. Preview is awaiting confirmation.
    4. Preview has not expired.
    5. Actual cart has not changed since preview creation.

    The cart update and preview confirmation happen
    in the same SQLite transaction.
    """

    with get_connection() as connection:

        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT
                user_id,
                status,
                data,
                expires_at
            FROM cart_change_previews
            WHERE preview_id = ?
        """, (preview_id,)).fetchone()

        if row is None:
            raise ValueError(
                "Cart change preview not found."
            )

        if row["user_id"] != user_id:
            raise PermissionError(
                "You cannot confirm another user's cart change."
            )

        if row["status"] != "awaiting_confirmation":
            raise ValueError(
                "This cart preview is no longer awaiting confirmation."
            )

        preview = deserialize(row["data"])

        if preview.get("confirmed_at"):
            raise ValueError(
                "This cart change has already been confirmed."
            )

        # Check expiry.
        try:

            expires_at = datetime.fromisoformat(
                row["expires_at"]
            )

            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(
                    tzinfo=timezone.utc
                )

        except (TypeError, ValueError):

            raise ValueError(
                "Invalid cart preview expiration time."
            )

        if get_utc_now() >= expires_at:
            raise ValueError(
                "This cart preview has expired. "
                "Please create a new preview."
            )

        # Retrieve the latest actual cart.
        cart_row = connection.execute("""
            SELECT data
            FROM carts
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        if cart_row is None:
            raise ValueError(
                "Your cart no longer exists. "
                "Please create a new preview."
            )

        current_cart = deserialize(cart_row["data"])

        original_cart = preview.get("original_cart")
        proposed_cart = preview.get("proposed_cart")

        if not isinstance(original_cart, dict):
            raise ValueError(
                "Invalid original cart in preview."
            )

        if not isinstance(proposed_cart, dict):
            raise ValueError(
                "Invalid proposed cart in preview."
            )

        # Reject if the cart changed after preview creation.
        if (
            _get_cart_state(current_cart)
            != _get_cart_state(original_cart)
        ):
            raise ValueError(
                "Your cart has changed since this preview "
                "was created. Please create a new preview."
            )

        # Recheck the current budget inside the confirmation transaction.
        # A read-only preview must never authorize an over-budget change.
        if preview.get("operation") in {"set_quantity", "replace"}:
            profile_row = connection.execute(
                "SELECT data FROM profiles WHERE user_id = ?", (user_id,)
            ).fetchone()
            profile = deserialize(profile_row["data"]) if profile_row else {}
            if dishes is not None:
                from commerce_api.safety import check_dish_safety
                original_quantities = {i["dish_id"]: i["quantity"]
                                       for i in original_cart.get("items", [])}
                catalog = {d["id"]: d for d in dishes}
                for item in proposed_cart.get("items", []):
                    if item["quantity"] <= original_quantities.get(item["dish_id"], 0):
                        continue
                    dish = catalog.get(item["dish_id"])
                    violations = check_dish_safety(dish, profile) if dish else ["Dish not found."]
                    if violations:
                        raise ValueError(" ".join(violations))
            budget = profile.get("budget")
            total = (preview.get("proposed_cart_display") or {}).get("total")
            if total is None:
                raise ValueError("Invalid cart total in preview. Please create a new preview.")
            if budget is not None and float(total) > float(budget):
                raise ValueError(
                    f"Updated cart total ₹{float(total):g} exceeds your saved "
                    f"budget of ₹{float(budget):g}. Update your profile budget "
                    "and create a new preview."
                )

        # Prepare the proposed cart.
        updated_cart = {
            **proposed_cart,
            "user_id": user_id
        }

        updated_cart.setdefault("items", [])

        # Ensure restaurant_id is cleared when cart is empty.
        if not updated_cart["items"]:
            updated_cart["restaurant_id"] = None

        # Save the proposed cart.
        connection.execute("""
            UPDATE carts
            SET data = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        """, (
            serialize(updated_cart),
            user_id
        ))

        # Mark preview as confirmed/applied.
        confirmed_at = get_utc_now().isoformat()

        preview["status"] = "confirmed"
        preview["confirmed_at"] = confirmed_at
        preview["resulting_cart"] = updated_cart

        cursor = connection.execute("""
            UPDATE cart_change_previews
            SET status = 'confirmed',
                data = ?
            WHERE preview_id = ?
              AND user_id = ?
              AND status = 'awaiting_confirmation'
        """, (
            serialize(preview),
            preview_id,
            user_id
        ))

        if cursor.rowcount != 1:
            raise ValueError(
                "Could not confirm the cart change."
            )

    return {
        "message": "Cart change confirmed successfully.",
        "preview": preview,
        "cart": updated_cart
    }


def cancel_cart_change_preview(
    preview_id: str,
    user_id: str
) -> dict:
    """
    Cancel a pending cart change preview.

    Cancelling a preview does not modify the cart.
    """

    with get_connection() as connection:

        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT user_id, status, data
            FROM cart_change_previews
            WHERE preview_id = ?
        """, (preview_id,)).fetchone()

        if row is None:
            raise ValueError(
                "Cart change preview not found."
            )

        if row["user_id"] != user_id:
            raise PermissionError(
                "You cannot cancel another user's cart preview."
            )

        if row["status"] != "awaiting_confirmation":
            raise ValueError(
                "This cart preview can no longer be cancelled."
            )

        preview = deserialize(row["data"])

        preview["status"] = "cancelled"
        preview["cancelled_at"] = get_utc_now().isoformat()

        cursor = connection.execute("""
            UPDATE cart_change_previews
            SET status = 'cancelled',
                data = ?
            WHERE preview_id = ?
              AND user_id = ?
              AND status = 'awaiting_confirmation'
        """, (
            serialize(preview),
            preview_id,
            user_id
        ))

        if cursor.rowcount != 1:
            raise ValueError(
                "Could not cancel the cart preview."
            )

    return {
        "message": "Cart change cancelled.",
        "preview": preview
    }


# ==========================================
# ORDER PREVIEW OPERATIONS
# ==========================================

def save_preview(preview: dict) -> dict:
    """
    Insert a new order preview.

    Existing previews cannot be overwritten.
    This prevents resetting a previously confirmed
    or placed preview.
    """

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO previews (
                preview_id,
                user_id,
                status,
                data
            )
            VALUES (?, ?, ?, ?)
        """, (
            preview["preview_id"],
            preview["user_id"],
            preview["status"],
            serialize(preview)
        ))

    return preview


def get_preview(preview_id: str) -> Optional[dict]:
    """Retrieve an order preview."""

    with get_connection() as connection:

        row = connection.execute("""
            SELECT data
            FROM previews
            WHERE preview_id = ?
        """, (preview_id,)).fetchone()

    return deserialize(row["data"]) if row else None


def confirm_preview(
    preview_id: str,
    user_id: str,
    acknowledge_high_value: bool = False,
) -> dict:
    """
    Record explicit confirmation from the authenticated user.

    Only previews awaiting confirmation can be confirmed.
    """

    with get_connection() as connection:

        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT user_id, status, data
            FROM previews
            WHERE preview_id = ?
        """, (preview_id,)).fetchone()

        if row is None:
            raise ValueError("Order preview not found.")

        if row["user_id"] != user_id:
            raise PermissionError(
                "You cannot confirm another user's order."
            )

        if row["status"] != "awaiting_confirmation":
            raise ValueError(
                "This preview is no longer awaiting confirmation."
            )

        preview = deserialize(row["data"])

        if preview.get("confirmed_at"):
            raise ValueError(
                "This preview has already been confirmed."
            )

        if preview.get("total", 0) > 2000 and acknowledge_high_value is not True:
            raise ValueError("Please explicitly acknowledge the order total above ₹2,000.")
        if preview.get("total", 0) > 2000:
            preview["high_value_acknowledged"] = True

        preview["confirmed_at"] = (
            get_utc_now().isoformat()
        )

        cursor = connection.execute("""
            UPDATE previews
            SET data = ?
            WHERE preview_id = ?
              AND user_id = ?
              AND status = 'awaiting_confirmation'
        """, (
            serialize(preview),
            preview_id,
            user_id
        ))

        if cursor.rowcount != 1:
            raise ValueError(
                "Could not record order confirmation."
            )

    return preview


# ==========================================
# ATOMIC ORDER PLACEMENT
# ==========================================

def place_order_atomic(
    preview_id: str,
    user_id: str,
    order: dict
) -> dict:
    """
    Atomically:
    1. Validate the confirmed preview.
    2. Mark the preview as placed.
    3. Save the order.
    4. Clear the user's cart.

    All operations succeed together or are rolled back together.
    """

    with get_connection() as connection:

        # Obtain the SQLite write lock before checking.
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT user_id, status, data
            FROM previews
            WHERE preview_id = ?
        """, (preview_id,)).fetchone()

        if row is None:
            raise ValueError("Order preview not found.")

        if row["user_id"] != user_id:
            raise PermissionError(
                "You cannot place another user's order."
            )

        if row["status"] != "awaiting_confirmation":
            raise ValueError(
                "This preview has already been used or is no longer valid."
            )

        preview = deserialize(row["data"])

        # Explicit user confirmation is mandatory.
        if not preview.get("confirmed_at"):
            raise ValueError(
                "Explicit user confirmation is required."
            )

        if order.get("preview_id") != preview_id:
            raise ValueError("Order preview ID mismatch.")

        if order.get("user_id") != user_id:
            raise ValueError("Order user ID mismatch.")

        existing_order = connection.execute("""
            SELECT order_id
            FROM orders
            WHERE preview_id = ?
        """, (preview_id,)).fetchone()

        if existing_order is not None:
            raise ValueError(
                "An order has already been created for this preview."
            )

        # STEP 1: Update preview status.
        preview["status"] = "placed"

        cursor = connection.execute("""
            UPDATE previews
            SET status = 'placed',
                data = ?
            WHERE preview_id = ?
              AND user_id = ?
              AND status = 'awaiting_confirmation'
        """, (
            serialize(preview),
            preview_id,
            user_id
        ))

        if cursor.rowcount != 1:
            raise ValueError(
                "Could not update order preview."
            )

        # STEP 2: Save the order.
        connection.execute("""
            INSERT INTO orders (
                order_id,
                user_id,
                preview_id,
                status,
                data
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            order["order_id"],
            user_id,
            preview_id,
            order["status"],
            serialize(order)
        ))

        # STEP 3: Clear only this user's cart.
        cart_row = connection.execute("""
            SELECT data
            FROM carts
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        if cart_row is not None:

            cart = deserialize(cart_row["data"]) or {}

            cart["user_id"] = user_id
            cart["items"] = []
            cart["restaurant_id"] = None
            cart["item_count"] = 0
            cart["total"] = 0

            connection.execute("""
                UPDATE carts
                SET data = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
            """, (
                serialize(cart),
                user_id
            ))

    return order


# ==========================================
# ORDER OPERATIONS
# ==========================================

def save_order(order: dict) -> dict:
    """Insert or update an order."""

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO orders (
                order_id,
                user_id,
                preview_id,
                status,
                data
            )
            VALUES (?, ?, ?, ?, ?)

            ON CONFLICT(order_id)
            DO UPDATE SET
                status = excluded.status,
                data = excluded.data
        """, (
            order["order_id"],
            order["user_id"],
            order["preview_id"],
            order["status"],
            serialize(order)
        ))

    return order


def get_order(order_id: str) -> Optional[dict]:
    """Retrieve an order by its ID."""

    with get_connection() as connection:

        row = connection.execute("""
            SELECT data
            FROM orders
            WHERE order_id = ?
        """, (order_id,)).fetchone()

    return deserialize(row["data"]) if row else None


def get_user_orders(user_id: str) -> list:
    """Retrieve all orders belonging to a user."""

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT data
            FROM orders
            WHERE user_id = ?
            ORDER BY created_at DESC
        """, (user_id,)).fetchall()

    return [
        deserialize(row["data"])
        for row in rows
    ]


# ==========================================
# DATABASE HEALTH
# ==========================================

def check_database_connection() -> bool:
    """Check whether SQLite is accessible."""

    try:

        with get_connection() as connection:
            connection.execute("SELECT 1")

        return True

    except sqlite3.Error:
        return False


# ==========================================
# INITIALIZE DATABASE
# ==========================================

initialize_database()


def update_simulated_order(order_id: str, user_id: str, cancel=False, now=None) -> dict:
    """Persist elapsed demo transitions and optional cancellation together."""
    from commerce_api.order_service import advance_simulated_order, cancel_order, OrderError
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT data FROM orders WHERE order_id = ? AND user_id = ?",
            (order_id, user_id),
        ).fetchone()
        if row is None:
            raise OrderError("Order not found.")
        order = advance_simulated_order(deserialize(row["data"]), now=now)
        if cancel:
            order = cancel_order([order], order_id, user_id)
            if order.get("status_simulated"):
                order["status_code"] = "CANCELLED"
        connection.execute(
            "UPDATE orders SET status = ?, data = ? WHERE order_id = ? AND user_id = ?",
            (order["status"], serialize(order), order_id, user_id),
        )
    return order
