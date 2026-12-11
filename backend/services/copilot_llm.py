"""Shared multi-provider LLM invocation helper for Helpify (Universal + Campus AI)."""

import json
import logging
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None

logger = logging.getLogger("smart_attendance.helpify")

DEFAULT_HTTP_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "Helpify-AI/1.0",
}

GEMINI_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-flash-latest",
)


def mask_secret(val: Optional[str]) -> str:
    clean = (val or "").strip()
    if not clean:
        return ""
    if len(clean) <= 6:
        return "••••"
    return f"{clean[:4]}••••{clean[-4:]}"


def _is_safe_llm_url(url: str, allow_local: bool = False) -> bool:
    """Validate LLM endpoint URL scheme and reject cloud metadata / SSRF targets."""
    try:
        import ipaddress
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("https", "http"):
            return False
        host = (parsed.hostname or "").lower()
        if not host:
            return False
        if host in ("127.0.0.1", "localhost", "::1"):
            return allow_local
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_unspecified:
                return allow_local and ip.is_loopback
            if ip.is_private and not allow_local:
                return False
        except ValueError:
            pass
        if not allow_local and parsed.scheme != "https":
            return False
        return True
    except Exception:
        return False


def _decrypt_ai_secret(val: str) -> str:
    clean = (val or "").strip()
    if not clean.startswith("enc:"):
        return clean
    try:
        try:
            from ..security import _get_cipher
        except (ImportError, ValueError):
            from security import _get_cipher
        cipher = _get_cipher()
        if cipher:
            return cipher.decrypt(clean[4:].encode("utf-8")).decode("utf-8")
    except Exception:
        pass
    return ""


def _load_db_ai_config(db: Any = None) -> Dict[str, str]:
    if not db:
        return {}
    try:
        try:
            from ..models import SystemSetting
        except (ImportError, ValueError):
            from models import SystemSetting
        row = db.query(SystemSetting).filter(SystemSetting.key == "helpify_ai_config").first()
        if row and row.value:
            data = json.loads(row.value)
            if isinstance(data, dict):
                return {str(k): _decrypt_ai_secret(str(v)) for k, v in data.items() if v is not None}
    except Exception as exc:
        logger.debug("Could not read helpify_ai_config from DB: %s", exc)
    return {}


def _resolve_setting(db_cfg: Dict[str, str], env_key: str, cfg_key: str, default: str = "") -> str:
    env_val = (os.getenv(env_key) or "").strip()
    if env_val:
        return env_val
    db_val = (db_cfg.get(cfg_key) or "").strip()
    return db_val or default


def _is_local_port_reachable(url: str) -> bool:
    """Fast 0.35s TCP probe for localhost URLs so unreachable local routers never stall requests."""
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        if host not in ("127.0.0.1", "localhost", "0.0.0.0"):
            return True
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        with socket.create_connection(("127.0.0.1" if host == "0.0.0.0" else host, port), timeout=0.35):
            return True
    except Exception:
        return False


def _extract_history_messages(history: Optional[List[Any]]) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    if not history:
        return items
    for h in history[-8:]:
        if isinstance(h, dict):
            raw_role = h.get("role", "user")
            content = str(h.get("content", "")).strip()
        else:
            raw_role = getattr(h, "role", "user")
            content = str(getattr(h, "content", "")).strip()
        if not content:
            continue
        norm_role = "user" if str(raw_role).lower() == "user" else "model"
        items.append((norm_role, content))
    return items


def _post_json(
    url: str,
    payload: Dict[str, Any],
    headers: Optional[Dict[str, str]],
    timeout: float,
    provider_label: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[int]]:
    """Send an HTTP POST JSON request with Helpify headers (avoids Cloudflare Python-urllib blocks)."""
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        logger.warning("%s refused non-http(s) URL scheme", provider_label)
        return None, None
    req_headers = dict(DEFAULT_HTTP_HEADERS)
    if headers:
        req_headers.update(headers)

    if httpx is not None:
        try:
            resp = httpx.post(url, json=payload, headers=req_headers, timeout=timeout)
            if resp.status_code >= 400:
                logger.warning("%s returned HTTP %s", provider_label, resp.status_code)
                return None, resp.status_code
            data = resp.json()
            return (data if isinstance(data, dict) else None), resp.status_code
        except Exception as exc:
            logger.warning("%s request failed: %s", provider_label, exc)
            return None, None

    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=req_headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
            return (data if isinstance(data, dict) else None), getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        logger.warning("%s returned HTTP %s", provider_label, exc.code)
        return None, exc.code
    except Exception as exc:
        logger.warning("%s request failed: %s", provider_label, exc)
        return None, None


_GEMINI_KEY_COOLDOWN_UNTIL: Dict[str, float] = {}


def _call_gemini(
    api_key: str,
    system_prompt: str,
    history_items: List[Tuple[str, str]],
    message: str,
    temperature: float,
    max_tokens: int,
    timeout: float,
) -> Optional[Tuple[str, str]]:
    if _GEMINI_KEY_COOLDOWN_UNTIL.get(api_key, 0.0) > time.time():
        return None

    contents = [
        {"role": role, "parts": [{"text": text}]}
        for role, text in history_items
    ]
    contents.append({"role": "user", "parts": [{"text": message}]})

    not_found_count = 0
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        res_data, status_code = _post_json(
            url, payload, {"x-goog-api-key": api_key}, timeout, f"Google Gemini ({model})"
        )
        if status_code in (401, 403):
            _GEMINI_KEY_COOLDOWN_UNTIL[api_key] = time.time() + 600.0
            return None
        if status_code == 429:
            _GEMINI_KEY_COOLDOWN_UNTIL[api_key] = time.time() + 60.0
            return None
        if res_data is None and status_code is None:
            return None
        if status_code == 404:
            not_found_count += 1
            if api_key.startswith("AQ.") or not_found_count >= 2:
                _GEMINI_KEY_COOLDOWN_UNTIL[api_key] = time.time() + 600.0
                return None
        if not res_data:
            continue
        candidates = res_data.get("candidates") or []
        if not candidates:
            continue
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if text:
            return text, f"Google Gemini ({model})"
    return None


def _call_openai_compatible(
    url: str,
    api_key: str,
    model: str,
    provider_label: str,
    system_prompt: str,
    history_items: List[Tuple[str, str]],
    message: str,
    temperature: float,
    max_tokens: int,
    timeout: float,
) -> Optional[Tuple[str, str]]:
    if not _is_local_port_reachable(url):
        return None

    headers: Dict[str, str] = {}
    if api_key and api_key.lower() != "none":
        headers["Authorization"] = f"Bearer {api_key}"

    if "/api/chat" in url and "/v1/" not in url:
        history_lines = "\n".join(
            f"{'User' if role == 'user' else 'Assistant'}: {content}" for role, content in history_items
        )
        prompt_text = "\n\n".join(part for part in (system_prompt, history_lines, f"User: {message}") if part)
        payload: Dict[str, Any] = {"message": prompt_text}
    else:
        messages = [{"role": "system", "content": system_prompt}]
        for role, content in history_items:
            messages.append({"role": "user" if role == "user" else "assistant", "content": content})
        messages.append({"role": "user", "content": message})
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    res_data, _ = _post_json(url, payload, headers, timeout, f"{provider_label} ({model})")
    if not res_data:
        return None

    choices = res_data.get("choices") or []
    if choices and isinstance(choices[0], dict) and "message" in choices[0]:
        raw_content = choices[0]["message"].get("content")
        text = (raw_content if isinstance(raw_content, str) else "").strip()
        if text:
            return text, f"{provider_label} ({model})"
    for direct_key in ("response", "reply", "text", "output"):
        val = res_data.get(direct_key)
        if isinstance(val, str) and val.strip():
            return val.strip(), provider_label
    return None


def get_helpify_provider_status(db: Any = None) -> Dict[str, Any]:
    db_cfg = _load_db_ai_config(db)
    gemini_key = _resolve_setting(db_cfg, "GEMINI_API_KEY", "gemini_api_key") or _resolve_setting(db_cfg, "GOOGLE_API_KEY", "gemini_api_key")
    groq_key = _resolve_setting(db_cfg, "GROQ_API_KEY", "groq_api_key")
    omni_url = _resolve_setting(db_cfg, "OMNIROUTE_URL", "omniroute_url", "http://127.0.0.1:20128/v1/chat/completions")
    omni_key = _resolve_setting(db_cfg, "OMNIROUTE_API_KEY", "omniroute_api_key")
    omni_active = bool(omni_key) or (_resolve_setting(db_cfg, "OMNIROUTE_URL", "omniroute_url") != "") or _is_local_port_reachable(omni_url)
    freellm_url = _resolve_setting(db_cfg, "FREELLM_URL", "freellm_url", "")
    freellm_key = _resolve_setting(db_cfg, "FREELLM_API_KEY", "freellm_api_key")
    freellm_active = bool(freellm_key) or (_resolve_setting(db_cfg, "FREELLM_URL", "freellm_url") != "") or _is_local_port_reachable(freellm_url)
    openrouter_key = _resolve_setting(db_cfg, "OPENROUTER_API_KEY", "openrouter_api_key")
    openai_key = _resolve_setting(db_cfg, "OPENAI_API_KEY", "openai_api_key")

    return {
        "gemini_configured": bool(gemini_key),
        "groq_configured": bool(groq_key),
        "omniroute_configured": bool(omni_active),
        "freellm_configured": bool(freellm_active),
        "openrouter_configured": bool(openrouter_key),
        "openai_configured": bool(openai_key),
        "any_llm_configured": any([gemini_key, groq_key, omni_active, freellm_active, openrouter_key, openai_key]),
        "gemini_preview": mask_secret(gemini_key),
        "groq_preview": mask_secret(groq_key),
        "openrouter_preview": mask_secret(openrouter_key),
        "openai_preview": mask_secret(openai_key),
        "omniroute_url": _resolve_setting(db_cfg, "OMNIROUTE_URL", "omniroute_url"),
        "omniroute_model": _resolve_setting(db_cfg, "OMNIROUTE_MODEL", "omniroute_model", "deepseek-ai/DeepSeek-V3"),
        "omniroute_key_preview": mask_secret(omni_key),
        "freellm_url": _resolve_setting(db_cfg, "FREELLM_URL", "freellm_url"),
        "freellm_model": _resolve_setting(db_cfg, "FREELLM_MODEL", "freellm_model", "default"),
        "freellm_key_preview": mask_secret(freellm_key),
    }


_IST_TZ = timezone(timedelta(hours=5, minutes=30))


_LATEX_SYMBOL_MAP = (
    ("\\displaystyle", ""),
    ("\\Bigl", ""),
    ("\\Bigr", ""),
    ("\\bigl", ""),
    ("\\bigr", ""),
    ("\\left", ""),
    ("\\right", ""),
    ("\\Rightarrow", "→"),
    ("\\rightarrow", "→"),
    ("\\implies", "→"),
    ("\\times", "×"),
    ("\\cdot", "·"),
    ("\\div", "÷"),
    ("\\pm", "±"),
    ("\\leq", "≤"),
    ("\\le", "≤"),
    ("\\geq", "≥"),
    ("\\ge", "≥"),
    ("\\neq", "≠"),
    ("\\approx", "≈"),
    ("\\infty", "∞"),
    ("\\int", "∫"),
    ("\\sum", "∑"),
    ("\\partial", "∂"),
    ("\\Delta", "Δ"),
    ("\\delta", "δ"),
    ("\\pi", "π"),
    ("\\theta", "θ"),
    ("\\alpha", "α"),
    ("\\beta", "β"),
    ("\\sigma", "σ"),
    ("\\lambda", "λ"),
    ("\\lim", "lim"),
    ("\\to", "→"),
    ("\\sin", "sin"),
    ("\\cos", "cos"),
    ("\\tan", "tan"),
    ("\\log", "log"),
    ("\\ln", "ln"),
    ("\\;", " "),
    ("\\,", " "),
)


def _extract_brace_group(text: str, start_idx: int) -> Tuple[Optional[str], int]:
    """Extract balanced {...} group starting at start_idx."""
    if start_idx >= len(text) or text[start_idx] != "{":
        return None, start_idx
    depth = 0
    for idx in range(start_idx, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start_idx + 1 : idx], idx + 1
    return None, start_idx


def _replace_latex_fracs_and_sqrts(text: str) -> str:
    """Recursively replace \\frac{a}{b}, \\dfrac{a}{b}, \\sqrt{x}, \\text{x} with plain readable math."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        if text.startswith(("\\dfrac{", "\\frac{"), i):
            cmd_len = 6 if text.startswith("\\dfrac", i) else 5
            num, next_i = _extract_brace_group(text, i + cmd_len)
            den, end_i = _extract_brace_group(text, next_i) if num is not None else (None, i)
            if num is not None and den is not None:
                c_num = _replace_latex_fracs_and_sqrts(num).strip()
                c_den = _replace_latex_fracs_and_sqrts(den).strip()
                num_s = f"({c_num})" if any(op in c_num for op in (" ", "+", "-")) else c_num
                den_s = f"({c_den})" if any(op in c_den for op in (" ", "+", "-")) else c_den
                out.append(f"{num_s}/{den_s}")
                i = end_i
                continue
        if text.startswith("\\sqrt{", i):
            inner, end_i = _extract_brace_group(text, i + 5)
            if inner is not None:
                c_inner = _replace_latex_fracs_and_sqrts(inner).strip()
                out.append(f"√({c_inner})")
                i = end_i
                continue
        if text.startswith("\\text{", i):
            inner, end_i = _extract_brace_group(text, i + 5)
            if inner is not None:
                out.append(_replace_latex_fracs_and_sqrts(inner))
                i = end_i
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _sanitize_chat_markdown(text: str) -> str:
    """Clean raw LaTeX/HTML tokens into readable Unicode/Markdown when returning chat prose."""
    if not text:
        return text
    stripped = text.lstrip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return text

    cleaned = text.replace("\u202f", " ").replace("\u00a0", " ")
    cleaned = re.sub(r"<br\s*/?>", ", ", cleaned, flags=re.IGNORECASE)
    latex_markers = (
        "\\(", "\\)", "\\[", "\\]", "\\frac", "\\dfrac", "\\sqrt",
        "\\times", "\\pm", "\\lim", "\\to", "\\Delta", "\\pi", "\\int",
    )
    if any(tok in cleaned for tok in latex_markers):
        cleaned = cleaned.replace("\\(", "").replace("\\)", "").replace("\\[", "").replace("\\]", "")
        cleaned = _replace_latex_fracs_and_sqrts(cleaned)
        for src_tok, dst_tok in _LATEX_SYMBOL_MAP:
            cleaned = cleaned.replace(src_tok, dst_tok)
        cleaned = cleaned.replace("^{2}", "²").replace("^{3}", "³")
        cleaned = re.sub(r"\^\{([^{}]+)\}", r"^(\1)", cleaned)
        cleaned = re.sub(r"_\{([^{}]+)\}", r"\1", cleaned)
        cleaned = cleaned.replace("lim_", "lim ")
        cleaned = re.sub(r" {2,}", " ", cleaned)
    return cleaned.strip()


def _ground_system_prompt(system_prompt: str, message: str = "") -> str:
    """Inject live IST server clock plus language-script & readable formatting rules."""
    if "[REAL-TIME CLOCK:" not in system_prompt:
        now_ist = datetime.now(_IST_TZ)
        clock_line = (
            f"[REAL-TIME CLOCK: Current India Standard Time (IST, UTC+05:30) is "
            f"{now_ist.strftime('%I:%M %p')} ({now_ist.strftime('%H:%M')}) on "
            f"{now_ist.strftime('%A, %d %B %Y')}. ALWAYS use this exact live server time/date "
            f"when asked for current time or date—never guess or invent placeholder times like 12:34 PM.]\n"
            f"[LANGUAGE & SCRIPT RULE: Strictly match the user's script and language. "
            f"If the user writes in English, answer in clear English. "
            f"If the user writes in Hinglish (Hindi written in Roman/English letters like 'main kon hu', 'formula do'), "
            f"reply ONLY in Roman-script Hinglish or simple English. NEVER output Devanagari Hindi script unless user typed in Devanagari.]\n"
            f"[FORMATTING RULE: The chat UI does NOT render LaTeX/KaTeX or HTML. "
            f"NEVER write \\(...\\), \\[...\\], \\frac, \\dfrac, \\sqrt, \\lim, \\to, \\times, $...$, or <br>. "
            f"Use plain readable math with Unicode symbols: (-b ± √(b² - 4ac)) / (2a), π × r², ∫, d/dx, →, ≈, ≤, ≥.]"
        )
        system_prompt = f"{clock_line}\n\n{system_prompt}".strip()

    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in (message or ""))
    if not has_devanagari and "[CRITICAL SCRIPT LOCK:" not in system_prompt:
        system_prompt += (
            "\n\n[CRITICAL SCRIPT LOCK: The current user message has ZERO Devanagari characters. "
            "Write 100% of your reply in English or Roman-script Hinglish (ASCII letters) ONLY—do NOT use any Devanagari Hindi characters anywhere.]"
        )
    return system_prompt


def _dispatch_chat_llm(
    system_prompt: str,
    history_items: List[Tuple[str, str]],
    message: str,
    temperature: float,
    max_tokens: int,
    timeout: float,
    db_cfg: Dict[str, Any],
) -> Optional[Tuple[str, str]]:

    primary_gemini = _resolve_setting(db_cfg, "GEMINI_API_KEY", "gemini_api_key") or _resolve_setting(db_cfg, "GOOGLE_API_KEY", "gemini_api_key")
    gemini_raw_pool = [
        primary_gemini,
        os.getenv("GEMINI_API_KEY_BACKUP", ""),
        os.getenv("GEMINI_API_KEY_BACKUP_2", ""),
        os.getenv("GEMINI_API_KEY_BACKUP_3", ""),
    ]
    gemini_candidates = []
    for raw_entry in gemini_raw_pool:
        for part in (raw_entry or "").split(","):
            clean_part = part.strip()
            if clean_part:
                gemini_candidates.append(clean_part)
    for g_key in dict.fromkeys(gemini_candidates):
        result = _call_gemini(
            g_key, system_prompt, history_items, message, temperature, max_tokens, timeout
        )
        if result:
            return result
        if g_key.startswith("AQ.") and _GEMINI_KEY_COOLDOWN_UNTIL.get(g_key, 0.0) > time.time():
            break

    groq_key = _resolve_setting(db_cfg, "GROQ_API_KEY", "groq_api_key")
    if groq_key:
        groq_models = [
            _resolve_setting(db_cfg, "GROQ_MODEL", "groq_model", "llama-3.3-70b-versatile"),
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ]
        for g_model in dict.fromkeys(groq_models):
            result = _call_openai_compatible(
                "https://api.groq.com/openai/v1/chat/completions",
                groq_key,
                g_model,
                "Groq AI",
                system_prompt,
                history_items,
                message,
                temperature,
                max_tokens,
                timeout,
            )
            if result:
                return result

    omni_url = _resolve_setting(db_cfg, "OMNIROUTE_URL", "omniroute_url", "http://127.0.0.1:20128/v1/chat/completions")
    omni_key = _resolve_setting(db_cfg, "OMNIROUTE_API_KEY", "omniroute_api_key")
    omni_model = _resolve_setting(db_cfg, "OMNIROUTE_MODEL", "omniroute_model", "deepseek-ai/DeepSeek-V3")
    if omni_url:
        result = _call_openai_compatible(
            omni_url,
            omni_key,
            omni_model,
            "OmniRoute",
            system_prompt,
            history_items,
            message,
            temperature,
            max_tokens,
            timeout,
        )
        if result:
            return result

    freellm_url = _resolve_setting(db_cfg, "FREELLM_URL", "freellm_url", "")
    freellm_key = _resolve_setting(db_cfg, "FREELLM_API_KEY", "freellm_api_key")
    freellm_model = _resolve_setting(db_cfg, "FREELLM_MODEL", "freellm_model", "default")
    if freellm_url:
        result = _call_openai_compatible(
            freellm_url,
            freellm_key,
            freellm_model,
            "FreeLLMAPI",
            system_prompt,
            history_items,
            message,
            temperature,
            max_tokens,
            timeout,
        )
        if result:
            return result

    openrouter_key = _resolve_setting(db_cfg, "OPENROUTER_API_KEY", "openrouter_api_key")
    if openrouter_key:
        result = _call_openai_compatible(
            "https://openrouter.ai/api/v1/chat/completions",
            openrouter_key,
            os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"),
            "OpenRouter",
            system_prompt,
            history_items,
            message,
            temperature,
            max_tokens,
            timeout,
        )
        if result:
            return result

    openai_key = _resolve_setting(db_cfg, "OPENAI_API_KEY", "openai_api_key")
    if openai_key:
        result = _call_openai_compatible(
            "https://api.openai.com/v1/chat/completions",
            openai_key,
            os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "OpenAI",
            system_prompt,
            history_items,
            message,
            temperature,
            max_tokens,
            timeout,
        )
        if result:
            return result

    custom_url = _resolve_setting(db_cfg, "LLM_API_URL", "llm_api_url")
    if custom_url and _is_safe_llm_url(custom_url, allow_local=False):
        custom_key = _resolve_setting(db_cfg, "LLM_API_KEY", "llm_api_key")
        custom_model = _resolve_setting(db_cfg, "LLM_MODEL", "llm_model", "default")
        result = _call_openai_compatible(
            custom_url,
            custom_key,
            custom_model,
            "Custom LLM",
            system_prompt,
            history_items,
            message,
            temperature,
            max_tokens,
            timeout,
        )
        if result:
            return result

    return None


def invoke_chat_llm(
    system_prompt: str,
    history: Optional[List[Any]],
    message: str,
    temperature: float = 0.4,
    max_tokens: int = 800,
    timeout: float = 8.0,
    db: Any = None,
) -> Optional[Tuple[str, str]]:
    """
    Resilient multi-provider LLM router for Helpify across:
    1. Google Gemini API (`GEMINI_API_KEY` / `GOOGLE_API_KEY`)
    2. Groq API (`GROQ_API_KEY`)
    3. OmniRoute Router (`OMNIROUTE_URL` / `OMNIROUTE_API_KEY` / local port 20128)
    4. FreeLLMAPI Router (`FREELLM_URL` / `FREELLM_API_KEY` / local port 3001)
    5. OpenRouter (`OPENROUTER_API_KEY`)
    6. OpenAI (`OPENAI_API_KEY`)
    7. Custom OpenAI-compatible URL (`LLM_API_URL`)
    Supports env vars and Admin Settings DB overrides cleanly.
    """
    db_cfg = _load_db_ai_config(db)
    history_items = _extract_history_messages(history)
    grounded_prompt = _ground_system_prompt(system_prompt, message)
    capped_timeout = min(max(float(timeout), 2.0), 8.0)
    result = _dispatch_chat_llm(
        grounded_prompt, history_items, message[:4000], temperature, max_tokens, capped_timeout, db_cfg
    )
    if not result:
        return None
    return _sanitize_chat_markdown(result[0]), result[1]
