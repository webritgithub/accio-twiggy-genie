"""Functional tests using in-memory catalogue responses."""
import asyncio
from agent.genie import detect_cart_intent
from agent.grounded import grounded_reply


class Session:
    def __init__(self):
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if name == "search_restaurants":
            return {"restaurants": [{"id": "R1", "name": "Dosa Kitchen",
                                     "cuisine": "South Indian", "rating": 4.7}]}
        if name == "get_menu":
            return {"dishes": [{"id": "D1", "name": "Masala Dosa", "price": 120}]}
        if name in ("add_to_cart", "view_cart"):
            return {"items": [{"dish_id": "D1", "name": "Masala Dosa", "quantity": 1,
                               "subtotal": 120}], "total": 120}
        if name == "preview_order":
            return {"preview_id": "preview", "delivery_address": "Test address"}
        raise AssertionError(name)


def run_reply(session, message):
    return asyncio.run(grounded_reply(session, message, [], [],
                       lambda value: {"is_error": False, "content": [value]}))


def test_combined_add_then_checkout():
    session = Session()
    reply = run_reply(session, "Add Masala Dosa from Dosa Kitchen to my cart and prepare checkout.")
    assert [name for name, _ in session.calls] == [
        "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order"]
    assert session.calls[0][1]["name"] == "Dosa Kitchen"
    assert session.calls[2][1] == {"dish_id": "D1", "quantity": 1}
    assert "confirm" in reply["response"]


def test_negated_add_does_not_call_tools():
    session = Session()
    message = "Do not add anything to my cart"
    assert detect_cart_intent(message) is None
    run_reply(session, message)
    assert session.calls == []


def test_requested_cuisine_filters_results():
    session = Session()
    reply = run_reply(session, "Find South Indian restaurants in Hyderabad")
    assert session.calls[0][1]["cuisine"] == "South Indian"
    assert session.calls[0][1]["city"] == "Hyderabad"
    assert "Dosa Kitchen" in reply["response"]

def test_named_restaurant_and_cuisine_in_order_search():
    session = Session()
    run_reply(session, "Order South Indian dosa from Dosa Kitchen")
    assert session.calls[0][1]["name"] == "Dosa Kitchen"
    assert session.calls[0][1]["cuisine"] == "South Indian"


def test_biryani_dish_is_not_treated_as_a_cuisine():
    from agent.grounded import requested_cuisine
    assert requested_cuisine("Order chicken biryani") is None
    assert requested_cuisine("Find Biryani restaurants") == "Biryani"
