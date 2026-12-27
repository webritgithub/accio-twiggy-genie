"""Checkout address selection and preview-only regression tests."""
import asyncio

import pytest

from agent.grounded import checkout_request, grounded_reply


class CheckoutSession:
    def __init__(self, saved_address):
        self.saved_address = saved_address
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if name == "view_cart":
            return {"items": [{"dish_id": "D0396", "name": "Veg Thali",
                               "quantity": 2, "subtotal": 1184}], "total": 1184}
        if name == "preview_order":
            address = arguments.get("delivery_address") or self.saved_address
            if not address:
                return {"error": "No delivery address found. Please add a delivery address."}
            return {"preview_id": "preview-test", "delivery_address": address,
                    "status": "awaiting_confirmation", "total": 1184}
        raise AssertionError("Unexpected tool: " + name)


def run_checkout(message, saved_address):
    session = CheckoutSession(saved_address)
    result = asyncio.run(grounded_reply(
        session, message, [], [], lambda payload: {"is_error": False, "content": [payload]}))
    return result, session.calls


def test_saved_address_is_selected_without_asking_or_placing_order():
    address = "Flat 302, Green Heights, Main Road, Hyderabad, Telangana"
    result, calls = run_checkout("Proceed to checkout. Use my saved delivery address.", address)
    assert calls == [("view_cart", {}), ("preview_order", {})]
    assert address in result["response"]
    assert result["tool_calls"][-1]["result"]["content"][0]["status"] == "awaiting_confirmation"


def test_explicit_address_overrides_for_preview_only():
    saved = "Flat 302, Green Heights, Main Road, Hyderabad, Telangana"
    alternate = "42 Lake Road, Hyderabad, Telangana"
    result, calls = run_checkout("Proceed to checkout. Deliver to " + alternate, saved)
    assert calls == [("view_cart", {}), ("preview_order", {"delivery_address": alternate})]
    assert alternate in result["response"] and saved not in result["response"]


def test_missing_address_asks_without_placing_order():
    result, calls = run_checkout("Proceed to checkout. Use my saved delivery address.", None)
    assert calls == [("view_cart", {}), ("preview_order", {})]
    assert "No delivery address is saved" in result["response"]


@pytest.mark.parametrize("message", [
    "Proceed to checkout. Use another address.",
    "Proceed to checkout. Use a different delivery address.",
])
def test_unspecified_alternative_is_not_replaced_with_saved_address(message):
    result, calls = run_checkout(message, "Saved address")
    assert not calls
    assert "full alternative delivery address" in result["response"]


def test_plain_checkout_uses_default():
    assert checkout_request("Proceed to checkout") == {}
