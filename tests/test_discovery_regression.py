"""Discovery and new-cart regressions with a temporary database."""
import asyncio
import pytest
from fastapi.testclient import TestClient

from commerce_api import database
from commerce_api.auth_service import initialize_auth_tables
from commerce_api.main import app
from agent.grounded import grounded_reply


@pytest.fixture
def new_user(tmp_path, monkeypatch):
    from datetime import time
    from commerce_api import main
    monkeypatch.setattr(main, "get_current_time", lambda: time(13))
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "discovery.db")
    database.initialize_database()
    initialize_auth_tables()
    with TestClient(app) as client:
        credentials = {"user_id": "discovery-fixture", "password": "TestPassword123!"}
        assert client.post("/auth/register", json=credentials).status_code == 200
        token = client.post("/auth/login", json=credentials).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        profile = {"user_id": credentials["user_id"], "city": "Hyderabad",
                   "diet": "eggetarian", "allergens": ["peanut"], "budget": 500,
                   "jain_friendly": False}
        assert client.post("/profiles", headers=headers, json=profile).status_code == 200
        yield client, headers, credentials["user_id"]


def test_vegetarian_listing_is_not_an_allergy_safe_menu(new_user):
    client, headers, _ = new_user
    response = client.post("/restaurants/search", json={
        "city": "Hyderabad", "diet": "veg", "open_now_only": True,
        "include_menu_summary": True, "allergens_to_avoid": ["peanut"], "max_price": 500})
    assert response.status_code == 200
    rows = response.json()["restaurants"]
    assert len(rows) >= 3
    row = next(r for r in rows if r["menu_summary"]["listed_dish_count"] > 0)
    summary = row["menu_summary"]
    assert summary["listed_price_range"]["max"] <= 500
    assert summary["allergen_check_required"] is True
    assert summary["verified_match_count"] == 0
    menu = client.post("/menu/search", json={"restaurant_id": row["id"], "diet": "veg",
                       "veg_type": "veg", "allergens_to_avoid": ["peanut"]})
    assert menu.status_code == 200 and menu.json()["dishes"] == []


def test_new_user_cart_is_empty_without_creation(new_user):
    client, headers, uid = new_user
    response = client.post("/cart/view", headers=headers, json={"user_id": uid})
    assert response.status_code == 200
    assert response.json()["items"] == [] and response.json()["total"] == 0
    assert database.get_cart(uid) is None


def test_discovery_uses_one_search_and_labels_unverified_allergens():
    class Session:
        def __init__(self):
            self.calls = []

        async def call_tool(self, name, arguments):
            self.calls.append((name, arguments))
            assert name == "search_restaurants"
            assert arguments["diet"] == "veg" and arguments["include_menu_summary"]
            return {"restaurants": [
                {"id": f"R{i}", "name": f"Kitchen {i}", "rating": 5 - i / 10,
                 "menu_summary": {"listed_dish_count": 2,
                   "listed_price_range": {"min": 120, "max": 250},
                   "allergen_check_required": True, "verified_match_count": 0}}
                for i in range(15)]}

    session = Session()
    result = asyncio.run(grounded_reply(session,
        "Find vegetarian restaurants in Hyderabad. Show me the top 3 options with their ratings and prices.",
        [], [], lambda value: {"is_error": False, "content": [value]}))
    assert len(session.calls) == 1
    assert result["response"].count("Listed dish prices") == 3
    assert "Allergy suitability unverified" in result["response"]
    assert "₹120" in result["response"]
