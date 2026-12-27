"""Functional Round 2 regression tests using synthetic data."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from commerce_api.safety import check_dish_safety, get_allergen_violations
from commerce_api.restaurant_service import delivery_estimate
from commerce_api.order_service import advance_simulated_order
from agent.grounded import grounded_reply


@pytest.mark.parametrize("diet,food,jain,allowed", [
    ("veg", "veg", False, True), ("veg", "egg", False, False),
    ("jain", "veg", True, True), ("jain", "nonveg", True, False),
    ("jain", "veg", False, False), ("eggetarian", "egg", False, True),
    ("eggetarian", "nonveg", False, False), ("eggetarian", "veg", False, True),
    ("nonveg", "nonveg", False, True), ("nonveg", "veg", False, True),
    ("unknown", "veg", False, False),
])
def test_diet(diet, food, jain, allowed):
    dish = {"veg_type": food, "jain_friendly": jain}
    assert (not check_dish_safety(dish, {"diet": diet})) is allowed


def test_allergens_require_complete_verified_data():
    assert get_allergen_violations({"allergens": []}, ["peanut"])
    assert get_allergen_violations({"allergen_data_verified": True}, ["peanut"])
    assert get_allergen_violations({"allergen_data_verified": True, "allergens": ["peanut"]}, ["peanut"])
    assert not get_allergen_violations({"allergen_data_verified": True, "allergens": []}, ["peanut"])


def test_eta_uses_coordinates_and_prep():
    restaurant = {"lat": 17.0, "lng": 78.0}
    dishes = [{"prep_minutes": 20}, {"prep_minutes": 12}]
    assert delivery_estimate(restaurant, dishes, 17.0, 78.0)["eta_minutes"] == 12
    estimate = delivery_estimate(restaurant, dishes, 17.01, 78.0)
    assert estimate["eta_minutes"] > 12 and estimate["distance_km"] > 0
    assert delivery_estimate(restaurant, dishes)["eta_minutes"] is None
    assert delivery_estimate(restaurant, [], 17.0, 78.0)["eta_minutes"] is None


@pytest.mark.parametrize("seconds,status", [
    (0, "placed"), (15, "accepted"), (30, "preparing"),
    (60, "out_for_delivery"), (120, "delivered"), (300, "delivered"),
])
def test_simulated_milestones(seconds, status):
    created = datetime(2026, 1, 1, tzinfo=timezone.utc)
    order = {"created_at": created.isoformat(), "status": "placed", "status_simulated": True}
    updated = advance_simulated_order(order, created + timedelta(seconds=seconds))
    assert updated["status"] == status
    assert updated["status_code"] == status.upper()
    assert updated["status_history"][-1]["status"] == status.upper()
    assert order["status"] == "placed"


def test_cancelled_simulation_does_not_advance():
    order = {"status": "cancelled", "status_simulated": True, "created_at": "2026-01-01T00:00:00+00:00"}
    assert advance_simulated_order(order)["status"] == "cancelled"


def test_spelled_quantity_uses_preview():
    class Session:
        async def call_tool(self, name, arguments):
            if name == "view_cart":
                return {"items": [{"dish_id": "D1", "quantity": 1}]}
            assert name == "preview_cart_change"
            assert arguments == {"operation": "set_quantity", "dish_id": "D1", "quantity": 2}
            return {"preview_id": "test", "can_confirm": True}
    result = asyncio.run(grounded_reply(Session(), "Make it two", [], [],
        lambda x: {"is_error": False, "content": [x]}))
    assert result["tool_calls"][-1]["tool"] == "preview_cart_change"


def test_replacement_uses_menu_and_preview():
    class Session:
        async def call_tool(self, name, arguments):
            if name == "view_cart":
                return {"restaurant_id": "R1", "items": [{"dish_id": "D1", "name": "Paneer"}]}
            if name == "get_menu":
                return {"dishes": [{"id": "D1", "name": "Paneer", "spice_level": 4},
                                   {"id": "D2", "name": "Mild Rice", "spice_level": 1, "price": 100}]}
            assert name == "preview_cart_change"
            assert arguments == {"operation": "replace", "dish_id": "D1", "replacement_dish_id": "D2"}
            return {"preview_id": "test"}
    result = asyncio.run(grounded_reply(Session(), "Replace the paneer with something less spicy", [], [],
        lambda x: {"is_error": False, "content": [x]}))
    assert "Mild Rice" in result["response"]


from test_cart_change_preview import client_and_headers, cart


def test_rejected_addition_leaves_cart_unchanged(client_and_headers):
    client, headers, profile = client_and_headers
    profile["diet"] = "eggetarian"
    profile["allergens"] = ["dairy"]
    assert client.post("/profiles", headers=headers, json=profile).status_code == 200
    before = cart(client, headers)
    response = client.post("/cart/add", headers=headers, json={
        "user_id": "preview-test", "dish_id": "D0396", "quantity": 1})
    assert response.status_code == 400
    assert cart(client, headers) == before


def test_high_value_preview_requires_extra_acknowledgement(client_and_headers):
    client, headers, profile = client_and_headers
    profile["budget"] = 5000
    assert client.post("/profiles", headers=headers, json=profile).status_code == 200
    assert client.post("/cart/add", headers=headers, json={
        "user_id": "preview-test", "dish_id": "D0396", "quantity": 3}).status_code == 200
    from commerce_api import main
    from datetime import time
    original = main.get_current_time
    main.get_current_time = lambda: time(13)
    try:
        preview = client.post("/orders/preview", headers=headers, json={
            "user_id": "preview-test", "delivery_address": "42 Main Road, Hyderabad"})
        assert preview.status_code == 200
        data = preview.json()
        assert data["requires_high_value_acknowledgement"] is True
        assert client.post("/orders/confirm", headers=headers,
            json={"preview_id": data["preview_id"]}).status_code == 400
        assert client.post("/orders/confirm", headers=headers, json={
            "preview_id": data["preview_id"], "acknowledge_high_value": True}).status_code == 200
        assert cart(client, headers)["total"] == 2368
    finally:
        main.get_current_time = original


def test_replacement_preview_does_not_change_cart(client_and_headers):
    client, headers, _ = client_and_headers
    from commerce_api.main import dishes
    replacement = next(d for d in dishes if d["restaurant_id"] == "R016"
                       and d["id"] != "D0396" and d["veg_type"] == "veg"
                       and d["price"] < 1000)
    response = client.post("/cart/preview-change", headers=headers, json={
        "operation": "replace", "dish_id": "D0396", "replacement_dish_id": replacement["id"]})
    assert response.status_code == 200
    assert response.json()["proposed_cart"]["items"][0]["dish_id"] == replacement["id"]
    assert cart(client, headers)["items"][0]["dish_id"] == "D0396"
