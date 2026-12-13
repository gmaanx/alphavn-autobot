import hashlib
import hmac
import time

from fastapi import Request, WebSocket

SESSION_COOKIE_NAME = "alphavn_session"


def _signing_key(password: str) -> bytes:
    return hashlib.sha256(f"alphavn-cloud-gate::{password}".encode("utf-8")).digest()


def verify_access_password(candidate: str, configured: str) -> bool:
    clean_cfg = configured.strip()
    if not clean_cfg:
        return True
    return hmac.compare_digest(candidate.encode("utf-8"), clean_cfg.encode("utf-8"))


def build_session_token(password: str, ttl_hours: int = 24) -> str:
    expires_epoch = int(time.time()) + max(1, ttl_hours) * 3600
    payload = f"v1.{expires_epoch}"
    sig = hmac.new(_signing_key(password.strip()), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str, password: str) -> bool:
    clean_cfg = password.strip()
    if not clean_cfg:
        return True
    if not token or token.count(".") != 2:
        return False
    version, exp_str, provided_sig = token.split(".", 2)
    if version != "v1":
        return False
    try:
        expires_epoch = int(exp_str)
    except ValueError:
        return False
    if int(time.time()) >= expires_epoch:
        return False
    expected_sig = hmac.new(
        _signing_key(clean_cfg),
        f"{version}.{exp_str}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected_sig)


def extract_request_token(request: Request) -> str:
    auth_hdr = request.headers.get("authorization", "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    custom_hdr = request.headers.get("x-alphavn-token", "").strip()
    if custom_hdr:
        return custom_hdr
    cookie_tok = request.cookies.get(SESSION_COOKIE_NAME, "").strip()
    return cookie_tok


def extract_ws_token(websocket: WebSocket) -> str:
    q_tok = websocket.query_params.get("token", "").strip()
    if q_tok:
        return q_tok
    return websocket.cookies.get(SESSION_COOKIE_NAME, "").strip()


def compute_sovereign_hmac(secret: str, ts_str: str, method: str, path: str) -> str:
    msg = f"sovereign:{ts_str}:{method.upper()}:{path}"
    return hmac.new(secret.strip().encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_sovereign_hmac(request: Request, dnse_secret: str, max_skew_seconds: int = 120) -> bool:
    clean_secret = (dnse_secret or "").strip()
    if not clean_secret:
        return False
    ts_hdr = request.headers.get("x-sovereign-ts", "").strip()
    sig_hdr = request.headers.get("x-sovereign-sig", "").strip()
    if not ts_hdr or not sig_hdr:
        return False
    try:
        ts_val = int(ts_hdr)
    except ValueError:
        return False
    if abs(int(time.time()) - ts_val) > max_skew_seconds:
        return False
    expected = compute_sovereign_hmac(clean_secret, ts_hdr, request.method, request.url.path)
    return hmac.compare_digest(sig_hdr, expected)
