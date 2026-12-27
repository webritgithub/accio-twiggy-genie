
from decimal import Decimal, InvalidOperation
from typing import Optional


class SafetyError(Exception):
    """Raised when a cart violates a safety or user constraint."""
    pass


def normalize_text(value: Optional[str]) -> str:
    """Normalize text for consistent comparisons."""
    return value.strip().casefold().replace("_", " ") if isinstance(value, str) else ""


def get_dietary_violations(dish: dict, profile: dict) -> list:
    """Nonveg permits all known food types. Eggetarian excludes meat and fish."""
    diet = normalize_text(profile.get("diet")).replace("-", "").replace(" ", "")
    food = normalize_text(dish.get("veg_type")).replace("-", "").replace(" ", "")
    food = {"vegetarian": "veg", "nonvegetarian": "nonveg",
            "eggetarian": "egg"}.get(food, food)
    allowed = {
        "veg": {"veg"}, "vegetarian": {"veg"},
        "jain": {"veg"}, "jainvegetarian": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
        "nonvegetarian": {"veg", "egg", "nonveg"},
    }
    violations = []
    if diet and diet not in allowed:
        violations.append("This dietary preference cannot be verified.")
    elif diet and food not in allowed[diet]:
        violations.append("This dish does not match the dietary preference.")
    if (diet in {"jain", "jainvegetarian"} or profile.get("jain_friendly") is True) and (
        dish.get("jain_friendly") is not True or food != "veg"
    ):
        violations.append("This dish is not verified as Jain-friendly vegetarian food.")
    return violations


def normalize_allergen(value: str) -> str:
    text = normalize_text(value).replace("-", " ")
    return {"peanuts": "peanut", "eggs": "egg", "milk": "dairy",
            "soya": "soy", "tree nuts": "tree nut", "tree nut": "tree nut"}.get(text, text)


def get_allergen_violations(
    dish: dict,
    allergens_to_avoid: list
) -> list:
    """
    Check allergen restrictions conservatively.

    A dish must explicitly have verified allergen information
    before it can be considered safe for an allergy-sensitive user.
    """

    if not allergens_to_avoid:
        return []

    if dish.get("allergen_data_verified") is not True:
        return [
            "Allergen information for this dish is not verified."
        ]

    if not isinstance(dish.get("allergens"), list) or any(
        not isinstance(item, str) or not item.strip() for item in dish["allergens"]
    ):
        return ["Allergen information for this dish is incomplete."]

    dish_allergens = {
        normalize_allergen(item)
        for item in dish.get("allergens", [])
    }

    violations = []

    for allergen in allergens_to_avoid:
        normalized_allergen = normalize_allergen(allergen)

        if normalized_allergen in dish_allergens:
            violations.append(
                f"This dish contains the allergen: {allergen}."
            )

    return violations


def check_dish_safety(
    dish: dict,
    profile: dict
) -> list:
    """Return all safety violations for one dish."""

    violations = []

    violations.extend(
        get_dietary_violations(dish, profile)
    )

    allergens = profile.get("allergens", [])

    if isinstance(allergens, list):
        violations.extend(
            get_allergen_violations(dish, allergens)
        )
    elif allergens:
        violations.append(
            "The allergy profile has an invalid format."
        )

    return violations


def validate_cart_safety(
    cart: dict,
    dishes: list,
    restaurant: dict,
    profile: dict
) -> dict:
    """
    Validate every cart item against the user's profile.

    Raises SafetyError if any item violates a requirement.
    """

    if not cart.get("items"):
        raise SafetyError("Cannot validate an empty cart.")

    if not profile:
        raise SafetyError("User safety profile is required.")

    violations = []

    # Verify restaurant and profile city.
    profile_city = normalize_text(profile.get("city"))
    restaurant_city = normalize_text(restaurant.get("city"))

    if profile_city and restaurant_city:
        if profile_city != restaurant_city:
            violations.append(
                "Restaurant city does not match the user's selected city."
            )

    # Check each selected dish.
    for item in cart["items"]:

        dish = next(
            (
                candidate
                for candidate in dishes
                if candidate.get("id") == item.get("dish_id")
            ),
            None
        )

        if dish is None:
            violations.append(
                f"Dish {item.get('dish_id')} was not found."
            )
            continue

        if dish.get("restaurant_id") != cart.get("restaurant_id"):
            violations.append(
                f"Dish {dish.get('id')} does not belong to the cart restaurant."
            )

        violations.extend(
            [
                f"{dish.get('name', dish.get('id'))}: {violation}"
                for violation in check_dish_safety(dish, profile)
            ]
        )

    # Enforce the user's maximum budget.
    budget = profile.get(
        "budget",
        profile.get("max_budget")
    )

    if budget is not None:
        try:
            budget_value = Decimal(str(budget))

            if not budget_value.is_finite() or budget_value < 0:
                raise InvalidOperation

            total = Decimal("0.00")

            for item in cart["items"]:
                dish = next(
                    (
                        candidate
                        for candidate in dishes
                        if candidate.get("id") == item.get("dish_id")
                    ),
                    None
                )

                if dish is not None:
                    total += (
                        Decimal(str(dish["price"]))
                        * item["quantity"]
                    )

            if total > budget_value:
                violations.append(
                    f"Cart total ₹{total:.2f} exceeds "
                    f"the budget ₹{budget_value:.2f}."
                )

        except (InvalidOperation, TypeError, ValueError, KeyError):
            violations.append(
                "The user's budget information is invalid."
            )

    if violations:
        raise SafetyError(
            "Safety validation failed: " + " ".join(violations)
        )

    return {
        "safe": True,
        "message": "All cart items passed the available safety checks."
    }
