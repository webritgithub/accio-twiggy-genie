
from datetime import datetime, time, timezone
from uuid import uuid4

from commerce_api.cart_service import (
    CartError,
    calculate_cart_total,
    view_cart,
)
from commerce_api.restaurant_service import (
    get_restaurant_by_id,
    can_accept_orders,
)


class OrderError(Exception):
    """Raised when an order operation is invalid."""
    pass


# ==========================================
# ORDER PREVIEW
# ==========================================

def preview_order(
    cart: dict,
    dishes: list,
    restaurants: list,
    delivery_address: str,
    current_time: time
) -> dict:
    """
    Prepare an order preview.

    This function does not place an order
    or modify the cart.
    """

    if not cart.get("items"):
        raise OrderError("Your cart is empty.")

    if not delivery_address or not delivery_address.strip():
        raise OrderError("A delivery address is required.")

    restaurant_id = cart.get("restaurant_id")

    restaurant = get_restaurant_by_id(
        restaurants,
        restaurant_id
    )

    if restaurant is None:
        raise OrderError("Restaurant not found.")

    if not can_accept_orders(restaurant, current_time):
        raise OrderError(
            "This restaurant is currently unavailable for new orders."
        )

    try:
        cart_details = view_cart(cart, dishes)
        total = calculate_cart_total(cart, dishes)

    except (CartError, KeyError, TypeError, ValueError) as exc:
        raise OrderError(str(exc)) from exc

    if total <= 0:
        raise OrderError(
            "Order total must be greater than zero."
        )

    return {
        "preview_id": str(uuid4()),
        "user_id": cart["user_id"],
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant["name"],
        "delivery_address": delivery_address.strip(),
        "items": cart_details["items"],
        "item_count": cart_details["item_count"],
        "total": float(total),
        "requires_high_value_acknowledgement": total > 2000,
        "status": "awaiting_confirmation",
        "created_at": datetime.now(timezone.utc).isoformat()
    }


# ==========================================
# PLACE ORDER
# ==========================================

def place_order(
    preview: dict,
    orders: list,
    restaurants: list,
    current_time: time,
    confirmed: bool = False,
    user_id: str = None
) -> dict:
    """
    Prepare an order for database placement.

    IMPORTANT:
    The confirmed argument is retained temporarily
    for compatibility with the existing API.

    It is NOT trusted for authorization.

    A confirmation timestamp recorded by the
    authenticated confirmation endpoint is required.

    Database persistence and atomic placement are
    handled separately by database.place_order_atomic().
    """

    if not preview:
        raise OrderError("Order preview is missing.")

    # Verify authenticated user ownership.
    if user_id is None or user_id != preview.get("user_id"):
        raise OrderError(
            "You are not authorized to place this order."
        )

    # Require confirmation recorded in the database.
    if not preview.get("confirmed_at"):
        raise OrderError(
            "Explicit user confirmation is required before placing an order."
        )

    # Verify preview is still available.
    if preview.get("status") != "awaiting_confirmation":
        raise OrderError(
            "This preview has already been used or is no longer valid."
        )

    if preview.get("total", 0) > 2000 and not preview.get("high_value_acknowledged"):
        raise OrderError("Explicit acknowledgement is required for orders above ₹2,000.")

    # Check restaurant availability again.
    restaurant = get_restaurant_by_id(
        restaurants,
        preview.get("restaurant_id")
    )

    if restaurant is None:
        raise OrderError("Restaurant not found.")

    if not can_accept_orders(restaurant, current_time):
        raise OrderError(
            "Restaurant is no longer accepting orders."
        )

    # Validate order details.
    if not preview.get("items"):
        raise OrderError("Cannot place an empty order.")

    if not preview.get("delivery_address"):
        raise OrderError("Delivery address is missing.")

    if preview.get("total") is None or preview["total"] <= 0:
        raise OrderError("Invalid order total.")

    # Prepare the order.
    # It is not saved until database.place_order_atomic()
    # successfully completes.
    order = {
        "order_id": f"ORD-{uuid4().hex[:10].upper()}",
        "preview_id": preview["preview_id"],
        "user_id": preview["user_id"],
        "restaurant_id": preview["restaurant_id"],
        "restaurant_name": preview["restaurant_name"],
        "delivery_address": preview["delivery_address"],
        "items": [
            item.copy()
            for item in preview["items"]
        ],
        "item_count": preview["item_count"],
        "total": preview["total"],
        "status": "placed",
        "status_simulated": True,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    # Do not append to orders or mutate preview here.
    # The database transaction handles both operations.

    return order


# ==========================================
# TRACK ORDER
# ==========================================

def track_order(
    orders: list,
    order_id: str,
    user_id: str
) -> dict:
    """Retrieve an order belonging to the requesting user."""

    for order in orders:

        if order["order_id"] == order_id:

            if order["user_id"] != user_id:
                raise OrderError(
                    "You are not authorized to view this order."
                )

            return order.copy()

    raise OrderError("Order not found.")


# ==========================================
# CANCEL ORDER
# ==========================================

def cancel_order(
    orders: list,
    order_id: str,
    user_id: str
) -> dict:
    """
    Cancel an order if it belongs to the user
    and has not moved beyond the placed state.
    """

    for order in orders:

        if order["order_id"] == order_id:

            if order["user_id"] != user_id:
                raise OrderError(
                    "You are not authorized to cancel this order."
                )

            if order["status"] != "placed":
                raise OrderError(
                    "This order can no longer be cancelled."
                )

            order["status"] = "cancelled"

            order["cancelled_at"] = (
                datetime.now(timezone.utc).isoformat()
            )

            return order.copy()

    raise OrderError("Order not found.")


SIMULATED_MILESTONES = (
    (0, "placed"), (15, "accepted"), (30, "preparing"),
    (60, "out_for_delivery"), (120, "delivered"),
)


def advance_simulated_order(order: dict, now=None) -> dict:
    """Advance the demo timeline from creation time when an order is queried."""
    result = dict(order)
    if not result.get("status_simulated") or result.get("status") == "cancelled":
        return result
    try:
        created = datetime.fromisoformat(result["created_at"])
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        elapsed = max(0, (current - created).total_seconds())
    except (KeyError, TypeError, ValueError):
        return result
    current_status = str(result.get("status", "placed")).lower()
    names = [name for _, name in SIMULATED_MILESTONES]
    current_index = names.index(current_status) if current_status in names else 0
    reached = max(i for i, (seconds, _) in enumerate(SIMULATED_MILESTONES)
                  if elapsed >= seconds)
    result["status"] = names[max(current_index, reached)]
    result["status_code"] = result["status"].upper()
    from datetime import timedelta
    result["status_history"] = [
        {"status": name.upper(), "at": (created + timedelta(seconds=seconds)).isoformat()}
        for seconds, name in SIMULATED_MILESTONES[:max(current_index, reached)+1]
    ]
    return result
