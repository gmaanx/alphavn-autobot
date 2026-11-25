import argparse
import base64
from datetime import datetime, timedelta, timezone
from email.utils import formatdate
import hashlib
import hmac
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
import uuid

DNSE_BASE_URL = "https://openapi.dnse.com.vn"
DNSE_API_VERSION = "2026-07-23"
ICT_TZ = timezone(timedelta(hours=7))


def _normalize_base_url(raw: str) -> str:
    cleaned = (raw or "").strip().rstrip("/")
    if not cleaned or "services.entrade.com.vn" in cleaned:
        return DNSE_BASE_URL
    return cleaned


def _sign_headers(
    api_key: str,
    api_secret: str,
    method: str,
    path: str,
    has_body: bool,
) -> dict[str, str]:
    rfc_date = formatdate(usegmt=True)
    nonce = uuid.uuid4().hex
    clean_path = path.split("?", 1)[0]
    signing = f"(request-target): {method.lower()} {clean_path}\ndate: {rfc_date}\nnonce: {nonce}"
    digest = hmac.new(api_secret.encode("utf-8"), signing.encode("utf-8"), hashlib.sha256).digest()
    encoded_sig = quote(base64.b64encode(digest).decode("ascii"), safe="")
    x_sig = (
        f'Signature keyId="{api_key}",algorithm="hmac-sha256",'
        f'headers="(request-target) date",signature="{encoded_sig}",nonce="{nonce}"'
    )
    headers = {
        "x-api-key": api_key,
        "Date": rfc_date,
        "X-Signature": x_sig,
        "version": DNSE_API_VERSION,
        "User-Agent": "AlphaVN-Cloud-OTP/1.0",
    }
    if has_body:
        headers["Content-Type"] = "application/json"
    return headers


def _request_json(
    base_url: str,
    api_key: str,
    api_secret: str,
    method: str,
    path: str,
    payload: dict[str, str] | None = None,
) -> dict[str, object]:
    upper_method = method.upper()
    if payload is not None:
        body_bytes: bytes | None = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    elif upper_method in ("POST", "PUT", "PATCH"):
        body_bytes = b""
    else:
        body_bytes = None
    headers = _sign_headers(api_key, api_secret, upper_method, path, has_body=(payload is not None))
    if body_bytes is not None:
        headers["Content-Length"] = str(len(body_bytes))
    parsed = urlparse(base_url)
    host = parsed.hostname or "openapi.dnse.com.vn"
    port = parsed.port or 443
    try:
        sock = socket.create_connection((host, port), timeout=8)
        sock.close()
    except OSError as exc:
        raise RuntimeError(
            f"KHONG KET NOI DUOC TCP TOI {host}:{port} ({exc}). "
            "Tuong lua DNSE (IP Viet Nam 103.151.242.24) dang chan ket noi tu may chu nuoc ngoai (GitHub Actions US/Azure)."
        ) from exc
    req = Request(f"{base_url}{path}", data=body_bytes, headers=headers, method=upper_method)
    try:
        with urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8").strip()
            return json.loads(raw) if raw else {}
    except HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"DNSE HTTP {exc.code}: {err_body}") from exc


def _send_ntfy(topic_url: str, title: str, message: str) -> None:
    raw = (topic_url or "").strip()
    if not raw:
        return
    full_url = raw.rstrip("/") if raw.startswith(("http://", "https://")) else f"https://ntfy.sh/{raw.strip('/')}"
    parsed = urlparse(full_url)
    parts = [seg for seg in parsed.path.split("/") if seg]
    if parsed.scheme not in ("http", "https") or not parsed.netloc or len(parts) != 1:
        return
    root_url = f"{parsed.scheme}://{parsed.netloc}"
    data = json.dumps(
        {"topic": parts[0], "title": title, "message": message, "priority": 4, "tags": ["key"]},
        ensure_ascii=False,
    ).encode("utf-8")
    req = Request(root_url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=8):
            return
    except Exception:
        return


def _save_trading_token_sqlite(sqlite_path: Path, token: str, ttl_hours: float = 8.0) -> str:
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    now_ict = datetime.now(tz=ICT_TZ)
    exp_ict = now_ict + timedelta(hours=ttl_hours)
    val_json = json.dumps({"token": token.strip(), "expires_at": exp_ict.isoformat()})
    conn = sqlite3.connect(str(sqlite_path), timeout=30.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS system_kv (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO system_kv (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at
            """,
            ("dnse_trading_token_session", val_json, now_ict.isoformat()),
        )
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    return exp_ict.strftime("%H:%M %d/%m/%Y")


def main() -> None:
    parser = argparse.ArgumentParser(description="Instant stdlib DNSE OTP Helper for Cloud")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("send-email")
    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--otp", required=True)
    p_ver.add_argument("--otp-type", default="email_otp", choices=["smart_otp", "email_otp"])
    p_ver.add_argument("--sqlite-path", default="storage/alphavn_state.sqlite3")
    args = parser.parse_args()

    api_key = os.getenv("DNSE_API_KEY", "").strip()
    api_secret = os.getenv("DNSE_API_SECRET", "").strip()
    base_url = _normalize_base_url(os.getenv("DNSE_API_BASE_URL", DNSE_BASE_URL))
    ntfy_url = os.getenv("NTFY_TOPIC_URL", "").strip()

    if not api_key or not api_secret:
        print("Thieu DNSE_API_KEY hoac DNSE_API_SECRET trong GitHub Secrets.", file=sys.stderr)
        sys.exit(1)

    if args.cmd == "send-email":
        _request_json(base_url, api_key, api_secret, "POST", "/registration/send-email-otp")
        msg = "DNSE đã gửi mã OTP 6 số về hộp thư Email đăng ký Entrade X của bạn (hiệu lực 2 phút). Hãy mở Email lấy mã rồi chạy lại Run workflow để mở khóa 8 tiếng!"
        print(msg)
        _send_ntfy(ntfy_url, "[AlphaVN Cloud] Đã gửi mã Email OTP!", msg)
        return

    code = args.otp.strip()
    if not code:
        print("Bo qua xac thuc vi khong nhap ma OTP.")
        return

    resp = _request_json(
        base_url,
        api_key,
        api_secret,
        "POST",
        "/registration/trading-token",
        payload={"otpType": args.otp_type, "passcode": code},
    )
    tok = str(resp.get("trading-token") or resp.get("tradingToken") or resp.get("token") or "").strip()
    if not tok:
        print("DNSE khong tra ve trading-token hop le.", file=sys.stderr)
        sys.exit(1)

    exp_str = _save_trading_token_sqlite(Path(args.sqlite_path), tok, ttl_hours=8.0)
    ok_msg = f"Đã mở khóa thành công phiên giao dịch thật Entrade X trên Cloud (hiệu lực tới {exp_str})!"
    print(ok_msg)
    _send_ntfy(ntfy_url, "[AlphaVN Cloud] Đã Mở Khóa Tự Động 8 Tiếng!", ok_msg)


if __name__ == "__main__":
    main()
