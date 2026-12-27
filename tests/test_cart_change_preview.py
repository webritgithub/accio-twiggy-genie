"""Regression tests for read-only cart previews and explicit confirmation."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from commerce_api import database
from commerce_api.auth_service import initialize_auth_tables
from commerce_api.main import app
from agent.grounded import grounded_reply


@pytest.fixture
def client_and_headers(pg_database):
    with TestClient(app) as client:
        credentials = {"user_id": "preview-test", "password": "TestPassword123!"}
        assert client.post("/auth/register", json=credentials).status_code == 200
        login = client.post("/auth/login", json=credentials)
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        profile = {"user_id": "preview-test", "diet": "veg", "city": "Hyderabad",
                   "allergens": [], "budget": 2000}
        assert client.post("/profiles", headers=headers, json=profile).status_code == 200
        assert client.post("/cart/add", headers=headers, json={
            "user_id": "preview-test", "dish_id": "D0396", "quantity": 1}).status_code == 200
        yield client, headers, profile


def preview(client, headers, quantity=2):
    return client.post("/cart/preview-change", headers=headers, json={
        "operation": "set_quantity", "dish_id": "D0396", "quantity": quantity})


def cart(client, headers):
    return client.post("/cart/view", headers=headers, json={"user_id": "preview-test"}).json()


def test_quantity_preview_requires_confirmation(client_and_headers):
    client, headers, _ = client_and_headers
    response = preview(client, headers)
    assert response.status_code == 200
    data = response.json()
    assert data["can_confirm"] is True
    assert data["requires_confirmation"] is True
    assert data["current_cart"]["total"] == 592
    assert data["proposed_cart"]["items"][0]["dish_id"] == "D0396"
    assert data["proposed_cart"]["items"][0]["quantity"] == 2
    assert data["proposed_cart"]["total"] == 1184
    assert cart(client, headers)["items"][0]["quantity"] == 1
    confirmed = client.post("/cart/confirm-change", headers=headers,
                            json={"preview_id": data["preview_id"]})
    assert confirmed.status_code == 200
    assert cart(client, headers)["total"] == 1184
    assert client.post("/cart/confirm-change", headers=headers,
                       json={"preview_id": data["preview_id"]}).status_code == 400


@pytest.mark.parametrize("quantity", [0, -1, 1.5, True, "2", None])
def test_invalid_quantity_does_not_change_cart(client_and_headers, quantity):
    client, headers, _ = client_and_headers
    assert preview(client, headers, quantity).status_code in (400, 422)
    assert cart(client, headers)["total"] == 592


def test_over_budget_preview_is_visible_but_cannot_be_confirmed(client_and_headers):
    client, headers, profile = client_and_headers
    profile["budget"] = 900
    assert client.post("/profiles", headers=headers, json=profile).status_code == 200
    response = preview(client, headers)
    assert response.status_code == 200
    data = response.json()
    assert data["can_confirm"] is False
    assert data["budget_warning"]
    assert data["proposed_cart"]["total"] == 1184
    assert client.post("/cart/confirm-change", headers=headers,
                       json={"preview_id": data["preview_id"]}).status_code == 400
    assert client.post("/cart/cancel-change", headers=headers,
                       json={"preview_id": data["preview_id"]}).status_code == 200
    assert cart(client, headers)["total"] == 592


def test_budget_is_rechecked_at_confirmation(client_and_headers):
    client, headers, profile = client_and_headers
    data = preview(client, headers).json()
    profile["budget"] = 900
    assert client.post("/profiles", headers=headers, json=profile).status_code == 200
    assert client.post("/cart/confirm-change", headers=headers,
                       json={"preview_id": data["preview_id"]}).status_code == 400
    assert cart(client, headers)["total"] == 592


def test_genie_reports_budget_preview():
    class Session:
        async def call_tool(self, name, arguments):
            if name == "view_cart":
                return {"items": [{"dish_id": "D0396", "quantity": 1}]}
            assert name == "preview_cart_change"
            assert arguments == {"operation": "set_quantity", "dish_id": "D0396", "quantity": 2}
            return {"preview_id": "test", "can_confirm": False,
                    "budget_warning": "Update your profile budget.",
                    "proposed_cart": {"items": [{"name": "Veg Thali", "quantity": 2,
                                                  "subtotal": 1184}], "total": 1184}}
    def extract(value):
        return {"is_error": False, "content": [value]}
    result = asyncio.run(grounded_reply(Session(), "Increase the quantity of that dish to 2.",
                                         [], [], extract))
    assert "1184" in result["response"]
    assert "Update your profile budget" in result["response"]

def test_quantity_preview_shows_updated_total(client_and_headers):
    client, headers, _ = client_and_headers
    response = preview(client, headers, quantity=2)
    assert response.status_code == 200
    proposed = response.json()["proposed_cart"]
    assert proposed["items"][0]["quantity"] == 2
    assert proposed["total"] == 1184
