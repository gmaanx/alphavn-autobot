from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import html
import json
import re
import time
from typing import Literal
from urllib.parse import quote_plus
import xml.etree.ElementTree as ET

import httpx
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.vn_rules import ICT_TZ

NewsCategoryV24 = Literal[
    "TOXIC_STRUCTURAL",
    "MACRO_SHOCK_BEARISH",
    "MACRO_CATALYST_BULLISH",
    "TICKER_CATALYST_BULLISH",
    "TICKER_NEGATIVE",
    "MARKET_GENERAL",
]


class MarketNewsItemV24(BaseModel):
    news_id: str
    source: str
    title: str
    published_at: str = ""
    url: str = ""
    matched_symbols: list[str] = []
    category: NewsCategoryV24 = "MARKET_GENERAL"
    sentiment_score: float = 0.0
    is_urgent_alert: bool = False


class NewsRadarSnapshotV24(BaseModel):
    scanned_at_iso: str = ""
    refresh_ttl_seconds: int = 180
    sources_polled: int = 0
    total_headlines: int = 0
    market_sentiment_index: float = 0.0
    market_mood_vi: str = "Tâm lý tin tức thị trường cân bằng"
    held_ticker_news: list[MarketNewsItemV24] = []
    macro_and_market_news: list[MarketNewsItemV24] = []
    newly_triggered_urgent_alerts: list[MarketNewsItemV24] = []


TOXIC_KEYWORDS_V24: tuple[str, ...] = (
    "khởi tố",
    "bắt tạm giam",
    "đình chỉ giao dịch",
    "hủy niêm yết bắt buộc",
    "buộc hủy niêm yết",
    "cưỡng chế thuế",
    "phong tỏa tài khoản",
    "mất khả năng thanh toán",
    "vỡ nợ trái phiếu",
)

MACRO_BEAR_KEYWORDS_V24: tuple[str, ...] = (
    "tăng lãi suất điều hành",
    "tỷ giá kịch trần",
    "bán giải chấp diện rộng",
    "call margin chéo",
    "áp thuế đối ứng",
    "khối ngoại bán ròng kỷ lục",
    "rút ròng mạnh",
)

MACRO_BULL_KEYWORDS_V24: tuple[str, ...] = (
    "nâng hạng thị trường",
    "hạ lãi suất",
    "giảm lãi suất điều hành",
    "khối ngoại mua ròng nghìn tỷ",
    "mua ròng mạnh",
    "tăng trưởng tín dụng tích cực",
    "dòng tiền bùng nổ",
)

TICKER_BULL_KEYWORDS_V24: tuple[str, ...] = (
    "lãi kỷ lục",
    "lợi nhuận đột biến",
    "lãi đột biến",
    "lợi nhuận gấp",
    "trúng thầu",
    "ký hợp đồng lớn",
    "vượt kế hoạch năm",
    "cổ tức tiền mặt",
    "tăng trưởng mạnh",
)

TICKER_BEAR_KEYWORDS_V24: tuple[str, ...] = (
    "lỗ nặng",
    "lỗ kỷ lục",
    "lợi nhuận lao dốc",
    "bị phạt",
    "cảnh cáo",
    "diện kiểm soát",
    "hạn chế giao dịch",
    "quyền mua cổ phiếu",
)

RSS_FEEDS_V24: tuple[tuple[str, str], ...] = (
    ("CafeF Chứng Khoán", "https://cafef.vn/thi-truong-chung-khoan.rss"),
    ("CafeF Doanh Nghiệp", "https://cafef.vn/doanh-nghiep.rss"),
    ("VnExpress Kinh Doanh", "https://vnexpress.net/rss/kinh-doanh.rss"),
    ("Vietstock Cổ Phiếu", "https://vietstock.vn/830/chung-khoan/co-phieu.rss"),
    (
        "Google News Tài Chính 24h",
        "https://news.google.com/rss/search?q=ch%E1%BB%A9ng+kho%C3%A1n+VN-Index+OR+NHNN+OR+t%E1%BB%B7+gi%C3%A1+when:1d&hl=vi&gl=VN&ceid=VN:vi",
    ),
)


def _clean_rss_title(raw_t: str) -> str:
    txt = html.unescape(raw_t or "").strip()
    txt = re.sub(r"<[^>]+>", "", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _classify_headline(
    title: str,
    tracked_symbols: set[str],
    held_symbols: set[str],
) -> tuple[list[str], NewsCategoryV24, float, bool]:
    low_t = title.lower()
    upper_tokens = set(re.findall(r"\b[A-Z]{3}\b", title))
    matched = sorted(s for s in tracked_symbols if s in upper_tokens)
    touches_held = any(s in held_symbols for s in matched)

    if any(k in low_t for k in TOXIC_KEYWORDS_V24):
        return matched, "TOXIC_STRUCTURAL", -9.5, bool(touches_held or matched)
    if any(k in low_t for k in MACRO_BEAR_KEYWORDS_V24):
        return matched, "MACRO_SHOCK_BEARISH", -7.8, True
    if any(k in low_t for k in MACRO_BULL_KEYWORDS_V24):
        return matched, "MACRO_CATALYST_BULLISH", 7.5, True
    if any(k in low_t for k in TICKER_BULL_KEYWORDS_V24):
        return matched, "TICKER_CATALYST_BULLISH", 6.2, touches_held
    if any(k in low_t for k in TICKER_BEAR_KEYWORDS_V24):
        return matched, "TICKER_NEGATIVE", -5.8, touches_held
    return matched, "MARKET_GENERAL", 0.0, False


def _fetch_single_rss(args: tuple[str, str]) -> list[tuple[str, str, str, str]]:
    src_label, url = args
    out: list[tuple[str, str, str, str]] = []
    try:
        with httpx.Client(timeout=3.5, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = client.get(url)
            if resp.status_code != 200 or not resp.text:
                return out
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item")[:12]:
                t_clean = _clean_rss_title(item.findtext("title") or "")
                if not t_clean:
                    continue
                pub = (item.findtext("pubDate") or "").strip()
                lnk = (item.findtext("link") or "").strip()
                src_el = item.find("source")
                eff_src = (src_el.text or src_label).strip() if src_el is not None else src_label
                out.append((eff_src, t_clean, pub, lnk))
    except Exception:
        return []
    return out


class MultiSourceNewsRadarV24:
    def __init__(self) -> None:
        self._last_scan_epoch: float = 0.0
        self._last_snapshot: NewsRadarSnapshotV24 | None = None

    def scan_market_and_portfolio_news_sync(
        self,
        held_symbols: set[str] | None = None,
        candidate_symbols: set[str] | None = None,
        known_universe: set[str] | None = None,
        state_store: SQLiteStateStore | None = None,
        force: bool = False,
        allow_network: bool = True,
    ) -> NewsRadarSnapshotV24:
        now_s = time.time()
        held_u = {s.upper().strip() for s in (held_symbols or set()) if s.strip()}
        cand_u = {s.upper().strip() for s in (candidate_symbols or set()) if s.strip()}
        tracked_u = (known_universe or set()) | held_u | cand_u

        if not force and self._last_snapshot is not None and (now_s - self._last_scan_epoch) < 180.0:
            return self._last_snapshot.model_copy(update={"newly_triggered_urgent_alerts": []})

        now_iso = datetime.now(tz=ICT_TZ).isoformat()
        if not allow_network:
            empty_snap = NewsRadarSnapshotV24(scanned_at_iso=now_iso)
            self._last_snapshot = empty_snap
            self._last_scan_epoch = now_s
            return empty_snap

        feed_jobs = list(RSS_FEEDS_V24)
        focus_syms = sorted(held_u)[:5] + [s for s in sorted(cand_u)[:3] if s not in held_u]
        if focus_syms:
            or_query = " OR ".join(f'"{s}"' for s in focus_syms[:6])
            q_enc = quote_plus(f"({or_query}) cổ phiếu when:2d")
            feed_jobs.append(
                (
                    "Google News Danh Mục 48h",
                    f"https://news.google.com/rss/search?q={q_enc}&hl=vi&gl=VN&ceid=VN:vi",
                )
            )

        raw_entries: list[tuple[str, str, str, str]] = []
        with ThreadPoolExecutor(max_workers=min(6, len(feed_jobs))) as pool:
            for chunk in pool.map(_fetch_single_rss, feed_jobs):
                raw_entries.extend(chunk)

        seen_alert_ids: list[str] = []
        if state_store is not None:
            raw_kv = state_store.get_kv("v24_seen_urgent_news_ids")
            if raw_kv:
                try:
                    parsed = json.loads(raw_kv)
                    if isinstance(parsed, list):
                        seen_alert_ids = [str(x) for x in parsed][-220:]
                except Exception:
                    seen_alert_ids = []
        seen_set = set(seen_alert_ids)

        dedup_titles: set[str] = set()
        held_items: list[MarketNewsItemV24] = []
        macro_items: list[MarketNewsItemV24] = []
        new_urgent: list[MarketNewsItemV24] = []
        scores: list[float] = []

        for src, title, pub, lnk in raw_entries:
            norm_key = re.sub(r"\W+", "", title.lower())[:70]
            if not norm_key or norm_key in dedup_titles:
                continue
            dedup_titles.add(norm_key)
            nid = hashlib.sha1(norm_key.encode("utf-8")).hexdigest()[:12]
            matched, cat, sc, is_urg = _classify_headline(title, tracked_u, held_u)
            if sc != 0.0:
                scores.append(sc)
            item_obj = MarketNewsItemV24(
                news_id=nid,
                source=src,
                title=title[:180],
                published_at=pub[:40],
                url=lnk,
                matched_symbols=matched,
                category=cat,
                sentiment_score=sc,
                is_urgent_alert=is_urg,
            )
            if any(s in held_u for s in matched):
                held_items.append(item_obj)
            else:
                macro_items.append(item_obj)
            if is_urg and nid not in seen_set:
                new_urgent.append(item_obj)
                seen_set.add(nid)
                seen_alert_ids.append(nid)

        if state_store is not None and new_urgent:
            state_store.set_kv("v24_seen_urgent_news_ids", json.dumps(seen_alert_ids[-220:]))

        macro_items.sort(key=lambda x: abs(x.sentiment_score), reverse=True)
        held_items.sort(key=lambda x: abs(x.sentiment_score), reverse=True)
        sent_idx = float(sum(scores) / len(scores)) if scores else 0.0
        if sent_idx >= 1.8:
            mood = f"TÍCH CỰC (+{sent_idx:.1f}/10) — Dòng tin tức vĩ mô & doanh nghiệp đang ủng hộ chiều mua"
        elif sent_idx <= -1.8:
            mood = f"THẬN TRỌNG ({sent_idx:.1f}/10) — Xuất hiện tin tức cảnh báo rủi ro, siết kỷ luật phòng thủ"
        else:
            mood = f"TRUNG TÍNH ({sent_idx:+.1f}/10) — Dòng tin tức ổn định, không có cú sốc bất thường"

        snap = NewsRadarSnapshotV24(
            scanned_at_iso=now_iso,
            refresh_ttl_seconds=180,
            sources_polled=len(feed_jobs),
            total_headlines=len(dedup_titles),
            market_sentiment_index=round(sent_idx, 2),
            market_mood_vi=mood,
            held_ticker_news=held_items[:8],
            macro_and_market_news=macro_items[:10],
            newly_triggered_urgent_alerts=new_urgent[:3],
        )
        self._last_snapshot = snap
        self._last_scan_epoch = now_s
        return snap

    def latest_snapshot(self) -> NewsRadarSnapshotV24 | None:
        return self._last_snapshot


def format_news_radar_telegram_text(snap: NewsRadarSnapshotV24) -> str:
    lines = [
        "📰 RADAR TIN TỨC ĐA NGUỒN 3 PHÚT (v24.0)",
        f"• Cập nhật lúc: {snap.scanned_at_iso[:19].replace('T', ' ')} ({snap.sources_polled} luồng báo · {snap.total_headlines} tin)",
        f"• Nhiệt kế tin tức: {snap.market_mood_vi}",
        "",
        "🎯 TIN LIÊN QUAN TRỰC TIẾP MÃ ĐANG GIỮ:",
    ]
    if snap.held_ticker_news:
        for it in snap.held_ticker_news[:5]:
            syms_s = ",".join(it.matched_symbols)
            icon = "🚨" if it.sentiment_score <= -5.0 else ("🟢" if it.sentiment_score >= 4.0 else "🔹")
            lines.append(f"{icon} [{syms_s} · {it.source}] {it.title}")
    else:
        lines.append("• Danh mục đang giữ hiện an toàn — không có tin xấu hay biến cố bất thường.")
    lines.append("")
    lines.append("🌐 TIN NÓNG VĨ MÔ & TOÀN THỊ TRƯỜNG:")
    for it in snap.macro_and_market_news[:6]:
        icon = "⚠️" if it.sentiment_score <= -5.0 else ("✨" if it.sentiment_score >= 4.0 else "•")
        sym_tag = f" ({','.join(it.matched_symbols)})" if it.matched_symbols else ""
        lines.append(f"{icon} [{it.source}]{sym_tag} {it.title}")
    return "\n".join(lines)


GLOBAL_NEWS_RADAR_V24 = MultiSourceNewsRadarV24()
