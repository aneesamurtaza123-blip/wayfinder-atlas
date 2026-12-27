"""
llm.py - optional AI comparison.

For every website the homepage screenshots are sent to ChatGPT (OpenAI),
Claude (Anthropic) and Gemini (Google). Each model answers the same codebook
questions as JSON, so its answers can be compared with the rule-based
measurement (see compare_llm in stats.py).

API keys are read from the environment or from the local file api_keys.env.
They never leave this computer except in the request to the model provider.
"""
import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).parent
KEY_FILE = BASE / "api_keys.env"

PROVIDERS = {
    "chatgpt": {"label": "ChatGPT", "env": "OPENAI_API_KEY", "model_env": "OPENAI_MODEL", "model": "gpt-4o-mini"},
    "claude": {"label": "Claude", "env": "ANTHROPIC_API_KEY", "model_env": "ANTHROPIC_MODEL", "model": "claude-sonnet-4-5"},
    "gemini": {"label": "Gemini", "env": "GEMINI_API_KEY", "model_env": "GEMINI_MODEL", "model": "gemini-2.5-flash"},
}

# measures an AI can judge from screenshots of the homepage alone
LLM_MEASURES = ["M2_menu_items", "M2b_menu_hidden", "M3_search_position", "M3b_search_visible",
                "M5_headlines_first_screen", "M6_page_length_screens", "M7_footer_trust_links"]

PROMPT = """You are a UX researcher coding the navigation design of a news website homepage.
You get two screenshots taken at 1920 x 1080 px: (1) the first screen without scrolling,
(2) the whole homepage, scaled down. Answer ONLY from what is visible. Use these definitions:

M2_menu_items: number of top-level items visible in the main navigation menu (integer; 0 if no visible menu).
M2b_menu_hidden: true if the main menu is hidden behind a menu button (hamburger) and fewer than 3 items are visible.
M3_search_position: where the search field or search icon is: "top-left", "top-center", "top-right", "elsewhere" or "none".
M3b_search_visible: true if a search input field (not only an icon) is visible on the first screen.
M5_headlines_first_screen: number of article headlines (clickable story titles) visible on the first screen (integer).
M6_page_length_screens: height of the whole homepage divided by 1080 px (number, one decimal).
M7_footer_trust_links: how many of these are visible as links on the homepage: imprint/about, contact (0, 1 or 2).

Return a single JSON object with exactly these keys and a short "comment" (max 25 words). No other text."""


# ---------------------------------------------------------------- keys
def load_keys() -> dict:
    keys = {}
    if KEY_FILE.exists():
        for line in KEY_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                keys[k.strip()] = v.strip()
    for p in PROVIDERS.values():
        for name in (p["env"], p["model_env"]):
            if os.environ.get(name):
                keys[name] = os.environ[name]
    return keys


def save_keys(new: dict):
    keys = load_keys()
    for k, v in new.items():
        if v is None:
            continue
        v = v.strip()
        if v == "__delete__":
            keys.pop(k, None)
        elif v:
            keys[k] = v
    KEY_FILE.write_text("# Wayfinder Atlas API keys - keep this file private, never share it\n" +
                        "\n".join(f"{k}={v}" for k, v in keys.items()) + "\n", encoding="utf-8")


def status() -> dict:
    keys = load_keys()
    return {pid: {"label": p["label"], "ready": bool(keys.get(p["env"])),
                  "model": keys.get(p["model_env"]) or p["model"]} for pid, p in PROVIDERS.items()}


# ---------------------------------------------------------------- images
def _png_b64(path: Path, max_w: int, max_h: int) -> str:
    try:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        im.thumbnail((max_w, max_h))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001  (Pillow missing: send original)
        return base64.b64encode(path.read_bytes()).decode()


def _images(site_dir: Path):
    imgs = []
    first, full = site_dir / "first_screen.png", site_dir / "full_page.png"
    if first.exists():
        imgs.append(_png_b64(first, 1600, 900))
    if full.exists():
        imgs.append(_png_b64(full, 700, 7000))
    return imgs


# ---------------------------------------------------------------- HTTP
def _post(url, headers, body, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:300]
        raise RuntimeError(f"HTTP {e.code}: {msg}") from None


def _ask_chatgpt(key, model, imgs, extra):
    content = [{"type": "text", "text": PROMPT + extra}] + [
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in imgs]
    r = _post("https://api.openai.com/v1/chat/completions", {"Authorization": f"Bearer {key}"},
              {"model": model, "temperature": 0, "response_format": {"type": "json_object"},
               "messages": [{"role": "user", "content": content}]})
    return r["choices"][0]["message"]["content"]


def _ask_claude(key, model, imgs, extra):
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}} for b in imgs]
    content.append({"type": "text", "text": PROMPT + extra})
    r = _post("https://api.anthropic.com/v1/messages",
              {"x-api-key": key, "anthropic-version": "2023-06-01"},
              {"model": model, "max_tokens": 600, "temperature": 0,
               "messages": [{"role": "user", "content": content}]})
    return "".join(c.get("text", "") for c in r["content"])


def _ask_gemini(key, model, imgs, extra):
    parts = [{"text": PROMPT + extra}] + [{"inline_data": {"mime_type": "image/jpeg", "data": b}} for b in imgs]
    r = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
              {"x-goog-api-key": key},
              {"contents": [{"parts": parts}],
               "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}})
    return r["candidates"][0]["content"]["parts"][0]["text"]


ASK = {"chatgpt": _ask_chatgpt, "claude": _ask_claude, "gemini": _ask_gemini}


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0) if m else text)
    out = {}
    for k in LLM_MEASURES:
        v = data.get(k)
        if k in ("M2b_menu_hidden", "M3b_search_visible"):
            v = v if isinstance(v, bool) else (str(v).lower() in ("true", "yes", "1") if v is not None else None)
        elif k == "M3_search_position":
            v = str(v).strip().lower() if v is not None else None
        elif v is not None:
            try:
                v = round(float(v), 1)
            except (TypeError, ValueError):
                v = None
        out[k] = v
    out["comment"] = str(data.get("comment", ""))[:200]
    return out


def ask_all(site_dir: Path, models: list, log=print) -> dict:
    """Ask every selected model. Returns {model_id: {...answers} or {"error": ...}}."""
    keys = load_keys()
    imgs = _images(site_dir)
    results = {}
    if not imgs:
        return {m: {"error": "no screenshots (site failed)"} for m in models}
    extra = "\nImage 1 is the first screen, image 2 the whole page."
    for mid in models:
        p = PROVIDERS[mid]
        key = keys.get(p["env"])
        if not key:
            results[mid] = {"error": "no API key"}
            continue
        model = keys.get(p["model_env"]) or p["model"]
        t = time.time()
        for attempt in (1, 2):
            try:
                ans = _parse(ASK[mid](key, model, imgs, extra))
                ans["model"] = model
                ans["seconds"] = round(time.time() - t, 1)
                results[mid] = ans
                log(f"AI {p['label']} ({model}): {json.dumps({k: ans[k] for k in LLM_MEASURES})}")
                break
            except Exception as e:  # noqa: BLE001
                results[mid] = {"error": str(e)[:300], "model": model}
                log(f"AI {p['label']} attempt {attempt} failed: {str(e)[:200]}")
                time.sleep(3)
    (site_dir / "ai_answers.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results
