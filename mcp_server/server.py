
import os
from typing import Literal

import httpx

from mcp.server.fastmcp import FastMCP
from mcp.server.auth.provider import TokenVerifier, AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.middleware.auth_context import get_access_token

from commerce_api.auth_service import get_user_from_token
from mcp_server.results import (
    ToolError, SearchRestaurantsResult, GetMenuResult, AddToCartResult,
    ViewCartResult, PreviewOrderResult, PlaceOrderResult, TrackOrderResult,
    CancelOrderResult,
)


# ==========================================
# CONFIGURATION
# ==========================================

COMMERCE_API_URL = os.getenv(
    "COMMERCE_API_URL",
    "http://127.0.0.1:8000",
).rstrip("/")

MCP_SERVER_URL = os.getenv(
    "MCP_SERVER_URL",
    "http://127.0.0.1:8001",
).rstrip("/")


# ==========================================
# MCP TOKEN VERIFIER
# ==========================================

class TwiggyTokenVerifier(TokenVerifier):
    """Verify MCP bearer tokens using Commerce API authentication."""

    async def verify_token(self, token: str) -> AccessToken | None:

        user_id = get_user_from_token(token)

        if user_id is None:
            return None

        return AccessToken(
            token=token,
            client_id="twiggy-genie",
            scopes=["twiggy:access"],
            subject=user_id,
        )


token_verifier = TwiggyTokenVerifier()


# ==========================================
# MCP SERVER SETUP
# ==========================================

mcp = FastMCP(
    name="Accio Twiggy MCP Server",
    instructions=(
        "Twiggy food ordering assistant. "
        "Search restaurants and menus, manage user carts, "
        "generate cart change previews, generate order previews, "
        "place orders that have already been explicitly confirmed "
        "by the user, track orders and cancel eligible orders. "

        "IMPORTANT CART RULES: "
        "Use add_to_cart ONLY when the user wants to add dishes "
        "or increase quantities. "
        "NEVER use add_to_cart for removals or quantity reductions. "
        "Use preview_cart_change for removing dishes, reducing "
        "quantities, setting quantities, or clearing the cart. "
        "Never directly execute cart removals, quantity updates, "
        "or cart clearing. Always create a cart change preview "
        "and wait for the user to confirm it in the frontend. "

        "Use the authenticated user's saved food preferences "
        "when searching restaurants and menus."
    ),
    host="127.0.0.1",
    port=8001,
    streamable_http_path="/mcp",
    token_verifier=token_verifier,
    auth=AuthSettings(
        issuer_url=MCP_SERVER_URL,
        resource_server_url=MCP_SERVER_URL,
        required_scopes=["twiggy:access"],
        validate_token_resource=False,
    ),
)


# ==========================================
# AUTHENTICATED USER HELPER
# ==========================================

def get_authenticated_identity():
    """
    Get the verified MCP access token and user identity.

    Never accept the user's identity from a tool argument.
    """

    access_token = get_access_token()

    if access_token is None:
        raise ValueError(
            "Authentication required. Please log in."
        )

    user_id = access_token.subject

    if not user_id:
        raise ValueError(
            "Authenticated user identity is missing."
        )

    return user_id, access_token.token


# ==========================================
# USER PROFILE HELPER
# ==========================================

async def fetch_user_profile(
    user_id: str,
    access_token: str,
) -> dict:
    """Fetch the authenticated user's saved food profile."""

    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:

            response = await client.get(
                f"{COMMERCE_API_URL}/profiles/{user_id}",
                headers=headers,
            )

            if response.status_code == 404:
                return {}

            response.raise_for_status()

            return response.json()

    except httpx.HTTPStatusError as exc:
        return {
            "error": "Unable to retrieve your food profile.",
            "status_code": exc.response.status_code,
        }

    except httpx.RequestError:
        return {
            "error": "Could not connect to retrieve your food profile.",
        }


# ==========================================
# COMMERCE API HELPER
# ==========================================

async def call_commerce_api(
    endpoint: str,
    payload: dict,
    access_token: str | None = None,
) -> dict:
    """Send a POST request to the Commerce API."""

    headers = {}

    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:

            response = await client.post(
                f"{COMMERCE_API_URL}{endpoint}",
                json=payload,
                headers=headers,
            )

            response.raise_for_status()

            return response.json()

    except httpx.HTTPStatusError as exc:
        return {
            "error": "Commerce API returned an error.",
            "status_code": exc.response.status_code,
            "details": exc.response.text,
        }

    except httpx.RequestError as exc:
        return {
            "error": "Could not connect to Commerce API.",
            "details": str(exc),
        }


# ==========================================
# TOOL 1: SEARCH RESTAURANTS
# ==========================================

@mcp.tool()
async def search_restaurants(
    city: str = "",
    cuisine: str = "",
    name: str = "",
    min_rating: float | None = None,
    price_band: int | None = None,
    open_now_only: bool = False,
    diet: str | None = None,
    include_menu_summary: bool = False,
    allergens_to_avoid: list[str] | None = None,
    max_price: float | None = None,
    dish_terms: list[str] | None = None,
    min_spice_level: int | None = None,
    max_eta_minutes: int | None = None,
) -> SearchRestaurantsResult | ToolError:
    """Search restaurants using the saved city and location when available."""

    user_id, token = get_authenticated_identity()

    profile = await fetch_user_profile(user_id, token)

    if "error" in profile:
        return profile

    selected_city = city.strip() or profile.get("city") or None
    avoided = list(dict.fromkeys((profile.get("allergens") or []) + (allergens_to_avoid or [])))
    budget = profile.get("budget") if include_menu_summary else None
    price_limit = min(budget, max_price) if budget is not None and max_price is not None else (
        budget if budget is not None else max_price)

    payload = {
        "city": selected_city,
        "cuisine": cuisine or None,
        "name": name or None,
        "min_rating": min_rating,
        "price_band": price_band,
        "open_now_only": open_now_only,
        "diet": diet or profile.get("diet"),
        "include_menu_summary": include_menu_summary,
        "dish_terms": dish_terms or [],
        "min_spice_level": min_spice_level,
        "max_eta_minutes": max_eta_minutes,
        "allergens_to_avoid": avoided,
        "max_price": price_limit,
        "customer_latitude": profile.get("latitude"),
        "customer_longitude": profile.get("longitude"),
    }

    payload = {
        key: value
        for key, value in payload.items()
        if value is not None
    }

    return await call_commerce_api(
        "/restaurants/search",
        payload,
        token,
    )


# ==========================================
# TOOL 2: GET MENU
# ==========================================

@mcp.tool()
async def get_menu(
    restaurant_id: str,
    veg_type: str | None = None,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    allergens_to_avoid: list[str] | None = None,
    max_price: float | None = None,
    max_prep_minutes: int | None = None,
    min_rating: float | None = None,
    spice_level: str | None = None,
) -> GetMenuResult | ToolError:
    """
    Get a restaurant menu using saved food preferences.

    Explicit menu filters narrow the saved dietary preference.
    Saved allergies are always included.

    Jain preference:
    - True means only Jain-friendly dishes.
    - False or None means no Jain-specific restriction.
    """

    user_id, token = get_authenticated_identity()

    profile = await fetch_user_profile(user_id, token)

    if "error" in profile:
        return profile

    # --------------------------------------
    # DIET PREFERENCE
    # --------------------------------------

    # Explicit menu filters narrow the saved dietary preference.
    selected_diet = diet or profile.get("diet")
    selected_type = veg_type

    # --------------------------------------
    # JAIN PREFERENCE
    # --------------------------------------

    selected_jain = jain_friendly

    if selected_jain is None:
        selected_jain = profile.get("jain_friendly")

    if selected_jain is not True:
        selected_jain = None

    # --------------------------------------
    # ALLERGY PREFERENCES
    # --------------------------------------

    saved_allergens = profile.get("allergens") or []
    requested_allergens = allergens_to_avoid or []

    combined_allergens = list(
        dict.fromkeys(
            allergen.strip()
            for allergen in saved_allergens + requested_allergens
            if isinstance(allergen, str) and allergen.strip()
        )
    )

    # --------------------------------------
    # BUILD MENU SEARCH REQUEST
    # --------------------------------------

    payload = {
        "restaurant_id": restaurant_id,
        "veg_type": selected_type,
        "diet": selected_diet,
        "jain_friendly": selected_jain,
        "allergens_to_avoid": combined_allergens or None,
        "max_price": max_price,
        "max_prep_minutes": max_prep_minutes,
        "min_rating": min_rating,
        "spice_level": spice_level,
    }

    payload = {
        key: value
        for key, value in payload.items()
        if value is not None
    }

    return await call_commerce_api(
        "/menu/search",
        payload,
        token,
    )


# ==========================================
# TOOL 3: ADD TO CART
# ==========================================

@mcp.tool()
async def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    max_budget: float | None = None,
) -> AddToCartResult | ToolError:
    """
    Add a dish to the authenticated user's cart.

    Use this tool ONLY when the user explicitly wants to:
    - Add a dish to the cart.
    - Increase the quantity of a dish.

    NEVER use this tool to:
    - Remove a dish.
    - Remove a specified quantity.
    - Reduce an existing quantity.
    - Clear the cart.

    For all removal, reduction, or clearing requests,
    use preview_cart_change instead.
    """

    user_id, token = get_authenticated_identity()

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity <= 0
    ):
        return {
            "error": "Quantity must be a positive integer."
        }

    payload = {
        "user_id": user_id,
        "dish_id": dish_id,
        "quantity": quantity,
        "max_budget": max_budget,
    }

    return await call_commerce_api(
        "/cart/add",
        payload,
        token,
    )


# ==========================================
# TOOL 4: VIEW CART
# ==========================================

@mcp.tool()
async def view_cart() -> ViewCartResult | ToolError:
    """View the authenticated user's current cart."""

    user_id, token = get_authenticated_identity()

    return await call_commerce_api(
        "/cart/view",
        {"user_id": user_id},
        token,
    )


# ==========================================
# TOOL 5: PREVIEW CART CHANGE
# ==========================================

@mcp.tool()
async def preview_cart_change(
    operation: Literal["remove", "set_quantity", "clear", "replace"],
    dish_id: str | None = None,
    quantity: int | None = None,
    replacement_dish_id: str | None = None,
) -> dict:
    """
    Prepare a cart modification preview for user review.

    Use this tool for:
    - Removing a complete dish from the cart.
    - Removing a specified number of units.
    - Reducing or setting the final quantity of a dish.
    - Clearing the entire cart.

    IMPORTANT:
    This tool NEVER modifies the actual cart.

    Supported operations:

    1. remove:
       - Provide dish_id.
       - Provide quantity to remove only that many units.
       - Omit quantity to remove the entire dish entry.

    2. set_quantity:
       - Provide dish_id.
       - Provide the desired final quantity.

    3. clear:
       - Removes all items in the proposed preview.
       - No dish_id or quantity is required.

    All removals, reductions, and clearing requests MUST use
    this tool instead of add_to_cart.

    The user must explicitly confirm the preview through
    the frontend before the change is applied.
    """

    user_id, token = get_authenticated_identity()

    if operation == "replace" and (not dish_id or not replacement_dish_id):
        return {"error": "Original and replacement dish IDs are required."}

    if operation in {"remove", "set_quantity"} and not dish_id:
        return {
            "error": "A dish ID is required for this operation."
        }

    if operation == "clear" and (
        dish_id is not None or quantity is not None
    ):
        return {
            "error": (
                "The clear operation does not accept "
                "a dish ID or quantity."
            )
        }

    if operation == "set_quantity" and quantity is None:
        return {
            "error": "A new quantity is required for this operation."
        }

    if quantity is not None:
        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            return {
                "error": "Quantity must be a positive integer."
            }

    payload = {
        "operation": operation,
        "dish_id": dish_id,
        "quantity": quantity,
        "replacement_dish_id": replacement_dish_id,
    }

    payload = {
        key: value
        for key, value in payload.items()
        if value is not None
    }

    result = await call_commerce_api(
        "/cart/preview-change",
        payload,
        token,
    )

    if "error" in result:
        return result

    return {
        **result,
        "requires_user_confirmation": True,
        "instruction": (
            "This is only a preview. The cart has not been changed. "
            + (result["budget_warning"] if result.get("can_confirm") is False
               else "Wait for the user to confirm or cancel using the frontend.")
        ),
    }


# ==========================================
# TOOL 6: PREVIEW ORDER
# ==========================================

@mcp.tool()
async def preview_order(
    delivery_address: str | None = None,
) -> PreviewOrderResult | ToolError:
    """
    Generate an order preview without placing the order.

    Uses the user's saved delivery address by default.
    An explicitly provided address overrides the saved address
    for this order only.
    """

    user_id, token = get_authenticated_identity()

    profile = await fetch_user_profile(user_id, token)

    if "error" in profile:
        return profile

    selected_address = (
        delivery_address.strip()
        if isinstance(delivery_address, str)
        and delivery_address.strip()
        else profile.get("delivery_address")
    )

    if not selected_address or not selected_address.strip():
        return {
            "error": (
                "No delivery address found. "
                "Please add a delivery address to your food profile "
                "or provide one for this order."
            )
        }

    return await call_commerce_api(
        "/orders/preview",
        {
            "user_id": user_id,
            "delivery_address": selected_address,
        },
        token,
    )


# ==========================================
# TOOL 7: PLACE ORDER
# ==========================================

@mcp.tool()
async def place_order(
    preview_id: str,
) -> PlaceOrderResult | ToolError:
    """
    Place an order whose preview has already been
    explicitly confirmed by the authenticated user.

    This tool cannot confirm an order itself.
    """

    user_id, token = get_authenticated_identity()

    return await call_commerce_api(
        "/orders/place",
        {
            "preview_id": preview_id,
        },
        token,
    )


# ==========================================
# TOOL 8: TRACK ORDER
# ==========================================

@mcp.tool()
async def track_order(
    order_id: str,
) -> TrackOrderResult | ToolError:
    """Track an order. Status updates marked status_simulated are simulated."""

    user_id, token = get_authenticated_identity()

    return await call_commerce_api(
        "/orders/track",
        {
            "order_id": order_id,
            "user_id": user_id,
        },
        token,
    )


# ==========================================
# TOOL 9: CANCEL ORDER
# ==========================================

@mcp.tool()
async def cancel_order(
    order_id: str,
) -> CancelOrderResult | ToolError:
    """Cancel an eligible order belonging to the authenticated user."""

    user_id, token = get_authenticated_identity()

    return await call_commerce_api(
        "/orders/cancel",
        {
            "order_id": order_id,
            "user_id": user_id,
        },
        token,
    )


# ==========================================
# START SERVER
# ==========================================

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
