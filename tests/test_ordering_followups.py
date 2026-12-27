"""Regression tests for grounded ordering and persisted demo timelines."""
import asyncio
from datetime import datetime, timedelta, timezone

from agent.grounded import grounded_reply
from commerce_api import database
from commerce_api.main import order_tracking
from commerce_api.schemas import OrderLookupRequest


class SearchSession:
    def __init__(self, exact=None, alternatives=None):
        self.exact = exact or []
        self.alternatives = alternatives or []
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if name == "search_restaurants":
            dishes = self.exact if len(arguments.get("dish_terms", [])) != 1 else self.alternatives
            return {"restaurants": [{"id": "R1", "menu_summary": {"matching_dishes": dishes}}]}
        if name == "add_to_cart":
            return {"items": [{"dish_id": arguments["dish_id"], "quantity": arguments["quantity"],
                              "name": "Requested dish", "subtotal": 240}], "total": 240}
        if name == "preview_order":
            return {"preview_id": "preview", "status": "awaiting_confirmation"}
        raise AssertionError(name)


def run(message, session):
    return asyncio.run(grounded_reply(session, message, [], [],
        lambda value: {"is_error": False, "content": [value]}))


def test_spicy_request_keeps_time_price_and_allergy_constraints():
    session = SearchSession()
    result = run("Order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian", session)
    assert len(session.calls) == 1
    args = session.calls[0][1]
    assert args["diet"] == "veg" and args["min_spice_level"] == 3
    assert args["max_eta_minutes"] == 30 and args["max_price"] < 300
    assert args["allergens_to_avoid"] == ["peanut"]
    assert "couldn't verify" in result["response"]
    assert all(name != "add_to_cart" for name, _ in session.calls)


def test_missing_exact_dish_offers_priced_alternative_without_adding():
    session = SearchSession(alternatives=[{"id": "D2", "name": "Paneer Rice", "price": 250}])
    result = run("Order 10 paneer biryanis for the office", session)
    assert "₹2500 for 10" in result["response"] and "above ₹2,000" in result["response"]
    assert "alternatives" in result["response"]
    assert all(name == "search_restaurants" for name, _ in session.calls)


def test_unavailable_named_dish_requires_choice():
    session = SearchSession(alternatives=[{"id": "D2", "name": "Chicken Rice", "price": 180}])
    result = run("Chicken biryani for two", session)
    assert "Chicken Rice" in result["response"] and "₹360 for 2" in result["response"]
    assert [name for name, _ in session.calls] == ["search_restaurants", "search_restaurants"]


def test_exact_match_is_previewed_without_placement():
    session = SearchSession(exact=[{"id": "D1", "name": "Chicken Biryani", "price": 120}])
    result = run("Chicken biryani for two", session)
    assert session.calls[1] == ("add_to_cart", {"dish_id": "D1", "quantity": 2})
    assert session.calls[2][0] == "preview_order"
    assert "confirm or cancel" in result["response"]


def test_simulated_status_is_persisted_and_returned_by_tracking(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "timeline.db")
    database.initialize_database()
    database.save_profile({"user_id": "synthetic"})
    created = datetime.now(timezone.utc) - timedelta(seconds=121)
    order = {"order_id": "ORD-SYNTHETIC", "user_id": "synthetic",
             "preview_id": "synthetic-preview", "status": "placed",
             "status_simulated": True, "created_at": created.isoformat()}
    database.save_order(order)
    for seconds, status in [(0, "placed"), (15, "accepted"), (30, "preparing"),
                            (60, "out_for_delivery"), (120, "delivered")]:
        updated = database.update_simulated_order("ORD-SYNTHETIC", "synthetic",
                                                  now=created + timedelta(seconds=seconds))
        assert updated["status"] == status
        assert database.get_order("ORD-SYNTHETIC")["status"] == status
    tracked = order_tracking(OrderLookupRequest(user_id="synthetic", order_id="ORD-SYNTHETIC"),
                             authenticated_user_id="synthetic")
    assert tracked["status"] == "delivered" and tracked["status_simulated"]
    assert len(tracked["status_history"]) == 5
