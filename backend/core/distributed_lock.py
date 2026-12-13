import base64
from datetime import datetime
import hashlib
import hmac
import json
import os
import socket
from typing import Any

from cryptography.fernet import Fernet
import httpx

from backend.config import Settings
from backend.core.vn_rules import ICT_TZ


PRIMARY_LOCK_KEY = "alphavn:primary_lock"
PRIMARY_LAST_SEEN_KEY = "alphavn:primary_last_seen"
ENCRYPTED_TRADING_TOKEN_KEY = "alphavn:dnse_trading_token_session"


def _derive_fernet_key(secret_material: str) -> bytes:
    seed = (secret_material or "alphavn_default_session_seed_v23").encode("utf-8")
    digest = hmac.new(b"alphavn_v23_token_sync", seed, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest)


class DistributedHeartbeatLock:
    def __init__(self, settings: Settings, host_id: str | None = None) -> None:
        self.settings = settings
        self.rest_url = (settings.upstash_redis_rest_url or os.getenv("UPSTASH_REDIS_REST_URL", "")).strip().rstrip("/")
        self.rest_token = (settings.upstash_redis_rest_token or os.getenv("UPSTASH_REDIS_REST_TOKEN", "")).strip()
        self.host_id = host_id or f"{socket.gethostname()}:{os.getpid()}"
        secret_seed = settings.dnse_api_secret or settings.dnse_api_key or "alphavn_v23"
        self._fernet = Fernet(_derive_fernet_key(secret_seed))
        self._hmac_key = hashlib.sha256(secret_seed.encode("utf-8")).digest()

    @property
    def is_configured(self) -> bool:
        return bool(self.rest_url and self.rest_token)

    def encrypt_trading_token_payload(self, token: str, expires_epoch: float) -> str:
        payload_str = json.dumps({"token": token, "expires_epoch": round(float(expires_epoch), 2)}, separators=(",", ":"))
        sig = hmac.new(self._hmac_key, payload_str.encode("utf-8"), hashlib.sha256).hexdigest()
        envelope = json.dumps({"body": payload_str, "hmac": sig}, separators=(",", ":"))
        return self._fernet.encrypt(envelope.encode("utf-8")).decode("ascii")

    def decrypt_trading_token_payload(self, encrypted_blob: str) -> tuple[str, float] | None:
        try:
            raw_env = self._fernet.decrypt(encrypted_blob.encode("ascii")).decode("utf-8")
            env_obj = json.loads(raw_env)
            body_str = str(env_obj.get("body") or "")
            sig_hex = str(env_obj.get("hmac") or "")
            expected_sig = hmac.new(self._hmac_key, body_str.encode("utf-8"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig_hex, expected_sig):
                return None
            parsed = json.loads(body_str)
            tok = str(parsed.get("token") or "").strip()
            exp_ep = float(parsed.get("expires_epoch") or 0.0)
            if not tok or exp_ep <= datetime.now(tz=ICT_TZ).timestamp():
                return None
            return tok, exp_ep
        except Exception:
            return None

    async def _exec_upstash(self, command: list[str]) -> Any:
        if not self.is_configured:
            return None
        headers = {
            "Authorization": f"Bearer {self.rest_token}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.post(self.rest_url, headers=headers, json=command)
            resp.raise_for_status()
            data = resp.json()
            return data.get("result") if isinstance(data, dict) else None

    async def acquire_or_refresh_primary_lock(
        self,
        ttl_seconds: int = 90,
        trading_token: str = "",
        trading_token_expires_epoch: float = 0.0,
    ) -> bool:
        if not self.is_configured:
            return False
        now_ict = datetime.now(tz=ICT_TZ)
        hb_json = json.dumps(
            {
                "host_id": self.host_id,
                "epoch_s": round(now_ict.timestamp(), 2),
                "iso": now_ict.isoformat(),
            },
            separators=(",", ":"),
        )
        try:
            await self._exec_upstash(["SET", PRIMARY_LOCK_KEY, hb_json, "EX", str(max(15, int(ttl_seconds)))])
            await self._exec_upstash(["SET", PRIMARY_LAST_SEEN_KEY, hb_json, "EX", "86400"])
            if trading_token and trading_token_expires_epoch > now_ict.timestamp() + 30.0:
                ttl_tok = max(60, int(trading_token_expires_epoch - now_ict.timestamp()))
                enc_tok = self.encrypt_trading_token_payload(trading_token, trading_token_expires_epoch)
                await self._exec_upstash(["SET", ENCRYPTED_TRADING_TOKEN_KEY, enc_tok, "EX", str(ttl_tok)])
            return True
        except Exception:
            return False

    async def inspect_primary_heartbeat_age(self) -> tuple[bool, float | None, dict[str, Any]]:
        if not self.is_configured:
            return False, None, {}
        now_ep = datetime.now(tz=ICT_TZ).timestamp()
        try:
            raw_lock = await self._exec_upstash(["GET", PRIMARY_LOCK_KEY])
            if isinstance(raw_lock, str) and raw_lock.strip():
                obj = json.loads(raw_lock)
                age = max(0.0, now_ep - float(obj.get("epoch_s") or now_ep))
                return True, round(age, 2), obj
            raw_last = await self._exec_upstash(["GET", PRIMARY_LAST_SEEN_KEY])
            if isinstance(raw_last, str) and raw_last.strip():
                obj_last = json.loads(raw_last)
                age_last = max(90.1, now_ep - float(obj_last.get("epoch_s") or 0.0))
                return False, round(age_last, 2), obj_last
            return False, 9999.0, {}
        except Exception:
            return True, 0.0, {"degraded_assume_primary_alive": True}

    async def fetch_synced_trading_token(self) -> tuple[str, float] | None:
        if not self.is_configured:
            return None
        try:
            enc_raw = await self._exec_upstash(["GET", ENCRYPTED_TRADING_TOKEN_KEY])
            if not isinstance(enc_raw, str) or not enc_raw.strip():
                return None
            return self.decrypt_trading_token_payload(enc_raw)
        except Exception:
            return None
