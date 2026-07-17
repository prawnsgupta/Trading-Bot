from dataclasses import dataclass, field
from typing import Optional, Any, Dict
from bot.enums import OrderSide, OrderType, TimeInForce

@dataclass
class OrderRequest:
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: float
    price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: Optional[TimeInForce] = None
    client_order_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Converts model parameters to standard payload dictionary for API requests."""
        payload = {
            "symbol": self.symbol,
            "side": self.side.value,
            "type": self.order_type.value,
            "quantity": f"{self.quantity}",
        }
        if self.price is not None:
            payload["price"] = f"{self.price}"
        if self.stop_price is not None:
            payload["stopPrice"] = f"{self.stop_price}"
        if self.time_in_force is not None:
            payload["timeInForce"] = self.time_in_force.value
        if self.client_order_id is not None:
            payload["newClientOrderId"] = self.client_order_id
        return payload

@dataclass
class OrderResponse:
    order_id: int
    symbol: str
    status: str
    side: str
    order_type: str
    executed_qty: float
    avg_price: float
    transaction_time: int
    client_order_id: str
    raw_payload: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> "OrderResponse":
        """Factory method constructing OrderResponse dataclass from raw Binance API response dictionary."""
        # Fetch executed parameters checking either LIMIT/MARKET fields
        order_id = int(data.get("orderId", 0))
        symbol = data.get("symbol", "")
        status = data.get("status", "UNKNOWN")
        side = data.get("side", "")
        order_type = data.get("type", "")
        
        # Quantities
        executed_qty = float(data.get("executedQty", 0.0))
        
        # Prices (average price calculation)
        avg_price = float(data.get("avgPrice", 0.0))
        if avg_price == 0.0:
            avg_price = float(data.get("price", 0.0))
            
        transaction_time = int(data.get("updateTime", 0))
        client_order_id = data.get("clientOrderId", "")

        return cls(
            order_id=order_id,
            symbol=symbol,
            status=status,
            side=side,
            order_type=order_type,
            executed_qty=executed_qty,
            avg_price=avg_price,
            transaction_time=transaction_time,
            client_order_id=client_order_id,
            raw_payload=data
        )
