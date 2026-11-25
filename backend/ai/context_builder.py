import json
import re
from typing import Any

import pandas as pd

from backend.ai.schemas import SanitizedMarketDossier, SanitizedNewsItem
from backend.data.vnstock_service import KNOWN_SYMBOL_METADATA, VNStockDataService
from backend.quant.signals import AlphaSignal

FORBIDDEN_PAYLOAD_SUBSTRINGS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "api_secret",
    "secret",
    "password",
    "passcode",
    "trading_token",
    "trading-token",
    "account_no",
    "account_id",
    "custodycode",
    "custody_code",
    "investorid",
    "investor_id",
    "cash_vnd",
    "nav_vnd",
    "balance_after",
    "dnse_account",
    "bearer ",
    "ai_za",
    "gsk_",
    "sk-or-",
)

CREDENTIAL_TOKEN_PATTERN = re.compile(r"\b(AIza[0-9A-Za-z\-_]{20,}|gsk_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z\-_]{20,})\b")


def sanitize_outbound_payload(raw_obj: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, val in raw_obj.items():
        low_key = str(key).lower()
        if any(forbidden in low_key for forbidden in FORBIDDEN_PAYLOAD_SUBSTRINGS):
            continue
        if isinstance(val, dict):
            cleaned[key] = sanitize_outbound_payload(val)
        elif isinstance(val, list):
            cleaned_list: list[Any] = []
            for item in val:
                if isinstance(item, dict):
                    cleaned_list.append(sanitize_outbound_payload(item))
                elif isinstance(item, str):
                    cleaned_list.append(CREDENTIAL_TOKEN_PATTERN.sub("[REDACTED]", item))
                else:
                    cleaned_list.append(item)
            cleaned[key] = cleaned_list
        elif isinstance(val, str):
            cleaned[key] = CREDENTIAL_TOKEN_PATTERN.sub("[REDACTED]", val)
        else:
            cleaned[key] = val

    serialized = json.dumps(cleaned, ensure_ascii=False).lower()
    for token in ("api_secret", "account_no", "cash_vnd", "nav_vnd"):
        if token in serialized:
            raise ValueError(f"Security violation: forbidden field {token} detected in outbound LLM payload")
    return cleaned


def summarize_vnindex_regime(vnindex_df: pd.DataFrame | None) -> str:
    if vnindex_df is None or len(vnindex_df) < 25:
        return "VN-Index breadth neutral (benchmark history limited)"
    closes = vnindex_df["close"].astype(float)
    last_px = float(closes.iloc[-1])
    ema_20 = float(closes.ewm(span=20, adjust=False).mean().iloc[-1])
    ema_50 = float(closes.ewm(span=50, adjust=False).mean().iloc[-1])
    ret_5d = (last_px / float(closes.iloc[-6]) - 1.0) * 100.0 if len(closes) >= 6 else 0.0
    if last_px > ema_20 > ema_50:
        return f"Bullish VN-Index regime ({last_px:,.1f} > EMA20 > EMA50, 5D {ret_5d:+.2f}%)"
    if last_px < ema_20 < ema_50:
        return f"Defensive/Correction VN-Index regime ({last_px:,.1f} < EMA20 < EMA50, 5D {ret_5d:+.2f}%)"
    return f"Transitional/Sideways VN-Index regime ({last_px:,.1f}, 5D {ret_5d:+.2f}%)"


class AIContextAssembler:
    def __init__(self, data_service: VNStockDataService) -> None:
        self.data_service = data_service

    async def build_dossier(
        self,
        signal: AlphaSignal,
        vnindex_df: pd.DataFrame | None = None,
    ) -> SanitizedMarketDossier:
        sym = signal.symbol.upper()
        meta = KNOWN_SYMBOL_METADATA.get(sym, (signal.exchange, sym, "Vietnam Equities"))
        raw_news = await self.data_service.fetch_company_and_market_news(sym, limit=5)

        news_items = [
            SanitizedNewsItem(
                source=item.get("source", "VN Portal"),
                title=CREDENTIAL_TOKEN_PATTERN.sub("[REDACTED]", item.get("title", "")),
                summary=CREDENTIAL_TOKEN_PATTERN.sub("[REDACTED]", item.get("summary", "")),
                published_at=item.get("published_at", ""),
                url=item.get("url", ""),
            )
            for item in raw_news
        ]

        mtf_factor = next(
            (f for f in signal.factor_breakdown if f.factor_key == "mtf_trend"),
            None,
        )
        trend_desc = mtf_factor.rationale if mtf_factor else "Neutral trend alignment"
        highlights = [
            f"{f.label}: {f.normalized_score:.0f}/100 ({f.rationale})"
            for f in signal.factor_breakdown
        ]

        dossier = SanitizedMarketDossier(
            symbol=sym,
            exchange=signal.exchange.value,
            company_name=meta[1],
            sector=meta[2],
            current_price_vnd=signal.entry_price_vnd,
            conviction_score=signal.conviction_score,
            ml_probability=signal.ml_probability,
            deterministic_score=signal.deterministic_score,
            trend_alignment_state=trend_desc,
            relative_volume_ratio=signal.rel_volume,
            atr_stop_loss_vnd=signal.stop_loss_vnd,
            take_profit_vnd=signal.take_profit_vnd,
            risk_reward_ratio=signal.risk_reward_ratio,
            rsi_14=signal.rsi_14,
            vnindex_breadth_state=summarize_vnindex_regime(vnindex_df),
            factor_highlights=highlights,
            recent_news=news_items,
        )
        sanitized_dict = sanitize_outbound_payload(dossier.model_dump())
        return SanitizedMarketDossier.model_validate(sanitized_dict)
