from abc import ABC, abstractmethod
from datetime import datetime

from backend.core.models import OHLCVBar, OrderRecord, OrderRequest, PortfolioSummary
from backend.core.vn_rules import SettlementBook


class BrokerAdapter(ABC):
    @property
    @abstractmethod
    def mode_name(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def settlement_book(self) -> SettlementBook:
        raise NotImplementedError

    @abstractmethod
    async def submit_order(self, order: OrderRequest) -> OrderRecord:
        raise NotImplementedError

    @abstractmethod
    def get_portfolio_summary(
        self,
        market_prices: dict[str, float] | None = None,
        as_of: datetime | None = None,
    ) -> PortfolioSummary:
        raise NotImplementedError

    @abstractmethod
    def get_orders(self, limit: int = 100) -> list[OrderRecord]:
        raise NotImplementedError

    @abstractmethod
    async def evaluate_protective_exits(self, bar: OHLCVBar, atr_vnd: float | None = None) -> OrderRecord | None:
        raise NotImplementedError

    @abstractmethod
    def reset_account(self, initial_cash_vnd: float | None = None) -> PortfolioSummary:
        raise NotImplementedError
