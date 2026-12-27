
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import uuid4
from copy import deepcopy
from typing import Optional

from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from commerce_api.config import APP_NAME, APP_VERSION
from commerce_api.data_loader import load_datasets
from commerce_api import database

from commerce_api.auth_service import (
    register_user,
    login_user,
    get_user_from_token,
    revoke_token,
)

from commerce_api.restaurant_service import search_restaurants, delivery_estimate
from commerce_api.menu_service import search_dishes

from commerce_api.cart_service import (
    CartError,
    create_cart,
    add_to_cart,
    view_cart,
    remove_from_cart,
    clear_cart,
)

from commerce_api.order_service import (
    OrderError,
    preview_order,
    place_order,
    track_order,
    cancel_order,
)

from commerce_api.safety import (
    SafetyError,
    validate_cart_safety,
    check_dish_safety,
    get_dietary_violations,
)

from commerce_api.schemas import (
    RestaurantSearchRequest,
    MenuSearchRequest,
    AddToCartRequest,
    CartUserRequest,
    RemoveFromCartRequest,
    PreviewOrderRequest,
    PlaceOrderRequest,
    OrderLookupRequest,
    UserProfile,
    RegisterRequest,
    LoginRequest,
    TokenResponse,
)

from fastapi.middleware.cors import CORSMiddleware


# ==========================================
# LOGGING CONFIGURATION
# ==========================================

logger = logging.getLogger(__name__)


# ==========================================
# REQUEST SCHEMAS
# ==========================================

class PreviewConfirmationRequest(BaseModel):
    """Request to explicitly confirm an order preview."""

    preview_id: str = Field(min_length=1)
    acknowledge_high_value: bool = False


class CartChangePreviewRequest(BaseModel):
    """
    Request to preview a cart modification.

    Supported operations:
    - remove: remove a dish or a specified quantity.
    - set_quantity: set the dish quantity to a new value.
    - clear: remove all items from the cart.
    """

    operation: str = Field(min_length=1)
    dish_id: Optional[str] = None
    quantity: Optional[int] = Field(default=None, gt=0, strict=True)
    replacement_dish_id: Optional[str] = None


class CartChangeConfirmationRequest(BaseModel):
    """Request to confirm a proposed cart modification."""

    preview_id: str = Field(min_length=1)


class ConversationCreateRequest(BaseModel):
    """Request to create a new chat conversation."""

    title: Optional[str] = Field(default="New chat", max_length=100)


class GenieChatRequest(BaseModel):
    """Request to send a message to Twiggy Genie."""

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: Optional[str] = None

    # Retained for backward compatibility.
    # Server-side conversation history is now authoritative.
    conversation_history: list[dict] = Field(default_factory=list)


# ==========================================
# APPLICATION SETUP
# ==========================================

app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    description="Commerce API for Accio Twiggy Genie",
)


# ==========================================
# CORS CONFIGURATION
# ==========================================

frontend_origin = os.getenv(
    "FRONTEND_ORIGIN",
    "",
).strip().rstrip("/")

allowed_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

if frontend_origin:
    if not frontend_origin.startswith(("https://", "http://")):
        raise ValueError(
            "FRONTEND_ORIGIN must be a valid HTTP or HTTPS origin."
        )

    if frontend_origin not in allowed_origins:
        allowed_origins.append(frontend_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.on_event("startup")
def initialize_postgres():
    database.initialize_database()


@app.on_event("shutdown")
def close_postgres():
    database.close_pool()


datasets = load_datasets()

restaurants = datasets["restaurants"]
dishes = datasets["dishes"]


# ==========================================
# AUTHENTICATION
# ==========================================

security = HTTPBearer(auto_error=False)


def require_authenticated_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Validate the bearer token and return the authenticated user ID.
    """

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide a bearer token.",
        )

    user_id = get_user_from_token(credentials.credentials)

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token.",
        )

    return user_id


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def get_current_time():
    """Get current Indian Standard Time."""

    return datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).time()


def get_user_cart(user_id: str):
    """Retrieve the authenticated user's cart from SQLite."""

    cart = database.get_cart(user_id)

    if cart is None:
        raise HTTPException(
            status_code=404,
            detail="Cart not found. Create a cart first.",
        )

    return cart


def copy_cart(cart: dict) -> dict:
    """
    Create an independent copy of a cart.

    Cart previews must never modify the live cart.
    """

    return deepcopy(cart)


def get_cart_display(cart: dict) -> dict:
    """Calculate the display representation of a cart."""

    return view_cart(
        copy_cart(cart),
        dishes,
    )


def get_owned_conversation(
    conversation_id: str,
    user_id: str,
):
    """
    Retrieve a conversation only if it belongs to the
    currently authenticated user.
    """

    conversation = database.get_conversation(
        conversation_id=conversation_id,
        user_id=user_id,
    )

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    return conversation


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/health")
def health_check():

    return {
        "status": "healthy",
        "app_name": APP_NAME,
        "version": APP_VERSION,
        "restaurants_loaded": len(restaurants),
        "dishes_loaded": len(dishes),
        "database_connected": database.check_database_connection(),
    }


# ==========================================
# AUTHENTICATION ENDPOINTS
# ==========================================

@app.post("/auth/register")
def register(request: RegisterRequest):

    try:
        return register_user(
            user_id=request.user_id,
            password=request.password,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


@app.post("/auth/login", response_model=TokenResponse)
def login(request: LoginRequest):

    try:
        return login_user(
            user_id=request.user_id,
            password=request.password,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=401,
            detail=str(exc),
        )


@app.get("/auth/me")
def authenticated_user(
    user_id: str = Depends(require_authenticated_user),
):

    return {
        "authenticated": True,
        "user_id": user_id,
    }


@app.post("/auth/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """Revoke the currently authenticated user's access token."""

    revoke_token(credentials.credentials)

    return {
        "message": "Logged out successfully.",
        "user_id": authenticated_user_id,
    }


# ==========================================
# CONVERSATION ENDPOINTS
# ==========================================

@app.post("/conversations")
def create_new_conversation(
    request: ConversationCreateRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """
    Create a new conversation for the authenticated user.

    Each conversation has its own independent message history.
    """

    try:
        conversation = database.create_conversation(
            user_id=authenticated_user_id,
            title=(request.title or "New chat").strip() or "New chat",
        )

        return {
            "message": "Conversation created successfully.",
            "conversation": conversation,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


@app.get("/conversations")
def list_conversations(
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """Return all conversations belonging to the authenticated user."""

    conversations = database.get_user_conversations(
        authenticated_user_id
    )

    return {
        "count": len(conversations),
        "conversations": conversations,
    }


@app.get("/conversations/{conversation_id}/messages")
def load_conversation_messages(
    conversation_id: str,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """
    Load messages for a selected conversation.

    A user cannot load another user's conversation.
    """

    get_owned_conversation(
        conversation_id,
        authenticated_user_id,
    )

    messages = database.get_conversation_messages(
        conversation_id=conversation_id,
        user_id=authenticated_user_id,
    )

    return {
        "conversation_id": conversation_id,
        "count": len(messages),
        "messages": messages,
    }


@app.delete("/conversations/{conversation_id}")
def delete_user_conversation(
    conversation_id: str,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """
    Delete a conversation and its messages.

    The database foreign-key cascade removes the messages.
    """

    deleted = database.delete_conversation(
        conversation_id=conversation_id,
        user_id=authenticated_user_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    return {
        "message": "Conversation deleted successfully.",
        "conversation_id": conversation_id,
    }


# ==========================================
# RESTAURANT ENDPOINTS
# ==========================================

@app.post("/restaurants/search")
def restaurant_search(request: RestaurantSearchRequest):

    try:
        results = search_restaurants(
            restaurants=restaurants,
            city=request.city,
            cuisine=request.cuisine,
            name=request.name,
            min_rating=request.min_rating,
            price_band=request.price_band,
            open_now_only=request.open_now_only,
            current_time=(
                get_current_time()
                if request.open_now_only
                else None
            ),
        )

        enriched = []
        for restaurant in results:
            matching = [
                d for d in dishes
                if d["restaurant_id"] == restaurant["id"]
                and not get_dietary_violations(
                    d,
                    {"diet": request.diet},
                )
            ]

            if request.diet and not matching:
                continue

            entry = {
                **restaurant,
                **delivery_estimate(
                    restaurant,
                    matching,
                    request.customer_latitude,
                    request.customer_longitude,
                ),
            }

            if request.include_menu_summary:
                from commerce_api.menu_service import is_dish_safe_for_allergens

                terms = [
                    t.strip().casefold()
                    for t in request.dish_terms
                    if t.strip()
                ]

                listed = [
                    d for d in matching
                    if isinstance(d.get("price"), (int, float))
                    and (
                        request.max_price is None
                        or d["price"] <= request.max_price
                    )
                    and all(
                        t in str(d.get("name", "")).casefold()
                        for t in terms
                    )
                    and (
                        request.min_spice_level is None
                        or (
                            isinstance(d.get("spice_level"), (int, float))
                            and d["spice_level"] >= request.min_spice_level
                        )
                    )
                ]

                verified = [
                    d for d in listed
                    if is_dish_safe_for_allergens(
                        d,
                        request.allergens_to_avoid,
                    )
                ]

                candidates = []

                for dish in sorted(
                    verified,
                    key=lambda d: (-d.get("rating", 0), d["price"]),
                ):
                    eta = delivery_estimate(
                        restaurant,
                        [dish],
                        request.customer_latitude,
                        request.customer_longitude,
                    )["eta_minutes"]

                    if (
                        request.max_eta_minutes is not None
                        and (eta is None or eta > request.max_eta_minutes)
                    ):
                        continue

                    candidates.append(
                        {
                            k: dish[k]
                            for k in (
                                "id",
                                "name",
                                "restaurant_id",
                                "price",
                                "veg_type",
                                "spice_level",
                                "prep_minutes",
                                "allergen_data_verified",
                                "allergens",
                            )
                            if k in dish
                        }
                        | {"eta_minutes": eta}
                    )

                    if len(candidates) == 3:
                        break

                def price_range(items):
                    prices = [d["price"] for d in items]

                    return (
                        {"min": min(prices), "max": max(prices)}
                        if prices
                        else None
                    )

                entry["menu_summary"] = {
                    "listed_dish_count": len(listed),
                    "listed_price_range": price_range(listed),
                    "allergen_check_required": bool(request.allergens_to_avoid),
                    "verified_match_count": len(verified),
                    "verified_price_range": price_range(verified),
                    "matching_dishes": candidates,
                }

            enriched.append(entry)

        return {
            "count": len(enriched),
            "restaurants": enriched,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ==========================================
# MENU ENDPOINTS
# ==========================================

@app.post("/menu/search")
def menu_search(request: MenuSearchRequest):

    results = search_dishes(
        dishes=dishes,
        restaurant_id=request.restaurant_id,
        veg_type=request.veg_type,
        jain_friendly=request.jain_friendly,
        allergens_to_avoid=request.allergens_to_avoid,
        max_price=request.max_price,
        max_prep_minutes=request.max_prep_minutes,
        min_rating=request.min_rating,
        spice_level=request.spice_level,
    )

    if request.diet:
        results = [
            d for d in results
            if not get_dietary_violations(d, {"diet": request.diet})
        ]

    return {
        "count": len(results),
        "dishes": results,
    }


# ==========================================
# USER PROFILE ENDPOINTS
# ==========================================

@app.post("/profiles")
def save_user_profile(
    request: UserProfile,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    profile = request.dict()

    # Never trust the user ID supplied in the request body.
    profile["user_id"] = authenticated_user_id

    database.save_profile(profile)

    return {
        "message": "User profile saved successfully.",
        "profile": profile,
    }


@app.get("/profiles/{user_id}")
def get_user_profile(
    user_id: str,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    if user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot access another user's profile.",
        )

    profile = database.get_profile(authenticated_user_id)

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="User profile not found.",
        )

    return profile


# ==========================================
# CART ENDPOINTS
# ==========================================

@app.post("/cart/create")
@database.user_transactional
def create_user_cart(
    request: CartUserRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    existing_cart = database.get_cart(authenticated_user_id)

    if existing_cart is not None:
        return view_cart(
            existing_cart,
            dishes,
        )

    cart = create_cart(authenticated_user_id)

    database.save_cart(cart)

    return view_cart(
        cart,
        dishes,
    )


@app.post("/cart/add")
@database.user_transactional
def add_cart_item(
    request: AddToCartRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    cart = database.get_cart(authenticated_user_id)

    if cart is None:
        cart = create_cart(authenticated_user_id)

    profile = database.get_profile(authenticated_user_id) or {}

    dish = next(
        (item for item in dishes if item["id"] == request.dish_id),
        None,
    )

    if dish is not None:
        violations = check_dish_safety(dish, profile)

        if violations:
            raise HTTPException(
                status_code=400,
                detail=" ".join(violations),
            )

    profile_budget = profile.get("budget")

    if profile_budget is not None and request.max_budget is not None:
        max_budget = min(
            float(profile_budget),
            request.max_budget,
        )

    elif profile_budget is not None:
        max_budget = profile_budget

    else:
        max_budget = request.max_budget

    try:
        result = add_to_cart(
            cart=cart,
            dishes=dishes,
            dish_id=request.dish_id,
            quantity=request.quantity,
            max_budget=max_budget,
        )

        database.save_cart(cart)

        return result

    except CartError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


@app.post("/cart/view")
def view_user_cart(
    request: CartUserRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    cart = database.get_cart(authenticated_user_id) or create_cart(authenticated_user_id)

    try:
        return view_cart(
            cart,
            dishes,
        )

    except CartError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ==========================================
# CART CHANGE PREVIEW
# ==========================================

@app.post("/cart/preview-change")
@database.user_transactional
def create_cart_change_preview(
    request: CartChangePreviewRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """
    Generate a proposed cart modification.

    IMPORTANT:
    This endpoint does not modify the actual cart.

    The user must explicitly confirm the preview
    through /cart/confirm-change.
    """

    original_cart = get_user_cart(authenticated_user_id)

    # Never pass the live cart to a modifying function.
    proposed_cart = copy_cart(original_cart)

    operation = request.operation.strip().lower()

    try:

        if operation == "remove":

            if not request.dish_id:
                raise CartError(
                    "Dish ID is required for removal."
                )

            remove_from_cart(
                cart=proposed_cart,
                dishes=dishes,
                dish_id=request.dish_id,
                quantity=request.quantity,
            )

            summary = (
                f"Remove {request.quantity} unit(s) "
                f"of dish {request.dish_id}."
                if request.quantity is not None
                else f"Remove all units of dish {request.dish_id}."
            )

        elif operation == "replace":

            if not request.dish_id or not request.replacement_dish_id:
                raise CartError(
                    "Both original and replacement dish IDs are required."
                )

            if request.dish_id == request.replacement_dish_id:
                raise CartError(
                    "Choose a different replacement dish."
                )

            original = next(
                (
                    i for i in proposed_cart["items"]
                    if i["dish_id"] == request.dish_id
                ),
                None,
            )

            replacement = next(
                (
                    d for d in dishes
                    if d["id"] == request.replacement_dish_id
                ),
                None,
            )

            if original is None or replacement is None:
                raise CartError(
                    "Original or replacement dish was not found."
                )

            if replacement["restaurant_id"] != proposed_cart["restaurant_id"]:
                raise CartError(
                    "Replacement must be from the same restaurant."
                )

            violations = check_dish_safety(
                replacement,
                database.get_profile(authenticated_user_id) or {},
            )

            if violations:
                raise CartError(" ".join(violations))

            count = original["quantity"]

            remove_from_cart(
                proposed_cart,
                dishes,
                request.dish_id,
            )

            add_to_cart(
                proposed_cart,
                dishes,
                request.replacement_dish_id,
                count,
            )

            summary = (
                f"Replace {request.dish_id} "
                f"with {request.replacement_dish_id}."
            )

        elif operation == "set_quantity":

            if not request.dish_id:
                raise CartError(
                    "Dish ID is required to update quantity."
                )

            if request.quantity is None:
                raise CartError(
                    "New quantity is required."
                )

            existing_item = next(
                (
                    item for item in proposed_cart.get("items", [])
                    if item["dish_id"] == request.dish_id
                ),
                None,
            )

            if existing_item is None:
                raise CartError(
                    "Dish is not present in the cart."
                )

            old_quantity = existing_item["quantity"]

            if request.quantity > old_quantity:
                dish = next(
                    (d for d in dishes if d["id"] == request.dish_id),
                    None,
                )

                if dish is None:
                    raise CartError("Dish not found.")

                violations = check_dish_safety(
                    dish,
                    database.get_profile(authenticated_user_id) or {},
                )

                if violations:
                    raise CartError(" ".join(violations))

            existing_item["quantity"] = request.quantity

            summary = (
                f"Change quantity of {request.dish_id} "
                f"from {old_quantity} to {request.quantity}."
            )

        elif operation == "clear":

            clear_cart(proposed_cart)

            summary = "Remove all items from the cart."

        else:
            raise CartError(
                "Unsupported operation. Use remove, set_quantity or clear."
            )

        current_cart_display = get_cart_display(original_cart)
        proposed_cart_display = get_cart_display(proposed_cart)

        profile = database.get_profile(authenticated_user_id) or {}
        budget = profile.get("budget")

        over_budget = (
            operation in {"set_quantity", "replace"}
            and budget is not None
            and float(proposed_cart_display["total"]) > float(budget)
        )

        budget_warning = (
            f"Proposed total ₹{proposed_cart_display['total']:g} exceeds "
            f"your saved budget of ₹{float(budget):g}. "
            "Update your profile budget and create a new preview to confirm."
            if over_budget
            else None
        )

        preview_id = f"CCP-{uuid4().hex[:12].upper()}"

        preview = {
            "preview_id": preview_id,
            "user_id": authenticated_user_id,
            "status": "awaiting_confirmation",
            "operation": operation,
            "summary": summary,
            "original_cart": copy_cart(original_cart),
            "proposed_cart": copy_cart(proposed_cart),
            "current_cart_display": current_cart_display,
            "proposed_cart_display": proposed_cart_display,
            "can_confirm": not over_budget,
            "budget_warning": budget_warning,
        }

        database.save_cart_change_preview(preview)

        saved_preview = database.get_cart_change_preview(
            preview_id
        )

        return {
            "message": "Cart change preview created.",
            "preview_id": saved_preview["preview_id"],
            "status": saved_preview["status"],
            "operation": saved_preview["operation"],
            "summary": saved_preview["summary"],
            "created_at": saved_preview["created_at"],
            "expires_at": saved_preview["expires_at"],
            "current_cart": saved_preview["current_cart_display"],
            "proposed_cart": saved_preview["proposed_cart_display"],
            "requires_confirmation": True,
            "can_confirm": saved_preview["can_confirm"],
            "budget_warning": saved_preview["budget_warning"],
        }

    except CartError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ==========================================
# CONFIRM CART CHANGE
# ==========================================

@app.post("/cart/confirm-change")
def confirm_cart_change(
    request: CartChangeConfirmationRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """
    Apply a cart change only after explicit confirmation.

    This endpoint should be called directly by the
    frontend confirmation button, not by the AI agent.
    """

    try:
        result = database.confirm_cart_change_preview(
            preview_id=request.preview_id,
            user_id=authenticated_user_id,
            dishes=dishes,
        )

        return {
            "message": result["message"],
            "preview_id": request.preview_id,
            "status": "confirmed",
            "cart": view_cart(
                result["cart"],
                dishes,
            ),
        }

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        )

    except ValueError as exc:
        message = str(exc)

        status_code = (
            404
            if message == "Cart change preview not found."
            else 400
        )

        raise HTTPException(
            status_code=status_code,
            detail=message,
        )


# ==========================================
# CANCEL CART CHANGE
# ==========================================

@app.post("/cart/cancel-change")
def cancel_cart_change(
    request: CartChangeConfirmationRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """
    Cancel a pending cart change.

    Cancelling a preview leaves the actual cart unchanged.
    """

    try:
        result = database.cancel_cart_change_preview(
            preview_id=request.preview_id,
            user_id=authenticated_user_id,
        )

        return {
            "message": result["message"],
            "preview_id": request.preview_id,
            "status": "cancelled",
        }

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        )

    except ValueError as exc:
        message = str(exc)

        status_code = (
            404
            if message == "Cart change preview not found."
            else 400
        )

        raise HTTPException(
            status_code=status_code,
            detail=message,
        )


# ==========================================
# LEGACY DIRECT REMOVE ENDPOINT
# ==========================================

@app.post("/cart/remove")
@database.user_transactional
def remove_cart_item(
    request: RemoveFromCartRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    """
    Legacy direct-removal endpoint.

    New MCP workflows should use /cart/preview-change
    followed by /cart/confirm-change instead.
    """

    cart = get_user_cart(authenticated_user_id)

    try:
        result = remove_from_cart(
            cart,
            dishes,
            request.dish_id,
        )

        database.save_cart(cart)

        return result

    except CartError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ==========================================
# LEGACY DIRECT CLEAR ENDPOINT
# ==========================================

@app.post("/cart/clear")
@database.user_transactional
def clear_user_cart(
    request: CartUserRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    cart = get_user_cart(authenticated_user_id)

    result = clear_cart(cart)

    database.save_cart(cart)

    return result


# ==========================================
# ORDER PREVIEW
# ==========================================

@app.post("/orders/preview")
@database.user_transactional
def create_order_preview(
    request: PreviewOrderRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    cart = get_user_cart(authenticated_user_id)

    profile = database.get_profile(authenticated_user_id)

    if profile is None:
        raise HTTPException(
            status_code=400,
            detail="Save your user profile before previewing an order.",
        )

    restaurant_id = cart.get("restaurant_id")

    restaurant = next(
        (
            item for item in restaurants
            if item["id"] == restaurant_id
        ),
        None,
    )

    if restaurant is None:
        raise HTTPException(
            status_code=400,
            detail="Restaurant not found.",
        )

    try:
        validate_cart_safety(
            cart=cart,
            dishes=dishes,
            restaurant=restaurant,
            profile=profile,
        )

        preview = preview_order(
            cart=cart,
            dishes=dishes,
            restaurants=restaurants,
            delivery_address=request.delivery_address,
            current_time=get_current_time(),
        )

        preview["user_id"] = authenticated_user_id

        database.save_preview(preview)

        return preview

    except (SafetyError, OrderError) as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ==========================================
# EXPLICIT ORDER CONFIRMATION
# ==========================================

@app.post("/orders/confirm")
def confirm_order_preview(
    request: PreviewConfirmationRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    try:
        preview = database.confirm_preview(
            preview_id=request.preview_id,
            user_id=authenticated_user_id,
            acknowledge_high_value=request.acknowledge_high_value,
        )

        return {
            "message": "Order confirmation recorded.",
            "preview_id": preview["preview_id"],
            "confirmed_at": preview["confirmed_at"],
            "status": preview["status"],
        }

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        )

    except ValueError as exc:
        message = str(exc)

        status_code = (
            404
            if message == "Order preview not found."
            else 400
        )

        raise HTTPException(
            status_code=status_code,
            detail=message,
        )


# ==========================================
# PLACE ORDER
# ==========================================

@app.post("/orders/place")
@database.user_transactional
def confirm_and_place_order(
    request: PlaceOrderRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):

    preview = database.get_preview(request.preview_id)

    if preview is None:
        raise HTTPException(
            status_code=404,
            detail="Order preview not found.",
        )

    if preview.get("user_id") != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot place another user's order.",
        )

    try:
        order = place_order(
            preview=preview,
            orders=[],
            restaurants=restaurants,
            current_time=get_current_time(),
            user_id=authenticated_user_id,
        )

        database.place_order_atomic(
            preview_id=request.preview_id,
            user_id=authenticated_user_id,
            order=order,
        )

        return order

    except OrderError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ==========================================
# TRACK ORDER
# ==========================================

@app.post("/orders/track")
def order_tracking(
    request: OrderLookupRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    try:
        return database.update_simulated_order(
            request.order_id,
            authenticated_user_id,
        )

    except OrderError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        )


@app.post("/orders/cancel")
def order_cancellation(
    request: OrderLookupRequest,
    authenticated_user_id: str = Depends(require_authenticated_user),
):
    try:
        return database.update_simulated_order(
            request.order_id,
            authenticated_user_id,
            cancel=True,
        )

    except OrderError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ==========================================
# TWIGGY GENIE CHAT
# ==========================================

@app.post("/chat")
async def chat(
    request: GenieChatRequest,
    user_id: str = Depends(require_authenticated_user),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Send a message to Twiggy Genie.

    Conversation history is loaded from SQLite.
    The frontend only needs to provide the conversation ID.

    This prevents messages from different conversations
    from accidentally mixing together.
    """

    from agent.genie import chat_with_genie

    conversation_id = request.conversation_id

    try:

        if conversation_id:

            get_owned_conversation(
                conversation_id,
                user_id,
            )

        else:

            conversation = database.create_conversation(
                user_id=user_id,
                title="New chat",
            )

            conversation_id = conversation["conversation_id"]

        previous_messages = database.get_conversation_messages(
            conversation_id=conversation_id,
            user_id=user_id,
        )

        conversation_history = []

        for item in previous_messages:

            role = item.get("role")
            content = item.get("content", "")

            if role in ("user", "assistant") and content:
                conversation_history.append({
                    "role": role,
                    "content": content,
                    "tool_calls": (
                        item.get("tool_calls")
                        if role == "assistant"
                        else None
                    ),
                })

        database.save_message(
            conversation_id=conversation_id,
            user_id=user_id,
            role="user",
            content=request.message,
        )

        result = await chat_with_genie(
            message=request.message,
            access_token=credentials.credentials,
            conversation_history=conversation_history,
        )

        assistant_response = result["response"]
        tool_calls = result.get("tool_calls", [])

        database.save_message(
            conversation_id=conversation_id,
            user_id=user_id,
            role="assistant",
            content=assistant_response,
            tool_calls=tool_calls,
        )

        return {
            "conversation_id": conversation_id,
            "response": assistant_response,
            "conversation_history": result.get(
                "conversation_history",
                conversation_history,
            ),
            "tool_calls": tool_calls,
        }

    except HTTPException:
        raise

    except ValueError as exc:
        logger.warning(
            "Twiggy Genie validation error: %s",
            exc,
        )

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except Exception:
        logger.exception(
            "Unexpected error while processing Twiggy Genie chat. "
            "User ID: %s | Conversation ID: %s",
            user_id,
            conversation_id,
        )

        raise HTTPException(
            status_code=502,
            detail="Twiggy Genie is temporarily unavailable. Please try again.",
        )
