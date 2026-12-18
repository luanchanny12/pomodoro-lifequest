"""
Bộ xoay vòng hạn mức 2 chiều (Multi-API-Key × Multi-Model Round-Robin Pool) cho Gemini AI:
- Xoay vòng liên tục qua 4 model độc lập hạn mức Free Tier:
  gemini-2.5-flash ⇄ gemini-2.5-flash-lite ⇄ gemini-3.5-flash-lite ⇄ gemini-3.1-flash-lite
- Hỗ trợ ghép nhiều API Key miễn phí (ngăn cách bằng dấu phẩy/dấu cách/xuống dòng trong GEMINI_API_KEY,
  GEMINI_API_KEYS, GEMINI_API_KEY_1..10, hoặc lưu trực tiếp trong DB `extra_gemini_keys` qua lệnh `/apikey`).
- Tự động cách ly (cooldown) tạm thời từng cặp (Key, Model) chạm trần 429/503 hoặc Key sai (400/403)
  và nhảy sang luồng kế tiếp ngay trong cùng 1 lượt gọi mà người dùng không hề bị gián đoạn.
"""
import logging
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

ROTATION_MODELS: List[str] = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]

_pool_lock = threading.Lock()
_rr_cursor: int = 0
_slot_cooldown_until: Dict[Tuple[str, str], float] = {}
_bad_key_until: Dict[str, float] = {}


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if len(k) <= 12:
        return "***"
    return f"{k[:8]}...{k[-5:]}"


def parse_raw_keys_string(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    tokens = re.split(r"[\s,;]+", raw.strip())
    return [t.strip() for t in tokens if len(t.strip()) >= 8]


def collect_gemini_api_keys(extra_keys_raw: Optional[str] = None) -> List[str]:
    """Thu thập danh sách toàn bộ Gemini API Key từ DB cá nhân + biến môi trường (khử trùng lặp)."""
    seen = set()
    ordered: List[str] = []

    sources: List[Optional[str]] = [
        extra_keys_raw,
        os.getenv("GEMINI_API_KEYS"),
        os.getenv("GEMINI_API_KEY"),
    ]
    for i in range(1, 11):
        sources.append(os.getenv(f"GEMINI_API_KEY_{i}"))

    for src in sources:
        for k in parse_raw_keys_string(src):
            if k not in seen:
                seen.add(k)
                ordered.append(k)
    return ordered


def get_rotation_models() -> List[str]:
    primary = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    models: List[str] = []
    if primary:
        models.append(primary)
    for m in ROTATION_MODELS:
        if m not in models:
            models.append(m)
    return models


def validate_single_gemini_key(api_key: str, timeout: float = 6.0) -> bool:
    k = (api_key or "").strip()
    if len(k) < 25:
        return False
    try:
        resp = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={k}&pageSize=1",
            timeout=timeout,
        )
        return resp.status_code == 200
    except Exception:
        return False


def get_pool_status_summary(extra_keys_raw: Optional[str] = None) -> Dict[str, Any]:
    keys = collect_gemini_api_keys(extra_keys_raw)
    models = get_rotation_models()
    now = time.time()
    slots_total = len(keys) * len(models)
    healthy_slots = 0
    key_statuses = []

    with _pool_lock:
        for k in keys:
            bad_until = _bad_key_until.get(k, 0.0)
            is_bad = bad_until > now
            active_models_for_key = 0
            if not is_bad:
                for m in models:
                    if _slot_cooldown_until.get((k, m), 0.0) <= now:
                        healthy_slots += 1
                        active_models_for_key += 1
            key_statuses.append(
                {
                    "masked": mask_api_key(k),
                    "valid": not is_bad,
                    "ready_models": active_models_for_key,
                    "total_models": len(models),
                }
            )

    return {
        "key_count": len(keys),
        "model_count": len(models),
        "models": models,
        "total_slots": slots_total,
        "healthy_slots": healthy_slots,
        "keys": key_statuses,
    }


def generate_content_with_rotation(
    payload: Dict[str, Any],
    extra_keys_raw: Optional[str] = None,
    timeout: int = 28,
    post_fn: Any = None,
    prefer_deep_model: bool = False,
) -> Optional[Tuple[Dict[str, Any], str, str]]:
    """
    Gửi request generateContent xoay vòng Round-Robin qua toàn bộ lưới (Key × Model):
    - Trải đều tải qua từng cặp (Key, Model) ở mỗi lượt chat để không bao giờ dồn vào 1 phễu 5 RPM.
    - Nếu 1 cặp gặp 429 / 503 / timeout -> đưa cặp đó vào cooldown ngắn hạn và nhảy sang cặp kế tiếp ngay tức thì.
    - Nếu 1 Key bị sai (400 API key not valid / 403) -> cách ly Key đó 15 phút và dùng các Key còn lại.
    Trả về `(response_json, used_model, masked_key)` hoặc `None` nếu toàn bộ lưới đều lỗi.
    """
    global _rr_cursor

    keys = collect_gemini_api_keys(extra_keys_raw)
    if not keys:
        return None
    models = get_rotation_models()

    # Đan xen (Key trước, Model sau) để tải được chia đều nhất có thể qua mọi Key và mọi Model
    all_slots: List[Tuple[str, str]] = []
    for m in models:
        for k in keys:
            all_slots.append((k, m))

    total = len(all_slots)
    if total == 0:
        return None

    with _pool_lock:
        start_idx = _rr_cursor % total
        _rr_cursor = (_rr_cursor + 1) % total

    now = time.time()

    # Ưu tiên các slot không nằm trong thời gian cooldown; dự phòng các slot sắp hết cooldown nếu cần
    ordered_candidates: List[Tuple[int, str, str]] = []
    cooldown_fallbacks: List[Tuple[float, int, str, str]] = []

    with _pool_lock:
        for offset in range(total):
            idx = (start_idx + offset) % total
            k, m = all_slots[idx]
            if _bad_key_until.get(k, 0.0) > now:
                continue
            cd_until = _slot_cooldown_until.get((k, m), 0.0)
            if cd_until <= now:
                ordered_candidates.append((idx, k, m))
            else:
                cooldown_fallbacks.append((cd_until, idx, k, m))

    if prefer_deep_model and ordered_candidates and models:
        primary_deep = models[0]
        ordered_candidates.sort(key=lambda item: (0 if item[2] == primary_deep else 1))

    if not ordered_candidates and cooldown_fallbacks:
        cooldown_fallbacks.sort(key=lambda x: x[0])
        ordered_candidates = [(idx, k, m) for _, idx, k, m in cooldown_fallbacks[:3]]

    http_post = post_fn or requests.post
    for idx, api_key, model_name in ordered_candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        try:
            resp = http_post(url, json=payload, timeout=timeout)
            code = resp.status_code
            if code == 200:
                data = resp.json()
                if data.get("candidates"):
                    with _pool_lock:
                        _rr_cursor = (idx + 1) % total
                    return data, model_name, mask_api_key(api_key)
                continue

            err_body = (resp.text or "")[:350]
            low_err = err_body.lower()
            logger.warning(f"[GeminiPool] {model_name} ({mask_api_key(api_key)}) HTTP {code}: {err_body[:180]}")

            with _pool_lock:
                if code in (400, 403) and ("api key not valid" in low_err or "api_key_invalid" in low_err or "permission_denied" in low_err):
                    _bad_key_until[api_key] = time.time() + 900.0
                elif code == 429:
                    if "perday" in low_err or "per_day" in low_err or "per day" in low_err:
                        _slot_cooldown_until[(api_key, model_name)] = time.time() + 1800.0
                    else:
                        _slot_cooldown_until[(api_key, model_name)] = time.time() + 62.0
                elif code in (500, 502, 503, 504):
                    _slot_cooldown_until[(api_key, model_name)] = time.time() + 20.0
                elif code == 404:
                    _slot_cooldown_until[(api_key, model_name)] = time.time() + 3600.0
            continue
        except requests.Timeout:
            logger.warning(f"[GeminiPool] {model_name} ({mask_api_key(api_key)}) timed out after {timeout}s")
            with _pool_lock:
                _slot_cooldown_until[(api_key, model_name)] = time.time() + 20.0
            continue
        except Exception as exc:
            logger.warning(f"[GeminiPool] {model_name} ({mask_api_key(api_key)}) error: {exc}")
            continue

    return None
