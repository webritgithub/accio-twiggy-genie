from commerce_api.data_loader import load_datasets
from commerce_api.menu_service import (
    get_dish_by_id,
    get_menu,
    search_dishes,
    is_dish_safe_for_allergens,
)


def test_menu_service():
    datasets = load_datasets()
    dishes = datasets["dishes"]

    # Test 1: Find a dish by its unique ID
    first_dish = dishes[0]

    found_dish = get_dish_by_id(
        dishes,
        first_dish["id"]
    )

    assert found_dish is not None
    assert found_dish["id"] == first_dish["id"]

    # Test 2: Get menu for a restaurant
    restaurant_id = first_dish["restaurant_id"]

    menu = get_menu(
        dishes,
        restaurant_id
    )

    assert len(menu) > 0
    assert all(
        dish["restaurant_id"] == restaurant_id
        for dish in menu
    )

    # Test 3: Filter by vegetarian type
    selected_type = first_dish["veg_type"]

    filtered_dishes = search_dishes(
        dishes,
        veg_type=selected_type
    )

    assert all(
        dish["veg_type"].casefold() == selected_type.casefold()
        for dish in filtered_dishes
    )

    # Test 4: Filter Jain-friendly dishes
    jain_dishes = search_dishes(
        dishes,
        jain_friendly=True
    )

    assert all(
        dish["jain_friendly"] is True
        for dish in jain_dishes
    )

    # Test 5: Filter by maximum price
    max_price = first_dish["price"]

    affordable_dishes = search_dishes(
        dishes,
        max_price=max_price
    )

    assert all(
        dish["price"] <= max_price
        for dish in affordable_dishes
    )

    # Test 6: Filter by maximum preparation time
    max_prep = first_dish["prep_minutes"]

    quick_dishes = search_dishes(
        dishes,
        max_prep_minutes=max_prep
    )

    assert all(
        dish["prep_minutes"] <= max_prep
        for dish in quick_dishes
    )

    # Test 7: Allergy safety must require verified allergen data
    unverified_dish = {
        "allergens": []
    }

    assert not is_dish_safe_for_allergens(
        unverified_dish,
        ["peanut"]
    )

    verified_safe_dish = {
        "allergens": ["gluten"],
        "allergen_data_verified": True
    }

    assert is_dish_safe_for_allergens(
        verified_safe_dish,
        ["peanut"]
    )

    verified_unsafe_dish = {
        "allergens": ["peanut"],
        "allergen_data_verified": True
    }

    assert not is_dish_safe_for_allergens(
        verified_unsafe_dish,
        ["peanut"]
    )

    # Test 8: Allergy-filtered search must return only verified-safe dishes
    peanut_safe_dishes = search_dishes(
        dishes,
        allergens_to_avoid=["peanut"]
    )

    assert all(
        is_dish_safe_for_allergens(dish, ["peanut"])
        for dish in peanut_safe_dishes
    )

    # Test 9: Results should be sorted by rating, highest first
    ratings = [
        dish.get("rating", 0)
        for dish in menu
    ]

    assert ratings == sorted(ratings, reverse=True)

    print("ALL MENU SERVICE TESTS PASSED!")


if __name__ == "__main__":
    test_menu_service()