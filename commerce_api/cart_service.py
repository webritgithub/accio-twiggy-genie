
from decimal import Decimal, InvalidOperation
from typing import Optional

from commerce_api.menu_service import get_dish_by_id


class CartError(Exception):
    """Raised when a cart operation is invalid."""
    pass


def create_cart(user_id: str) -> dict:
    """Create a new empty cart for a user."""
    if not user_id or not user_id.strip():
        raise CartError("User ID is required.")

    return {
        "user_id": user_id,
        "restaurant_id": None,
        "items": []
    }


def calculate_cart_total(cart: dict, dishes: list) -> Decimal:
    """Calculate the total using current dish prices."""
    total = Decimal("0.00")

    for item in cart["items"]:
        dish = get_dish_by_id(dishes, item["dish_id"])

        if dish is None:
            raise CartError(
                f"Dish {item['dish_id']} no longer exists."
            )

        try:
            price = Decimal(str(dish["price"]))
        except (InvalidOperation, TypeError, KeyError):
            raise CartError("Dish has an invalid price.")

        if price < 0:
            raise CartError("Dish price cannot be negative.")

        total += price * item["quantity"]

    return total.quantize(Decimal("0.01"))


def add_to_cart(
    cart: dict,
    dishes: list,
    dish_id: str,
    quantity: int = 1,
    max_budget: Optional[float] = None
) -> dict:
    """Add a dish to the cart or increase its quantity."""

    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
        raise CartError("Quantity must be a positive integer.")

    dish = get_dish_by_id(dishes, dish_id)

    if dish is None:
        raise CartError("Dish not found.")

    restaurant_id = dish.get("restaurant_id")

    if not restaurant_id:
        raise CartError("Dish has no valid restaurant.")

    # A cart can contain items from only one restaurant.
    if cart["restaurant_id"] is not None:
        if cart["restaurant_id"] != restaurant_id:
            raise CartError(
                "Your cart already contains items from another restaurant. "
                "Clear the cart before choosing a different restaurant."
            )

    # Work on a copy so a failed operation does not partially modify the cart.
    updated_items = [
        item.copy()
        for item in cart["items"]
    ]

    existing_item = next(
        (
            item for item in updated_items
            if item["dish_id"] == dish_id
        ),
        None
    )

    if existing_item:
        existing_item["quantity"] += quantity
    else:
        updated_items.append({
            "dish_id": dish_id,
            "quantity": quantity
        })

    updated_cart = {
        **cart,
        "restaurant_id": restaurant_id,
        "items": updated_items
    }

    # Enforce budget before committing the change.
    if max_budget is not None:
        budget = Decimal(str(max_budget))

        if budget < 0:
            raise CartError("Budget cannot be negative.")

        total = calculate_cart_total(updated_cart, dishes)

        if total > budget:
            raise CartError(
                f"Cart total ₹{total} exceeds budget ₹{budget}."
            )

    # Commit the update only after all checks pass.
    cart.update(updated_cart)

    return view_cart(cart, dishes)


def view_cart(cart: dict, dishes: list) -> dict:
    """Return cart items with dish details and calculated totals."""

    cart_items = []

    for item in cart["items"]:
        dish = get_dish_by_id(dishes, item["dish_id"])

        if dish is None:
            raise CartError(
                f"Dish {item['dish_id']} no longer exists."
            )

        price = Decimal(str(dish["price"]))
        quantity = item["quantity"]
        subtotal = price * quantity

        cart_items.append({
            "dish_id": dish["id"],
            "name": dish["name"],
            "restaurant_id": dish["restaurant_id"],
            "quantity": quantity,
            "unit_price": float(price),
            "subtotal": float(subtotal)
        })

    total = calculate_cart_total(cart, dishes)

    return {
        "user_id": cart["user_id"],
        "restaurant_id": cart["restaurant_id"],
        "items": cart_items,
        "item_count": sum(
            item["quantity"] for item in cart["items"]
        ),
        "total": float(total)
    }



def remove_from_cart(
    cart: dict,
    dishes: list,
    dish_id: str,
    quantity: Optional[int] = None
) -> dict:
    """
    Remove a specific quantity of a dish from the cart.

    If quantity is None, remove the entire dish entry.
    Otherwise, decrease the dish quantity by the requested amount.
    """

    if not dish_id or not dish_id.strip():
        raise CartError("Dish ID is required.")

    existing_item = next(
        (
            item for item in cart["items"]
            if item["dish_id"] == dish_id
        ),
        None
    )

    if existing_item is None:
        raise CartError("Dish is not present in the cart.")

    current_quantity = existing_item["quantity"]

    if quantity is not None:
        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            raise CartError(
                "Removal quantity must be a positive integer."
            )

        if quantity > current_quantity:
            raise CartError(
                f"Cannot remove {quantity} units. "
                f"Only {current_quantity} available in your cart."
            )

    # Work on a copy to avoid partial modifications.
    updated_items = [
        item.copy()
        for item in cart["items"]
    ]

    updated_item = next(
        item for item in updated_items
        if item["dish_id"] == dish_id
    )

    if quantity is None or quantity == current_quantity:
        updated_items = [
            item for item in updated_items
            if item["dish_id"] != dish_id
        ]
    else:
        updated_item["quantity"] -= quantity

    updated_cart = {
        **cart,
        "items": updated_items,
        "restaurant_id": (
            cart["restaurant_id"]
            if updated_items
            else None
        )
    }

    cart.update(updated_cart)

    return view_cart(cart, dishes)



def clear_cart(cart: dict) -> dict:
    """Remove all items from the cart."""

    cart["items"] = []
    cart["restaurant_id"] = None

    return cart
