from typing import Optional


def normalize_text(value: Optional[str]) -> str:
    """Normalize text for case-insensitive comparisons."""
    return value.strip().casefold() if isinstance(value, str) else ""


def get_dish_by_id(dishes: list, dish_id: str):
    """Find a dish using its unique ID."""
    for dish in dishes:
        if dish.get("id") == dish_id:
            return dish

    return None


def is_dish_safe_for_allergens(
    dish: dict,
    allergens_to_avoid: list
) -> bool:
    """
    Return True only when allergen information is explicitly verified
    and none of the avoided allergens are present.

    An empty allergens list alone is not proof of safety.
    """
    from commerce_api.safety import get_allergen_violations
    return not get_allergen_violations(dish, allergens_to_avoid)



def search_dishes(
    dishes: list,
    restaurant_id: Optional[str] = None,
    veg_type: Optional[str] = None,
    jain_friendly: Optional[bool] = None,
    allergens_to_avoid: Optional[list] = None,
    max_price: Optional[float] = None,
    max_prep_minutes: Optional[int] = None,
    min_rating: Optional[float] = None,
    spice_level: Optional[str] = None
) -> list:
    """
    Search dishes using optional filters.

    Allergy filtering is conservative: a dish is included only if
    its allergen information is explicitly verified.
    """

    results = []

    for dish in dishes:

        # Restaurant filter
        if restaurant_id:
            if dish.get("restaurant_id") != restaurant_id:
                continue

        # Vegetarian / non-vegetarian / egg filter
        if veg_type:
            if normalize_text(dish.get("veg_type")) != normalize_text(veg_type):
                continue

        # Jain-friendly filter
        if jain_friendly is not None:
            if dish.get("jain_friendly") is not jain_friendly:
                continue

        # Allergen safety filter
        if allergens_to_avoid:
            if not is_dish_safe_for_allergens(
                dish,
                allergens_to_avoid
            ):
                continue

        # Maximum price filter
        if max_price is not None:
            price = dish.get("price")

            if price is None or price > max_price:
                continue

        # Maximum preparation time filter
        if max_prep_minutes is not None:
            prep_minutes = dish.get("prep_minutes")

            if prep_minutes is None or prep_minutes > max_prep_minutes:
                continue

        # Minimum rating filter
        if min_rating is not None:
            rating = dish.get("rating")

            if rating is None or rating < min_rating:
                continue

        # Spice level filter
        if spice_level:
            if normalize_text(dish.get("spice_level")) != normalize_text(spice_level):
                continue

        results.append(dish)

    # Highest-rated dishes first; lower price breaks rating ties.
    results.sort(
        key=lambda dish: (
            -(dish.get("rating") or 0),
            dish.get("price") or float("inf")
        )
    )

    return results


def get_menu(dishes: list, restaurant_id: str) -> list:
    """Return all dishes belonging to a particular restaurant."""
    return search_dishes(
        dishes=dishes,
        restaurant_id=restaurant_id
    )