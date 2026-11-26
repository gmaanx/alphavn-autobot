import asyncio
import json
import re
import time
from typing import Any

from google import genai
import httpx

from backend.ai.context_builder import sanitize_outbound_payload
from backend.ai.schemas import AIDecisionVerdict, SanitizedMarketDossier
from backend.config import Settings
from backend.quant.world_knowledge import WORLD_PLAYBOOK_SUMMARY_FOR_LLM

DEPRECATED_GEMINI_PREFIXES: tuple[str, ...] = ("gemini-2.5", "gemini-2.0", "gemini-1.5")

SYSTEM_ANALYST_PROMPT = (
    "Bạn là Giám đốc Đầu tư Định lượng & Quản trị Rủi ro Chứng khoán Việt Nam. "
    f"{WORLD_PLAYBOOK_SUMMARY_FOR_LLM} "
    "Hãy phân tích hồ sơ cổ phiếu HOSE/HNX/UPCOM được cung cấp. Không bao giờ tự bịa giá. "
    "Soi thật kỹ các rủi ro tin xấu (phát hành thêm pha loãng, ESOP khủng, lỗ bất thường, "
    "cổ đông nội bộ bán chui, độ rộng VN-Index suy yếu, hoặc kéo xả Giai đoạn 3-4 Weinstein). "
    "Trả về JSON hợp lệ theo schema với decision trong ['APPROVE', 'WAIT', 'VETO'], ai_confidence (0-100), "
    "catalyst_summary tiếng Việt ngắn gọn dễ hiểu cho người mới, tối đa 3 ý bull_thesis, "
    "tối đa 3 ý risk_red_flags, và execution_note hướng dẫn cụ thể nên mua hay đứng ngoài."
)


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
    red_flags: list[str] = []
    bull_points: list[str] = []

    combined_news = " ".join(f"{n.title} {n.summary}".lower() for n in dossier.recent_news)
    adverse_keywords = ("phát hành thêm", "pha loãng", "lỗ", "bị phạt", "cảnh báo", "kiểm soát", "huỷ niêm yết", "bán giải chấp")
    dilution_hit = any(kw in combined_news for kw in adverse_keywords)

    if dilution_hit:
        red_flags.append("Phát hiện từ khóa rủi ro pha loãng hoặc tin tức bất lợi trong luồng tin doanh nghiệp gần đây.")
    if "defensive" in dossier.vnindex_breadth_state.lower() or "correction" in dossier.vnindex_breadth_state.lower():
        red_flags.append(f"Độ rộng thị trường chung suy yếu: {dossier.vnindex_breadth_state}.")
    if dossier.rsi_14 >= 74.0:
        red_flags.append(f"Xung lực ngắn hạn quá mua (RSI-14 = {dossier.rsi_14:.1f}), rủi ro rung lắc T+2.5 cao.")
    if dossier.relative_volume_ratio < 0.9:
        red_flags.append(f"Thanh khoản khớp lệnh thấp hơn trung bình 20 phiên ({dossier.relative_volume_ratio:.2f}x).")
    if not red_flags:
        red_flags.append("Rủi ro thanh khoản T+2.5 tiêu chuẩn trên thị trường cơ sở Việt Nam.")

    if dossier.conviction_score >= 70.0:
        bull_points.append(f"Điểm hội tụ định lượng cao ({dossier.conviction_score:.1f}/100, xác suất ML {dossier.ml_probability * 100:.1f}%).")
    if dossier.relative_volume_ratio >= 1.15:
        bull_points.append(f"Dòng tiền chủ động gia tăng ({dossier.relative_volume_ratio:.2f}x trung bình 20 phiên).")
    if dossier.risk_reward_ratio >= 1.6:
        bull_points.append(f"Tỷ lệ Lợi nhuận/Rủi ro hấp dẫn ({dossier.risk_reward_ratio:.2f}R) với cắt lỗ ATR chặt chẽ.")
    if not bull_points:
        bull_points.append(f"Cấu trúc xu hướng: {dossier.trend_alignment_state}.")

    if dilution_hit or (dossier.rsi_14 >= 78.0 and "defensive" in dossier.vnindex_breadth_state.lower()):
        decision = "VETO"
        confidence = 76
        exec_note = "Tạm dừng giải ngân tự động do xung đột rủi ro tin tức/độ rộng thị trường."
    elif dossier.conviction_score >= 70.0 and dossier.risk_reward_ratio >= 1.5 and len(red_flags) <= 2:
        decision = "APPROVE"
        confidence = min(92, max(65, int(round(dossier.conviction_score))))
        exec_note = f"Giải ngân từng phần theo lô chẵn 100 cổ phiếu quanh {dossier.current_price_vnd:,.0f} VND, tuân thủ cắt lỗ {dossier.atr_stop_loss_vnd:,.0f} VND."
    else:
        decision = "WAIT"
        confidence = 62
        exec_note = "Chờ xác nhận thêm dòng tiền phiên khớp lệnh liên tục trước khi mở vị thế mới."

    catalyst = (
        f"{dossier.symbol} ({dossier.exchange} - {dossier.sector}): Điểm định lượng {dossier.conviction_score:.1f}/100, "
        f"R:R {dossier.risk_reward_ratio:.2f}x. {dossier.vnindex_breadth_state}."
    )
    return AIDecisionVerdict(
        decision=decision,
        ai_confidence=confidence,
        catalyst_summary=catalyst,
        bull_thesis=bull_points[:3],
        risk_red_flags=red_flags[:3],
        execution_note=exec_note,
    )


class MultiProviderLLMRouter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _build_user_prompt(self, dossier: SanitizedMarketDossier) -> str:
        safe_dict = sanitize_outbound_payload(dossier.model_dump())
        schema_json = json.dumps(AIDecisionVerdict.model_json_schema(), ensure_ascii=False)
        return (
            f"SANITZED_MARKET_DOSSIER:\n{json.dumps(safe_dict, ensure_ascii=False, indent=2)}\n\n"
            f"REQUIRED_JSON_SCHEMA:\n{schema_json}"
        )

    async def _call_gemini(self, prompt: str) -> tuple[AIDecisionVerdict, str]:
        model_name = normalize_gemini_model_name(self.settings.gemini_model)
        api_key = self.settings.gemini_api_key.strip()

        def _sync_invoke() -> str:
            client = genai.Client(api_key=api_key)
            interaction = client.interactions.create(
                model=model_name,
                system_instruction=SYSTEM_ANALYST_PROMPT,
                input=prompt,
                store=False,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": AIDecisionVerdict.model_json_schema(),
                },
            )
            return interaction.output_text or ""

        raw_text = await asyncio.wait_for(asyncio.to_thread(_sync_invoke), timeout=8.0)
        verdict = AIDecisionVerdict.model_validate_json(_extract_json_object(raw_text))
        return verdict, model_name

    async def _call_openai_compatible(
        self,
        base_url: str,
        api_key: str,
        model: str,
        prompt: str,
    ) -> tuple[AIDecisionVerdict, str]:
        endpoint = f"{base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key.strip()}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": model,
            "temperature": 0.15,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_ANALYST_PROMPT},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=18.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
        content = body["choices"][0]["message"]["content"]
        verdict = AIDecisionVerdict.model_validate_json(_extract_json_object(content))
        return verdict, model

    async def evaluate_dossier(
        self,
        dossier: SanitizedMarketDossier,
    ) -> tuple[AIDecisionVerdict, str, str, float]:
        prompt = self._build_user_prompt(dossier)

        providers: list[tuple[str, bool]] = [
            ("gemini", bool(self.settings.gemini_api_key.strip())),
            ("groq", bool(self.settings.groq_api_key.strip())),
            ("openrouter", bool(self.settings.openrouter_api_key.strip())),
            ("nvidia", bool(self.settings.nvidia_api_key.strip())),
        ]

        for provider_name, has_key in providers:
            if not has_key:
                continue
            started = time.perf_counter()
            try:
                if provider_name == "gemini":
                    verdict, used_model = await self._call_gemini(prompt)
                elif provider_name == "groq":
                    verdict, used_model = await self._call_openai_compatible(
                        self.settings.groq_base_url,
                        self.settings.groq_api_key,
                        self.settings.groq_model,
                        prompt,
                    )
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
                latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
                return verdict, provider_name, used_model, latency_ms
            except Exception:
                continue

        started_fb = time.perf_counter()
        fallback = build_deterministic_fallback_verdict(dossier)
        latency_fb = round((time.perf_counter() - started_fb) * 1000.0, 2)
        return fallback, "deterministic_fallback", "quant-committee-rules-v1", latency_fb
