
import asyncio
import json
import secrets
import uuid

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


COMMERCE_API_URL = "http://127.0.0.1:8000"
MCP_URL = "http://127.0.0.1:8001/mcp"


def parse_result(result):
    """Convert an MCP text response into Python data."""

    for content in result.content:
        if content.type == "text":
            try:
                return json.loads(content.text)
            except json.JSONDecodeError:
                return content.text

    return None


def assert_api_success(data, operation):
    """Fail the test if the Commerce API returned an error."""

    assert isinstance(data, dict), (
        f"{operation}: Expected a dictionary, received {data}"
    )

    assert data.get("error") is None, (
        f"{operation} failed: {data}"
    )


async def register_and_login():
    """Create a fresh user and obtain an access token."""

    user_id = f"user_mcp_test_{uuid.uuid4().hex[:8]}"
    password = secrets.token_urlsafe(24)

    async with httpx.AsyncClient(timeout=15.0) as client:

        register_response = await client.post(
            f"{COMMERCE_API_URL}/auth/register",
            json={
                "user_id": user_id,
                "password": password,
            },
        )

        register_response.raise_for_status()

        print("Fresh test user registered successfully.")

        login_response = await client.post(
            f"{COMMERCE_API_URL}/auth/login",
            json={
                "user_id": user_id,
                "password": password,
            },
        )

        login_response.raise_for_status()

        login_data = login_response.json()
        access_token = login_data.get("access_token")

        assert access_token, (
            f"Login did not return an access token: {login_data}"
        )

        print("Test user logged in successfully.")

        return user_id, access_token


async def create_test_profile(user_id, access_token):
    """Create a profile for the authenticated test user."""

    profile = {
        "user_id": user_id,
        "diet": "veg",
        "allergens": [],
        "city": "Hyderabad",
        "budget": 500,
        "jain_friendly": False,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:

        response = await client.post(
            f"{COMMERCE_API_URL}/profiles",
            json=profile,
            headers={
                "Authorization": f"Bearer {access_token}"
            },
        )

        response.raise_for_status()

    print("Test user profile created successfully.")


async def test_unauthenticated_connection():
    """Verify that MCP rejects a connection without a token."""

    print("\n========== TEST: UNAUTHENTICATED MCP ACCESS ==========\n")

    rejected = False

    try:
        async with streamablehttp_client(MCP_URL) as streams:

            read_stream, write_stream, _ = streams

            async with ClientSession(
                read_stream,
                write_stream,
            ) as session:

                await session.initialize()

    except Exception as exc:
        rejected = True
        print("Unauthenticated connection rejected.")
        print("Reason:", type(exc).__name__)

    assert rejected, (
        "SECURITY FAILURE: MCP accepted a connection without a token."
    )

    print("\nUnauthenticated access protection: PASSED")


async def confirm_order_directly(preview_id, access_token):
    """
    Record explicit user confirmation directly through
    the authenticated Commerce API.

    This action is deliberately not an MCP tool.
    """

    print("\n========== EXPLICIT USER CONFIRMATION ==========\n")

    async with httpx.AsyncClient(timeout=15.0) as client:

        response = await client.post(
            f"{COMMERCE_API_URL}/orders/confirm",
            json={
                "preview_id": preview_id,
            },
            headers={
                "Authorization": f"Bearer {access_token}"
            },
        )

        response.raise_for_status()

        confirmation = response.json()

    print(json.dumps(confirmation, indent=2))

    assert confirmation.get("preview_id") == preview_id, (
        f"Unexpected confirmation response: {confirmation}"
    )

    assert confirmation.get("status") == "awaiting_confirmation", (
        f"Unexpected preview status after confirmation: {confirmation}"
    )

    assert confirmation.get("confirmed_at"), (
        f"Confirmation timestamp missing: {confirmation}"
    )

    print("\nExplicit user confirmation: PASSED")

    return confirmation


async def main():

    dish_id = "D0230"

    print("\n========== PREPARING TEST ==========\n")

    user_id, access_token = await register_and_login()

    await create_test_profile(user_id, access_token)

    # --------------------------------------------------
    # 1. VERIFY AUTHENTICATION IS REQUIRED
    # --------------------------------------------------

    await test_unauthenticated_connection()

    # --------------------------------------------------
    # 2. CONNECT USING THE BEARER TOKEN
    # --------------------------------------------------

    print("\n========== CONNECTING TO MCP WITH AUTH ==========\n")

    headers = {
        "Authorization": f"Bearer {access_token}"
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

            print("Authenticated MCP connection successful.")

            # --------------------------------------------------
            # 3. DISCOVER ALL MCP TOOLS
            # --------------------------------------------------

            tools_result = await session.list_tools()

            available_tools = {
                tool.name: tool
                for tool in tools_result.tools
            }

            expected_tools = {
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "view_cart",
                "preview_order",
                "place_order",
                "track_order",
                "cancel_order",
            }

            print("\nAvailable MCP tools:")

            for tool_name in sorted(available_tools):
                print("-", tool_name)

            missing_tools = expected_tools - set(available_tools)

            assert not missing_tools, (
                f"Missing MCP tools: {missing_tools}"
            )

            print("\nAll 8 MCP tools discovered successfully.")

            # Verify that the AI cannot send a confirmation flag.

            place_order_schema = (
                available_tools["place_order"].inputSchema
            )

            place_order_properties = (
                place_order_schema.get("properties", {})
            )

            assert set(place_order_properties) == {"preview_id"}, (
                "SECURITY FAILURE: place_order exposes unexpected "
                f"arguments: {place_order_properties}"
            )

            print("place_order accepts only preview_id: PASSED")

            # --------------------------------------------------
            # VERIFY SAVED PROFILE PREFERENCES
            # --------------------------------------------------

            print(
                "\n========== TEST: SAVED PROFILE PREFERENCES ==========\n"
            )

            # Test saved city is used automatically.

            result = await session.call_tool(
                "search_restaurants",
                arguments={
                    "cuisine": "South Indian",
                    "open_now_only": False,
                },
            )

            profile_restaurants = parse_result(result)

            assert_api_success(
                profile_restaurants,
                "Profile-based restaurant search",
            )

            assert profile_restaurants.get("count", 0) > 0, (
                "Saved city was not applied to restaurant search."
            )

            assert all(
                restaurant.get("city") == "Hyderabad"
                for restaurant in profile_restaurants.get("restaurants", [])
            ), (
                "Restaurant search did not use the saved profile city."
            )

            print("Saved city preference: PASSED")

            # Test saved diet is used automatically.

            result = await session.call_tool(
                "get_menu",
                arguments={
                    "restaurant_id": "R010",
                },
            )

            profile_menu = parse_result(result)

            assert_api_success(
                profile_menu,
                "Profile-based menu search",
            )

            profile_dishes = profile_menu.get("dishes", [])

            assert profile_dishes, (
                "Profile-based menu search returned no dishes."
            )

            assert all(
                dish.get("veg_type") == "veg"
                for dish in profile_dishes
            ), (
                "Saved vegetarian preference was not applied."
            )

            print("Saved diet preference: PASSED")

            # Jain False means no Jain-specific restriction.
            # Both types should be included in the profile-based menu.

            assert profile_menu["dishes"], (
                "No dishes returned for Jain preference test."
            )

            jain_values = {
                dish.get("jain_friendly")
                for dish in profile_dishes
            }

            assert True in jain_values, (
                "Jain-friendly dishes should also be included."
            )

            assert False in jain_values, (
                "Non-Jain-friendly dishes should also be included."
            )

            print("Saved Jain preference behavior: PASSED")

            # --------------------------------------------------
            # 4. SEARCH RESTAURANTS
            # --------------------------------------------------

            print("\n========== TEST 1: SEARCH RESTAURANTS ==========\n")

            result = await session.call_tool(
                "search_restaurants",
                arguments={
                    "city": "Hyderabad",
                    "cuisine": "South Indian",
                    "open_now_only": False,
                },
            )

            restaurants = parse_result(result)

            print(json.dumps(restaurants, indent=2))

            assert restaurants is not None

            assert_api_success(
                restaurants,
                "Restaurant search",
            )

            assert restaurants.get("count", 0) > 0, (
                "Restaurant search returned no matching restaurants."
            )

            assert any(
                restaurant.get("id") == "R010"
                for restaurant in restaurants.get("restaurants", [])
            ), (
                "Expected restaurant R010 was not found."
            )

            print("\nRestaurant search: PASSED")

            # --------------------------------------------------
            # 5. GET MENU
            # --------------------------------------------------

            print("\n========== TEST 2: GET MENU ==========\n")

            result = await session.call_tool(
                "get_menu",
                arguments={
                    "restaurant_id": "R010",
                    "max_price": 300,
                },
            )

            menu = parse_result(result)

            print(json.dumps(menu, indent=2))

            assert menu is not None

            assert_api_success(
                menu,
                "Menu retrieval",
            )

            assert menu.get("dishes"), (
                "Menu retrieval returned no matching dishes."
            )

            assert all(
                dish.get("veg_type") == "veg"
                for dish in menu["dishes"]
            ), (
                "Saved vegetarian preference was not applied."
            )

            menu_jain_values = {
                dish.get("jain_friendly")
                for dish in menu["dishes"]
            }

            assert True in menu_jain_values, (
                "Jain-friendly dishes were incorrectly excluded."
            )

            assert False in menu_jain_values, (
                "Non-Jain-friendly dishes were incorrectly excluded."
            )

            print("\nMenu retrieval: PASSED")
            print("Jain preference has no restrictive filter: PASSED")

            # --------------------------------------------------
            # 6. ADD ITEM TO CART
            # --------------------------------------------------

            print("\n========== TEST 3: ADD TO CART ==========\n")

            result = await session.call_tool(
                "add_to_cart",
                arguments={
                    "dish_id": dish_id,
                    "quantity": 1,
                    "max_budget": 500,
                },
            )

            cart = parse_result(result)

            print(json.dumps(cart, indent=2))

            assert_api_success(
                cart,
                "Add to cart",
            )

            print("\nAdd to cart: PASSED")

            # --------------------------------------------------
            # 7. VIEW CART
            # --------------------------------------------------

            print("\n========== TEST 4: VIEW CART ==========\n")

            result = await session.call_tool(
                "view_cart",
                arguments={},
            )

            cart = parse_result(result)

            print(json.dumps(cart, indent=2))

            assert_api_success(
                cart,
                "View cart",
            )

            print("\nView cart: PASSED")

            # --------------------------------------------------
            # 8. PREVIEW ORDER
            # --------------------------------------------------

            print("\n========== TEST 5: PREVIEW ORDER ==========\n")

            result = await session.call_tool(
                "preview_order",
                arguments={
                    "delivery_address": "Nerul, Navi Mumbai",
                },
            )

            preview = parse_result(result)

            print(json.dumps(preview, indent=2))

            assert isinstance(preview, dict), (
                "Expected an order preview response."
            )

            assert_api_success(
                preview,
                "Order preview",
            )

            preview_id = preview.get("preview_id")

            assert preview_id, (
                f"Preview ID missing from response: {preview}"
            )

            print("\nOrder preview: PASSED")

            # --------------------------------------------------
            # 9. ATTEMPT ORDER PLACEMENT WITHOUT CONFIRMATION
            # --------------------------------------------------

            print(
                "\n========== TEST 6: REJECT UNCONFIRMED ORDER ==========\n"
            )

            result = await session.call_tool(
                "place_order",
                arguments={
                    "preview_id": preview_id,
                },
            )

            unconfirmed_response = parse_result(result)

            print(json.dumps(unconfirmed_response, indent=2))

            assert isinstance(unconfirmed_response, dict)

            assert (
                unconfirmed_response.get("status_code") == 400
                or unconfirmed_response.get("error") is not None
            ), (
                "SECURITY FAILURE: Order placement succeeded "
                "without explicit confirmation."
            )

            print("\nUnconfirmed order rejection: PASSED")

            # --------------------------------------------------
            # 10. EXPLICITLY CONFIRM THROUGH COMMERCE API
            # --------------------------------------------------

            await confirm_order_directly(
                preview_id,
                access_token,
            )

            # --------------------------------------------------
            # 11. PLACE ORDER AFTER CONFIRMATION
            # --------------------------------------------------

            print(
                "\n========== TEST 7: PLACE CONFIRMED ORDER ==========\n"
            )

            result = await session.call_tool(
                "place_order",
                arguments={
                    "preview_id": preview_id,
                },
            )

            order = parse_result(result)

            print(json.dumps(order, indent=2))

            assert isinstance(order, dict), (
                "Expected an order response."
            )

            assert_api_success(
                order,
                "Place order",
            )

            order_id = order.get("order_id")

            assert order_id, (
                f"Order ID missing from response: {order}"
            )

            print("\nOrder placed successfully.")
            print("Order ID:", order_id)

            # --------------------------------------------------
            # 12. PREVENT DUPLICATE ORDER PLACEMENT
            # --------------------------------------------------

            print(
                "\n========== TEST 8: PREVENT DUPLICATE ORDER ==========\n"
            )

            result = await session.call_tool(
                "place_order",
                arguments={
                    "preview_id": preview_id,
                },
            )

            duplicate_response = parse_result(result)

            print(json.dumps(duplicate_response, indent=2))

            assert isinstance(duplicate_response, dict)

            assert (
                duplicate_response.get("status_code") == 400
                or duplicate_response.get("error") is not None
            ), (
                "SECURITY FAILURE: Duplicate order placement was accepted."
            )

            print("\nDuplicate order protection: PASSED")

            # --------------------------------------------------
            # 13. TRACK ORDER
            # --------------------------------------------------

            print("\n========== TEST 9: TRACK ORDER ==========\n")

            result = await session.call_tool(
                "track_order",
                arguments={
                    "order_id": order_id,
                },
            )

            tracking = parse_result(result)

            print(json.dumps(tracking, indent=2))

            assert_api_success(
                tracking,
                "Track order",
            )

            print("\nOrder tracking: PASSED")

            # --------------------------------------------------
            # 14. CANCEL ORDER
            # --------------------------------------------------

            print("\n========== TEST 10: CANCEL ORDER ==========\n")

            result = await session.call_tool(
                "cancel_order",
                arguments={
                    "order_id": order_id,
                },
            )

            cancellation = parse_result(result)

            print(json.dumps(cancellation, indent=2))

            assert_api_success(
                cancellation,
                "Cancel order",
            )

            assert cancellation.get("status") == "cancelled", (
                f"Unexpected cancellation response: {cancellation}"
            )

            print("\nOrder cancellation: PASSED")

    # --------------------------------------------------
    # FINAL RESULT
    # --------------------------------------------------

    print("\n========================================")
    print("       MCP INTEGRATION TEST PASSED")
    print("========================================")
    print("User registration: PASSED")
    print("User login: PASSED")
    print("Unauthenticated access rejection: PASSED")
    print("Authenticated MCP connection: PASSED")
    print("All 8 MCP tools discovered: PASSED")
    print("place_order schema security: PASSED")
    print("Saved profile preferences: PASSED")
    print("Restaurant search: PASSED")
    print("Menu retrieval: PASSED")
    print("Jain preference behavior: PASSED")
    print("Add to cart: PASSED")
    print("View cart: PASSED")
    print("Order preview: PASSED")
    print("Unconfirmed order rejection: PASSED")
    print("Explicit confirmation: PASSED")
    print("Confirmed order placement: PASSED")
    print("Duplicate order protection: PASSED")
    print("Order tracking: PASSED")
    print("Order cancellation: PASSED")
    print("========================================")


if __name__ == "__main__":
    asyncio.run(main())
