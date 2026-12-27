
from datetime import datetime, time
from typing import Optional


def normalize_text(value: Optional[str]) -> str:
    """Normalize text for case-insensitive matching."""
    return value.strip().casefold() if isinstance(value, str) else ""


def get_restaurant_by_id(restaurants: list, restaurant_id: str):
    """Find a restaurant using its unique ID."""
    for restaurant in restaurants:
        if restaurant.get("id") == restaurant_id:
            return restaurant

    return None


def is_within_open_hours(
    open_hours: str,
    current_time: time
) -> bool:
    """
    Check whether a time falls within restaurant operating hours.

    Supports normal hours such as 10:00-23:00
    and overnight hours such as 18:00-02:00.

    current_time must be in the restaurant's local timezone.
    """
    try:
        opening_text, closing_text = open_hours.split("-")

        opening_time = time.fromisoformat(opening_text.strip())
        closing_time = time.fromisoformat(closing_text.strip())

    except (ValueError, AttributeError):
        return False

    if opening_time == closing_time:
        return True

    # Normal operating hours, e.g. 10:00-23:00
    if opening_time < closing_time:
        return opening_time <= current_time < closing_time

    # Overnight operating hours, e.g. 18:00-02:00
    return current_time >= opening_time or current_time < closing_time


def can_accept_orders(
    restaurant: dict,
    current_time: time
) -> bool:
    """
    Check whether a restaurant can accept a new order.

    Both its operational status and opening hours must allow ordering.
    """
    if not restaurant.get("is_open", False):
        return False

    return is_within_open_hours(
        restaurant.get("open_hours", ""),
        current_time
    )


def search_restaurants(
    restaurants: list,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    name: Optional[str] = None,
    min_rating: Optional[float] = None,
    price_band: Optional[int] = None,
    open_now_only: bool = False,
    current_time: Optional[time] = None
) -> list:
    """
    Search restaurants using optional filters.

    Closed restaurants are included by default so their
    availability can be displayed accurately.

    Set open_now_only=True to return only orderable restaurants.
    """

    if open_now_only and current_time is None:
        raise ValueError(
            "current_time is required when open_now_only=True"
        )

    results = []

    for restaurant in restaurants:

        # City filter
        if city and normalize_text(restaurant.get("city")) != normalize_text(city):
            continue

        # Cuisine filter
        if cuisine and normalize_text(restaurant.get("cuisine")) != normalize_text(cuisine):
            continue

        # Restaurant name search
        if name and normalize_text(name) not in normalize_text(restaurant.get("name")):
            continue

        # Minimum rating filter
        if min_rating is not None:
            if restaurant.get("rating", 0) < min_rating:
                continue

        # Price band filter
        if price_band is not None:
            if restaurant.get("price_band") != price_band:
                continue

        # Availability filter
        if open_now_only:
            if not can_accept_orders(restaurant, current_time):
                continue

        results.append(restaurant)

    # Sort by rating, highest first
    results.sort(
        key=lambda item: item.get("rating", 0),
        reverse=True
    )

    return results


def delivery_estimate(restaurant, matching_dishes, latitude=None, longitude=None):
    """Estimate minimum matching prep time + straight-line travel at 20 km/h.
    No estimate is available without both coordinates and a preparation time.
    """
    from math import asin, ceil, cos, radians, sin, sqrt
    values = (latitude, longitude, restaurant.get("lat"), restaurant.get("lng"))
    if any(not isinstance(v, (int, float)) for v in values):
        return {"eta_minutes": None, "distance_km": None, "eta_is_estimate": True}
    prep = [d["prep_minutes"] for d in matching_dishes
            if isinstance(d.get("prep_minutes"), (int, float)) and d["prep_minutes"] > 0]
    if not prep:
        return {"eta_minutes": None, "distance_km": None, "eta_is_estimate": True}
    a, b, c, d = map(radians, values)
    h = sin((c-a)/2)**2 + cos(a)*cos(c)*sin((d-b)/2)**2
    distance = 6371 * 2 * asin(min(1, sqrt(max(0, h))))
    return {"eta_minutes": ceil(min(prep) + distance / 20 * 60),
            "distance_km": round(distance, 2), "eta_is_estimate": True}
