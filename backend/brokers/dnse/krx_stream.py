import asyncio
from datetime import datetime
import json
import time
from typing import Any
import uuid

from pydantic import BaseModel
import websockets

from backend.core.vn_rules import ICT_TZ


def _encode_mqtt_remaining_length(length: int) -> bytes:
    out = bytearray()
    val = length
    while True:
        encoded = val % 128
        val //= 128
        if val > 0:
            encoded |= 128
        out.append(encoded)
        if val <= 0:
            break
    return bytes(out)


def _encode_mqtt_utf8(text: str) -> bytes:
    raw = text.encode("utf-8")
    return len(raw).to_bytes(2, "big") + raw


def build_mqtt_connect_packet(client_id: str, username: str = "", password: str = "", keepalive: int = 45) -> bytes:
    var_hdr = bytearray()
    var_hdr.extend(_encode_mqtt_utf8("MQTT"))
    var_hdr.append(4)
    flags = 0x02
    payload = bytearray()
    payload.extend(_encode_mqtt_utf8(client_id))
    if username:
        flags |= 0x80
        payload.extend(_encode_mqtt_utf8(username))
    if password:
        flags |= 0x40
        payload.extend(_encode_mqtt_utf8(password))
    var_hdr.append(flags)
    var_hdr.extend(int(keepalive).to_bytes(2, "big"))
    body = bytes(var_hdr) + bytes(payload)
    return bytes([0x10]) + _encode_mqtt_remaining_length(len(body)) + body


def build_mqtt_subscribe_packet(packet_id: int, topics: list[str]) -> bytes:
    var_hdr = int(packet_id).to_bytes(2, "big")
    payload = bytearray()
    for t in topics:
        payload.extend(_encode_mqtt_utf8(t))
        payload.append(0)
    body = var_hdr + bytes(payload)
    return bytes([0x82]) + _encode_mqtt_remaining_length(len(body)) + body


def decode_mqtt_publish_packet(packet: bytes) -> tuple[str, bytes] | None:
    if len(packet) < 4:
        return None
    pkt_type = (packet[0] & 0xF0) >> 4
    if pkt_type != 3:
        return None
    qos = (packet[0] & 0x06) >> 1
    idx = 1
    mult = 1
    rem_len = 0
    while idx < len(packet):
        b = packet[idx]
        rem_len += (b & 127) * mult
        idx += 1
        if (b & 128) == 0:
            break
        mult *= 128
    if idx + 2 > len(packet):
        return None
    t_len = int.from_bytes(packet[idx : idx + 2], "big")
    idx += 2
    if idx + t_len > len(packet):
        return None
    topic = packet[idx : idx + t_len].decode("utf-8", errors="ignore")
    idx += t_len
    if qos > 0:
        idx += 2
    if idx > len(packet):
        return None
    return topic, packet[idx:]


def _norm_krx_px(raw_val: Any) -> float:
    try:
        v = float(raw_val or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if 0.0 < v < 500.0:
        return round(v * 1000.0, 2)
    return round(v, 2)


class KRXBoardQuote(BaseModel):
    symbol: str
    last_price_vnd: float = 0.0
    ref_price_vnd: float = 0.0
    ceiling_price_vnd: float = 0.0
    floor_price_vnd: float = 0.0
    high_vnd: float = 0.0
    low_vnd: float = 0.0
    vwap_vnd: float = 0.0
    volume_today: float = 0.0
    g1_bid_1_vnd: float = 0.0
    g1_bid_1_vol: float = 0.0
    g1_ask_1_vnd: float = 0.0
    g1_ask_1_vol: float = 0.0
    g4_bid_1_vnd: float = 0.0
    g4_bid_1_vol: float = 0.0
    g4_ask_1_vnd: float = 0.0
    g4_ask_1_vol: float = 0.0
    updated_epoch_s: float = 0.0


class DNSEKRXMarketStream:
    def __init__(self, wss_url: str = "wss://datafeed-lts-krx.dnse.com.vn/wss") -> None:
        self.wss_url = wss_url
        self._quotes: dict[str, KRXBoardQuote] = {}
        self._connected: bool = False
        self._jwt_token: str = ""
        self._investor_id: str = ""
        self._subscribed_symbols: set[str] = set()
        self._task: asyncio.Task[None] | None = None

    @property
    def is_connected(self) -> bool:
        return self._connected

    def configure_auth(self, investor_id: str, jwt_token: str) -> None:
        self._investor_id = (investor_id or "").strip()
        self._jwt_token = (jwt_token or "").strip()

    def get_quote(self, symbol: str, max_age_s: float = 30.0) -> KRXBoardQuote | None:
        q = self._quotes.get(symbol.upper().strip())
        if q is None:
            return None
        if max_age_s > 0 and (time.time() - q.updated_epoch_s) > max_age_s:
            return None
        return q

    def ingest_krx_message(self, topic: str, payload: dict[str, Any]) -> KRXBoardQuote | None:
        sym = str(payload.get("symbol") or "").upper().strip()
        if not sym and "/" in topic:
            tail = topic.rsplit("/", 1)[-1].upper().strip()
            if 3 <= len(tail) <= 10:
                sym = tail
        if not sym:
            return None
        q = self._quotes.get(sym) or KRXBoardQuote(symbol=sym)
        low_topic = topic.lower()
        is_oddlot = "oddlot" in low_topic or str(payload.get("boardId") or "").upper() == "G4"

        if "tick" in low_topic and not is_oddlot:
            px = _norm_krx_px(payload.get("matchPrice") or payload.get("price"))
            if px > 0:
                q.last_price_vnd = px
                q.high_vnd = max(q.high_vnd, px) if q.high_vnd > 0 else px
                q.low_vnd = min(q.low_vnd, px) if q.low_vnd > 0 else px
            tot_v = float(payload.get("totalVolumeTraded") or payload.get("accumulatedVolume") or 0.0)
            if tot_v > 0:
                q.volume_today = tot_v
        else:
            ref_p = _norm_krx_px(payload.get("referencePrice") or payload.get("basicPrice"))
            ceil_p = _norm_krx_px(payload.get("ceilingPrice") or payload.get("highLimitPrice"))
            flr_p = _norm_krx_px(payload.get("floorPrice") or payload.get("lowLimitPrice"))
            if ref_p > 0:
                q.ref_price_vnd = ref_p
            if ceil_p > 0:
                q.ceiling_price_vnd = ceil_p
            if flr_p > 0:
                q.floor_price_vnd = flr_p

            bids = payload.get("bid") or payload.get("bidPrices") or []
            asks = payload.get("offer") or payload.get("ask") or payload.get("askPrices") or []
            b1_px = _norm_krx_px(bids[0].get("price")) if bids and isinstance(bids[0], dict) else _norm_krx_px(payload.get("bestBidPrice") or payload.get("bidPrice1"))
            b1_v = float(bids[0].get("qtty") or bids[0].get("volume") or 0.0) if bids and isinstance(bids[0], dict) else float(payload.get("bestBidQtty") or payload.get("bidVol1") or 0.0)
            a1_px = _norm_krx_px(asks[0].get("price")) if asks and isinstance(asks[0], dict) else _norm_krx_px(payload.get("bestOfferPrice") or payload.get("askPrice1"))
            a1_v = float(asks[0].get("qtty") or asks[0].get("volume") or 0.0) if asks and isinstance(asks[0], dict) else float(payload.get("bestOfferQtty") or payload.get("askVol1") or 0.0)

            if is_oddlot:
                q.g4_bid_1_vnd = b1_px
                q.g4_bid_1_vol = b1_v
                q.g4_ask_1_vnd = a1_px
                q.g4_ask_1_vol = a1_v
            else:
                q.g1_bid_1_vnd = b1_px
                q.g1_bid_1_vol = b1_v
                q.g1_ask_1_vnd = a1_px
                q.g1_ask_1_vol = a1_v
                m_px = _norm_krx_px(payload.get("matchPrice") or payload.get("lastPrice"))
                if m_px > 0:
                    q.last_price_vnd = m_px

        q.updated_epoch_s = time.time()
        self._quotes[sym] = q
        return q

    def ensure_background_stream(self, symbols: list[str]) -> None:
        for s in symbols[:120]:
            clean_s = s.upper().strip()
            if clean_s and clean_s != "VNINDEX":
                self._subscribed_symbols.add(clean_s)
        if not self._jwt_token:
            return
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._stream_loop())

    async def stop(self) -> None:
        self._connected = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _stream_loop(self) -> None:
        while self._jwt_token:
            try:
                client_id = f"alphavn-krx-{uuid.uuid4().hex[:10]}"
                async with websockets.connect(
                    self.wss_url,
                    subprotocols=["mqtt"],
                    ping_interval=25.0,
                    open_timeout=5.0,
                    close_timeout=2.0,
                ) as ws:
                    await ws.send(build_mqtt_connect_packet(client_id, self._investor_id or "dnse", self._jwt_token))
                    ack = await asyncio.wait_for(ws.recv(), timeout=4.0)
                    if not isinstance(ack, (bytes, bytearray)) or len(ack) < 4 or ack[0] != 0x20 or ack[3] != 0x00:
                        self._connected = False
                        await asyncio.sleep(30.0)
                        continue
                    self._connected = True
                    syms = sorted(self._subscribed_symbols)[:80]
                    topics: list[str] = []
                    for sym in syms:
                        topics.append(f"plaintext/quotes/krx/mdds/tick/v1/roundlot/symbol/{sym}")
                        topics.append(f"plaintext/quotes/krx/mdds/topprice/v1/roundlot/symbol/{sym}")
                        topics.append(f"plaintext/quotes/krx/mdds/topprice/v1/oddlot/symbol/{sym}")
                    for chunk_idx in range(0, len(topics), 24):
                        pkt = build_mqtt_subscribe_packet(chunk_idx + 1, topics[chunk_idx : chunk_idx + 24])
                        await ws.send(pkt)
                    last_ping = datetime.now(tz=ICT_TZ).timestamp()
                    while True:
                        raw_msg = await asyncio.wait_for(ws.recv(), timeout=35.0)
                        if isinstance(raw_msg, (bytes, bytearray)):
                            decoded = decode_mqtt_publish_packet(bytes(raw_msg))
                            if decoded is not None:
                                top_str, body_bytes = decoded
                                try:
                                    js = json.loads(body_bytes.decode("utf-8", errors="ignore"))
                                    if isinstance(js, dict):
                                        self.ingest_krx_message(top_str, js)
                                except Exception:
                                    pass
                        now_s = datetime.now(tz=ICT_TZ).timestamp()
                        if now_s - last_ping >= 25.0:
                            await ws.send(bytes([0xC0, 0x00]))
                            last_ping = now_s
            except asyncio.CancelledError:
                self._connected = False
                break
            except Exception:
                self._connected = False
                await asyncio.sleep(20.0)
