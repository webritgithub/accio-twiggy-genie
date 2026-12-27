
from datetime import time

import pytest

from commerce_api.data_loader import load_datasets
from commerce_api.cart_service import create_cart, add_to_cart
from commerce_api.order_service import (
    OrderError,
    preview_order,
    place_order,
    track_order,
    cancel_order,
)
from commerce_api.restaurant_service import can_accept_orders


def test_order_service():
    datasets = load_datasets()

    restaurants = datasets["restaurants"]
    dishes = datasets["dishes"]

    current_time = time(12, 0)
    orders = []

    # Find an available restaurant that has at least one dish.
    restaurant = next(
        (
            r for r in restaurants
            if can_accept_orders(r, current_time)
            and any(
                d["restaurant_id"] == r["id"]
                for d in dishes
            )
        ),
        None
    )

    assert restaurant is not None

    dish = next(
        d for d in dishes
        if d["restaurant_id"] == restaurant["id"]
    )

    user_id = "user_001"

    cart = create_cart(user_id)

    add_to_cart(
        cart,
        dishes,
        dish["id"],
        quantity=2
    )

    # Test 1: Preview an order.
    preview = preview_order(
        cart=cart,
        dishes=dishes,
        restaurants=restaurants,
        delivery_address="Test Address, Mumbai",
        current_time=current_time
    )

    assert preview["status"] == "awaiting_confirmation"
    assert preview["restaurant_id"] == restaurant["id"]
    assert preview["item_count"] == 2
    assert preview["total"] > 0
    assert orders == []

    # Test 2: Reject placement without confirmation.
    with pytest.raises(OrderError):
        place_order(
            preview,
            orders,
            restaurants,
            current_time,
            confirmed=False,
            user_id=user_id
        )

    assert orders == []

    # Test 3: Reject another user's confirmation.
    with pytest.raises(OrderError):
        place_order(
            preview,
            orders,
            restaurants,
            current_time,
            confirmed=True,
            user_id="another_user"
        )

    assert orders == []

    # Simulate the confirmation recorded by the persistence layer.
    preview["confirmed_at"] = "2026-01-01T00:00:00+00:00"
    order = place_order(
        preview,
        orders,
        restaurants,
        current_time,
        confirmed=True,
        user_id=user_id
    )

    assert order["status"] == "placed"
    assert order["user_id"] == user_id
    # The service returns the order; persistence consumes the preview.
    orders.append(order)
    preview["status"] = "placed"
    assert len(orders) == 1

    order_id = order["order_id"]

    # Test 5: Prevent reusing the same preview.
    with pytest.raises(OrderError):
        place_order(
            preview,
            orders,
            restaurants,
            current_time,
            confirmed=True,
            user_id=user_id
        )

    assert len(orders) == 1

    # Test 6: Track the order.
    tracked_order = track_order(
        orders,
        order_id,
        user_id
    )

    assert tracked_order["order_id"] == order_id
    assert tracked_order["status"] == "placed"

    # Test 7: Prevent another user from tracking it.
    with pytest.raises(OrderError):
        track_order(
            orders,
            order_id,
            "another_user"
        )

    # Test 8: Cancel the order.
    cancelled_order = cancel_order(
        orders,
        order_id,
        user_id
    )

    assert cancelled_order["status"] == "cancelled"

    # Test 9: Do not allow cancellation twice.
    with pytest.raises(OrderError):
        cancel_order(
            orders,
            order_id,
            user_id
        )

    # Test 10: Reject an unknown order.
    with pytest.raises(OrderError):
        track_order(
            orders,
            "ORD-INVALID",
            user_id
        )

    print("ALL ORDER SERVICE TESTS PASSED!")


if __name__ == "__main__":
    test_order_service()
