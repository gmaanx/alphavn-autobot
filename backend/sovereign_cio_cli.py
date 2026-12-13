import argparse
import json
import os
from pathlib import Path
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from backend.config import get_settings
from backend.core.auth import build_session_token, compute_sovereign_hmac

DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def _build_headers(method: str, full_url: str) -> dict[str, str]:
    settings = get_settings()
    parsed = urllib.parse.urlsplit(full_url)
    path = parsed.path or "/"
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if settings.dnse_api_secret.strip():
        ts_str = str(int(time.time()))
        headers["X-Sovereign-Ts"] = ts_str
        headers["X-Sovereign-Sig"] = compute_sovereign_hmac(settings.dnse_api_secret, ts_str, method, path)
    if settings.app_access_password.strip():
        headers["X-AlphaVN-Token"] = build_session_token(settings.app_access_password, ttl_hours=2)
    return headers


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 25.0,
) -> tuple[int, dict[str, Any]]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url=url, data=body, headers=_build_headers(method, url), method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return int(resp.status), (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        err_raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(err_raw) if err_raw else {"detail": str(exc)}
        except Exception:
            parsed = {"detail": err_raw or str(exc)}
        return int(exc.code), parsed
    except Exception as exc:
        return 0, {"error": str(exc)}


def _load_json_arg(raw_value: str) -> dict[str, Any]:
    cand = Path(raw_value)
    if cand.exists() and cand.is_file():
        return json.loads(cand.read_text(encoding="utf-8"))
    return json.loads(raw_value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sovereign_cio_cli")
    parser.add_argument("--base-url", default=os.getenv("ALPHAVN_BASE_URL", DEFAULT_BASE_URL))
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_brief = sub.add_parser("brief")
    p_brief.add_argument("--refresh", action="store_true")

    p_dir = sub.add_parser("directive")
    p_dir.add_argument("--json", required=True)

    p_d1 = sub.add_parser("decision1")
    p_d1.add_argument("symbol")

    sub.add_parser("scan-now")

    p_paper = sub.add_parser("paper-report")
    p_paper.add_argument("--days", type=int, default=10)
    p_paper.add_argument("--limit", type=int, default=50)
    p_paper.add_argument("--save-file", action="store_true")
    p_paper.add_argument("--scan", action="store_true")

    args = parser.parse_args(argv)
    base = str(args.base_url).rstrip("/")

    if args.cmd == "brief":
        q = "?refresh=true" if args.refresh else ""
        code, data = _http_json("GET", f"{base}/api/v27/sovereign-brief{q}", timeout=30.0)
        print(json.dumps({"http_status": code, "brief": data}, ensure_ascii=False))
        return 0 if code == 200 else 1

    if args.cmd == "directive":
        payload = _load_json_arg(args.json)
        code, data = _http_json("POST", f"{base}/api/v27/sovereign-directive", payload=payload, timeout=30.0)
        print(json.dumps({"http_status": code, "result": data}, ensure_ascii=False))
        return 0 if code == 200 else 1

    if args.cmd == "decision1":
        sym = str(args.symbol).strip().upper()
        code, data = _http_json("GET", f"{base}/api/v27/decision1-audit/{sym}", timeout=20.0)
        print(json.dumps({"http_status": code, "audit": data}, ensure_ascii=False))
        return 0 if code == 200 else 1

    if args.cmd == "scan-now":
        code, data = _http_json("POST", f"{base}/api/autobot/run-now", payload={}, timeout=35.0)
        print(json.dumps({"http_status": code, "cycle": data}, ensure_ascii=False))
        return 0 if code == 200 else 1

    if args.cmd == "paper-report":
        sf = "true" if args.save_file else "false"
        sc = "true" if args.scan else "false"
        url_p = f"{base}/api/v28/paper-shadow/report?days={int(args.days)}&limit={int(args.limit)}&save_file={sf}&force_scan={sc}"
        code, data = _http_json("GET", url_p, timeout=35.0)
        print(json.dumps({"http_status": code, "report": data}, ensure_ascii=False))
        return 0 if code == 200 else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
