
import json

from commerce_api.config import (
    RESTAURANTS_FILE,
    DISHES_FILE,
    INTENTS_FILE,
)


def load_json_file(file_path):
    """Load and validate a JSON file."""

    if not file_path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {file_path}"
        )

    try:
        with open(file_path, "r", encoding="utf-8") as file:
            data = json.load(file)

    except json.JSONDecodeError as error:
        raise ValueError(
            f"Invalid JSON in {file_path.name}: {error}"
        )

    if not isinstance(data, list):
        raise ValueError(
            f"{file_path.name} must contain a JSON array."
        )

    return data


def validate_required_fields(records, fields, dataset_name):
    """Check required fields in every record."""

    for index, record in enumerate(records):

        if not isinstance(record, dict):
            raise ValueError(
                f"{dataset_name}: Record {index} must be an object."
            )

        missing = [
            field for field in fields
            if field not in record
        ]

        if missing:
            raise ValueError(
                f"{dataset_name}: Record {index} "
                f"is missing fields: {missing}"
            )


def validate_unique_ids(records, dataset_name):
    """Ensure that all records have unique IDs."""

    seen_ids = set()

    for record in records:
        record_id = record.get("id")

        if record_id is None:
            raise ValueError(
                f"{dataset_name}: Record has no ID."
            )

        if record_id in seen_ids:
            raise ValueError(
                f"{dataset_name}: Duplicate ID {record_id}"
            )

        seen_ids.add(record_id)


def validate_datasets(restaurants, dishes, intents):
    """Validate dataset structure and relationships."""

    validate_required_fields(
        restaurants,
        ["id", "name", "city"],
        "Restaurants"
    )

    validate_required_fields(
        dishes,
        [
            "id",
            "restaurant_id",
            "name",
            "veg_type",
            "jain_friendly",
            "spice_level",
            "allergens",
            "price",
            "prep_minutes",
            "rating",
        ],
        "Dishes"
    )

    validate_required_fields(
        intents,
        ["id", "profile", "text", "expect"],
        "Intents"
    )

    validate_unique_ids(restaurants, "Restaurants")
    validate_unique_ids(dishes, "Dishes")
    validate_unique_ids(intents, "Intents")

    restaurant_ids = {
        restaurant["id"] for restaurant in restaurants
    }

    for dish in dishes:
        if dish["restaurant_id"] not in restaurant_ids:
            raise ValueError(
                f"Dish {dish['id']} references unknown "
                f"restaurant {dish['restaurant_id']}"
            )

    return True


def load_datasets():
    """Load all datasets and return them together."""

    restaurants = load_json_file(RESTAURANTS_FILE)
    dishes = load_json_file(DISHES_FILE)
    intents = load_json_file(INTENTS_FILE)

    validate_datasets(
        restaurants,
        dishes,
        intents
    )

    return {
        "restaurants": restaurants,
        "dishes": dishes,
        "intents": intents,
    }
