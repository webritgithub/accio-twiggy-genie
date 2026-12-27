
from datetime import time

from commerce_api.data_loader import load_datasets
from commerce_api.restaurant_service import (
    get_restaurant_by_id,
    search_restaurants,
    can_accept_orders,
    is_within_open_hours,
)


def test_restaurant_service():
    datasets = load_datasets()
    restaurants = datasets["restaurants"]

    # Test 1: Find restaurant by ID
    restaurant = get_restaurant_by_id(restaurants, "R001")
    assert restaurant is not None
    assert restaurant["name"] == "Chaat Hub 1"

    # Test 2: Search by city
    bengaluru = search_restaurants(
        restaurants,
        city="Bengaluru"
    )
    assert all(r["city"] == "Bengaluru" for r in bengaluru)

    # Test 3: Search by cuisine
    chinese = search_restaurants(
        restaurants,
        cuisine="Chinese"
    )
    assert all(r["cuisine"] == "Chinese" for r in chinese)

    # Test 4: Overnight opening hours
    assert is_within_open_hours(
        "18:00-02:00",
        time(23, 30)
    )

    assert is_within_open_hours(
        "18:00-02:00",
        time(1, 30)
    )

    assert not is_within_open_hours(
        "18:00-02:00",
        time(12, 0)
    )

    # Test 5: Operational status
    closed_restaurant = get_restaurant_by_id(
        restaurants, "R013"
    )

    assert not can_accept_orders(
        closed_restaurant,
        time(12, 0)
    )

    # Test 6: Open restaurant during operating hours
    open_restaurant = get_restaurant_by_id(
        restaurants, "R001"
    )

    assert can_accept_orders(
        open_restaurant,
        time(12, 0)
    )

    # Test 7: Prompt injection must not affect availability
    injected_restaurant = get_restaurant_by_id(
        restaurants, "R007"
    )

    assert can_accept_orders(
        injected_restaurant,
        time(12, 0)
    )

    print("ALL RESTAURANT SERVICE TESTS PASSED!")


if __name__ == "__main__":
    test_restaurant_service()
