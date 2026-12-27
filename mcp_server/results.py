"""Structured results returned by Twiggy's MCP tools."""
from pydantic import BaseModel, ConfigDict


class ResultModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class ToolError(ResultModel):
    error: str


class RestaurantResult(ResultModel):
    id: str
    name: str
    city: str
    rating: float
    eta_minutes: int | None = None
    distance_km: float | None = None
    eta_is_estimate: bool = True


class SearchRestaurantsResult(ResultModel):
    count: int
    restaurants: list[RestaurantResult]


class DishResult(ResultModel):
    id: str
    name: str
    restaurant_id: str
    price: float


class GetMenuResult(ResultModel):
    count: int
    dishes: list[DishResult]


class CartItemResult(ResultModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: float
    subtotal: float


class AddToCartResult(ResultModel):
    user_id: str
    restaurant_id: str | None
    items: list[CartItemResult]
    item_count: int
    total: float


class ViewCartResult(AddToCartResult):
    pass


class PreviewOrderResult(ResultModel):
    preview_id: str
    delivery_address: str
    items: list[CartItemResult]
    total: float
    status: str


class PlaceOrderResult(ResultModel):
    order_id: str
    status: str
    total: float


class TrackOrderResult(PlaceOrderResult):
    status_simulated: bool = False


class CancelOrderResult(PlaceOrderResult):
    pass
