
import pytest
from fastapi.testclient import TestClient

from commerce_api import database
from commerce_api.auth_service import initialize_auth_tables
from commerce_api.main import app


@pytest.fixture
def two_users(tmp_path, monkeypatch):
    monkeypatch.setattr(
        database, "DATABASE_PATH", tmp_path / "cart-isolation.db"
    )
    database.initialize_database()
    initialize_auth_tables()

    with TestClient(app) as client:
        users = {}

        for user_id in ("cart_user_a", "cart_user_b"):
            credentials = {
                "user_id": user_id,
                "password": "TestPassword123!",
            }

            assert client.post(
                "/auth/register", json=credentials
            ).status_code == 200

            login = client.post("/auth/login", json=credentials)
            assert login.status_code == 200

            headers = {
                "Authorization": "Bearer "
                + login.json()["access_token"]
            }

            profile = {
                "user_id": user_id,
                "diet": "veg",
                "city": "Hyderabad",
                "allergens": [],
                "budget": 2000,
            }

            assert client.post(
                "/profiles", headers=headers, json=profile
            ).status_code == 200

            users[user_id] = headers

        yield client, users


def get_cart(client, headers, user_id):
    response = client.post(
        "/cart/view",
        headers=headers,
        json={"user_id": user_id},
    )
    assert response.status_code == 200
    return response.json()


def test_cart_add_uses_authenticated_identity(two_users):
    client, users = two_users

    user_a = users["cart_user_a"]
    user_b = users["cart_user_b"]

    # User A attempts to add a dish while supplying User B's ID.
    response = client.post(
        "/cart/add",
        headers=user_a,
        json={
            "user_id": "cart_user_b",
            "dish_id": "D0396",
            "quantity": 1,
        },
    )

    assert response.status_code == 200, response.text

    cart_a = get_cart(client, user_a, "cart_user_a")
    cart_b = get_cart(client, user_b, "cart_user_b")

    # The authenticated user's cart must receive the item.
    assert len(cart_a["items"]) == 1
    assert cart_a["items"][0]["dish_id"] == "D0396"
    assert cart_a["items"][0]["quantity"] == 1

    # The supplied user_id must not redirect the operation.
    assert cart_b["items"] == []
    assert cart_b["total"] == 0


def test_cart_add_requires_authentication(two_users):
    client, _ = two_users

    response = client.post(
        "/cart/add",
        json={
            "user_id": "cart_user_b",
            "dish_id": "D0396",
            "quantity": 1,
        },
    )

    assert response.status_code == 401
