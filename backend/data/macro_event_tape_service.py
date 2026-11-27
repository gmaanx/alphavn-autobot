from datetime import datetime
import html
import json
import re
import time
from typing import Literal
from urllib.parse import quote_plus
import warnings
import xml.etree.ElementTree as ET

import httpx
import numpy as np
from pydantic import BaseModel
import vnstock

from backend.core.database import SQLiteStateStore
from backend.core.vn_rules import ICT_TZ


class ActiveTapeAudit(BaseModel):
    symbol: str
    tape_available: bool = False
    matched_trades_count: int = 0
    total_matched_vol: float = 0.0
    active_buy_vol: float = 0.0
    active_sell_vol: float = 0.0
    active_buy_pct: float = 50.0
    shark_buy_prints: int = 0
    shark_sell_prints: int = 0
    poc_price_vnd: float = 0.0
    spoofing_trap_detected: bool = False
    ceiling_ignition_tape: bool = False
    score_adjustment: float = 0.0
    summary_vi: str = "Chờ phiên khớp lệnh liên tục mở băng đọc lệnh chủ động [BU/SD]"


class TickerEventCatalystShield(BaseModel):
    symbol: str
    headlines_checked: int = 0
    latest_headline_vi: str = ""
    ex_rights_paper_trap: bool = False
    toxic_news_veto: bool = False
    positive_catalyst_detected: bool = False
    hard_blocked: bool = False
    block_reason_vi: str = ""
    score_adjustment: float = 0.0
    summary_vi: str = "Không phát hiện bẫy chia cổ tức giấy hay tin xấu bất thường"


class MacroAssetTick(BaseModel):
    code: str
    label_vi: str
    last_value: float = 0.0
    change_1d_pct: float = 0.0
    change_5d_pct: float = 0.0


class InterMarketMacroCompass(BaseModel):
    as_of: str = ""
    sp500: MacroAssetTick = MacroAssetTick(code="SP500", label_vi="S&P 500 Mỹ")
    dxy: MacroAssetTick = MacroAssetTick(code="DXY", label_vi="Chỉ số USD (DXY)")
    brent_oil: MacroAssetTick = MacroAssetTick(code="BRENT", label_vi="Dầu Thô Brent")
    usdvnd: MacroAssetTick = MacroAssetTick(code="USDVND", label_vi="Tỷ giá USD/VND")
    vn30f_price: float = 0.0
    vn30f_basis_pts: float = 0.0
    vn30f_change_pct: float = 0.0
    morning_bull_trap_warning: bool = False
    global_regime_code: Literal["RISK_ON", "NEUTRAL", "RISK_OFF_DEFENSIVE"] = "NEUTRAL"
    favored_sectors_vi: list[str] = []
    cautioned_sectors_vi: list[str] = []
    summary_vi: str = "Vĩ mô liên thị trường cân bằng"


PAPER_RIGHTS_PATTERNS: tuple[str, ...] = (
    "cổ tức bằng cổ phiếu",
    "phát hành cổ phiếu trả cổ tức",
    "cổ phiếu thưởng",
    "quyền mua cổ phiếu",
    "chào bán cho cổ đông hiện hữu",
    "phát hành thêm cho cổ đông",
    "thực hiện quyền mua",
)

TOXIC_NEWS_PATTERNS: tuple[str, ...] = (
    "khởi tố",
    "bắt tạm giam",
    "đình chỉ giao dịch",
    "hủy niêm yết bắt buộc",
    "buộc hủy niêm yết",
    "cưỡng chế thuế",
    "phong tỏa tài khoản",
    "lỗ kỷ lục",
    "lỗ nặng",
    "âm vốn chủ",
    "cháy nhà máy",
)

POSITIVE_CATALYST_PATTERNS: tuple[str, ...] = (
    "lãi đột biến",
    "lợi nhuận đột biến",
    "lãi kỷ lục",
    "lợi nhuận gấp",
    "vượt kế hoạch năm",
    "trúng thầu",
    "ký hợp đồng lớn",
    "thoái vốn nhà nước",
    "lãi ròng tăng mạnh",
)


class MacroEventTapeService:
    def __init__(self, state_store: SQLiteStateStore | None = None) -> None:
        self.state_store = state_store
        self._tape_cache: dict[str, tuple[float, ActiveTapeAudit]] = {}
        self._event_cache: dict[str, tuple[float, TickerEventCatalystShield, list[dict[str, str]]]] = {}
        self._macro_cache: tuple[float, InterMarketMacroCompass | None] = (0.0, None)

    def inspect_active_tape_sync(
        self,
        symbol: str,
        resting_whale_asymmetry: float = 1.0,
        resting_obi_3lvl: float = 0.0,
    ) -> ActiveTapeAudit:
        sym = symbol.upper().strip()
        now_s = time.time()
        cached = self._tape_cache.get(sym)
        if cached is not None and (now_s - cached[0]) < 25.0:
            return cached[1]

        now_ict = datetime.now(tz=ICT_TZ)
        in_market_hours = now_ict.weekday() < 5 and (9 <= now_ict.hour <= 15)
        if not in_market_hours:
            idle_res = ActiveTapeAudit(symbol=sym)
            self._tape_cache[sym] = (now_s, idle_res)
            return idle_res

        poc_px = 0.0
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                eq = vnstock.Market(source="dnse").equity(sym)
                trades_df = eq.trades()
                try:
                    vp_df = eq.volume_profile()
                    if vp_df is not None and not vp_df.empty:
                        p_col = next((c for c in vp_df.columns if "price" in str(c).lower()), None)
                        v_col = next((c for c in vp_df.columns if "vol" in str(c).lower()), None)
                        if p_col and v_col:
                            idx_max = vp_df[v_col].astype(float).idxmax()
                            raw_poc = float(vp_df.loc[idx_max, p_col])
                            poc_px = raw_poc * 1000.0 if 0 < raw_poc < 1000.0 else raw_poc
                except Exception:
                    poc_px = 0.0

            if trades_df is None or trades_df.empty:
                res = ActiveTapeAudit(symbol=sym, poc_price_vnd=round(poc_px, 0))
                self._tape_cache[sym] = (now_s, res)
                return res

            vol_col = next((c for c in trades_df.columns if str(c).lower() in ("volume", "match_vol", "vol", "q")), None)
            px_col = next((c for c in trades_df.columns if str(c).lower() in ("price", "match_price", "p")), None)
            side_col = next((c for c in trades_df.columns if str(c).lower() in ("side", "match_type", "type", "action")), None)
            if not vol_col or not px_col:
                res = ActiveTapeAudit(symbol=sym, poc_price_vnd=round(poc_px, 0))
                self._tape_cache[sym] = (now_s, res)
                return res

            vols = trades_df[vol_col].astype(float).to_numpy()
            pxs_raw = trades_df[px_col].astype(float).to_numpy()
            med_p = float(np.median(pxs_raw)) if len(pxs_raw) > 0 else 0.0
            pxs = pxs_raw * 1000.0 if (0 < med_p < 1000.0) else pxs_raw

            if side_col:
                sides_raw = trades_df[side_col].astype(str).str.upper().str.strip().to_numpy()
                is_buy = np.array([s in ("B", "BUY", "BU", "MUA", "ACTIVE_BUY") for s in sides_raw], dtype=bool)
                is_sell = np.array([s in ("S", "SELL", "SD", "BAN", "ACTIVE_SELL") for s in sides_raw], dtype=bool)
            else:
                diffs = np.diff(pxs, prepend=pxs[0])
                is_buy = diffs >= 0
                is_sell = diffs < 0

            bu_vol = float(np.sum(vols[is_buy]))
            sd_vol = float(np.sum(vols[is_sell]))
            tot_vol = float(np.sum(vols))
            dir_vol = bu_vol + sd_vol
            bu_pct = (bu_vol / dir_vol * 100.0) if dir_vol > 0 else 50.0

            trade_vals = vols * pxs
            shark_thr = 150_000_000.0
            shark_bu = int(np.sum(is_buy & (trade_vals >= shark_thr)))
            shark_sd = int(np.sum(is_sell & (trade_vals >= shark_thr)))

            spoof_trap = bool(
                tot_vol >= 15_000.0
                and (
                    (resting_whale_asymmetry >= 1.35 and resting_obi_3lvl >= 0.12 and bu_pct <= 34.0)
                    or (bu_pct <= 28.0 and shark_sd >= shark_bu + 2)
                )
            )
            ceil_ign = bool(tot_vol >= 20_000.0 and bu_pct >= 68.0 and shark_bu >= shark_sd)

            if spoof_trap:
                adj = -18.0
                sum_vi = (
                    f"CẢNH BÁO SPOOFING KÊ LỆNH ẢO: Sổ chờ kê mua nhưng khớp thật Mua chủ động chỉ {bu_pct:.0f}% "
                    f"(Lô lớn Cá mập Bán {shark_sd} vs Mua {shark_bu}) — Chặn mua!"
                )
            elif ceil_ign:
                adj = 3.8
                sum_vi = (
                    f"Băng khớp lệnh CƯỚP HÀNG MẠNH: Mua chủ động [BU] chiếm {bu_pct:.1f}% "
                    f"({shark_bu} lô Cá mập ăn thẳng dư bán"
                    + (f" · POC {poc_px:,.0f}đ)" if poc_px > 0 else ")")
                )
            elif bu_pct >= 58.0:
                adj = 1.8
                sum_vi = f"Tiền thật ăn lên chủ động [BU {bu_pct:.0f}%] · Lô lớn Mua {shark_bu} / Bán {shark_sd}"
            elif bu_pct <= 38.0 and tot_vol >= 10_000.0:
                adj = -3.2
                sum_vi = f"Áp lực Bán chủ động [SD {100.0 - bu_pct:.0f}%] lấn át trên băng khớp lệnh"
            else:
                adj = 0.0
                sum_vi = f"Khớp lệnh chủ động cân bằng [BU {bu_pct:.0f}% / SD {100.0 - bu_pct:.0f}%]"

            audit = ActiveTapeAudit(
                symbol=sym,
                tape_available=True,
                matched_trades_count=len(vols),
                total_matched_vol=round(tot_vol, 0),
                active_buy_vol=round(bu_vol, 0),
                active_sell_vol=round(sd_vol, 0),
                active_buy_pct=round(bu_pct, 1),
                shark_buy_prints=shark_bu,
                shark_sell_prints=shark_sd,
                poc_price_vnd=round(poc_px, 0),
                spoofing_trap_detected=spoof_trap,
                ceiling_ignition_tape=ceil_ign,
                score_adjustment=round(adj, 2),
                summary_vi=sum_vi,
            )
            self._tape_cache[sym] = (now_s, audit)
            return audit
        except Exception:
            fallback = ActiveTapeAudit(symbol=sym, poc_price_vnd=round(poc_px, 0))
            self._tape_cache[sym] = (now_s, fallback)
            return fallback

    def fetch_ticker_news_and_event_shield_sync(
        self,
        symbol: str,
        company_name: str = "",
    ) -> tuple[TickerEventCatalystShield, list[dict[str, str]]]:
        sym = symbol.upper().strip()
        now_s = time.time()
        cached = self._event_cache.get(sym)
        if cached is not None and (now_s - cached[0]) < 1800.0:
            return cached[1], cached[2]

        q_str = quote_plus(f'"{sym}" cổ phiếu when:10d')
        rss_url = f"https://news.google.com/rss/search?q={q_str}&hl=vi&gl=VN&ceid=VN:vi"
        news_list: list[dict[str, str]] = []

        try:
            with httpx.Client(timeout=3.8, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
                resp = client.get(rss_url)
                if resp.status_code == 200 and resp.text:
                    root = ET.fromstring(resp.text)
                    sym_pat = re.compile(rf"\b{re.escape(sym.lower())}\b")
                    for item in root.findall(".//item")[:14]:
                        raw_title = html.unescape(item.findtext("title") or "").strip()
                        raw_pub = (item.findtext("pubDate") or "").strip()
                        raw_link = (item.findtext("link") or "").strip()
                        src_el = item.find("source")
                        src_name = (src_el.text or "Báo Tài Chính VN").strip() if src_el is not None else "Báo Tài Chính VN"
                        low_t = raw_title.lower()
                        if not raw_title:
                            continue
                        if sym_pat.search(low_t) or (company_name and len(company_name) >= 5 and company_name.lower() in low_t):
                            news_list.append(
                                {
                                    "source": src_name,
                                    "title": raw_title,
                                    "summary": raw_title,
                                    "published_at": raw_pub,
                                    "url": raw_link,
                                }
                            )
        except Exception:
            news_list = []

        paper_trap = False
        toxic_hit = False
        pos_hit = False
        matched_reason = ""
        latest_hl = news_list[0]["title"] if news_list else ""

        for item in news_list[:8]:
            tl = item["title"].lower()
            if any(p in tl for p in TOXIC_NEWS_PATTERNS):
                toxic_hit = True
                matched_reason = f"Tin rủi ro trọng yếu: {item['title'][:110]}"
                break
            has_paper_kw = any(p in tl for p in PAPER_RIGHTS_PATTERNS)
            has_upcoming_kw = any(k in tl for k in ("sắp", "chốt danh sách", "không hưởng quyền", "ngày đăng ký cuối cùng", "chuẩn bị", "triển khai"))
            if has_paper_kw and has_upcoming_kw:
                paper_trap = True
                matched_reason = f"Tránh giam vốn cổ tức giấy/quyền mua: {item['title'][:110]}"
                break
            if any(p in tl for p in POSITIVE_CATALYST_PATTERNS):
                pos_hit = True
                if not matched_reason:
                    matched_reason = item["title"][:110]

        hard_blk = toxic_hit or paper_trap
        if toxic_hit:
            adj = -35.0
            sum_vi = matched_reason
        elif paper_trap:
            adj = -28.0
            sum_vi = matched_reason
        elif pos_hit:
            adj = 2.8
            sum_vi = f"Xúc tác tin tích cực: {matched_reason}"
        elif latest_hl:
            adj = 0.0
            sum_vi = f"Tin mới ({len(news_list)} bài): {latest_hl[:95]}"
        else:
            adj = 0.0
            sum_vi = "Không có tin xấu hay lịch chốt quyền chia cổ tức giấy trong 10 ngày qua"

        shield = TickerEventCatalystShield(
            symbol=sym,
            headlines_checked=len(news_list),
            latest_headline_vi=latest_hl[:140],
            ex_rights_paper_trap=paper_trap,
            toxic_news_veto=toxic_hit,
            positive_catalyst_detected=pos_hit,
            hard_blocked=hard_blk,
            block_reason_vi=matched_reason if hard_blk else "",
            score_adjustment=round(adj, 2),
            summary_vi=sum_vi,
        )
        self._event_cache[sym] = (now_s, shield, news_list)
        return shield, news_list

    def _fetch_yahoo_tick(self, client: httpx.Client, yh_sym: str, code: str, label_vi: str) -> MacroAssetTick:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yh_sym}?interval=1d&range=7d"
        try:
            r = client.get(url)
            if r.status_code != 200:
                return MacroAssetTick(code=code, label_vi=label_vi)
            res = ((r.json().get("chart") or {}).get("result") or [None])[0] or {}
            closes_raw = (((res.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
            closes = [float(x) for x in closes_raw if x is not None and float(x) > 0]
            if not closes:
                return MacroAssetTick(code=code, label_vi=label_vi)
            last_v = closes[-1]
            c1 = ((last_v - closes[-2]) / closes[-2] * 100.0) if len(closes) >= 2 else 0.0
            c5 = ((last_v - closes[0]) / closes[0] * 100.0) if len(closes) >= 2 else 0.0
            return MacroAssetTick(
                code=code,
                label_vi=label_vi,
                last_value=round(last_v, 2),
                change_1d_pct=round(c1, 2),
                change_5d_pct=round(c5, 2),
            )
        except Exception:
            return MacroAssetTick(code=code, label_vi=label_vi)

    def fetch_intermarket_macro_compass_sync(
        self,
        vn30f_price: float = 0.0,
        vn30f_basis: float = 0.0,
        force: bool = False,
    ) -> InterMarketMacroCompass:
        now_s = time.time()
        c_ts, c_val = self._macro_cache
        if not force and c_val is not None and (now_s - c_ts) < 600.0:
            return c_val

        headers = {"User-Agent": "Mozilla/5.0"}
        from concurrent.futures import ThreadPoolExecutor

        def _get_yh(args: tuple[str, str, str]) -> MacroAssetTick:
            with httpx.Client(timeout=3.2, headers=headers) as c_yh:
                return self._fetch_yahoo_tick(c_yh, args[0], args[1], args[2])

        with ThreadPoolExecutor(max_workers=4) as pool:
            sp500, dxy, brent, usdvnd = list(
                pool.map(
                    _get_yh,
                    [
                        ("%5EGSPC", "SP500", "S&P 500 Mỹ"),
                        ("DX-Y.NYB", "DXY", "Chỉ số USD (DXY)"),
                        ("BZ=F", "BRENT", "Dầu Thô Brent"),
                        ("VND=X", "USDVND", "Tỷ giá USD/VND"),
                    ],
                )
            )

        with httpx.Client(timeout=3.2, headers=headers) as client:

            f_px = vn30f_price
            f_chg = 0.0
            if f_px <= 0:
                try:
                    t1 = int(now_s)
                    t0 = t1 - 5 * 86400
                    rf = client.get(
                        f"https://services.entrade.com.vn/chart-api/v2/ohlcs/derivative?from={t0}&to={t1}&symbol=VN30F1M&resolution=1D"
                    )
                    if rf.status_code == 200:
                        cs = rf.json().get("c") or []
                        if cs:
                            f_px = float(cs[-1])
                            if len(cs) >= 2 and float(cs[-2]) > 0:
                                f_chg = (f_px - float(cs[-2])) / float(cs[-2]) * 100.0
                except Exception:
                    f_px = vn30f_price

        favored: list[str] = []
        cautioned: list[str] = []
        if brent.change_1d_pct >= 1.6 or brent.change_5d_pct >= 3.0:
            favored.append("Dầu khí & Năng lượng (Dầu Brent tăng mạnh)")
        if dxy.change_5d_pct >= 0.6 or usdvnd.change_5d_pct >= 0.35:
            favored.append("Xuất khẩu, Thủy sản, Dệt may, Công nghệ IT (Hưởng lợi USD cao)")
            cautioned.append("Bất động sản vay nợ cao (Áp lực tỷ giá DXY)")
        if sp500.change_1d_pct >= 0.6 and dxy.change_1d_pct <= 0.2:
            favored.append("Chứng khoán, Ngân hàng & Khu công nghiệp (Dòng tiền Risk-On)")

        bull_trap_warn = bool(
            (f_chg <= -0.65 or vn30f_basis <= -9.5)
            or (sp500.change_1d_pct <= -1.6 and dxy.change_1d_pct >= 0.5)
        )
        if bull_trap_warn:
            regime: Literal["RISK_ON", "NEUTRAL", "RISK_OFF_DEFENSIVE"] = "RISK_OFF_DEFENSIVE"
        elif sp500.change_1d_pct >= 0.5 and f_chg >= -0.15:
            regime = "RISK_ON"
        else:
            regime = "NEUTRAL"

        sum_vi = (
            f"S&P500 {sp500.change_1d_pct:+.2f}% · DXY {dxy.last_value:.2f} ({dxy.change_1d_pct:+.2f}%) · "
            f"Dầu Brent {brent.last_value:.1f}$ ({brent.change_1d_pct:+.2f}%) · USD/VND {usdvnd.last_value:,.0f} · "
            f"VN30F1M {f_px:,.1f} ({f_chg:+.2f}%)"
            + (" — CẢNH BÁO PHÒNG THỦ BULL-TRAP ĐẦU SÁNG!" if bull_trap_warn else " — Thuận lợi săn cổ phiếu mạnh!")
        )

        compass = InterMarketMacroCompass(
            as_of=datetime.now(tz=ICT_TZ).isoformat(),
            sp500=sp500,
            dxy=dxy,
            brent_oil=brent,
            usdvnd=usdvnd,
            vn30f_price=round(f_px, 1),
            vn30f_basis_pts=round(vn30f_basis, 2),
            vn30f_change_pct=round(f_chg, 2),
            morning_bull_trap_warning=bull_trap_warn,
            global_regime_code=regime,
            favored_sectors_vi=favored,
            cautioned_sectors_vi=cautioned,
            summary_vi=sum_vi,
        )
        self._macro_cache = (now_s, compass)
        if self.state_store is not None:
            try:
                self.state_store.set_kv("v13_macro_compass", json.dumps(compass.model_dump(mode="json")))
            except Exception:
                pass
        return compass

    def sector_macro_adjustment(self, symbol: str, sector_name: str, compass: InterMarketMacroCompass) -> float:
        sym = symbol.upper()
        sec_low = sector_name.lower()
        adj = 0.0
        oil_syms = {"PVD", "PVS", "BSR", "PLX", "OIL", "GAS", "PVT", "PVC"}
        usd_export_syms = {"FPT", "CMG", "VHC", "ANV", "IDI", "FMC", "TNG", "MSH", "GMD", "HAH", "VOS", "DGC"}
        if (sym in oil_syms or "dầu" in sec_low or "năng lượng" in sec_low) and (
            compass.brent_oil.change_1d_pct >= 1.5 or compass.brent_oil.change_5d_pct >= 3.0
        ):
            adj += 2.6
        if (sym in usd_export_syms or "thủy sản" in sec_low or "dệt" in sec_low or "công nghệ" in sec_low) and (
            compass.dxy.change_5d_pct >= 0.5 or compass.usdvnd.change_5d_pct >= 0.3
        ):
            adj += 1.8
        if "bất động sản" in sec_low and compass.dxy.change_5d_pct >= 0.8 and compass.usdvnd.change_5d_pct >= 0.4:
            adj -= 1.5
        if compass.morning_bull_trap_warning:
            adj -= 2.0
        return round(adj, 2)


GLOBAL_MACRO_EVENT_TAPE = MacroEventTapeService()
