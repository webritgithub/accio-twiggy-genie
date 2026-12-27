
import asyncio
import json
import os
import re
import copy
import time
import math
from collections import deque

import httpx

# Importing config loads the project's .env file.
from commerce_api import config

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from agent.prompts import SYSTEM_PROMPT
from agent.grounded import (grounded_reply, factual_reply, compact_result,
                            grounded_dish_ids, avoidance_context, dish_matches_avoidance, negated_add_request)



# ==========================================
# CONFIGURATION
# ==========================================

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b",
)

GROQ_API_URL = (
    "https://api.groq.com/openai/v1/chat/completions"
)

MCP_URL = os.getenv(
    "MCP_URL",
    "http://127.0.0.1:8001/mcp",
)

MAX_TOOL_ROUNDS = 4
MAX_COMPLETION_TOKENS = 350

MAX_HISTORY_TURNS = 8
MAX_HISTORY_MESSAGE_LENGTH = 2000

MAX_GROQ_RETRIES = 2
GROQ_TIMEOUT = 90.0

MAX_TOOL_RESULT_CHARS = 12000

COMPACT_TOOL_RESULT_ITEMS = 15
COMPACT_TOOL_RESULT_STRING_LENGTH = 2000

RETRY_TOOL_RESULT_ITEMS = 8
RETRY_TOOL_RESULT_STRING_LENGTH = 1000

MAX_RETRY_TOOL_RESULT_CHARS = 4000

# ==========================================
# GROQ TOKEN BUDGET
# ==========================================

# Based on the 8,000 TPM limit observed in the project.
# Can be changed through .env if the model's limit differs.

GROQ_TPM_LIMIT = int(
    os.getenv("GROQ_TPM_LIMIT", "8000")
)

# Keep a safety margin instead of using the entire limit.
GROQ_SAFE_TOKEN_BUDGET = max(
    1000,
    GROQ_TPM_LIMIT - 700,
)

GROQ_TOKEN_WINDOW_SECONDS = 60

# Approximate payload bytes per token.
# This is only used to estimate the next request.
GROQ_ESTIMATED_BYTES_PER_TOKEN = 5.0

# Store successful request usage in a rolling window.
# Entries: (monotonic timestamp, actual total tokens)
GROQ_TOKEN_USAGE = deque()

# Prevent concurrent requests from bypassing the local budget.
GROQ_TOKEN_LOCK = asyncio.Lock()


# ==========================================
# VALIDATE CONFIGURATION
# ==========================================

def validate_configuration():
    if not GROQ_API_KEY:
        raise ValueError(
            "GROQ_API_KEY is missing from the .env file."
        )

    if not MCP_URL:
        raise ValueError(
            "MCP_URL is not configured."
        )


# ==========================================
# GROQ TOKEN BUDGET MANAGEMENT
# ==========================================

def remove_expired_token_usage():
    now = time.monotonic()

    while GROQ_TOKEN_USAGE:
        timestamp, _ = GROQ_TOKEN_USAGE[0]

        if (
            now - timestamp
            >= GROQ_TOKEN_WINDOW_SECONDS
        ):
            GROQ_TOKEN_USAGE.popleft()
        else:
            break


def get_recent_token_usage():
    remove_expired_token_usage()

    return sum(
        tokens
        for _, tokens in GROQ_TOKEN_USAGE
    )


def estimate_request_tokens(payload_size):
    """
    Estimate the next request's token usage.

    Actual usage from successful Groq responses is preferred
    for previous requests.
    """

    estimated_prompt_tokens = math.ceil(
        payload_size / GROQ_ESTIMATED_BYTES_PER_TOKEN
    )

    return (
        estimated_prompt_tokens
        + MAX_COMPLETION_TOKENS
    )


async def wait_for_groq_token_budget(
    estimated_tokens,
):
    """
    Keep estimated usage below the rolling TPM budget.

    Wait until older requests leave the rolling 60-second
    window when necessary.
    """

    async with GROQ_TOKEN_LOCK:

        while True:
            remove_expired_token_usage()

            recent_usage = get_recent_token_usage()

            if (
                recent_usage + estimated_tokens
                <= GROQ_SAFE_TOKEN_BUDGET
            ):
                print(
                    "\nGroq rolling token budget:"
                )
                print(
                    f"  Recent usage: {recent_usage:,}"
                )
                print(
                    f"  Estimated next request: "
                    f"{estimated_tokens:,}"
                )
                print(
                    f"  Safe budget: "
                    f"{GROQ_SAFE_TOKEN_BUDGET:,}"
                )
                return

            if not GROQ_TOKEN_USAGE:
                return

            oldest_timestamp = (
                GROQ_TOKEN_USAGE[0][0]
            )

            wait_seconds = max(
                0.5,
                GROQ_TOKEN_WINDOW_SECONDS
                - (time.monotonic() - oldest_timestamp)
                + 0.5,
            )

            print(
                "\nGroq token budget nearly exhausted."
            )
            print(
                f"  Recent usage: {recent_usage:,}"
            )
            print(
                f"  Next request estimate: "
                f"{estimated_tokens:,}"
            )
            print(
                f"  Waiting {wait_seconds:.1f} seconds "
                "for older requests to expire."
            )

            # Release the lock while sleeping.
            GROQ_TOKEN_LOCK.release()

            try:
                await asyncio.sleep(wait_seconds)
            finally:
                await GROQ_TOKEN_LOCK.acquire()


def record_groq_token_usage(tokens):
    """
    Record actual token usage returned by Groq.
    """

    if (
        not isinstance(tokens, int)
        or isinstance(tokens, bool)
        or tokens <= 0
    ):
        return

    remove_expired_token_usage()

    GROQ_TOKEN_USAGE.append((
        time.monotonic(),
        tokens,
    ))

    print(
        "\nRecorded Groq usage:",
        f"{tokens:,} tokens",
    )

    print(
        "Current rolling usage:",
        f"{get_recent_token_usage():,} tokens",
    )


# ==========================================
# MCP TOOL SCHEMAS
# ==========================================

def clean_schema(schema):
    if isinstance(schema, dict):
        return {
            key: clean_schema(value)
            for key, value in schema.items()
            if key != "title"
        }

    if isinstance(schema, list):
        return [
            clean_schema(item)
            for item in schema
        ]

    return schema


def convert_mcp_tools_to_groq(mcp_tools):
    groq_tools = []

    for tool in mcp_tools:
        groq_tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": (tool.description or "").strip().split("\n", 1)[0][:160],
                "parameters": clean_schema(
                    copy.deepcopy(tool.inputSchema)
                ),
            },
        })

    return groq_tools


def compact_groq_tools(tools):
    return copy.deepcopy(tools)


# ==========================================
# SELECT RELEVANT TOOLS
# ==========================================

def is_restaurant_discovery_request(message):
    text = message.lower()

    patterns = [
        r"\brestaurant(s)?\b",
        r"\beateries\b",
        r"\bplaces to eat\b",
        r"\bfood places\b",
        r"\bdining places\b",
        r"\bwhere can i eat\b",
        r"\bfind me places\b",
        r"\btop restaurants\b",
    ]

    return any(
        re.search(pattern, text)
        for pattern in patterns
    )


def select_relevant_tools(
    tools,
    latest_user_message,
):
    """
    Keep cart and order tools available whenever the user
    requests an action involving the cart or an order.
    """

    text = latest_user_message.lower()

    action_patterns = [
        r"\badd\b",
        r"\bremove\b",
        r"\bdelete\b",
        r"\bcart\b",
        r"\bbasket\b",
        r"\bcheckout\b",
        r"\border\b",
        r"\btrack\b",
        r"\bcancel\b",
        r"\bquantity\b",
        r"\bconfirm\b",
    ]

    has_action_intent = any(
        re.search(pattern, text)
        for pattern in action_patterns
    )

    if (
        not is_restaurant_discovery_request(
            latest_user_message
        )
        or has_action_intent
    ):
        return copy.deepcopy(tools)

    relevant_names = {
        "search_restaurants",
        "get_menu",
    }

    selected = [
        tool
        for tool in tools
        if tool["function"]["name"] in relevant_names
    ]

    if not selected:
        return copy.deepcopy(tools)

    print(
        "\nRestaurant discovery detected. "
        "Sending relevant tools to Groq:"
    )

    for tool in selected:
        print(
            "-",
            tool["function"]["name"],
        )

    return selected


# ==========================================
# MCP TOOL LOGGING
# ==========================================

def log_available_mcp_tools(mcp_tools):
    print(
        f"\nDiscovered {len(mcp_tools)} MCP tools."
    )

    print("\nAvailable MCP tools:")

    for tool in mcp_tools:
        print(f"\n- {tool.name}")
        print(f"  Description: {tool.description}")

        if tool.name == "preview_cart_change":
            print("  Input schema:")
            print(
                json.dumps(
                    tool.inputSchema,
                    indent=2,
                )
            )


# ==========================================
# CONVERSATION HISTORY SECURITY
# ==========================================

def trim_conversation_history(messages):
    """Keep recent user and assistant text; tool metadata stays server-side."""
    if not isinstance(messages, list):
        return []
    cleaned = []
    for item in messages:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        content = item.get("content")
        if isinstance(content, str) and content.strip():
            cleaned.append({"role": item["role"], "content": content.strip()[:MAX_HISTORY_MESSAGE_LENGTH]})
    return cleaned[-2 * MAX_HISTORY_TURNS:]


# ==========================================
# CART INTENT DETECTION
# ==========================================

def detect_cart_intent(
    message,
    conversation_history=None,
):
    if not isinstance(message, str):
        return None
    if negated_add_request(message):
        return None

    text = message.lower().strip()

    if not text:
        return None

    clear_patterns = [
        r"\bclear\b.*\bcart\b",
        r"\bempty\b.*\bcart\b",
        r"\bempty out\b.*\bcart\b",
        r"\bclear\b.*\bbasket\b",
        r"\bempty\b.*\bbasket\b",
        r"\bremove all\b.*\b(cart|basket|items)\b",
        r"\bdelete all\b.*\b(cart|basket|items)\b",
    ]

    if any(
        re.search(pattern, text)
        for pattern in clear_patterns
    ):
        return "clear"

    set_quantity_patterns = [
        r"\bset\b.{0,40}\b(quantity|qty)\b",
        r"\bchange\b.{0,40}\b(quantity|qty)\b",
        r"\bupdate\b.{0,40}\b(quantity|qty)\b",
        r"\bmake\b.{0,40}\b(quantity|qty)\b",
        r"\b(quantity|qty)\b.{0,40}\bto\s+\d+\b",
    ]

    if any(
        re.search(pattern, text)
        for pattern in set_quantity_patterns
    ):
        return "set_quantity"

    remove_patterns = [
        r"\bremove\b",
        r"\bdelete\b",
        r"\btake out\b",
        r"\bget rid of\b",
        r"\bdecrease\b",
        r"\breduce\b",
        r"\blower\b",
        r"\bsubtract\b",
        r"\bone less\b",
    ]

    wants_removal = any(
        re.search(pattern, text)
        for pattern in remove_patterns
    )

    add_patterns = [
        r"\badd\b",
        r"\bput\b.{0,40}\b(cart|basket)\b",
        r"\binclude\b.{0,40}\b(cart|basket)\b",
        r"\bone more\b",
        r"\banother one\b",
    ]

    wants_addition = any(
        re.search(pattern, text)
        for pattern in add_patterns
    )

    if wants_addition and wants_removal:
        return "mixed"

    if wants_removal:
        return "remove"

    if wants_addition:
        return "add"

    contextual_set_patterns = [
        r"\bmake it\s+\d+\b",
        r"\bmake that\s+\d+\b",
        r"\bchange it to\s+\d+\b",
        r"\bset it to\s+\d+\b",
        r"\bset that to\s+\d+\b",
        r"\bi want\s+\d+\s+(instead|servings?)\b",
    ]

    is_contextual_set = any(
        re.search(pattern, text)
        for pattern in contextual_set_patterns
    )

    if is_contextual_set:
        history = trim_conversation_history(
            conversation_history
        )

        cart_context_patterns = [
            r"\bcart\b",
            r"\bbasket\b",
            r"\badd\b",
            r"\badded\b",
            r"\bdish\b",
            r"\bserving\b",
            r"\bquantity\b",
            r"\bqty\b",
        ]

        has_cart_context = any(
            any(
                re.search(
                    pattern,
                    item["content"].lower(),
                )
                for pattern in cart_context_patterns
            )
            for item in history
        )

        if has_cart_context:
            return "set_quantity"

    return None


# ==========================================
# CART TOOL SAFETY
# ==========================================

def validate_cart_tool_intent(
    tool_name,
    latest_user_message,
    conversation_history=None,
):
    cart_tools = {
        "add_to_cart",
        "preview_cart_change",
    }

    if tool_name not in cart_tools:
        return

    intent = detect_cart_intent(
        latest_user_message,
        conversation_history,
    )

    print(
        f"\nDetected cart intent: {intent}"
    )

    if intent is None:
        raise ValueError(
            "The latest user message does not clearly request "
            "a cart modification. Do not execute cart tools."
        )

    if intent == "mixed":
        raise ValueError(
            "The latest user message contains conflicting "
            "cart actions. Ask the user to clarify."
        )

    if (
        intent == "add"
        and tool_name == "preview_cart_change"
    ):
        raise ValueError(
            "The user requested an addition. "
            "Use add_to_cart instead."
        )

    if intent in {"remove", "set_quantity", "clear"}:
        if tool_name == "add_to_cart":
            raise ValueError(
                "The user requested a cart modification, "
                "not an addition. Use preview_cart_change."
            )


# ==========================================
# PREPARE TRUSTED CONVERSATION
# ==========================================

def prepare_conversation(
    message,
    conversation_history=None,
    include_history=True,
):
    messages = [{
        "role": "system",
        "content": SYSTEM_PROMPT,
    }]

    if include_history:
        messages.extend(
            trim_conversation_history(
                conversation_history
            )
        )

    messages.append({
        "role": "user",
        "content": message.strip(),
    })

    return messages


# ==========================================
# MCP RESULT SERIALIZATION
# ==========================================

def serialize_tool_result(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
    )


# ==========================================
# MCP RESULT COMPACTION
# ==========================================

def compact_result_value(
    value,
    max_items=COMPACT_TOOL_RESULT_ITEMS,
    max_string_length=COMPACT_TOOL_RESULT_STRING_LENGTH,
):
    if isinstance(value, dict):
        return {
            key: compact_result_value(
                item,
                max_items=max_items,
                max_string_length=max_string_length,
            )
            for key, item in value.items()
        }

    if isinstance(value, list):
        compacted = [
            compact_result_value(
                item,
                max_items=max_items,
                max_string_length=max_string_length,
            )
            for item in value[:max_items]
        ]

        if len(value) > max_items:
            compacted.append({
                "notice": (
                    f"{len(value) - max_items} additional "
                    "items omitted because the result was oversized."
                )
            })

        return compacted

    if isinstance(value, str):
        if len(value) > max_string_length:
            return (
                value[:max_string_length]
                + "... [text shortened because the result was oversized]"
            )

        return value

    return value


def compact_tool_result_content(content):
    complete_serialized = serialize_tool_result(
        content
    )

    if len(complete_serialized) <= MAX_TOOL_RESULT_CHARS:
        return complete_serialized

    print(
        "\nMCP result exceeds the normal size limit. "
        "Applying progressive compaction."
    )

    first_compaction = compact_result_value(
        content,
        max_items=COMPACT_TOOL_RESULT_ITEMS,
        max_string_length=COMPACT_TOOL_RESULT_STRING_LENGTH,
    )

    first_serialized = serialize_tool_result(
        first_compaction
    )

    if len(first_serialized) <= MAX_TOOL_RESULT_CHARS:
        return first_serialized

    second_compaction = compact_result_value(
        content,
        max_items=RETRY_TOOL_RESULT_ITEMS,
        max_string_length=RETRY_TOOL_RESULT_STRING_LENGTH,
    )

    second_serialized = serialize_tool_result(
        second_compaction
    )

    if len(second_serialized) <= MAX_TOOL_RESULT_CHARS:
        return second_serialized

    print(
        "MCP result remains oversized. "
        "Sending a bounded result preview."
    )

    return serialize_tool_result({
        "notice": (
            "The complete MCP result was too large. "
            "This is a shortened preview. "
            "Do not assume omitted information is absent."
        ),
        "preview": second_serialized[
            :MAX_RETRY_TOOL_RESULT_CHARS
        ],
    })


# ==========================================
# MCP RESULT HANDLER
# ==========================================

def extract_mcp_result(result):
    extracted_content = []

    for content in result.content:
        if content.type == "text":
            try:
                extracted_content.append(
                    json.loads(content.text)
                )
            except json.JSONDecodeError:
                extracted_content.append(
                    content.text
                )
        else:
            extracted_content.append({
                "type": content.type,
            })

    return {
        "is_error": result.isError,
        "content": extracted_content,
    }


# ==========================================
# MENU RESULT CACHE
# ==========================================

def can_reuse_menu_result(previous_arguments, new_arguments):
    # Different filters can change the returned dishes.
    return (isinstance(previous_arguments, dict) and isinstance(new_arguments, dict)
            and previous_arguments == new_arguments)


# ==========================================
# GROQ RATE LIMIT HANDLING
# ==========================================

def get_retry_delay(response):
    retry_after = response.headers.get(
        "Retry-After"
    )

    if retry_after:
        try:
            return max(
                0.1,
                float(retry_after),
            )
        except ValueError:
            pass

    reset_header = response.headers.get(
        "x-ratelimit-reset-tokens"
    )

    if reset_header:
        match = re.search(
            r"([0-9.]+)\s*(ms|milliseconds?|s|seconds?)",
            reset_header,
            re.IGNORECASE,
        )

        if match:
            amount = float(match.group(1))
            unit = match.group(2).lower()

            if unit.startswith("m"):
                return max(
                    0.1,
                    amount / 1000,
                )

            return max(
                0.1,
                amount,
            )

    try:
        error_data = response.json()

        error_message = error_data.get(
            "error", {}
        ).get("message", "")

        match = re.search(
            r"try again in\s+([0-9.]+)\s*(ms|milliseconds?|s|seconds?)",
            error_message,
            re.IGNORECASE,
        )

        if match:
            amount = float(match.group(1))
            unit = match.group(2).lower()

            if unit.startswith("m"):
                return max(
                    0.1,
                    amount / 1000,
                )

            return max(
                0.1,
                amount,
            )

    except (
        ValueError,
        AttributeError,
        TypeError,
    ):
        pass

    return 60


# ==========================================
# COMPACT MESSAGES AFTER OVERSIZED REQUEST
# ==========================================

def compact_messages_after_413(messages):
    system_message = None
    latest_user_index = None

    for index, item in enumerate(messages):
        if not isinstance(item, dict):
            continue

        if item.get("role") == "system":
            system_message = item

        if item.get("role") == "user":
            latest_user_index = index

    compacted = []

    if system_message:
        compacted.append(
            copy.deepcopy(system_message)
        )

    if latest_user_index is None:
        return compacted

    for item in messages[latest_user_index:]:
        if not isinstance(item, dict):
            continue

        copied_item = copy.deepcopy(item)

        if copied_item.get("role") == "tool":
            content = copied_item.get(
                "content",
                "",
            )

            if isinstance(content, str):
                copied_item["content"] = content[
                    :MAX_RETRY_TOOL_RESULT_CHARS
                ]

        compacted.append(copied_item)

    return compacted


# ==========================================
# GROQ API REQUEST
# ==========================================

async def request_groq(
    messages,
    tools,
    tool_choice="auto",
):
    """
    Send a Groq request with rolling TPM protection.

    Normal tool selection remains autonomous.
    """

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    current_messages = copy.deepcopy(messages)
    current_tools = copy.deepcopy(tools)

    async with httpx.AsyncClient(
        timeout=GROQ_TIMEOUT
    ) as client:

        rate_limit_attempt = 0
        payload_compacted = False

        while True:
            payload = {
                "model": GROQ_MODEL,
                "messages": current_messages,
                "temperature": 0,
                "max_completion_tokens": MAX_COMPLETION_TOKENS,
            }
            if tool_choice != "none" and current_tools:
                payload.update(tools=current_tools, tool_choice=tool_choice)

            serialized_payload = json.dumps(
                payload,
                ensure_ascii=False,
            )

            payload_size = len(
                serialized_payload.encode("utf-8")
            )

            estimated_tokens = estimate_request_tokens(
                payload_size
            )

            print(
                f"\nGroq request payload size: "
                f"{payload_size:,} bytes"
            )

            # Proactively compact a request that is too large
            # for the available token budget.
            if (
                estimated_tokens > GROQ_SAFE_TOKEN_BUDGET
                and not payload_compacted
            ):
                print(
                    "\nRequest estimate exceeds the safe budget. "
                    "Compacting conversation."
                )

                current_messages = compact_messages_after_413(
                    current_messages
                )

                payload_compacted = True
                continue

            await wait_for_groq_token_budget(
                estimated_tokens
            )

            response = await client.post(
                GROQ_API_URL,
                headers=headers,
                json=payload,
            )

            if response.status_code == 413:
                if payload_compacted:
                    print(
                        "\nGroq rejected the compacted request."
                    )
                    print(
                        "Groq response:",
                        response.text[:2000],
                    )
                    response.raise_for_status()

                print(
                    "\nGroq returned HTTP 413. "
                    "Compacting the current conversation."
                )

                current_messages = compact_messages_after_413(
                    current_messages
                )

                payload_compacted = True
                continue

            if response.status_code == 429:
                if rate_limit_attempt >= MAX_GROQ_RETRIES:
                    print(
                        "\nGroq rate limit persists after retries."
                    )
                    print(
                        "Groq response:",
                        response.text[:2000],
                    )
                    response.raise_for_status()

                server_wait = get_retry_delay(
                    response
                )

                # A full rolling window is safer for TPM errors
                # than blindly retrying after a short delay.
                wait_seconds = max(
                    server_wait,
                    GROQ_TOKEN_WINDOW_SECONDS,
                )

                print(
                    "\nGroq rate limit reached."
                )
                print(
                    f"Waiting {wait_seconds:.1f} seconds "
                    "before retrying."
                )

                await asyncio.sleep(
                    wait_seconds + 1
                )

                rate_limit_attempt += 1
                continue

            response.raise_for_status()

            result = response.json()

            usage = result.get(
                "usage",
                {},
            )

            if usage:
                prompt_tokens = usage.get(
                    "prompt_tokens",
                    0,
                )

                completion_tokens = usage.get(
                    "completion_tokens",
                    0,
                )

                total_tokens = usage.get(
                    "total_tokens",
                    prompt_tokens + completion_tokens,
                )

                print(
                    "\nGroq token usage:"
                )
                print(
                    "  Prompt tokens:",
                    prompt_tokens,
                )
                print(
                    "  Completion tokens:",
                    completion_tokens,
                )
                print(
                    "  Total tokens:",
                    total_tokens,
                )

                record_groq_token_usage(
                    total_tokens
                )

            else:
                # Keep local tracking conservative if usage
                # information is missing from the response.
                record_groq_token_usage(
                    estimated_tokens
                )

            return result


# ==========================================
# TOOL ARGUMENT VALIDATION
# ==========================================

def validate_tool_arguments(
    tool_name,
    arguments,
):
    if not isinstance(arguments, dict):
        raise ValueError(
            "Tool arguments must be a JSON object."
        )

    if tool_name == "preview_cart_change":
        operation = arguments.get(
            "operation"
        )

        if operation not in {
            "remove",
            "set_quantity",
            "clear",
            "replace",
        }:
            raise ValueError(
                "Invalid cart change operation."
            )

        dish_id = arguments.get("dish_id")
        quantity = arguments.get("quantity")

        if operation in {
            "remove",
            "set_quantity",
        }:
            if (
                not isinstance(dish_id, str)
                or not dish_id.strip()
            ):
                raise ValueError(
                    "A valid dish ID is required."
                )

        if operation == "replace" and (
            not isinstance(dish_id, str) or not dish_id.strip()
            or not isinstance(arguments.get("replacement_dish_id"), str)
            or not arguments["replacement_dish_id"].strip()
        ):
            raise ValueError("Replacement requires both dish IDs.")

        if operation == "set_quantity":
            if (
                not isinstance(quantity, int)
                or isinstance(quantity, bool)
                or quantity <= 0
            ):
                raise ValueError(
                    "set_quantity requires a positive integer quantity."
                )

        if operation == "remove" and quantity is not None:
            if (
                not isinstance(quantity, int)
                or isinstance(quantity, bool)
                or quantity <= 0
            ):
                raise ValueError(
                    "Removal quantity must be a positive integer."
                )

        if operation == "clear":
            if (
                dish_id is not None
                or quantity is not None
            ):
                raise ValueError(
                    "The clear operation must not include "
                    "dish_id or quantity."
                )

    if tool_name == "add_to_cart":
        dish_id = arguments.get("dish_id")
        quantity = arguments.get(
            "quantity",
            1,
        )

        if (
            not isinstance(dish_id, str)
            or not dish_id.strip()
        ):
            raise ValueError(
                "A valid dish ID is required."
            )

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            raise ValueError(
                "Add quantity must be a positive integer."
            )


# ==========================================
# CART RESPONSE FORMATTER
# ==========================================

def build_cart_response(
    tool_name,
    arguments,
):
    if tool_name == "add_to_cart":
        return (
            "Your dish has been added to the cart. 🎉\n\n"
            "You can view your cart, add more items, "
            "or proceed to checkout whenever you're ready."
        )

    operation = arguments.get(
        "operation"
    )

    if operation == "clear":
        return (
            "I've prepared your request to clear the cart. "
            "Please review the preview below and confirm or cancel."
        )

    if operation == "remove":
        return (
            "I've prepared your cart removal. "
            "Please review the preview below and confirm or cancel."
        )

    if operation == "set_quantity":
        return (
            "I've prepared your quantity change. "
            "Please review the preview below and confirm or cancel."
        )

    return (
        "I've prepared your cart change. "
        "Please review the preview below and confirm or cancel."
    )


# ==========================================
# MAIN GENIE AGENT
# ==========================================

async def vegetarian_discovery(session, message, messages):
    """Answer straightforward vegetarian restaurant searches from MCP data."""
    match = re.fullmatch(
        r"\s*(?:find|show me|recommend)\s+(?:the\s+)?(?:top\s+(\d+)\s+)?"
        r"(?:vegetarian|veg)\s+restaurants\s+in\s+([a-zA-Z ]+?)"
        r"(?:[.!?]|\.\s*show me the top \d+ options with their ratings and prices[.!?]?)?\s*",
        message, re.IGNORECASE,
    )
    if not match:
        return None
    count = int(match.group(1) or 3)
    if not 1 <= count <= 10:
        return None
    city = match.group(2).strip()
    logs = []

    async def call(name, arguments):
        result = extract_mcp_result(await session.call_tool(name, arguments=arguments))
        logs.append({"tool": name, "arguments": arguments, "result": result})
        if result.get("is_error"):
            raise RuntimeError("Restaurant search is temporarily unavailable. Please try again.")
        content = result.get("content", [])
        return content[0] if content and isinstance(content[0], dict) else {}

    search = await call("search_restaurants", {"city": city})
    rows = sorted(search.get("restaurants", []), key=lambda r: r.get("rating", 0), reverse=True)
    options = []
    for row in rows:
        menu = await call("get_menu", {"restaurant_id": row["id"], "veg_type": "veg"})
        dishes = menu.get("dishes", [])
        prices = [d["price"] for d in dishes if d.get("veg_type") == "veg"
                  and isinstance(d.get("price"), (int, float))]
        if not prices:
            continue
        low, high = min(prices), max(prices)
        price = f"₹{low:g}" if low == high else f"₹{low:g}–₹{high:g}"
        options.append(f"{len(options)+1}. **{row.get('name', 'Restaurant')}** — "
                       f"⭐ {row.get('rating', 'N/A')} · Veg dishes {price}")
        if len(options) >= count:
            break
    response = ("Vegetarian options in " + city + " (ranked by rating):\n\n"
                + "\n".join(options) if options else
                "I couldn't find restaurants with vegetarian dishes in " + city + ".")
    return {"response": response, "conversation_history": messages, "tool_calls": logs}


async def chat_with_genie(
    message: str,
    access_token: str,
    conversation_history: list | None = None,
):
    validate_configuration()

    if (
        not isinstance(message, str)
        or not message.strip()
    ):
        raise ValueError(
            "Message cannot be empty."
        )

    if (
        not isinstance(access_token, str)
        or not access_token.strip()
    ):
        raise ValueError(
            "An authenticated access token is required."
        )

    latest_user_message = message.strip()

    safe_history = trim_conversation_history(
        conversation_history
    )

    latest_cart_intent = detect_cart_intent(
        latest_user_message,
        safe_history,
    )

    print(
        f"\nLatest user message: {latest_user_message}"
    )

    print(
        f"Latest detected cart intent: {latest_cart_intent}"
    )

    if latest_cart_intent == "mixed":
        return {
            "response": (
                "I noticed conflicting cart actions. "
                "Would you like to add an item or modify "
                "an existing cart item?"
            ),
            "conversation_history": prepare_conversation(
                latest_user_message,
                include_history=False,
            ),
            "tool_calls": [],
        }

    messages = prepare_conversation(
        latest_user_message,
        safe_history,
        include_history=True,
    )

    avoided, unknown_allergy = avoidance_context(conversation_history or [], latest_user_message)
    if unknown_allergy and re.search(r"\b(add|order|menu|restaurant|restaurants|dish|dishes|cart)\b", latest_user_message, re.I):
        return {"response": "Which allergen should I avoid? I need it to check the menu.",
                "conversation_history": messages, "tool_calls": []}

    tool_call_logs = []

    menu_result_cache = {}
    search_result_cache = {}

    mcp_headers = {
        "Authorization": f"Bearer {access_token}",
    }

    async with streamablehttp_client(
        MCP_URL,
        headers=mcp_headers,
    ) as streams:

        read_stream, write_stream, _ = streams

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            tools_result = await session.list_tools()

            all_groq_tools = convert_mcp_tools_to_groq(
                tools_result.tools
            )

            available_tool_names = {
                tool.name
                for tool in tools_result.tools
            }

            log_available_mcp_tools(
                tools_result.tools
            )

            if not all_groq_tools:
                raise RuntimeError(
                    "No MCP tools were discovered."
                )

            groq_tools = select_relevant_tools(
                all_groq_tools,
                latest_user_message,
            )

            grounded = await grounded_reply(
                session, latest_user_message, conversation_history or [], messages, extract_mcp_result
            )
            if grounded is not None:
                return grounded

            # ======================================
            # TOOL-CALLING ROUNDS
            # ======================================

            for round_number in range(
                MAX_TOOL_ROUNDS
            ):

                print(
                    f"\nGenie reasoning round: "
                    f"{round_number + 1}"
                )

                try:
                    groq_response = await request_groq(messages, groq_tools, tool_choice="auto")
                except (httpx.HTTPStatusError, httpx.RequestError) as exc:
                    grounded_text = factual_reply(latest_user_message, tool_call_logs, conversation_history or [])
                    return {
                        "response": grounded_text or "Genie could not complete that request. Please try again.",
                        "conversation_history": messages,
                        "tool_calls": tool_call_logs,
                    }

                assistant_message = (
                    groq_response["choices"][0]["message"]
                )

                messages.append(
                    assistant_message
                )

                tool_calls = assistant_message.get(
                    "tool_calls",
                    [],
                )

                if not tool_calls:
                    grounded_text = factual_reply(latest_user_message, tool_call_logs, conversation_history or [])
                    factual_question = re.search(
                        r"\b(restaurant|restaurants|menu|menus|dish|dishes|recommend|suggest)\b",
                        latest_user_message, re.I)
                    action_question = re.search(
                        r"\b(cart|basket|order|checkout|add|remove|quantity|track|cancel)\b",
                        latest_user_message, re.I)
                    if grounded_text is None and factual_question and not action_question:
                        grounded_text = "Please specify a city or restaurant so I can look up the actual menu."
                    return {
                        "response": grounded_text if grounded_text is not None else
                            (assistant_message.get("content") or "Could you clarify what you would like?"),
                        "conversation_history": messages,
                        "tool_calls": tool_call_logs,
                    }

                # ==================================
                # EXECUTE REQUESTED TOOLS
                # ==================================

                for tool_call in tool_calls:

                    function_data = tool_call.get(
                        "function",
                        {},
                    )

                    tool_name = function_data.get(
                        "name"
                    )

                    raw_arguments = function_data.get(
                        "arguments",
                        "{}",
                    )

                    tool_call_id = tool_call.get(
                        "id"
                    )

                    arguments = {}
                    reused_read = False

                    try:
                        if (
                            not isinstance(tool_call_id, str)
                            or not tool_call_id
                        ):
                            raise ValueError(
                                "Invalid tool call ID."
                            )

                        if (
                            tool_name
                            not in available_tool_names
                        ):
                            raise ValueError(
                                f"Unknown MCP tool: {tool_name}"
                            )

                        if not any(
                            item["function"]["name"]
                            == tool_name
                            for item in groq_tools
                        ):
                            raise ValueError(
                                "This tool is not available "
                                "for the current request."
                            )

                        if isinstance(raw_arguments, str):
                            arguments = json.loads(
                                raw_arguments
                            )

                        elif isinstance(raw_arguments, dict):
                            arguments = raw_arguments

                        else:
                            raise ValueError(
                                "Invalid tool arguments."
                            )

                        if tool_name == "add_to_cart" and arguments.get("dish_id") not in grounded_dish_ids(
                            conversation_history or [], tool_call_logs, avoided
                        ):
                            raise ValueError("Choose a dish returned by a menu lookup first.")

                        if tool_name == "get_menu" and avoided:
                            arguments["allergens_to_avoid"] = list(dict.fromkeys(
                                (arguments.get("allergens_to_avoid") or []) + avoided))

                        validate_cart_tool_intent(
                            tool_name,
                            latest_user_message,
                            safe_history,
                        )

                        validate_tool_arguments(
                            tool_name,
                            arguments,
                        )

                        print(
                            f"\nExecuting MCP tool: {tool_name}"
                        )

                        print(
                            "Tool arguments:",
                            json.dumps(
                                arguments,
                                ensure_ascii=False,
                            ),
                        )

                        # ------------------------------
                        # MENU RESULT CACHE
                        # ------------------------------

                        if tool_name == "get_menu":
                            restaurant_id = arguments.get(
                                "restaurant_id"
                            )

                            cached = menu_result_cache.get(
                                restaurant_id
                            )

                            if (
                                cached
                                and can_reuse_menu_result(
                                    cached["arguments"],
                                    arguments,
                                )
                            ):
                                print(
                                    "\nReusing existing menu result "
                                    f"for {restaurant_id}."
                                )

                                reused_read = True
                                extracted_result = cached["result"]

                            else:
                                tool_result = await session.call_tool(
                                    tool_name,
                                    arguments=arguments,
                                )

                                extracted_result = extract_mcp_result(
                                    tool_result
                                )

                                if (
                                    restaurant_id
                                    and not extracted_result.get(
                                        "is_error"
                                    )
                                ):
                                    menu_result_cache[
                                        restaurant_id
                                    ] = {
                                        "arguments": copy.deepcopy(
                                            arguments
                                        ),
                                        "result": extracted_result,
                                    }

                        elif tool_name == "search_restaurants":
                            cache_key = json.dumps(arguments, sort_keys=True)
                            if cache_key in search_result_cache:
                                reused_read = True
                                extracted_result = search_result_cache[cache_key]
                            else:
                                tool_result = await session.call_tool(tool_name, arguments=arguments)
                                extracted_result = extract_mcp_result(tool_result)
                                if not extracted_result.get("is_error"):
                                    search_result_cache[cache_key] = extracted_result
                        else:
                            tool_result = await session.call_tool(tool_name, arguments=arguments)
                            extracted_result = extract_mcp_result(tool_result)

                    except Exception as exc:
                        print(
                            f"Tool execution error: {exc}"
                        )

                        extracted_result = {
                            "is_error": True,
                            "content": [{
                                "error": str(exc),
                            }],
                        }

                    if tool_name == "get_menu" and avoided:
                        extracted_result = copy.deepcopy(extracted_result)
                        for item in extracted_result.get("content") or []:
                            if isinstance(item, dict) and "dishes" in item:
                                item["dishes"] = [d for d in item["dishes"] if dish_matches_avoidance(d, avoided)]

                    tool_call_logs.append({
                        "tool": tool_name,
                        "arguments": arguments,
                        "result": extracted_result,
                    })

                    if reused_read:
                        grounded_text = factual_reply(latest_user_message, tool_call_logs, conversation_history or [])
                        if grounded_text is not None:
                            return {"response": grounded_text, "conversation_history": messages,
                                    "tool_calls": tool_call_logs}

                    # ==================================
                    # CART OPERATIONS
                    # ==================================

                    if tool_name in {
                        "add_to_cart",
                        "preview_cart_change",
                    }:

                        if extracted_result.get(
                            "is_error"
                        ):
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tool_call_id,
                                "content": compact_tool_result_content(
                                    extracted_result
                                ),
                            })

                            continue

                        if tool_name == "add_to_cart":
                            print(
                                "\nAddition succeeded. "
                                "Verifying the updated cart."
                            )

                            try:
                                cart_result = await session.call_tool(
                                    "view_cart",
                                    arguments={},
                                )

                                extracted_cart = extract_mcp_result(
                                    cart_result
                                )

                                tool_call_logs.append({
                                    "tool": "view_cart",
                                    "arguments": {},
                                    "result": extracted_cart,
                                })

                                if extracted_cart.get(
                                    "is_error"
                                ):
                                    print(
                                        "Cart verification returned an error."
                                    )

                            except Exception as exc:
                                print(
                                    "Cart verification failed:",
                                    exc,
                                )

                        print(
                            "\nCart operation successful. "
                            "Skipping additional Groq request."
                        )

                        return {
                            "response": build_cart_response(
                                tool_name,
                                arguments,
                            ),
                            "conversation_history": messages,
                            "tool_calls": tool_call_logs,
                        }

                    # ==================================
                    # SEND RESULT BACK TO GROQ
                    # ==================================

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "content": compact_tool_result_content(
                            compact_result(tool_name, extracted_result)
                        ),
                    })

            # ======================================
            # FINAL RESPONSE
            # ======================================

            print(
                "\nTool rounds completed. "
                "Requesting a final response without further tools."
            )

            grounded_text = factual_reply(latest_user_message, tool_call_logs, conversation_history or [])
            if grounded_text is not None:
                return {"response": grounded_text, "conversation_history": messages,
                        "tool_calls": tool_call_logs}
            try:
                final_response = await request_groq(messages, groq_tools, tool_choice="none")
            except (httpx.HTTPStatusError, httpx.RequestError):
                return {"response": "Genie could not finish this request. Please try again.",
                        "conversation_history": messages, "tool_calls": tool_call_logs}

            final_message = (
                final_response["choices"][0]["message"]
            )

            return {
                "response": (
                    final_message.get("content", "")
                    or "I retrieved the available information, "
                       "but couldn't prepare a final response."
                ),
                "conversation_history": messages + [
                    final_message
                ],
                "tool_calls": tool_call_logs,
            }


# ==========================================
# SIMPLE DIRECT TEST
# ==========================================

async def main():
    print("Twiggy Genie agent module loaded.")
    print("Groq model:", GROQ_MODEL)
    print("MCP endpoint:", MCP_URL)
    print("Tool selection: Groq autonomous (auto)")
    print("Restaurant discovery: relevant tools only")
    print("Maximum tool rounds:", MAX_TOOL_ROUNDS)
    print("Maximum completion tokens:", MAX_COMPLETION_TOKENS)
    print("Maximum Groq retries:", MAX_GROQ_RETRIES)
    print("Groq TPM limit:", GROQ_TPM_LIMIT)
    print("Groq safe token budget:", GROQ_SAFE_TOKEN_BUDGET)


if __name__ == "__main__":
    asyncio.run(main())
