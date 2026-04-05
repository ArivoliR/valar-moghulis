# IMC Prosperity - Official datamodel
# Copy of the platform's datamodel.py — keep in sync with the competition version.

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
import json

Symbol = str
Product = str
Position = int
UserId = str
ObservationValue = int


@dataclass
class Listing:
    symbol: Symbol
    product: Product
    denomination: str


@dataclass
class Order:
    symbol: Symbol
    price: int
    quantity: int  # positive = buy, negative = sell

    def __str__(self) -> str:
        return f"Order({self.symbol}, {self.price}, {self.quantity})"

    def __repr__(self) -> str:
        return str(self)


@dataclass
class OrderDepth:
    buy_orders: Dict[int, int] = field(default_factory=dict)   # price -> quantity (positive)
    sell_orders: Dict[int, int] = field(default_factory=dict)  # price -> quantity (negative)


@dataclass
class Trade:
    symbol: Symbol
    price: int
    quantity: int
    buyer: UserId
    seller: UserId
    timestamp: int


@dataclass
class ConversionObservation:
    bidPrice: float
    askPrice: float
    transportFees: float
    exportTariff: float
    importTariff: float
    sugarPrice: float
    sunlightIndex: float


@dataclass
class Observation:
    plainValueObservations: Dict[Product, ObservationValue]
    conversionObservations: Dict[Product, ConversionObservation]


@dataclass
class TradingState:
    traderData: str
    timestamp: int
    listings: Dict[Symbol, Listing]
    order_depths: Dict[Symbol, OrderDepth]
    own_trades: Dict[Symbol, List[Trade]]
    market_trades: Dict[Symbol, List[Trade]]
    position: Dict[Product, Position]
    observations: Observation

    def toJSON(self) -> str:
        return json.dumps(self, default=lambda o: o.__dict__, sort_keys=True)
