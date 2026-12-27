
import asyncio
import json
import os
import secrets

import httpx

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


# ==========================================
# CONFIGURATION
# ==========================================

API_URL = os.getenv(
    "COMMERCE_API_URL",
    "http://127.0.0.1:8000",
).rstrip("/")

MCP_URL = os.getenv(
    "MCP_URL",
    "http://127.0.0.1:8001/mcp",
)


# ==========================================
# MCP RESULT PARSER
# ==========================================

def parse_result(result):
    """Convert MCP text content into a Python dictionary."""

    for content in result.content:

        if content.type == "text":

            try:
                return json.loads(content.text)

            except json.JSONDecodeError:
                return {"raw": content.text}

    return {}


# ==========================================
# CREATE TEST USER
# ==========================================

async def create_test_user(client, label):
    """Register, log in and create a profile."""

    user_id = (
        f"isolation_{label}_{secrets.token_hex(4)}"
    )

    password = secrets.token_urlsafe(16)

    # Register
    register_response = await client.post(
        f"{API_URL}/auth/register",
        json={
            "user_id": user_id,
            "password": password,
        },
    )

    assert register_response.status_code in (200, 201), (
        f"Registration failed: {register_response.text}"
    )

    # Login
    login_response = await client.post(
        f"{API_URL}/auth/login",
        json={
            "user_id": user_id,
            "password": password,
        },
    )

    assert login_response.status_code == 200, (
        f"Login failed: {login_response.text}"
    )

    access_token = login_response.json()["access_token"]

    # Create profile
    profile_response = await client.post(
        f"{API_URL}/profiles",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "user_id": user_id,
            "diet": "vegetarian",
            "allergens": [],
            "city": "Hyderabad",
            "budget": 1000,
            "jain_friendly": False,
        },
    )

    assert profile_response.status_code in (200, 201), (
        f"Profile creation failed: {profile_response.text}"
    )

    print(f"Created user: {user_id}")

    return {
        "user_id": user_id,
        "access_token": access_token,
    }


# ==========================================
# AUTHENTICATED MCP TOOL CALL
# ==========================================

async def call_mcp_tool(
    access_token,
    tool_name,
    arguments=None,
):
    """Call an MCP tool using the specified user's token."""

    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    async with streamablehttp_client(
        MCP_URL,
        headers=headers,
    ) as streams:

        read_stream, write_stream, _ = streams

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            result = await session.call_tool(
                tool_name,
                arguments=arguments or {},
            )

            return parse_result(result)


# ==========================================
# MAIN MULTI-USER ISOLATION TEST
# ==========================================

async def test_multi_user_isolation():

    print("\nTesting Twiggy multi-user isolation...")

    async with httpx.AsyncClient(timeout=30.0) as client:

        # ======================================
        # STEP 1: CREATE TWO USERS
        # ======================================

        user_a = await create_test_user(client, "A")
        user_b = await create_test_user(client, "B")

        token_a = user_a["access_token"]
        token_b = user_b["access_token"]

        print("\nUser A and User B created successfully.")

        # ======================================
        # STEP 2: FIND RESTAURANT
        # ======================================

        restaurant_result = await call_mcp_tool(
            token_a,
            "search_restaurants",
            {
                "city": "Hyderabad",
                "open_now_only": True,
            },
        )

        restaurants = restaurant_result.get(
            "restaurants",
            [],
        )

        assert restaurants, (
            "No open Hyderabad restaurant found. "
            "Try again when a restaurant is accepting orders."
        )

        restaurant_id = restaurants[0]["id"]

        # ======================================
        # STEP 3: GET MENU
        # ======================================

        menu_result = await call_mcp_tool(
            token_a,
            "get_menu",
            {
                "restaurant_id": restaurant_id,
                "veg_type": "veg",
            },
        )

        dishes = menu_result.get("dishes", [])

        assert dishes, (
            f"No vegetarian dishes found for {restaurant_id}"
        )

        dish_id = dishes[0]["id"]

        print(f"\nSelected restaurant: {restaurant_id}")
        print(f"Selected dish: {dish_id}")

        # ======================================
        # TEST 1: USER A ADDS ITEM TO CART
        # ======================================

        add_a = await call_mcp_tool(
            token_a,
            "add_to_cart",
            {
                "dish_id": dish_id,
                "quantity": 1,
                "max_budget": 1000,
            },
        )

        assert "error" not in add_a, (
            f"User A could not add item: {add_a}"
        )

        print("\nPASSED: User A added an item to their cart.")

        # ======================================
        # TEST 2: USER B CREATES THEIR OWN CART
        # ======================================

        add_b = await call_mcp_tool(
            token_b,
            "add_to_cart",
            {
                "dish_id": dish_id,
                "quantity": 2,
                "max_budget": 1000,
            },
        )

        assert "error" not in add_b, (
            f"User B could not add item: {add_b}"
        )

        print("User B added their own cart item.")

        # ======================================
        # TEST 3: VERIFY CART ISOLATION
        # ======================================

        cart_a = await call_mcp_tool(
            token_a,
            "view_cart",
        )

        cart_b = await call_mcp_tool(
            token_b,
            "view_cart",
        )

        assert "error" not in cart_a, (
            f"User A cart request failed: {cart_a}"
        )

        assert "error" not in cart_b, (
            f"User B cart request failed: {cart_b}"
        )

        items_a = cart_a.get("items", [])
        items_b = cart_b.get("items", [])

        assert items_a, (
            f"User A's cart should contain an item: {cart_a}"
        )

        assert items_b, (
            f"User B's cart should contain an item: {cart_b}"
        )

        assert items_a[0].get("quantity") == 1, (
            f"Unexpected User A cart contents: {cart_a}"
        )

        assert items_b[0].get("quantity") == 2, (
            f"Unexpected User B cart contents: {cart_b}"
        )

        print(
            "PASSED: User A and User B have independent carts."
        )

        # ======================================
        # STEP 4: USER A CREATES ORDER PREVIEW
        # ======================================

        preview_result = await call_mcp_tool(
            token_a,
            "preview_order",
            {
                "delivery_address": "Nerul, Navi Mumbai",
            },
        )

        assert "error" not in preview_result, (
            f"User A preview failed: {preview_result}"
        )

        preview_id = preview_result.get("preview_id")

        assert preview_id, (
            f"Preview ID missing: {preview_result}"
        )

        print("\nUser A checkout preview created.")

        # ======================================
        # TEST 4: USER B CANNOT CONFIRM USER A PREVIEW
        # ======================================

        confirm_b = await client.post(
            f"{API_URL}/orders/confirm",
            headers={
                "Authorization": f"Bearer {token_b}",
            },
            json={
                "preview_id": preview_id,
            },
        )

        assert confirm_b.status_code in (400, 403, 404), (
            "SECURITY FAILURE: User B unexpectedly accessed "
            f"User A's preview. HTTP {confirm_b.status_code}: "
            f"{confirm_b.text}"
        )

        assert (
            "another user's order" in confirm_b.text.lower()
        ), (
            "Expected an explicit ownership rejection, "
            f"but received: {confirm_b.text}"
        )

        print(
            "PASSED: User B cannot confirm User A's preview."
        )

        # ======================================
        # STEP 5: USER A CONFIRMS THEIR OWN PREVIEW
        # ======================================

        confirm_a = await client.post(
            f"{API_URL}/orders/confirm",
            headers={
                "Authorization": f"Bearer {token_a}",
            },
            json={
                "preview_id": preview_id,
            },
        )

        assert confirm_a.status_code == 200, (
            "User A could not confirm their own preview: "
            f"{confirm_a.text}"
        )

        print(
            "PASSED: User A confirmed their own preview."
        )

        # ======================================
        # STEP 6: USER A PLACES THEIR ORDER
        # ======================================

        order_result = await call_mcp_tool(
            token_a,
            "place_order",
            {
                "preview_id": preview_id,
            },
        )

        assert "error" not in order_result, (
            f"User A order placement failed: {order_result}"
        )

        order_id = order_result.get("order_id")

        assert order_id, (
            f"Order ID missing: {order_result}"
        )

        print(f"\nUser A placed order: {order_id}")

        # ======================================
        # TEST 5: USER B CANNOT TRACK USER A ORDER
        # ======================================

        track_b = await call_mcp_tool(
            token_b,
            "track_order",
            {
                "order_id": order_id,
            },
        )

        assert track_b.get("status_code") in (
            400,
            403,
            404,
        ), (
            "SECURITY FAILURE: User B accessed User A's order: "
            f"{track_b}"
        )

        print(
            "PASSED: User B cannot track User A's order."
        )

        # ======================================
        # TEST 6: USER A CAN TRACK THEIR OWN ORDER
        # ======================================

        track_a = await call_mcp_tool(
            token_a,
            "track_order",
            {
                "order_id": order_id,
            },
        )

        assert "error" not in track_a, (
            f"User A cannot track their own order: {track_a}"
        )

        print(
            "PASSED: User A can track their own order."
        )

    # ==========================================
    # FINAL RESULT
    # ==========================================

    print("\n==========================================")
    print("ALL MULTI-USER ISOLATION TESTS PASSED")
    print("==========================================")


# ==========================================
# RUN TEST
# ==========================================

if __name__ == "__main__":

    try:
        asyncio.run(test_multi_user_isolation())

    except Exception as exc:

        print("\nMULTI-USER TEST FAILED:")
        print(str(exc))

        raise
