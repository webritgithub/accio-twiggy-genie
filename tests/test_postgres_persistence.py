"""Functional persistence checks in a temporary PostgreSQL schema."""
from datetime import datetime, timedelta, timezone

from commerce_api import database


def test_conversation_and_cart_persist(pg_database):
    database.save_profile({"user_id": "synthetic", "diet": "veg", "budget": 500})
    conversation = database.create_conversation("synthetic")
    database.save_message(conversation["conversation_id"], "synthetic", "user", "Hello")
    database.save_message(conversation["conversation_id"], "synthetic", "assistant", "Welcome")
    messages = database.get_conversation_messages(conversation["conversation_id"], "synthetic")
    assert [m["content"] for m in messages] == ["Hello", "Welcome"]
    cart = {"user_id": "synthetic", "restaurant_id": "R001",
            "items": [{"dish_id": "D0001", "quantity": 2}]}
    database.save_cart(cart)
    assert database.get_cart("synthetic") == cart


def test_simulated_order_persistence(pg_database):
    database.save_profile({"user_id": "synthetic"})
    created = datetime.now(timezone.utc) - timedelta(seconds=121)
    order = {"order_id": "ORD-SYNTHETIC", "user_id": "synthetic",
             "preview_id": "synthetic-preview", "status": "placed",
             "status_simulated": True, "created_at": created.isoformat()}
    database.save_order(order)
    updated = database.update_simulated_order("ORD-SYNTHETIC", "synthetic")
    assert updated["status"] == "delivered"
    assert database.get_order("ORD-SYNTHETIC")["status"] == "delivered"


def test_simulated_cancellation_persists(pg_database):
    database.save_profile({"user_id": "synthetic"})
    created = datetime.now(timezone.utc)
    order = {"order_id": "ORD-CANCEL-SYNTHETIC", "user_id": "synthetic",
             "preview_id": "synthetic-cancel-preview", "status": "placed",
             "status_simulated": True, "created_at": created.isoformat()}
    database.save_order(order)
    cancelled = database.update_simulated_order(
        order["order_id"], "synthetic", cancel=True, now=created
    )
    assert cancelled["status"] == "cancelled"
    assert database.get_order(order["order_id"])["status"] == "cancelled"
