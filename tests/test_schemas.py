
import pytest
from pydantic import ValidationError

from commerce_api.schemas import (
    RestaurantSearchRequest,
    MenuSearchRequest,
    AddToCartRequest,
    CartUserRequest,
    RemoveFromCartRequest,
    PreviewOrderRequest,
    PlaceOrderRequest,
    OrderLookupRequest,
    UserProfile,
)


def test_schemas():

    # Test 1: Valid restaurant search
    restaurant_request = RestaurantSearchRequest(
        city="Mumbai",
        cuisine="Chinese",
        min_rating=4.0,
        price_band=2
    )

    assert restaurant_request.city == "Mumbai"
    assert restaurant_request.min_rating == 4.0

    # Test 2: Invalid restaurant rating
    with pytest.raises(ValidationError):
        RestaurantSearchRequest(
            min_rating=6
        )

    # Test 3: Invalid price band
    with pytest.raises(ValidationError):
        RestaurantSearchRequest(
            price_band=5
        )

    # Test 4: Valid menu search
    menu_request = MenuSearchRequest(
        restaurant_id="R001",
        veg_type="veg",
        jain_friendly=True,
        allergens_to_avoid=["peanut"],
        max_price=300
    )

    assert menu_request.restaurant_id == "R001"
    assert menu_request.allergens_to_avoid == ["peanut"]

    # Test 5: Missing restaurant ID
    with pytest.raises(ValidationError):
        MenuSearchRequest(
            restaurant_id=""
        )

    # Test 6: Valid add-to-cart request
    cart_request = AddToCartRequest(
        user_id="user_001",
        dish_id="D001",
        quantity=2,
        max_budget=500
    )

    assert cart_request.quantity == 2

    # Test 7: Reject zero quantity
    with pytest.raises(ValidationError):
        AddToCartRequest(
            user_id="user_001",
            dish_id="D001",
            quantity=0
        )

    # Test 8: Reject negative quantity
    with pytest.raises(ValidationError):
        AddToCartRequest(
            user_id="user_001",
            dish_id="D001",
            quantity=-1
        )

    # Test 9: Valid cart user request
    assert CartUserRequest(
        user_id="user_001"
    ).user_id == "user_001"

    # Test 10: Valid remove-from-cart request
    remove_request = RemoveFromCartRequest(
        user_id="user_001",
        dish_id="D001"
    )

    assert remove_request.dish_id == "D001"

    # Test 11: Valid order preview request
    preview_request = PreviewOrderRequest(
        user_id="user_001",
        delivery_address="Navi Mumbai, Maharashtra"
    )

    assert preview_request.delivery_address

    # Test 12: Reject an empty delivery address
    with pytest.raises(ValidationError):
        PreviewOrderRequest(
            user_id="user_001",
            delivery_address=""
        )

    # Placement accepts a preview ID; confirmation is recorded separately.
    place_request = PlaceOrderRequest(preview_id="PREVIEW001")
    assert place_request.preview_id == "PREVIEW001"
    with pytest.raises(ValidationError):
        PlaceOrderRequest(preview_id="")

    # Test 15: Valid order lookup
    lookup_request = OrderLookupRequest(
        user_id="user_001",
        order_id="ORD-123456"
    )

    assert lookup_request.order_id == "ORD-123456"

    # Test 16: Valid user profile
    profile = UserProfile(
        user_id="user_001",
        diet="vegetarian",
        allergens=["peanut"],
        city="Mumbai",
        budget=500
    )

    assert profile.diet == "vegetarian"
    assert profile.budget == 500

    # Test 17: Reject negative budget
    with pytest.raises(ValidationError):
        UserProfile(
            user_id="user_001",
            budget=-100
        )

    print("ALL PYDANTIC SCHEMA TESTS PASSED!")


if __name__ == "__main__":
    test_schemas()
