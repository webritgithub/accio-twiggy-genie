
import pytest

from commerce_api.data_loader import load_datasets
from commerce_api.cart_service import (
    CartError,
    create_cart,
    add_to_cart,
    view_cart,
    remove_from_cart,
    clear_cart,
)


def test_cart_service():
    datasets = load_datasets()
    dishes = datasets["dishes"]

    # Find two dishes from the same restaurant.
    first_dish = dishes[0]

    same_restaurant_dish = next(
        dish for dish in dishes[1:]
        if dish["restaurant_id"] == first_dish["restaurant_id"]
    )

    # Find a dish from a different restaurant.
    different_restaurant_dish = next(
        dish for dish in dishes
        if dish["restaurant_id"] != first_dish["restaurant_id"]
    )

    cart = create_cart("user_001")

    # Test 1: Empty cart
    assert cart["user_id"] == "user_001"
    assert cart["items"] == []

    # Test 2: Add first dish
    result = add_to_cart(
        cart, dishes, first_dish["id"], 1
    )

    assert result["item_count"] == 1
    assert len(cart["items"]) == 1

    # Test 3: Add another dish from the same restaurant
    add_to_cart(
        cart, dishes, same_restaurant_dish["id"], 2
    )

    assert len(cart["items"]) == 2

    # Test 4: Increase quantity of an existing dish
    add_to_cart(
        cart, dishes, first_dish["id"], 2
    )

    first_item = next(
        item for item in cart["items"]
        if item["dish_id"] == first_dish["id"]
    )

    assert first_item["quantity"] == 3

    # Test 5: View cart and verify calculated total
    result = view_cart(cart, dishes)

    expected_total = sum(
        dish["price"] * item["quantity"]
        for item in cart["items"]
        for dish in dishes
        if dish["id"] == item["dish_id"]
    )

    assert result["total"] == pytest.approx(expected_total)

    # Test 6: Reject a different restaurant
    with pytest.raises(CartError):
        add_to_cart(
            cart,
            dishes,
            different_restaurant_dish["id"]
        )

    # Test 7: Reject invalid quantity
    with pytest.raises(CartError):
        add_to_cart(
            cart,
            dishes,
            first_dish["id"],
            0
        )

    # Test 8: Reject nonexistent dish
    with pytest.raises(CartError):
        add_to_cart(
            cart,
            dishes,
            "INVALID_DISH"
        )

    # Test 9: Enforce budget
    expensive_cart = create_cart("user_002")

    with pytest.raises(CartError):
        add_to_cart(
            expensive_cart,
            dishes,
            first_dish["id"],
            quantity=1,
            max_budget=0.01
        )

    assert expensive_cart["items"] == []

    # Test 10: Remove a dish
    remove_from_cart(
        cart,
        dishes,
        first_dish["id"]
    )

    assert all(
        item["dish_id"] != first_dish["id"]
        for item in cart["items"]
    )

    # Test 11: Clear cart
    clear_cart(cart)

    assert cart["items"] == []
    assert cart["restaurant_id"] is None

    print("ALL CART SERVICE TESTS PASSED!")


if __name__ == "__main__":
    test_cart_service()
