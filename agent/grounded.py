"""Grounded, low-latency responses for common Genie follow-ups.

Only server-saved MCP results supply entity IDs and factual menu data.
"""
import re


def result_payload(result):
    if not isinstance(result, dict) or result.get("is_error"):
        return {}
    for item in result.get("content") or []:
        if isinstance(item, dict) and "error" not in item:
            return item
    return {}


def saved_grounding(history):
    restaurants, dishes = [], []
    for message in history or []:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        text = str(message.get("content") or "").casefold()
        calls = message.get("tool_calls") or []
        for call in calls:
            if not isinstance(call, dict):
                continue
            payload = result_payload(call.get("result"))
            if call.get("tool") == "search_restaurants":
                rows = [r for r in payload.get("restaurants", [])
                        if isinstance(r, dict) and r.get("id") and r.get("name")
                        and r["name"].casefold() in text]
                if rows:
                    restaurants = sorted(rows, key=lambda r: text.index(r["name"].casefold()))
            if call.get("tool") == "get_menu":
                rows = [d for d in payload.get("dishes", [])
                        if isinstance(d, dict) and d.get("id") and d.get("name")
                        and d["name"].casefold() in text]
                if rows:
                    dishes = sorted(rows, key=lambda d: text.index(d["name"].casefold()))
    return restaurants, dishes


CUISINES = ("South Indian", "North Indian", "Chinese", "Seafood", "Biryani", "Desserts", "Healthy", "Street Food")


def requested_cuisine(message):
    for cuisine in CUISINES:
        pattern = r"\b" + re.escape(cuisine) + r"\b"
        if cuisine in ("Biryani", "Desserts", "Healthy"):
            pattern += r"(?=\s+(?:restaurants?|cuisine|places)\b)"
        if re.search(pattern, message, re.I):
            return cuisine
    return None


def negated_add_request(message):
    return bool(re.search(r"\b(?:do not|don't|dont|never|no need to|not to)\s+(?:please\s+)?(?:add|put|include)\b", message, re.I))


def discovery_request(message):
    # Match only complete, simple requests. Extra constraints must go to the agent.
    text = message.strip()
    parts = re.split(r"(?:[.!?]\s*|\s+and\s+)(?=(?:show|list|give)\b)", text, maxsplit=1, flags=re.I)
    head = parts[0].rstrip(".!? ")
    match = re.fullmatch(
        r"(?:find|show me|recommend|list)\s+(?:the\s+)?(?:top\s+(\d+)\s+)?"
        r"(vegetarian|veg|jain)\s+restaurants\s+in\s+([a-zA-Z ]+)", head, re.I)
    if not match:
        return None
    count = int(match.group(1) or 3)
    city = match.group(3).strip()
    if not 1 <= count <= 10 or re.search(r"\b(with|without|under|near|for|and|within)\b", city, re.I):
        return None
    if len(parts) == 2:
        tail = parts[1].rstrip(".!? ")
        suffix = re.fullmatch(
            r"(?:show(?: me)?|list|give(?: me)?)\s+(?:the\s+)?top\s+(\d+)"
            r"(?:\s+options)?(?:\s+with(?: their)?\s+ratings and prices)?", tail, re.I)
        if not suffix:
            return None
        count = int(suffix.group(1))
        if not 1 <= count <= 10:
            return None
    return city, count, match.group(2).casefold() == "jain"


def menu_text(dishes, restaurant_name=None):
    valid = [d for d in dishes if isinstance(d, dict) and d.get("id") and d.get("name")
             and isinstance(d.get("price"), (int, float))]
    if not valid:
        return "No matching dishes were returned for this restaurant."
    title = f"Menu for **{restaurant_name}**" if restaurant_name else "Matching menu items"
    return title + "\n\n" + "\n".join(
        f"{i}. **{d['name']}** — ₹{d['price']:g} (ID {d['id']})"
        for i, d in enumerate(valid[:5], 1))


def cart_text(cart):
    items = cart.get("items") or []
    if not items:
        return "Your cart is empty."
    lines = [f"- {i.get('name', i.get('dish_id'))} × {i.get('quantity')} "
             f"— ₹{i.get('subtotal', 0):g}" for i in items]
    return "Your cart\n\n" + "\n".join(lines) + f"\n\nTotal ₹{cart.get('total', 0):g}"


def checkout_request(message):
    """Return preview arguments for a simple checkout, or None for other intents."""
    match = re.match(
        r"^\s*(?:please\s+)?(?:proceed to checkout|checkout|check out|"
        r"(?:prepare|show|create|generate)\s+(?:my |the |an? )?order preview)\b",
        message, re.I,
    )
    if not match:
        if re.fullmatch(r"\s*show me (?:the |my )?(?:updated )?cart and "
                        r"(?:prepare|create|generate) (?:an? |the |my )?order preview[.!?]?\s*",
                        message, re.I):
            return {}
        return None
    rest = message[match.end():].strip(" \t\r\n.,!?;:")
    rest = re.sub(r"^and\s+", "", rest, flags=re.I)
    if not rest or re.fullmatch(
        r"(?:please\s+)?use\s+(?:my|the)\s+saved\s+(?:delivery\s+)?address(?:\s+please)?",
        rest, re.I,
    ):
        return {}
    address = re.fullmatch(
        r"(?:please\s+)?(?:deliver to|use|delivery address(?:\s+is|:))\s+(.+)",
        rest, re.I | re.S,
    )
    if address:
        value = address.group(1).strip().rstrip(".!?")
        value = re.sub(r"\s+as (?:my|the) (?:delivery )?address$", "", value, flags=re.I)
        value = re.sub(r"^(?:this|the following) (?:delivery )?address\s*:\s*", "", value, flags=re.I)
        if 5 <= len(value) <= 500 and not re.search(
            r"\b(?:saved|another|different|alternative)\s+(?:delivery\s+)?address\b", value, re.I
        ):
            return {"delivery_address": value}
    # An address was mentioned but could not be resolved. Never silently
    # substitute the saved address for an unclear alternative.
    return {"needs_address_clarification": True}


async def grounded_reply(session, message, history, messages, extract):
    restaurants, dishes = saved_grounding(history)
    avoided, unknown_allergy = avoidance_context(history, message)
    logs = []

    async def call(name, args):
        try:
            result = extract(await session.call_tool(name, arguments=args))
        except Exception:
            result = {"is_error": True, "content": [{"error": "Tool unavailable"}]}
        logs.append({"tool": name, "arguments": args, "result": result})
        return result_payload(result)

    def reply(text):
        return {"response": text, "conversation_history": messages, "tool_calls": logs}

    text = message.casefold().strip()
    if negated_add_request(message):
        return reply("I won't add anything to your cart. What would you like to do instead?")

    combined = re.fullmatch(
        r"\s*(?:please\s+)?(?:add|put)\s+(.+?)\s+and\s+"
        r"(?:please\s+)?(?:prepare|proceed to|start|show|create|generate)\s+"
        r"(?:an? |the |my )?(?:checkout|check out|order preview)[.!?]?\s*", message, re.I)
    if combined:
        if unknown_allergy:
            return reply("Which allergen should I avoid before choosing a dish?")
        item = re.sub(r"\s+(?:to|in)\s+(?:my|the)\s+(?:cart|basket)$", "",
                      combined.group(1).strip(), flags=re.I)
        item = re.sub(r"^(?:one|1|a|an)\s+", "", item, flags=re.I)
        named = re.split(r"\s+from\s+", item, maxsplit=1, flags=re.I)
        dish_name = named[0].strip()
        ordinal = re.fullmatch(r"(?:the )?(first|second|third) dish", dish_name, re.I)
        if ordinal:
            index = {"first": 0, "second": 1, "third": 2}[ordinal.group(1).casefold()]
            if index >= len(dishes):
                return reply("Please show the menu or name the dish you want to add.")
            dish_name = dishes[index]["name"]
        if not dish_name:
            return reply("Which dish would you like to add?")
        args = {"open_now_only": True, "include_menu_summary": True}
        if len(named) == 2:
            args["name"] = named[1].strip()
        else:
            args["dish_terms"] = [dish_name]
        cuisine = requested_cuisine(message)
        if cuisine:
            args["cuisine"] = cuisine
        if avoided:
            args["allergens_to_avoid"] = avoided
        found = await call("search_restaurants", args)
        rows = found.get("restaurants") or []
        if len(rows) != 1:
            return reply("Please specify the restaurant and dish you want to add." if rows else
                         "I couldn't find that dish at a matching open restaurant.")
        menu_args = {"restaurant_id": rows[0]["id"]}
        if avoided:
            menu_args["allergens_to_avoid"] = avoided
        menu = await call("get_menu", menu_args)
        matches = [d for d in menu.get("dishes") or [] if d.get("id") and
                   dish_name.casefold() in str(d.get("name", "")).casefold()
                   and dish_matches_avoidance(d, avoided)]
        if len(matches) != 1:
            return reply("Please specify the exact menu dish." if matches else
                         "I couldn't verify that dish on the restaurant menu.")
        added = await call("add_to_cart", {"dish_id": matches[0]["id"], "quantity": 1})
        if "items" not in added:
            return reply("I couldn't add that dish. Please check your cart.")
        cart = await call("view_cart", {})
        if not cart.get("items"):
            return reply("The cart is currently unavailable. Please check it before checkout.")
        preview = await call("preview_order", {})
        if not preview.get("preview_id"):
            return reply(cart_text(cart) + "\n\nI couldn't prepare the order preview. Please check your delivery address.")
        address = preview.get("delivery_address")
        return reply(cart_text(cart) + (f"\n\nDelivery address: {address}" if address else "") +
                     "\n\nPlease review the order preview and explicitly confirm or cancel.")

    cuisine = requested_cuisine(message)
    cuisine_discovery = re.fullmatch(
        r"\s*(?:find|show me|recommend|list)\s+(?:the\s+)?(?:top\s+(\d+)\s+)?"
        r"(?:(?:vegetarian|veg|jain)\s+)?" + (re.escape(cuisine) if cuisine else r"(?!)") +
        r"\s+restaurants(?:\s+in\s+([a-zA-Z ]+))?[.!?]?\s*", message, re.I)
    if cuisine_discovery:
        count = min(10, max(1, int(cuisine_discovery.group(1) or 3)))
        args = {"cuisine": cuisine, "open_now_only": True, "include_menu_summary": True}
        if cuisine_discovery.group(2):
            args["city"] = cuisine_discovery.group(2).strip()
        if re.search(r"\b(?:vegetarian|veg|jain)\b", text):
            args["diet"] = "jain" if re.search(r"\bjain\b", text) else "veg"
        if avoided:
            args["allergens_to_avoid"] = avoided
        if unknown_allergy:
            return reply("Which allergen should I avoid? I need it to check the menu.")
        found = await call("search_restaurants", args)
        rows = sorted((r for r in found.get("restaurants") or []
                       if str(r.get("cuisine", "")).casefold() == cuisine.casefold()
                       and r.get("id") and r.get("name")),
                      key=lambda r: r.get("rating") or 0, reverse=True)[:count]
        if not rows:
            return reply(f"I couldn't find matching open {cuisine} restaurants.")
        return reply(f"Matching {cuisine} restaurants\n\n" + "\n".join(
            f"{i}. **{r['name']}** - rating {r.get('rating', 'unavailable')}"
            for i, r in enumerate(rows, 1)))

    request = discovery_request(message)
    if request:
        city, count, jain = request
        if unknown_allergy:
            return reply("Which allergen should I avoid? I need it to check the menu.")
        args = {"city": city, "open_now_only": True,
                "diet": "jain" if jain else "veg", "include_menu_summary": True}
        if avoided:
            args["allergens_to_avoid"] = avoided
        payload = await call("search_restaurants", args)
        if not isinstance(payload.get("restaurants"), list):
            return reply("Restaurant search is temporarily unavailable. Please try again.")
        rows = sorted(payload["restaurants"], key=lambda r: r.get("rating") or 0, reverse=True)
        options, unverified = [], False
        for row in rows:
            summary = row.get("menu_summary") or {}
            if not row.get("id") or not row.get("name") or not summary.get("listed_dish_count"):
                continue
            needs_check = summary.get("allergen_check_required") is True
            verified = needs_check and bool(summary.get("verified_match_count"))
            prices = summary.get("verified_price_range") if verified else summary.get("listed_price_range")
            if not isinstance(prices, dict) or not all(
                isinstance(prices.get(k), (int, float)) for k in ("min", "max")
            ):
                continue
            low, high = prices["min"], prices["max"]
            price = f"₹{low:g}" if low == high else f"₹{low:g}–₹{high:g}"
            label = "Verified matching dish prices" if verified else "Listed dish prices"
            note = " · Allergy suitability unverified" if needs_check and not verified else ""
            unverified = unverified or bool(note)
            options.append(f"{len(options)+1}. **{row['name']}** — "
                           f"⭐ {row.get('rating', 'N/A')} · {label} {price}{note}")
            if len(options) >= count:
                break
        if not options:
            return reply(f"I couldn't find open restaurants with listed matching dishes in {city}.")
        warning = ("\n\nThese are restaurant listings, not allergy-safe dish recommendations. "
                   "Verify ingredients and cross-contact with the restaurant before ordering."
                   if unverified else "")
        return reply(f"Open restaurants with {'Jain-friendly' if jain else 'vegetarian'} options "
                     f"in {city} (ranked by rating):\n\n" + "\n".join(options) + warning)

    text = message.casefold().strip()
    if re.search(r"\b(menu|menus)\b", text) and re.search(r"\b(first|second|third|1st|2nd|3rd|that)\b", text):
        ordinal = re.search(r"\b(first|second|third|1st|2nd|3rd|that)\b", text).group(1)
        index = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "that": 0}[ordinal]
        if not restaurants or index >= len(restaurants) or (ordinal == "that" and len(restaurants) != 1):
            return reply("Which restaurant would you like the menu for? Please give its name.")
        row = restaurants[index]
        args = {"restaurant_id": row["id"]}
        if re.search(r"\b(vegetarian|veg)\b", text):
            args["veg_type"] = "veg"
            args["diet"] = "veg"
        if re.search(r"\bjain\b", text):
            args.update(veg_type="veg", diet="jain", jain_friendly=True)
        if unknown_allergy:
            return reply("Which allergen should I avoid? I need that to check the menu.")
        if avoided:
            args["allergens_to_avoid"] = avoided
        menu = await call("get_menu", args)
        if "dishes" in menu:
            menu["dishes"] = [d for d in menu["dishes"] if dish_matches_avoidance(d, avoided)]
        return reply(menu_text(menu.get("dishes") or [], row["name"]) if "dishes" in menu
                     else "That menu is temporarily unavailable. Please try again.")

    if re.fullmatch(r"(?:show(?: me)?|view|what(?:'s| is) in)\s+(?:my|the|the updated|my updated)\s+cart[.!?]?", text):
        cart = await call("view_cart", {})
        return reply(cart_text(cart) if "items" in cart else "Your cart is currently unavailable or empty.")

    if re.search(r"\bcancel\b.*\b(?:order )?preview\b", text) and not re.search(r"\bplace the order\b", text.replace("do not place the order", "")):
        return reply("No order has been placed by this request. Dismiss the order preview in the app to close it.")

    if re.search(r"\b(?:add|put)\b", text) and re.search(r"\b(?:one suitable dish|a suitable dish|that dish)\b", text) and re.search(r"\b(?:cart|basket)\b", text):
        if not dishes or ("that dish" in text and len(dishes) != 1):
            return reply("Which dish should I add? Please choose a dish from the menu.")
        if unknown_allergy:
            return reply("Which allergen should I avoid before choosing a dish?")
        eligible = [d for d in dishes if dish_matches_avoidance(d, avoided)]
        if not eligible:
            return reply("I cannot verify a matching dish for your allergy. Please confirm ingredients with the restaurant.")
        dish = eligible[0]
        added = await call("add_to_cart", {"dish_id": dish["id"], "quantity": 1})
        if not added or "message" not in added and "items" not in added and "error" in added:
            return reply("I couldn't add that dish. Please check the cart or try again.")
        if logs[-1]["result"].get("is_error") or not added:
            return reply("I couldn't add that dish. Please try again.")
        cart = await call("view_cart", {})
        return reply(f"Added **{dish['name']}**.\n\n" + (cart_text(cart) if "items" in cart else "Cart verification is unavailable."))

    if re.fullmatch(r"(?:the )?(?:first|second|third) dish[.!?]?", text):
        ordinal = re.search(r"(first|second|third)", text).group(1)
        index = {"first": 0, "second": 1, "third": 2}[ordinal]
        if index >= len(dishes):
            return reply("Please show the menu or name the dish you mean.")
        return reply(f"Would you like me to add **{dishes[index]['name']}** to your cart?")

    if re.search(r"\b(?:add|put)\b.*\b(?:first|second|third) dish\b", text):
        ordinal = re.search(r"\b(first|second|third) dish\b", text).group(1)
        index = {"first": 0, "second": 1, "third": 2}[ordinal]
        if index >= len(dishes):
            return reply("Please show the menu or name the dish you want to add.")
        dish = dishes[index]
        added = await call("add_to_cart", {"dish_id": dish["id"], "quantity": 1})
        return reply(f"Added **{dish['name']}**." if "items" in added else
                     "I couldn't add that dish. Please check your cart.")

    replacement = re.search(r"\b(?:replace|swap)\s+(?:the\s+)?(.+?)\s+(?:with|for)\s+(.+)", text)
    if replacement:
        cart = await call("view_cart", {})
        target, request = replacement.groups()
        items = cart.get("items") or []
        matches = [i for i in items if target.strip() in str(i.get("name", "")).casefold()
                   or target.strip() == str(i.get("dish_id", "")).casefold()]
        if len(matches) != 1:
            return reply("Which cart dish should I replace? Please name one.")
        if "less spicy" not in request:
            return reply("What would you like as the replacement? Please name a dish or ask for a less spicy option.")
        menu = await call("get_menu", {"restaurant_id": cart.get("restaurant_id")})
        rows = menu.get("dishes") or []
        original = next((d for d in rows if d.get("id") == matches[0]["dish_id"]), None)
        if not original or not isinstance(original.get("spice_level"), (int, float)):
            return reply("I couldn't verify the original dish's spice level. Please choose a replacement.")
        eligible = [d for d in rows if d.get("id") != original["id"]
                    and isinstance(d.get("spice_level"), (int, float))
                    and d["spice_level"] < original["spice_level"]
                    and dish_matches_avoidance(d, avoided)]
        if not eligible:
            return reply("I couldn't verify a less spicy replacement on this menu.")
        choice = min(eligible, key=lambda d: (d["spice_level"], d.get("price", float("inf"))))
        change = await call("preview_cart_change", {"operation": "replace",
                            "dish_id": original["id"], "replacement_dish_id": choice["id"]})
        return reply(f"Review the replacement with **{choice['name']}** and confirm or cancel."
                     if change.get("preview_id") else "I couldn't prepare that replacement.")

    number_words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    quantity = re.search(r"\b(?:quantity|make it|set it|increase it)\b.*?\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", text)
    if quantity and re.search(r"\b(?:that dish|it|quantity)\b", text):
        value = quantity.group(1)
        count = number_words[value] if value in number_words else int(value)
        if count < 1 or count > 100:
            return reply("Please choose a quantity between 1 and 100.")
        cart = await call("view_cart", {})
        items = cart.get("items") or []
        if len(items) != 1 or not items[0].get("dish_id"):
            return reply("Which cart item should I change? Please specify its name.")
        preview = await call("preview_cart_change", {"operation": "set_quantity",
                             "dish_id": items[0]["dish_id"], "quantity": count})
        if not preview.get("preview_id"):
            return reply("I couldn't prepare that cart change. Please check your cart and try again.")
        if preview.get("can_confirm") is False:
            return reply(cart_text(preview.get("proposed_cart") or {}) + "\n\n" +
                         (preview.get("budget_warning") or "This change exceeds your saved budget."))
        return reply("I've prepared your quantity change. Please review the preview and confirm or cancel.")

    if re.fullmatch(r"\s*(?:something nice|anything|surprise me)[.!?]?\s*", text):
        return reply("What kind of food would you like?")

    # Handle simple food requests locally, using only menu results for selection.
    food_terms = [term for term in ("chicken", "prawn", "egg", "paneer", "biryani",
                  "fried rice", "curry", "dosa", "thali") if re.search(
                      r"\b" + term + r"s?\b", text)]
    generic_jain = bool(re.search(r"\bjain (?:food|lunch|dinner|meal)\b", text))
    ordering = bool(re.match(r"^(?:order|get me|i want)\b", text) or
                    re.search(r"\bfor (?:two|[1-9]\d*)\b|\bplease[.!]?$", text))
    generic_food = bool(re.search(r"\bsomething (?:spicy|vegetarian|veg|jain)\b", text))
    if ordering and (food_terms or generic_jain or generic_food):
        if unknown_allergy:
            return reply("Which allergen should I avoid? I need it to check the menu.")
        limit_match = re.search(r"\b(?:under|below|less than)\s*(?:₹|rs\.?\s*)?(\d+)\b", text)
        maximum = int(limit_match.group(1)) if limit_match else None
        qty_match = re.search(r"\bfor (two|[1-9]\d*)\b|\border\s+(\d+)\b", text)
        raw_qty = (qty_match.group(1) or qty_match.group(2)) if qty_match else "1"
        count = 2 if raw_qty == "two" else int(raw_qty)
        if not 1 <= count <= 100:
            return reply("Please choose a quantity between 1 and 100.")
        eta_match = re.search(r"\b(?:in|within|under)\s+(\d+)\s*(?:minutes?|mins?)\b", text)
        args = {"open_now_only": True, "include_menu_summary": True, "dish_terms": food_terms}
        if cuisine:
            args["cuisine"] = cuisine
        restaurant = re.search(r"\bfrom\s+([\w '&-]+?)(?=\s+(?:in|under|within|with|for|and)\b|[.!?]|$)", message, re.I)
        if restaurant:
            args["name"] = restaurant.group(1).strip()
        if re.search(r"\bjain\b", text):
            args["diet"] = "jain"
        elif re.search(r"\b(?:vegetarian|veg)\b", text):
            args["diet"] = "veg"
        if avoided:
            args["allergens_to_avoid"] = avoided
        if maximum is not None:
            args["max_price"] = max(0, (maximum - 0.01) / count)
        if re.search(r"\bspicy\b", text):
            args["min_spice_level"] = 3
        if eta_match:
            args["max_eta_minutes"] = int(eta_match.group(1))

        def matches(result):
            return [dish for restaurant in result.get("restaurants") or []
                    for dish in (restaurant.get("menu_summary") or {}).get("matching_dishes") or []
                    if dish.get("id") and isinstance(dish.get("price"), (int, float))
                    and dish_matches_avoidance(dish, avoided)
                    and (maximum is None or dish["price"] * count < maximum)]

        found = await call("search_restaurants", args)
        if "restaurants" not in found:
            return reply("Restaurant search is temporarily unavailable. Please try again.")
        choices = matches(found)
        if not choices:
            if eta_match or avoided:
                missing = []
                if avoided:
                    missing.append("allergen suitability")
                if eta_match:
                    missing.append("the requested delivery time")
                return reply("I couldn't verify " + " or ".join(missing) +
                             " for a matching dish. Please confirm with the restaurant, "
                             "or tell me which constraint you would like to change.")
            alternatives = []
            if len(food_terms) > 1:
                broader = dict(args, dish_terms=food_terms[:1])
                alternatives = matches(await call("search_restaurants", broader))[:3]
            if alternatives:
                lines = []
                for dish in alternatives:
                    total = dish["price"] * count
                    warning = " (above ₹2,000)" if total > 2000 else ""
                    lines.append(f"- {dish['name']} — ₹{dish['price']:g} each, "
                                 f"₹{total:g} for {count}{warning}")
                return reply("I couldn't find the exact dish in open restaurants in your city. "
                             "Would you like one of these alternatives instead?\n\n" + "\n".join(lines))
            return reply("I couldn't verify an exact match within the available menu and budget constraints. "
                         "Would you like to try another dish or change your preferences?")
        chosen = choices[0]
        if chosen["price"] * count > 2000:
            return reply(f"This would cost ₹{chosen['price'] * count:g}, above ₹2,000. "
                         "Would you like to continue reviewing this amount or choose a smaller quantity?")
        added = await call("add_to_cart", {"dish_id": chosen["id"], "quantity": count})
        if "items" not in added:
            return reply("I couldn't add that dish within your profile constraints. "
                         "Please review your budget and preferences.")
        preview = await call("preview_order", {})
        if not preview.get("preview_id"):
            return reply(cart_text(added) + "\n\nPlease check your delivery address and prepare the order preview.")
        return reply(cart_text(added) + "\n\nPlease review the order preview and explicitly confirm or cancel.")

    tracking = re.fullmatch(r"(?:please )?track (?:my |the )?(?:order )?(ORD-[A-Z0-9]+)[.!?]?", message.strip(), re.I)
    if tracking:
        order = await call("track_order", {"order_id": tracking.group(1).upper()})
        if not order.get("status"):
            return reply("I couldn't retrieve that order. Please check the order ID.")
        label = "Simulated status" if order.get("status_simulated") else "Recorded status"
        return reply(f"{label} for {tracking.group(1).upper()}: {order['status']}.")

    # Food discovery can answer a constrained request without changing the cart.
    recommendation = bool(re.search(
        r"\b(?:vegetarian|jain food|jain lunch|gluten free|chinese food|dessert)\b", text
    )) and not ordering
    if recommendation:
        if unknown_allergy:
            return reply("Which allergen should I avoid? I need it to check the menu.")
        limit = re.search(r"\b(?:under|below|less than)\s*(?:₹|rs\.?\s*)?(\d+)\b", text)
        search_args = {"open_now_only": True}
        if "chinese food" in text:
            search_args["cuisine"] = "Chinese"
        found = await call("search_restaurants", search_args)
        options = []
        for restaurant in (found.get("restaurants") or [])[:3]:
            args = {"restaurant_id": restaurant["id"]}
            if avoided:
                args["allergens_to_avoid"] = avoided
            if "jain" in text:
                args["jain_friendly"] = True
            if "vegetarian" in text:
                args["veg_type"] = "veg"
            if limit:
                args["max_price"] = int(limit.group(1))
            menu = await call("get_menu", args)
            for dish in menu.get("dishes") or []:
                if not dish_matches_avoidance(dish, avoided):
                    continue
                if limit and dish.get("price", float("inf")) >= int(limit.group(1)):
                    continue
                if "dessert" in text and "dessert" not in str(dish.get("name", "")).casefold():
                    continue
                if dish.get("id") and dish.get("name") and isinstance(dish.get("price"), (int, float)):
                    options.append(f"**{dish['name']}** — ₹{dish['price']:g} at {restaurant['name']}")
                if len(options) >= 3:
                    break
            if len(options) >= 3:
                break
        if not options:
            return reply("I couldn't verify a matching dish in the available menus. Would you like to change your request?")
        return reply("Matching menu options\n\n" + "\n".join("- " + x for x in options))

    checkout = checkout_request(message)
    if checkout is not None:
        if checkout.get("needs_address_clarification"):
            return reply("Please provide the full alternative delivery address, or say to use your saved address.")
        cart = await call("view_cart", {})
        if not cart.get("items"):
            return reply("Your cart is empty or unavailable. Add a dish before preparing an order preview.")
        preview = await call("preview_order", checkout)
        if not preview.get("preview_id"):
            content = logs[-1]["result"].get("content") or []
            if any(isinstance(item, dict) and "No delivery address found" in str(item.get("error", ""))
                   for item in content):
                return reply("No delivery address is saved. Please provide one for this order or update your profile.")
            return reply("I couldn't prepare an order preview. Check your delivery address and cart.")
        address = preview.get("delivery_address")
        return reply(cart_text(cart) + (f"\n\nDelivery address: {address}" if address else "") +
                     "\n\nPlease review the order preview and explicitly confirm or cancel.")

    return None


def compact_result(name, result):
    """Keep model-facing facts small while retaining the full logged MCP result."""
    if name not in ("search_restaurants", "get_menu"):
        return result
    payload = result_payload(result)
    key = "restaurants" if name == "search_restaurants" else "dishes"
    if key not in payload:
        return result
    fields = (("id", "name", "city", "cuisine", "rating", "price_band", "is_open")
              if key == "restaurants" else
              ("id", "name", "restaurant_id", "veg_type", "jain_friendly",
               "allergens", "allergen_data_verified", "price", "rating", "prep_minutes", "spice_level"))
    rows = payload[key]
    return {"is_error": False, "content": [{key: [
        {field: row[field] for field in fields if field in row}
        for row in rows[:10] if isinstance(row, dict)], "count": len(rows)}]}


def factual_reply(message, calls, history=None):
    """Render factual lookup answers from MCP data, never model-invented prose."""
    text = message.casefold()
    avoided, unknown = avoidance_context(history, message)
    if unknown:
        return "Which allergen should I avoid? I need that to check the menu."
    if not re.search(r"\b(restaurant|restaurants|menu|menus|dish|dishes)\b", text):
        return None
    if re.search(r"\b(cart|basket|order|checkout|add|remove|quantity|track|cancel)\b", text):
        return None
    for call in reversed(calls):
        payload = result_payload(call.get("result"))
        if call.get("tool") == "get_menu" and isinstance(payload.get("dishes"), list):
            dishes = [d for d in payload["dishes"] if dish_matches_avoidance(d, avoided)]
            return menu_text(dishes) if dishes else "No verified matching dishes were returned."
        if call.get("tool") == "search_restaurants" and isinstance(payload.get("restaurants"), list):
            if avoided:
                return "I could not verify matching dishes for your stated allergies."
            rows = payload["restaurants"][:5]
            if not rows:
                return "No matching restaurants were returned."
            return "Matching restaurants\n\n" + "\n".join(
                f"- **{r['name']}** — rating {r.get('rating', 'unavailable')}"
                for r in rows if r.get("name"))
    return None


def grounded_dish_ids(history, calls, avoided=()):
    _, dishes = saved_grounding(history)
    ids = {d["id"] for d in dishes if dish_matches_avoidance(d, avoided)}
    for call in calls:
        if call.get("tool") == "get_menu":
            ids.update(d["id"] for d in result_payload(call.get("result")).get("dishes", [])
                       if isinstance(d, dict) and d.get("id") and dish_matches_avoidance(d, avoided))
    return ids


ALLERGEN_ALIASES = {
    "peanut": "peanut", "peanuts": "peanut", "milk": "dairy", "dairy": "dairy",
    "egg": "egg", "eggs": "egg", "soy": "soy", "soya": "soy",
    "gluten": "gluten", "wheat": "wheat", "sesame": "sesame",
    "shellfish": "shellfish", "fish": "fish",
    "tree nut": "tree_nut", "tree nuts": "tree_nut", "tree_nut": "tree_nut",
}


def avoidance_context(history, message):
    """Retain explicit food exclusions across user turns."""
    texts = [m.get("content", "") for m in history or []
             if isinstance(m, dict) and m.get("role") == "user"] + [message]
    avoided, unknown = set(), False
    for text in texts:
        if not isinstance(text, str):
            continue
        if not re.search(r"\b(allerg(?:y|ies|ic|en|ens)|intoleran\w*|avoid|without|no|free)\b", text, re.I):
            continue
        matches = {canonical for alias, canonical in ALLERGEN_ALIASES.items()
                   if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text, re.I)}
        avoided.update(matches)
        if re.search(r"\b(allerg(?:y|ies|ic|en|ens)|intoleran\w*)\b", text, re.I) and not matches:
            unknown = True
    return sorted(avoided), unknown


def dish_matches_avoidance(dish, avoided):
    if not avoided:
        return True
    if dish.get("allergen_data_verified") is not True or not isinstance(dish.get("allergens"), list):
        return False
    present = {ALLERGEN_ALIASES.get(str(a).strip().casefold(), str(a).strip().casefold())
               for a in dish["allergens"]}
    return not present.intersection(avoided)
