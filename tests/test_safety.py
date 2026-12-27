
import pytest

from commerce_api.safety import (
    SafetyError,
    check_dish_safety,
    get_allergen_violations,
    validate_cart_safety,
)


def test_safety_service():

    # Sample dish with verified allergen information.
    safe_dish = {
        "id": "D001",
        "restaurant_id": "R001",
        "name": "Vegetable Rice",
        "veg_type": "veg",
        "jain_friendly": True,
        "allergens": ["gluten"],
        "allergen_data_verified": True,
        "price": 150
    }

    # Test 1: Vegetarian dish passes vegetarian requirement.
    violations = check_dish_safety(
        safe_dish,
        {"diet": "vegetarian"}
    )

    assert violations == []

    # Test 2: Non-vegetarian dish fails vegetarian requirement.
    non_veg_dish = {
        **safe_dish,
        "veg_type": "non-veg"
    }

    violations = check_dish_safety(
        non_veg_dish,
        {"diet": "vegetarian"}
    )

    assert len(violations) > 0

    # Test 3: Jain-friendly requirement.
    assert check_dish_safety(
        safe_dish,
        {"diet": "jain"}
    ) == []

    # Test 4: Non-Jain dish is rejected.
    non_jain_dish = {
        **safe_dish,
        "jain_friendly": False
    }

    assert check_dish_safety(
        non_jain_dish,
        {"diet": "jain"}
    )

    # Test 5: Verified dish without peanut passes peanut restriction.
    assert get_allergen_violations(
        safe_dish,
        ["peanut"]
    ) == []

    # Test 6: Dish containing peanut is rejected.
    peanut_dish = {
        **safe_dish,
        "allergens": ["peanut"],
        "allergen_data_verified": True
    }

    assert get_allergen_violations(
        peanut_dish,
        ["peanut"]
    )

    # Test 7: Unverified allergen information is rejected.
    unverified_dish = {
    **safe_dish,
    "allergens": [],
    "allergen_data_verified": False
}

    assert get_allergen_violations(
        unverified_dish,
        ["peanut"]
    )

    # Test 8: Vegan requirement cannot be verified.
    assert check_dish_safety(
        safe_dish,
        {"diet": "vegan"}
    )

    dishes = [safe_dish]

    cart = {
        "user_id": "user_001",
        "restaurant_id": "R001",
        "items": [
            {
                "dish_id": "D001",
                "quantity": 2
            }
        ]
    }

    restaurant = {
        "id": "R001",
        "name": "Test Restaurant",
        "city": "Mumbai"
    }

    # Test 9: Valid cart passes safety validation.
    result = validate_cart_safety(
        cart,
        dishes,
        restaurant,
        {
            "diet": "vegetarian",
            "allergens": ["peanut"],
            "city": "Mumbai",
            "budget": 400
        }
    )

    assert result["safe"] is True

    # Test 10: Budget violation is rejected.
    with pytest.raises(SafetyError):
        validate_cart_safety(
            cart,
            dishes,
            restaurant,
            {
                "diet": "vegetarian",
                "city": "Mumbai",
                "budget": 100
            }
        )

    # Test 11: City mismatch is rejected.
    with pytest.raises(SafetyError):
        validate_cart_safety(
            cart,
            dishes,
            restaurant,
            {
                "diet": "vegetarian",
                "city": "Pune"
            }
        )

    # Test 12: Empty cart is rejected.
    with pytest.raises(SafetyError):
        validate_cart_safety(
            {
                "user_id": "user_001",
                "restaurant_id": "R001",
                "items": []
            },
            dishes,
            restaurant,
            {"diet": "vegetarian"}
        )

    print("ALL SAFETY SERVICE TESTS PASSED!")


if __name__ == "__main__":
    test_safety_service()
