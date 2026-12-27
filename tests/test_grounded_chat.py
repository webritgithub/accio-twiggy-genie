"""Regression tests for grounded conversation follow-ups."""
import asyncio

from agent.genie import trim_conversation_history
from agent.grounded import (compact_result, discovery_request, factual_reply,
                            grounded_reply, saved_grounding)


class MenuSession:
    def __init__(self):
        self.calls = []
        self.quantity = 0

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if name == "search_restaurants":
            return {"restaurants": [
                {"id": rid, "name": name, "rating": rating, "menu_summary": {
                    "listed_dish_count": 1, "listed_price_range": {"min": 120, "max": 120},
                    "allergen_check_required": False}}
                for rid, name, rating in [("R1", "First Kitchen", 4.8),
                                          ("R2", "Second Kitchen", 4.6),
                                          ("R3", "Third Kitchen", 4.5)]]}
        if name == "get_menu":
            rid = arguments["restaurant_id"]
            return {"dishes": [{"id": "D" + rid[1:], "name": "Veg Dosa " + rid,
                                 "veg_type": "veg", "price": 120, "rating": 4.5}]}
        if name == "add_to_cart":
            self.quantity += arguments["quantity"]
            return {"items": [{"dish_id": "D1", "name": "Veg Dosa R1", "quantity": self.quantity,
                               "unit_price": 120, "subtotal": 120 * self.quantity}], "total": 120 * self.quantity}
        if name == "view_cart":
            return {"items": [{"dish_id": "D1", "name": "Veg Dosa R1", "quantity": self.quantity,
                               "unit_price": 120, "subtotal": 120 * self.quantity}], "total": 120 * self.quantity}
        if name == "preview_cart_change":
            return {"preview_id": "change-1"}
        if name == "preview_order":
            return {"preview_id": "order-preview-1"}
        raise AssertionError(name)


def extract(payload):
    return {"is_error": False, "content": [payload]}


def test_history_keeps_both_roles_and_omits_other_roles():
    history = [{"role": "user", "content": "Hyderabad"},
               {"role": "assistant", "content": "First Kitchen"},
               {"role": "tool", "content": "not a conversation message"}]
    assert trim_conversation_history(history) == history[:2]


def test_discovery_and_followups_are_grounded():
    async def run():
        session, history = MenuSession(), []
        async def turn(text):
            result = await grounded_reply(session, text, history, [], extract)
            assert result is not None
            history.append({"role": "user", "content": text})
            history.append({"role": "assistant", "content": result["response"],
                            "tool_calls": result["tool_calls"]})
            return result
        first = await turn("Find vegetarian restaurants in Hyderabad and show the top 3 with ratings and prices.")
        assert "First Kitchen" in first["response"] and "₹120" in first["response"]
        menu = await turn("Show me the vegetarian menu of the first restaurant.")
        assert menu["tool_calls"][0]["arguments"]["restaurant_id"] == "R1"
        assert "Veg Dosa R1" in menu["response"]
        added = await turn("I want to add one suitable dish to my cart.")
        assert added["tool_calls"][0]["arguments"]["dish_id"] == "D1"
        cart = await turn("Show me my cart.")
        assert "₹120" in cart["response"]
        change = await turn("Increase the quantity of that dish to 2.")
        assert change["tool_calls"][-1]["arguments"] == {
            "operation": "set_quantity", "dish_id": "D1", "quantity": 2}
        assert session.quantity == 1
        await turn("Show me the updated cart and prepare an order preview.")
        assert session.calls[-1][0] == "preview_order"
        await turn("Cancel the order preview. Do not place the order.")
        assert all(name != "place_order" for name, _ in session.calls)
    asyncio.run(run())


def test_no_invented_dish_or_restaurant_reference():
    async def run():
        session = MenuSession()
        result = await grounded_reply(session, "I want to add one suitable dish to my cart.", [], [], extract)
        assert "Which dish" in result["response"] and not session.calls
        result = await grounded_reply(session, "Show me the vegetarian menu of the first restaurant.", [], [], extract)
        assert "Which restaurant" in result["response"] and not session.calls
    asyncio.run(run())


def test_grounding_ignores_names_not_in_mcp_results():
    history = [{"role": "assistant", "content": "Imaginary Kitchen",
                "tool_calls": [{"tool": "search_restaurants", "result": extract({
                    "restaurants": [{"id": "R1", "name": "Actual Kitchen"}]})}]}]
    assert saved_grounding(history) == ([], [])
    assert factual_reply("Show the menu", []) is None
    result = compact_result("get_menu", extract({"dishes": [
        {"id": "D1", "name": "Dosa", "price": 120, "description": "long text"}]}))
    assert "description" not in result["content"][0]["dishes"][0]


def test_discovery_does_not_drop_extra_constraints():
    assert discovery_request("Find vegetarian restaurants in Hyderabad under 300") is None
    assert discovery_request("Find vegetarian restaurants in Hyderabad without peanuts") is None


def test_stated_allergy_is_retained_and_unverified_dishes_are_not_added():
    from agent.grounded import avoidance_context, dish_matches_avoidance
    history = [{"role": "user", "content": "I have a peanut allergy."}]
    assert avoidance_context(history, "Add one suitable dish to my cart.") == (["peanut"], False)
    assert not dish_matches_avoidance({"allergens": []}, ["peanut"])
    assert not dish_matches_avoidance({"allergens": ["peanuts"], "allergen_data_verified": True}, ["peanut"])
    assert dish_matches_avoidance({"allergens": [], "allergen_data_verified": True}, ["peanut"])
    assert avoidance_context([], "I have a mustard allergy.")[1] is True
