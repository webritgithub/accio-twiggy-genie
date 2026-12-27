
from typing import Optional

from pydantic import BaseModel, Field


# ==========================================
# RESTAURANT SCHEMAS
# ==========================================

class RestaurantSearchRequest(BaseModel):
    city: Optional[str] = None
    cuisine: Optional[str] = None
    name: Optional[str] = None

    min_rating: Optional[float] = Field(
        default=None,
        ge=0,
        le=5
    )

    diet: Optional[str] = None
    include_menu_summary: bool = False
    dish_terms: list[str] = Field(default_factory=list)
    min_spice_level: int | None = Field(default=None, ge=0)
    max_eta_minutes: int | None = Field(default=None, gt=0)
    allergens_to_avoid: list[str] = Field(default_factory=list)
    max_price: Optional[float] = Field(default=None, ge=0)
    customer_latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    customer_longitude: Optional[float] = Field(default=None, ge=-180, le=180)

    price_band: Optional[int] = Field(
        default=None,
        ge=1,
        le=3
    )

    open_now_only: bool = False


class RestaurantResponse(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    price_band: int


# ==========================================
# MENU SCHEMAS
# ==========================================

class MenuSearchRequest(BaseModel):
    restaurant_id: str = Field(min_length=1)
    diet: Optional[str] = None

    veg_type: Optional[str] = None
    jain_friendly: Optional[bool] = None

    allergens_to_avoid: list[str] = Field(
        default_factory=list
    )

    max_price: Optional[float] = Field(
        default=None,
        ge=0
    )

    max_prep_minutes: Optional[int] = Field(
        default=None,
        gt=0
    )

    min_rating: Optional[float] = Field(
        default=None,
        ge=0,
        le=5
    )

    spice_level: Optional[str] = None


class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: str
    allergens: list[str]
    price: float
    prep_minutes: int
    rating: float


# ==========================================
# CART SCHEMAS
# ==========================================

class AddToCartRequest(BaseModel):
    user_id: str = Field(min_length=1)
    dish_id: str = Field(min_length=1)

    quantity: int = Field(
        default=1,
        gt=0
    )

    max_budget: Optional[float] = Field(
        default=None,
        ge=0
    )


class CartUserRequest(BaseModel):
    user_id: str = Field(min_length=1)


class RemoveFromCartRequest(BaseModel):
    user_id: str = Field(min_length=1)
    dish_id: str = Field(min_length=1)


class CartItemResponse(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    quantity: int
    unit_price: float
    subtotal: float


class CartResponse(BaseModel):
    user_id: str
    restaurant_id: Optional[str] = None
    items: list[CartItemResponse]
    item_count: int
    total: float


# ==========================================
# ORDER SCHEMAS
# ==========================================

class PreviewOrderRequest(BaseModel):
    user_id: str = Field(min_length=1)

    delivery_address: str = Field(
        min_length=5,
        max_length=500
    )


class PlaceOrderRequest(BaseModel):
    preview_id: str = Field(min_length=1)


class OrderLookupRequest(BaseModel):
    user_id: str = Field(min_length=1)
    order_id: str = Field(min_length=1)


class OrderItemResponse(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    quantity: int
    unit_price: float
    subtotal: float


class OrderResponse(BaseModel):
    order_id: str
    preview_id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[OrderItemResponse]
    item_count: int
    total: float
    status: str
    created_at: str


# ==========================================
# USER PROFILE SCHEMAS
# ==========================================


class UserProfile(BaseModel):
    user_id: str = Field(min_length=1)

    diet: Optional[str] = None

    allergens: list[str] = Field(
        default_factory=list
    )

    city: Optional[str] = None
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)

    budget: Optional[float] = Field(
        default=None,
        ge=0
    )

    jain_friendly: Optional[bool] = None

    delivery_address: Optional[str] = Field(
        default=None,
        min_length=5,
        max_length=500
    )


# ==========================================
# GENERAL RESPONSE SCHEMAS
# ==========================================

class MessageResponse(BaseModel):
    message: str
    success: bool = True


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str


# ==========================================
# AUTHENTICATION SCHEMAS
# ==========================================

class RegisterRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=100)

    password: str = Field(
        min_length=12,
        max_length=128
    )


class LoginRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=100)

    password: str = Field(
        min_length=1,
        max_length=128
    )


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    user_id: str
    expires_at: str
