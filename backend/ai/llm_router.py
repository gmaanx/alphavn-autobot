import asyncio
from datetime import datetime
import json
import re
import time
from typing import Any

from google import genai
import httpx

from backend.ai.context_builder import sanitize_outbound_payload
from backend.ai.schemas import (
    AIDecisionVerdict,
    SanitizedMarketDossier,
    StructuralRiskAudit,
    StructuralRiskFlag,
)
from backend.config import Settings
from backend.core.vn_rules import ICT_TZ

DEPRECATED_GEMINI_PREFIXES: tuple[str, ...] = ("gemini-2.5", "gemini-2.0", "gemini-1.5")

SYSTEM_STRUCTURAL_AUDITOR_PROMPT = (
    "Bạn là Kiểm toán viên Rủi ro Cấu trúc Nhị phân & Phán quan T+2.5 Chứng khoán Việt Nam (AlphaVN v27.0). "
    "QUY TẮC BẤT BIẾN: "
    "(1) Cấm tuyệt đối cộng điểm hưng phấn theo tin tốt truyền thông (max_score_boost = 0.0, score_boost = 0.0). "
    "(2) Cấm tuyệt đối phủ quyết (VETO) lệnh chỉ vì tin tức vĩ mô bi quan chung, tâm lý đám đông sợ hãi hay thị trường giảm điểm. "
    "(3) Chỉ được phép trả về decision = 'VETO' KHI VÀ CHỈ KHI có bằng chứng cụ thể thuộc đúng 5 nhóm sự kiện cấu trúc trong structural_flags: "
    "['EXECUTIVE_ARREST_OR_FRAUD', 'QUALIFIED_OR_DISCLAIMER_AUDIT', 'BOND_OR_DEBT_DEFAULT', "
    "'EXCHANGE_RESTRICTION_OR_DELISTING', 'MASSIVE_DILUTIVE_ISSUANCE']. "
    "Nếu không có bất kỳ cờ nào trong 5 nhóm trên, trả về 'APPROVE' hoặc 'WAIT' với structural_flags = [] theo đúng JSON schema."
)

SYSTEM_ANALYST_PROMPT = SYSTEM_STRUCTURAL_AUDITOR_PROMPT

STRUCTURAL_KEYWORD_MAP: dict[StructuralRiskFlag, tuple[str, ...]] = {
    "EXECUTIVE_ARREST_OR_FRAUD": (
        "khởi tố",
        "bắt tạm giam",
        "thao túng chứng khoán",
        "lừa đảo chiếm đoạt",
        "bắt chủ tịch",
        "cơ quan cảnh sát điều tra",
    ),
    "QUALIFIED_OR_DISCLAIMER_AUDIT": (
        "ý kiến ngoại trừ",
        "từ chối đưa ra ý kiến",
        "nghi ngờ khả năng hoạt động liên tục",
        "kiểm toán ngoại trừ",
    ),
    "BOND_OR_DEBT_DEFAULT": (
        "vỡ nợ trái phiếu",
        "chậm trả gốc lãi trái phiếu",
        "mất khả năng thanh toán nợ",
        "nợ quá hạn nhóm 5",
    ),
    "EXCHANGE_RESTRICTION_OR_DELISTING": (
        "hủy niêm yết",
        "huỷ niêm yết",
        "đình chỉ giao dịch",
        "hạn chế giao dịch",
        "diện kiểm soát đặc biệt",
    ),
    "MASSIVE_DILUTIVE_ISSUANCE": (
        "phát hành thêm pha loãng khủng",
        "in giấy pha loãng",
        "phát hành thêm tỷ lệ 1:1",
        "phát hành cổ phiếu tăng vốn gấp đôi",
    ),
}

_HYDROGEN_USAGE_STATE: dict[str, Any] = {"day": "", "count": 0}


def detect_structural_flags_from_text(text: str) -> list[StructuralRiskFlag]:
    lowered = (text or "").lower()
    found: list[StructuralRiskFlag] = []
    for flag_code, kw_tuple in STRUCTURAL_KEYWORD_MAP.items():
        if any(kw in lowered for kw in kw_tuple):
            found.append(flag_code)
    return found


def normalize_gemini_model_name(configured_model: str) -> str:
    candidate = configured_model.strip() or "gemini-4-hydrogen"
    if candidate.lower().startswith(DEPRECATED_GEMINI_PREFIXES):
        return "gemini-4-hydrogen"
    return candidate


def _extract_json_object(raw_text: str) -> str:
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end != -1 and end > start:
        return stripped[start : end + 1]
    return stripped


def build_deterministic_fallback_verdict(dossier: SanitizedMarketDossier) -> AIDecisionVerdict:
    combined_news = " ".join(f"{n.title} {n.summary}" for n in dossier.recent_news)
    detected_flags = detect_structural_flags_from_text(combined_news)

    red_flags: list[str] = []
    bull_points: list[str] = []

    if detected_flags:
        for fl in detected_flags[:3]:
            red_flags.append(f"Phát hiện cờ rủi ro cấu trúc nghiêm trọng: {fl}.")
    else:
        red_flags.append("Không phát hiện 5 nhóm sự kiện rủi ro cấu trúc doanh nghiệp.")

    if dossier.conviction_score >= 65.0:
        bull_points.append(f"Điểm hội tụ định lượng đạt {dossier.conviction_score:.1f}/100 (ML {dossier.ml_probability * 100:.1f}%).")
    if dossier.risk_reward_ratio >= 1.5:
        bull_points.append(f"Tỷ lệ R:R {dossier.risk_reward_ratio:.2f}x kèm điểm cắt lỗ {dossier.atr_stop_loss_vnd:,.0f} VND.")
    if not bull_points:
        bull_points.append(f"Trạng thái kỹ thuật hiện tại: {dossier.trend_alignment_state} (max_score_boost = 0.0).")

    if detected_flags:
        decision = "VETO"
        confidence = 92
        exec_note = f"KHÓA VETO CẤU TRÚC NHỊ PHÂN ({', '.join(detected_flags)}): Tuyệt đối không giải ngân mã {dossier.symbol}."
    elif dossier.conviction_score >= 62.0 and dossier.risk_reward_ratio >= 1.4:
        decision = "APPROVE"
        confidence = min(90, max(65, int(round(dossier.conviction_score))))
        exec_note = (
            f"Hồ sơ sạch 5 cờ rủi ro cấu trúc (max_score_boost = 0.0): Cho phép thực thi lô chẵn 100 cp bảng G1 quanh "
            f"{dossier.current_price_vnd:,.0f} VND, dừng lỗ {dossier.atr_stop_loss_vnd:,.0f} VND."
        )
    else:
        decision = "WAIT"
        confidence = 62
        exec_note = "Hồ sơ sạch rủi ro cấu trúc nhưng điểm định lượng chưa vượt ngưỡng giải ngân tự động."

    catalyst = (
        f"Kiểm toán cấu trúc {dossier.symbol} ({dossier.exchange}): "
        f"{'VETO (' + ', '.join(detected_flags) + ')' if detected_flags else 'SẠCH 5 CỜ CẤU TRÚC'} · "
        f"Điểm gốc {dossier.conviction_score:.1f}/100 (cộng điểm truyền thông = 0.0)."
    )
    return AIDecisionVerdict(
        decision=decision,
        ai_confidence=confidence,
        catalyst_summary=catalyst,
        bull_thesis=bull_points[:3],
        risk_red_flags=red_flags[:3],
        execution_note=exec_note,
        structural_flags=detected_flags,
        score_boost=0.0,
        structural_audit=StructuralRiskAudit(
            structural_flags=detected_flags,
            max_score_boost=0.0,
            score_boost=0.0,
            macro_pessimism_veto_forbidden=True,
            evidence_summary=", ".join(detected_flags) if detected_flags else "CLEAN",
        ),
    )


class MultiProviderLLMRouter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _build_user_prompt(self, dossier: SanitizedMarketDossier, decision1_cal: dict[str, Any] | None = None) -> str:
        safe_dict = sanitize_outbound_payload(dossier.model_dump())
        schema_json = json.dumps(AIDecisionVerdict.model_json_schema(), ensure_ascii=False)
        cal_txt = f"\nGEMINI_DECISION_1_CALIBRATED_PRIOR:\n{json.dumps(decision1_cal, ensure_ascii=False)}\n" if decision1_cal else ""
        return (
            f"SANITIZED_MARKET_DOSSIER:\n{json.dumps(safe_dict, ensure_ascii=False, indent=2)}\n"
            f"{cal_txt}\n"
            f"REQUIRED_JSON_SCHEMA:\n{schema_json}"
        )

    async def query_gemini_decision_1(
        self,
        dossier: SanitizedMarketDossier,
        timeout_s: float = 3.5,
    ) -> dict[str, dict[str, float]] | None:
        api_key = self.settings.gemini_api_key.strip()
        if not api_key:
            return None
        safe_dict = sanitize_outbound_payload(dossier.model_dump())
        compact_input = json.dumps(safe_dict, ensure_ascii=False)
        body = {
            "model": "gemini-decision-1",
            "input": compact_input,
            "questions": {
                "structural_veto_event": {
                    "type": "noul",
                    "instructions": (
                        "Does recent_news contain concrete evidence of executive arrest/fraud, qualified/disclaimer audit, "
                        "bond/debt default, exchange restriction/delisting, or massive >=1:1 dilutive share issuance?"
                    ),
                },
                "bull_trap_risk": {
                    "type": "noul",
                    "instructions": "Do technicals and news show severe climax distribution, bull-trap exhaustion, or heavy dumping?",
                },
                "t25_fast_explosion": {
                    "type": "noul",
                    "instructions": "Do relative volume, trend alignment, ML probability, and R:R strongly support an explosive T+2.5 markup?",
                },
            },
        }
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.post(
                "https://generativelanguage.googleapis.com/v1beta/decisions",
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                json=body,
            )
            if resp.status_code != 200:
                return None
            answers = resp.json().get("answers") or {}
        out: dict[str, dict[str, float]] = {}
        for q_id, val in answers.items():
            if isinstance(val, dict) and "noul" in val:
                out[q_id] = {
                    "p_yes": round(float(val.get("noul", 0.0)), 4),
                    "confidence": round(float(val.get("confidence", 0.0)), 4),
                }
        return out or None

    def _can_use_hydrogen_today(self) -> bool:
        today_s = datetime.now(tz=ICT_TZ).strftime("%Y-%m-%d")
        if _HYDROGEN_USAGE_STATE["day"] != today_s:
            _HYDROGEN_USAGE_STATE["day"] = today_s
            _HYDROGEN_USAGE_STATE["count"] = 0
        return int(_HYDROGEN_USAGE_STATE["count"]) < 14

    async def _call_gemini(self, prompt: str) -> tuple[AIDecisionVerdict, str]:
        primary = normalize_gemini_model_name(self.settings.gemini_model)
        api_key = self.settings.gemini_api_key.strip()

        if primary.startswith("gemini-4-") and self._can_use_hydrogen_today():
            try:
                def _sync_interactions() -> str:
                    client = genai.Client(api_key=api_key)
                    interaction = client.interactions.create(
                        model=primary,
                        system_instruction=SYSTEM_STRUCTURAL_AUDITOR_PROMPT,
                        input=prompt,
                        store=False,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": AIDecisionVerdict.model_json_schema(),
                        },
                    )
                    return interaction.output_text or ""

                raw_text = await asyncio.wait_for(asyncio.to_thread(_sync_interactions), timeout=6.5)
                _HYDROGEN_USAGE_STATE["count"] = int(_HYDROGEN_USAGE_STATE["count"]) + 1
                return AIDecisionVerdict.model_validate_json(_extract_json_object(raw_text)), primary
            except Exception:
                _HYDROGEN_USAGE_STATE["count"] = 14

        async with httpx.AsyncClient(timeout=7.5) as client:
            for mdl in ("gemini-3.6-flash", "gemini-3.5-flash"):
                resp = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent",
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    json={
                        "systemInstruction": {"parts": [{"text": SYSTEM_STRUCTURAL_AUDITOR_PROMPT}]},
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.1,
                            "maxOutputTokens": 650,
                            "responseMimeType": "application/json",
                        },
                    },
                )
                if resp.status_code != 200:
                    continue
                cands = resp.json().get("candidates") or []
                if not cands:
                    continue
                parts = ((cands[0].get("content") or {}).get("parts")) or []
                txt = "".join(str(p.get("text", "")) for p in parts if not p.get("thought"))
                if txt.strip():
                    return AIDecisionVerdict.model_validate_json(_extract_json_object(txt)), mdl
        raise RuntimeError("All Gemini Frontier models unavailable")

    async def _call_groq_frontier(self, prompt: str) -> tuple[AIDecisionVerdict, str]:
        base = self.settings.groq_base_url.rstrip("/")
        api_key = self.settings.groq_api_key.strip()
        cfg_m = self.settings.groq_model.strip()
        models = []
        for cand_m in (cfg_m, "openai/gpt-oss-120b", "openai/gpt-oss-20b"):
            if cand_m and "llama-3." not in cand_m and cand_m not in models:
                models.append(cand_m)
        async with httpx.AsyncClient(timeout=9.0) as client:
            for mdl in models:
                payload: dict[str, Any] = {
                    "model": mdl,
                    "temperature": 0.1,
                    "max_completion_tokens": 750,
                    "messages": [
                        {"role": "system", "content": SYSTEM_STRUCTURAL_AUDITOR_PROMPT + " Trả về duy nhất 1 JSON object hợp lệ."},
                        {"role": "user", "content": prompt},
                    ],
                }
                if "gpt-oss" in mdl:
                    payload["reasoning_effort"] = "low"
                resp = await client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                if resp.status_code != 200:
                    continue
                choices = resp.json().get("choices") or []
                if not choices:
                    continue
                content = str((choices[0].get("message") or {}).get("content", ""))
                if content.strip():
                    return AIDecisionVerdict.model_validate_json(_extract_json_object(content)), mdl
        raise RuntimeError("All Groq Frontier models unavailable")

    async def _call_openai_compatible(
        self,
        base_url: str,
        api_key: str,
        model: str,
        prompt: str,
    ) -> tuple[AIDecisionVerdict, str]:
        endpoint = f"{base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key.strip()}", "Content-Type": "application/json"}
        payload: dict[str, Any] = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_STRUCTURAL_AUDITOR_PROMPT},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
        content = body["choices"][0]["message"]["content"]
        return AIDecisionVerdict.model_validate_json(_extract_json_object(content)), model

    async def evaluate_dossier(
        self,
        dossier: SanitizedMarketDossier,
    ) -> tuple[AIDecisionVerdict, str, str, float]:
        t_start = time.perf_counter()
        decision1_cal: dict[str, Any] | None = None
        if self.settings.gemini_api_key.strip():
            try:
                decision1_cal = await self.query_gemini_decision_1(dossier, timeout_s=3.0)
            except Exception:
                decision1_cal = None

        prompt = self._build_user_prompt(dossier, decision1_cal=decision1_cal)
        providers: list[tuple[str, bool]] = [
            ("gemini", bool(self.settings.gemini_api_key.strip())),
            ("groq", bool(self.settings.groq_api_key.strip())),
            ("openrouter", bool(self.settings.openrouter_api_key.strip())),
            ("nvidia", bool(self.settings.nvidia_api_key.strip())),
        ]

        for provider_name, has_key in providers:
            if not has_key:
                continue
            try:
                if provider_name == "gemini":
                    verdict, used_model = await self._call_gemini(prompt)
                    if decision1_cal is not None:
                        used_model = f"gemini-decision-1+{used_model}"
                elif provider_name == "groq":
                    verdict, used_model = await self._call_groq_frontier(prompt)
                    if decision1_cal is not None:
                        used_model = f"gemini-decision-1+{used_model}"
                elif provider_name == "openrouter":
                    verdict, used_model = await self._call_openai_compatible(
                        self.settings.openrouter_base_url,
                        self.settings.openrouter_api_key,
                        self.settings.openrouter_model,
                        prompt,
                    )
                else:
                    verdict, used_model = await self._call_openai_compatible(
                        self.settings.nvidia_base_url,
                        self.settings.nvidia_api_key,
                        self.settings.nvidia_model,
                        prompt,
                    )
                latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                return verdict, provider_name, used_model, latency_ms
            except Exception:
                continue

        fallback = build_deterministic_fallback_verdict(dossier)
        if decision1_cal is not None:
            exp_p = float((decision1_cal.get("t25_fast_explosion") or {}).get("p_yes", 0.5))
            trap_p = float((decision1_cal.get("bull_trap_risk") or {}).get("p_yes", 0.2))
            if fallback.decision == "APPROVE" and trap_p >= 0.72 and exp_p < 0.45:
                fallback = fallback.model_copy(
                    update={
                        "decision": "WAIT",
                        "execution_note": f"gemini-decision-1 phát hiện rủi ro bẫy phân phối cao (P_trap={trap_p:.0%}), tạm chờ điểm rũ.",
                    }
                )
            latency_d1 = round((time.perf_counter() - t_start) * 1000.0, 2)
            return fallback, "gemini_decision_1", "gemini-decision-1", latency_d1

        latency_fb = round((time.perf_counter() - t_start) * 1000.0, 2)
        return fallback, "deterministic_fallback", "structural-risk-auditor-v23", latency_fb
