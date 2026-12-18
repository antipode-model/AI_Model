"""
AI digital empowerment platform - backend (FastAPI).

Six modules share one engine: template -> prompt -> LLM -> validate -> output.
  1. site     : website content generation (field-table template, JSON output, length check)
  2. seo      : SEO title / description / article
  3. kb       : knowledge base building (upload docs, vector index, auto FAQ)
  4. chat     : customer-service Q&A over a knowledge base (vector search + rerank)
  5. edu      : training material generation (optionally grounded on a knowledge base)
  6. industry : industry knowledge digest, saved as reusable "industry templates"
Plus: model routing per module, and a model comparison tool.

Config via environment variables (see README):
  API_URL, API_KEY, MODEL, APP_PASSWORD, MAX_TOKENS, EMBED_*, RERANK_*, RATE_LIMIT
Model routing lives in models.json.
"""
import json
import math
import os
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

import requests
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# All timestamps (leads, usage logs, daily limits) use Taiwan time even if the VPS clock is UTC.
os.environ["TZ"] = os.environ.get("APP_TZ", "Asia/Taipei")
if hasattr(time, "tzset"):
    time.tzset()

BASE = Path(__file__).parent
DATA = BASE / "data"
KB_DIR = DATA / "kb"
IND_DIR = DATA / "industry"
LOG_DIR = BASE / "logs"
TEMPLATE_DIR = BASE / "templates"
for d in (KB_DIR, IND_DIR, LOG_DIR):
    d.mkdir(parents=True, exist_ok=True)

API_URL = os.environ.get("API_URL", "")
API_KEY = os.environ.get("API_KEY", "")
MODEL = os.environ.get("MODEL", "gemma-4-31B-it")  # fallback when models.json has no route
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
DEFAULT_MAX_TOKENS = int(os.environ.get("MAX_TOKENS", "2000"))
# Embedding (vector search). EMBED_URL empty -> auto-guess from API_URL.
EMBED_URL = os.environ.get("EMBED_URL", "")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")
EMBED_INPUT_KEY = os.environ.get("EMBED_INPUT_KEY", "input")
EMBED_MIN_SIM = float(os.environ.get("EMBED_MIN_SIM", "0.3"))
# Reranker (re-orders retrieved chunks). Fails silently back to vector order.
RERANK_ENABLED = os.environ.get("RERANK_ENABLED", "1") not in ("0", "false", "")
RERANK_URL = os.environ.get("RERANK_URL", "")
RERANK_MODEL = os.environ.get("RERANK_MODEL", "BGE-Reranker-V2-M3")
# Max heavy requests per IP per minute (0 = unlimited)
RATE_LIMIT = int(os.environ.get("RATE_LIMIT", "20"))

app = FastAPI(title="AI Digital Empowerment Platform")


# --------------------------------------------------------------------------
# Auth + logging
# --------------------------------------------------------------------------
_rate_hits = defaultdict(list)


_auth_fails = defaultdict(list)


def client_ip(request: Request) -> str:
    """Real client IP; trusts X-Forwarded-For only when the request comes from a local reverse proxy (Caddy/nginx)."""
    host = request.client.host if request.client else "unknown"
    if host in ("127.0.0.1", "::1"):
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip() or host
    return host


# ADMIN_DISABLED=1: this copy only serves the public planner (e.g. an industry-specific site); every admin API answers 404.
ADMIN_DISABLED = os.environ.get("ADMIN_DISABLED", "").strip().lower() in ("1", "true", "yes", "on")


def check_auth(request: Request, x_app_password: Optional[str] = Header(default=None)):
    if ADMIN_DISABLED:
        raise HTTPException(status_code=404, detail="Not Found")
    # APP_PASSWORD empty -> open access (API key is never sent to the browser anyway)
    if not APP_PASSWORD:
        return
    ip = client_ip(request)
    now = time.time()
    fails = [t for t in _auth_fails[ip] if now - t < 600]
    _auth_fails[ip] = fails
    if len(fails) >= 10:
        raise HTTPException(status_code=429, detail="密碼錯誤次數過多，請 10 分鐘後再試")
    if x_app_password != APP_PASSWORD:
        if x_app_password:  # an empty header just means "not logged in yet"
            fails.append(now)
        raise HTTPException(status_code=401, detail="密碼錯誤或未輸入")


def check_heavy(request: Request, x_app_password: Optional[str] = Header(default=None)):
    """Auth + per-IP rate limit, for endpoints that cost API quota."""
    check_auth(request, x_app_password)
    if RATE_LIMIT:
        ip = client_ip(request)
        now = time.time()
        recent = [t for t in _rate_hits[ip] if now - t < 60]
        if len(recent) >= RATE_LIMIT:
            _rate_hits[ip] = recent
            raise HTTPException(status_code=429, detail="使用太頻繁，請稍後一分鐘再試")
        recent.append(now)
        _rate_hits[ip] = recent


def log_usage(module: str, ok: bool, seconds: float, extra: Optional[dict] = None):
    rec = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "module": module,
        "ok": ok,
        "seconds": round(seconds, 2),
    }
    if extra:
        rec.update(extra)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / "usage.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------
# Model routing (models.json)
# --------------------------------------------------------------------------
def load_models_cfg() -> dict:
    try:
        cfg = json.loads((BASE / "models.json").read_text(encoding="utf-8"))
        cfg.setdefault("routing", {})
        cfg.setdefault("models", [])
        return cfg
    except (OSError, ValueError):
        return {"routing": {}, "models": [{"id": MODEL, "label": MODEL, "group": "可用"}]}


AI_BUSY = "AI 服務暫時無法回應，請稍後再試"


def ai_fail(detail: str):
    """Log the real reason on the server only; the browser gets a generic message (no URLs, models or API errors)."""
    print(f"[ai] {detail}", flush=True)
    raise HTTPException(502, AI_BUSY)


def pick_model(module: str, requested: Optional[str] = None) -> str:
    """Model for a module: explicit choice (must be in models.json) > routing > MODEL env."""
    cfg = load_models_cfg()
    ids = {m["id"] for m in cfg["models"]}
    if requested:
        if requested not in ids:
            print(f"[ai] model not in models.json: {requested}", flush=True)
            raise HTTPException(400, "選擇的設定無法使用，請改用「自動」")
        return requested
    return cfg["routing"].get(module) or MODEL


# --------------------------------------------------------------------------
# LLM call
# --------------------------------------------------------------------------
def extract_content(data) -> str:
    """Pull the assistant text out of the response; tolerant of several shapes."""
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        pass
    for key in ("content", "text", "output", "response", "answer", "result"):
        if isinstance(data, dict) and isinstance(data.get(key), str):
            return data[key]
    if isinstance(data, dict):
        for key in ("data", "result"):
            inner = data.get(key)
            if isinstance(inner, dict):
                try:
                    return extract_content(inner)
                except HTTPException:
                    pass
    ai_fail("unparseable response: " + json.dumps(data, ensure_ascii=False)[:500])


def api_model(name):
    """Some API endpoints only accept lower-case model IDs. MODEL_NAME_LOWER=0 turns this off."""
    n = (name or "").strip()
    return n if os.environ.get("MODEL_NAME_LOWER", "1").lower() in ("0", "false", "no") else n.lower()


_TW_CC = None
_LATEX = [("$\\square$", "☐"), ("\\square", "☐"), ("$\\checkmark$", "✓"), ("\\checkmark", "✓"),
          ("$\\rightarrow$", "→"), ("\\rightarrow", "→"), ("$\\to$", "→"), ("$\\times$", "×"), ("\\times", "×")]


# Characters valid in Traditional Chinese too (台灣, 了解, 公里, 皇后…): never treated as evidence of Simplified text.
_TW_AMBIG = set("台了里干后面只系余发云准冲范几咸卷周向夸丰吊回复才斗划制松借尽征症游沈汇历布折采致据谷表")


def to_tw(text: str) -> str:
    """Model output -> Traditional Chinese (Taiwan usage), touching only the parts that contain Simplified characters,
    so Traditional wording such as 項目／了解／台灣 is kept as written. LaTeX symbols -> plain characters."""
    global _TW_CC
    for k, v in _LATEX:
        text = text.replace(k, v)
    try:
        if _TW_CC is None:
            from opencc import OpenCC
            _TW_CC = (OpenCC("s2twp"), OpenCC("s2t"))
        full, char = _TW_CC
        conv = full.convert(text)
        if conv == text:
            return text
        import difflib
        out = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, text, conv, autojunk=False).get_opcodes():
            seg = text[i1:i2]
            simp = op != "equal" and any(c not in _TW_AMBIG and char.convert(c) != c for c in seg)
            out.append(conv[j1:j2] if simp else seg)
        return "".join(out)
    except Exception:
        return text


def _stream_llm(payload: dict, headers: dict, timeout: float) -> str:
    """Streamed chat completion: the gateway gets bytes right away, so long outputs do not hit its ~2-minute 504."""
    p = dict(payload, stream=True)
    try:
        r = requests.post(API_URL, headers=headers, json=p, timeout=(15, 120), stream=True)
    except requests.RequestException as e:
        ai_fail(f"connect error: {e}")
    if r.status_code != 200:
        ai_fail(f"HTTP {r.status_code} model={p['model']}: {r.text[:400]}")
    parts, t0 = [], time.time()
    for raw in r.iter_lines():
        if not raw:
            continue
        line = raw.decode("utf-8", "ignore").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            j = json.loads(data)
        except ValueError:
            continue
        ch = (j.get("choices") or [{}])[0]
        c = (ch.get("delta") or {}).get("content") or ch.get("text") or ""
        if c:
            parts.append(c)
        if time.time() - t0 > max(timeout, 420):
            break
    out = "".join(parts).strip()
    if not out:
        ai_fail("empty streamed response")
    conv = globals().get("to_tw")
    return conv(out) if conv else out


def call_llm(messages, max_tokens: Optional[int] = None, temperature: float = 0.7, model: Optional[str] = None, timeout: float = 180) -> str:
    if not API_URL or not API_KEY:
        raise HTTPException(500, "尚未設定 AI 服務，請聯絡系統管理員")
    payload = {
        "model": api_model(model or MODEL),
        "messages": messages,
        "max_tokens": max_tokens or DEFAULT_MAX_TOKENS,
        "temperature": temperature,
    }
    headers = {"Content-Type": "application/json", "X-API-KEY": API_KEY}
    if (max_tokens or DEFAULT_MAX_TOKENS) >= 3000 and os.environ.get("LLM_STREAM", "1") != "0":
        return _stream_llm(payload, headers, timeout)
    try:
        r = requests.post(API_URL, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as e:
        ai_fail(f"connect error: {e}")
    if r.status_code != 200:
        ai_fail(f"HTTP {r.status_code} model={payload['model']}: {r.text[:400]}")
    try:
        data = r.json()
    except ValueError:
        ai_fail("non-JSON response: " + r.text[:300])
    log_tokens(payload["model"], data)
    return to_tw(extract_content(data).strip())


def log_tokens(model: str, data) -> None:
    """Record token usage when the API reports it (to estimate how many credits were used)."""
    try:
        u = data.get("usage") if isinstance(data, dict) else None
        if not isinstance(u, dict):
            return
        rec = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "model": model,
               "prompt": int(u.get("prompt_tokens") or 0), "completion": int(u.get("completion_tokens") or 0),
               "total": int(u.get("total_tokens") or 0)}
        if not rec["total"]:
            rec["total"] = rec["prompt"] + rec["completion"]
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_DIR / "tokens.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def raw_post(url: str, payload: dict, timeout: int = 60) -> dict:
    if isinstance(payload, dict) and payload.get("model"):
        payload = {**payload, "model": api_model(payload["model"])}
    headers = {"Content-Type": "application/json", "X-API-KEY": API_KEY}
    t0 = time.time()
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as e:
        return {"status": 0, "text": str(e), "json": None, "ms": int((time.time() - t0) * 1000)}
    try:
        j = r.json()
    except ValueError:
        j = None
    return {"status": r.status_code, "text": r.text, "json": j, "ms": int((time.time() - t0) * 1000)}


# --------------------------------------------------------------------------
# Industry templates (saved output of module 6, reusable by modules 1 and 2)
# --------------------------------------------------------------------------
def safe_name(name: str) -> str:
    safe = re.sub(r"[^\w\-]", "_", name.strip())[:60]
    if not safe:
        raise HTTPException(400, "名稱不可為空")
    return safe


def load_industry_tpl(name: Optional[str]) -> str:
    if not name or not name.strip():
        return ""
    p = IND_DIR / f"{safe_name(name)}.md"
    if not p.exists():
        raise HTTPException(404, f"找不到產業模板：{name}")
    return p.read_text(encoding="utf-8")[:6000]


TPL_NOTE = (
    "\n\n【產業知識模板】（供參考以貼近該產業，不要照抄，不要編造模板中沒有的事實）\n"
)


class TplSave(BaseModel):
    name: str
    content: str


@app.post("/api/industry/save", dependencies=[Depends(check_auth)])
def api_industry_save(req: TplSave):
    content = req.content.strip()
    if not content:
        raise HTTPException(400, "內容是空的")
    name = safe_name(req.name)
    (IND_DIR / f"{name}.md").write_text(content[:20000], encoding="utf-8")
    return {"name": name, "chars": len(content)}


DISTILL_SYSTEM = (
    "你是產業知識編輯，使用繁體中文。任務：把『單一店家』已確認的成果，沉澱成可給其他同產業店家重複使用的「產業模板」。\n"
    "規則：\n"
    "1. 只能使用提供的成果內容，不得加入其中沒有的事實，不得編造數據、法規、療效或引用。\n"
    "2. 必須移除店家專屬資訊：店名、人名、電話、地址、網址、價格、營業時間、特定商品名稱，改寫成通用說法；"
    "無法通用的就整句捨棄。\n"
    "3. 凡是『每家店都不一樣、需要店家自己填』的項目，在「店家層欄位」中列成清單，格式：【店家填寫：項目名稱】。\n"
    "4. 總長度控制在 2200 字內，條列、精簡，方便當作後續生成的參考。\n"
    "輸出 Markdown，固定包含：\n"
    "## 客群與痛點（通用）\n## 網站文案結構與語氣\n## 常見問題 FAQ 骨架（問題通用，答案留店家填寫處）\n"
    "## SEO 關鍵字方向\n## 新人教材重點與考核項目\n## 店家層欄位（每家店要自己補的）\n"
)


class DistillItem(BaseModel):
    title: str
    md: str


class DistillReq(BaseModel):
    name: str
    industry: str
    business: str = ""
    store: dict = {}
    items: list[DistillItem]
    confirmed: bool = False
    model: Optional[str] = None


@app.post("/api/industry/distill", dependencies=[Depends(check_heavy)])
def api_industry_distill(req: DistillReq):
    """Turn one store's confirmed outputs into (or merge into) a reusable industry template."""
    if not req.confirmed:
        raise HTTPException(400, "請先確認內容已由店家或負責人檢查過，再存成模板")
    items = [i for i in req.items if i.md.strip()]
    if not items:
        raise HTTPException(400, "沒有可沉澱的內容")
    name = safe_name(req.name)
    path = IND_DIR / f"{name}.md"
    old_n, old_body = 0, ""
    if path.exists():
        old = path.read_text(encoding="utf-8")
        m = re.search(r"累積店家數：(\d+)", old)
        old_n = int(m.group(1)) if m else 1
        old_body = old.split("---", 2)[-1].strip() if old.startswith("---") else old
    t0 = time.time()
    model = pick_model("industry", req.model)
    parts = []
    for it in items:
        parts.append("### " + it.title + "\n" + it.md.strip()[:4500])
    user = f"產業：{req.industry}\n（以下是單一店家的成果，其中的店家專屬資訊都要移除）\n\n" + "\n\n".join(parts)
    if old_body:
        user += ("\n\n【既有產業模板（已累積 %d 家）】請與上述新成果合併：保留兩邊都合理的通用內容，"
                 "重複的合併，不要因為新成果而刪掉既有的共通項目。\n" % old_n) + old_body[:3500]
    try:
        out = call_llm([{"role": "system", "content": DISTILL_SYSTEM}, {"role": "user", "content": user}],
                       max_tokens=3500, model=model)
    except HTTPException:
        log_usage("industry", False, time.time() - t0, {"model": model, "distill": True})
        raise
    n = old_n + 1
    head = (f"---\n來源：店家成果沉澱（人工已確認）；產業：{req.industry.strip()[:40]}；累積店家數：{n}\n"
            f"層級：{'產業層（多店累積）' if n > 1 else '單店沉澱（待更多店家累積）'}\n---\n")
    path.write_text(head + out.strip(), encoding="utf-8")
    log_usage("industry", True, time.time() - t0, {"chars": len(out), "model": model, "distill": True, "stores": n})
    return {"name": name, "stores": n, "chars": len(out), "merged": bool(old_body)}


@app.get("/api/industry/list", dependencies=[Depends(check_auth)])
def api_industry_list():
    return [{"name": p.stem, "chars": len(p.read_text(encoding="utf-8"))} for p in sorted(IND_DIR.glob("*.md"))]


@app.get("/api/industry/get", dependencies=[Depends(check_auth)])
def api_industry_get(name: str):
    p = IND_DIR / f"{safe_name(name)}.md"
    if not p.exists():
        raise HTTPException(404, "找不到這個產業模板")
    return {"name": p.stem, "content": p.read_text(encoding="utf-8")}


# --------------------------------------------------------------------------
# Module 1: website content (field-table template)
# --------------------------------------------------------------------------
FIELD_RE = re.compile(
    r"^\[(\w+)\]\s*(.+?)\s*\|\s*(\d+)\s*-\s*(\d+)\s*字\s*\|\s*(.+?)\s*\|\s*(.*)$"
)


def load_template(name: str):
    safe = re.sub(r"[^\w\-]", "", name)
    path = TEMPLATE_DIR / f"{safe}.txt"
    if not path.exists():
        raise HTTPException(404, f"找不到模板 {name}")
    fields, section = [], ""
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("="):
            section = line.strip("= ").strip()
            continue
        m = FIELD_RE.match(line)
        if m:
            fields.append(
                {
                    "id": m.group(1),
                    "label": m.group(2),
                    "min": int(m.group(3)),
                    "max": int(m.group(4)),
                    "hint": m.group(5),
                    "example": m.group(6),
                    "section": section,
                }
            )
    return fields


def _clean_name(n: str) -> bool:
    try:
        n.encode("utf-8")
        return True
    except UnicodeEncodeError:  # garbled file name left by a bad unzip
        return False


def list_templates():
    return sorted(p.stem for p in TEMPLATE_DIR.glob("*.txt") if _clean_name(p.stem))


def parse_json_loose(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found")
    return json.loads(t[start : end + 1])


def find_violations(fields, result: dict, tol: int = 2):
    bad = []
    for f in fields:
        txt = str(result.get(f["id"], "")).strip()
        n = len(txt)
        if n == 0 or n < f["min"] - tol or n > f["max"] + tol:
            bad.append((f, n))
    return bad


def field_lines(fields):
    return "\n".join(
        f"[{f['id']}] {f['label']} | {f['min']}-{f['max']}字 | {f['hint']} | 原模板示意：{f['example']}"
        for f in fields
    )


class SiteReq(BaseModel):
    template: str = "版型1"
    business: str
    industry: str
    features: str = ""
    style: str = ""
    industry_tpl: str = ""
    model: Optional[str] = None


SITE_SYSTEM = (
    "你是台灣的繁體中文網頁文案寫手。依客戶資料替網站每個欄位撰寫文案。"
    "只輸出一個 JSON 物件：key 是欄位 ID，value 是該欄位的文案字串；不要輸出任何其他文字或程式碼框。"
    "每個欄位的字數（以中文字元計，含標點）必須落在指定範圍內。"
    "『原模板示意』只用來判斷該欄位的位置與長度，絕對不要照抄或翻譯。"
    "不要編造具體數字、獎項、年份或客戶評價內容；客戶姓名請用常見化名。"
    "按鈕欄位用動詞開頭的短詞；標題要有記憶點，內容要符合該產業與客戶特色。"
)


@app.post("/api/site", dependencies=[Depends(check_heavy)])
def api_site(req: SiteReq):
    t0 = time.time()
    model = pick_model("site", req.model)
    fields = load_template(req.template)
    tpl = load_industry_tpl(req.industry_tpl)
    user = (
        f"店名／品牌：{req.business}\n產業：{req.industry}\n"
        f"特色與賣點：{req.features or '（未提供，請依產業合理發揮但不要編造數字）'}\n"
        f"風格語氣：{req.style or '專業親切'}\n"
        + (TPL_NOTE + tpl + "\n" if tpl else "")
        + f"\n欄位清單：\n{field_lines(fields)}"
    )
    messages = [{"role": "system", "content": SITE_SYSTEM}, {"role": "user", "content": user}]
    retried = False
    try:
        raw = call_llm(messages, max_tokens=max(DEFAULT_MAX_TOKENS, 3000), temperature=0.7, model=model)
        try:
            result = parse_json_loose(raw)
        except ValueError:
            result = {}
        bad = find_violations(fields, result)
        if bad:
            retried = True
            fix = "\n".join(
                f"[{f['id']}] {f['label']}：目前 {n} 字，必須 {f['min']}-{f['max']} 字" for f, n in bad
            )
            messages += [
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": "以下欄位字數不符或缺漏，請只針對這些欄位重寫，"
                    "仍然只輸出 JSON 物件（key 為欄位 ID）：\n" + fix,
                },
            ]
            raw2 = call_llm(messages, max_tokens=2000, temperature=0.5, model=model)
            try:
                result.update(parse_json_loose(raw2))
            except ValueError:
                pass
        out = []
        for f in fields:
            txt = str(result.get(f["id"], "")).strip()
            out.append(
                {
                    "id": f["id"],
                    "label": f["label"],
                    "section": f["section"],
                    "text": txt,
                    "len": len(txt),
                    "min": f["min"],
                    "max": f["max"],
                    "ok": f["min"] - 2 <= len(txt) <= f["max"] + 2 and len(txt) > 0,
                }
            )
        log_usage("site", True, time.time() - t0, {"retried": retried, "model": model, "tpl": bool(tpl)})
        return {"fields": out, "retried": retried}
    except HTTPException:
        log_usage("site", False, time.time() - t0, {"model": model})
        raise


# --------------------------------------------------------------------------
# Modules 2, 5, 6: generic text generation
# --------------------------------------------------------------------------
EDU_KB_ADDENDUM = (
    "\n本教材是企業內部的教育訓練教材。內容必須以使用者提供的【企業資料】為準；"
    "資料沒有的內容請標註『需補充』，不要自行編造公司制度、數字或流程。"
)

EDU_HUMAN = (
    "\n寫作風格（很重要）：\n"
    "- 像一位有耐心的前輩在帶新人：用『你』稱呼讀者，句子短、口語自然，避免官腔與空泛口號。\n"
    "- 每個單元先用一個真實情境開場（例如：『第一天上班，客人問你……』），再說明怎麼做、為什麼這樣做。\n"
    "- 每個單元加入『前輩小提醒』（新人常犯的錯與補救方式）和『一句話記住』。\n"
    "- 可以適度鼓勵，但不要誇張；不要使用表情符號。\n"
    "- 遇到專有名詞，馬上用白話解釋一次。\n"
)
EDU_FORMAL = "\n語氣專業、簡潔，多用條列與表格，避免口語與贅詞。\n"
EDU_ASSESS = (
    "\n## 考核套件（要能直接列印使用，全部用 Markdown 表格或清單）\n"
    "1. 新人檢核清單：分『第 1 天／第 1 週／第 1 個月』，每項以『☐』開頭；表格欄位：項目｜驗收標準（具體、可觀察）｜完成日期｜主管簽名。至少 12 項。\n"
    "2. 技能評分表：表格欄位：能力項目｜1 分（需加強）｜2 分（基本）｜3 分（良好）｜4 分（優秀）｜得分。"
    "每個能力項目的每個分數都要寫『可觀察的行為描述』，不能只寫形容詞。5-6 個能力項目，最後列出總分與及格標準。\n"
    "3. 小測驗：5 題選擇題（每題 4 個選項）＋3 題情境題。選擇題附答案與一句解析；情境題附『評分重點』（做到哪幾點才給分）。\n"
    "4. 主管觀察紀錄與面談表：欄位：觀察日期｜情境｜做得好的地方｜需改進｜下次行動｜簽名；另留 3 行空白列供手寫。\n"
    "5. 結訓／試用期結果：總分、是否通過、補強計畫、簽核欄（新人／主管／日期）。\n"
    "規則：公司沒有提供的規定、分數門檻或數字，請標註『（建議值，請依公司調整）』，不要編造公司制度。\n"
)

EDU_THEORY = {
    "綜合": (
        "\n## 管理理論依據（請在輸出中落實，並在最後加『## 理論依據對照』表）\n"
        "- 學習目標：用布魯姆認知層次（Bloom's taxonomy：記憶、理解、應用、分析）寫成『可觀察的行為目標』（動詞＋情境＋標準），並依職能模型拆成 KSA（知識 Knowledge／技能 Skill／態度 Attitude）。\n"
        "- 訓練設計：依 70-20-10 學習模型配置（70% 在職實作、20% 前輩帶領與回饋、10% 課堂學習），每個單元標示屬於哪一類；新人初期用情境領導（Hersey-Blanchard）的『指導型』，逐步放手到『授權型』。\n"
        "- 評量：用柯氏四層評估（Kirkpatrick：反應、學習、行為、成果）；技能評分表採行為錨定評等量表（BARS），每個分數寫具體行為；用 30-60-90 天目標（SMART 原則）追蹤。\n"
        "- 主管回饋：用 SBI（情境 Situation－行為 Behavior－影響 Impact）說法，面談用 GROW（目標、現況、選項、行動）。\n"
        "只說明理論名稱與『在這份教材怎麼用』，不要編造書籍、作者年份、研究數據或引用文獻。\n"
    ),
    "柯氏四層": (
        "\n## 管理理論依據：以柯氏四層評估（Kirkpatrick）為主軸\n"
        "整份教材與考核依序對應 L1 反應（滿意度問卷）、L2 學習（小測驗與實作驗收）、L3 行為（回到工作後 30/60/90 天由主管觀察）、L4 成果（業務指標，標註『建議值，請依公司調整』）。"
        "最後加『## 理論依據對照』表，說明每個教材元素對應哪一層。不要編造引用文獻或數據。\n"
    ),
    "職能KSA": (
        "\n## 管理理論依據：以職能模型（KSA）＋行為錨定評等量表（BARS）為主軸\n"
        "先列出此職務的核心職能，拆成知識／技能／態度，各職能對應教材單元；評分表採 BARS，每個分數層級寫具體可觀察行為。"
        "最後加『## 理論依據對照』表。不要編造引用文獻或數據。\n"
    ),
    "70-20-10": (
        "\n## 管理理論依據：以 70-20-10 學習模型＋情境領導為主軸\n"
        "每個單元標示『70% 在職實作／20% 前輩帶領與回饋／10% 課堂學習』的具體活動，並依新人成熟度說明主管該用指導、教練、支持或授權哪一種帶法。"
        "最後加『## 理論依據對照』表。不要編造引用文獻或數據。\n"
    ),
}


def theory_block(values: dict) -> str:
    t = values.get("theory", "")
    if "不特別" in t or "不套用" in t:
        return ""
    if "柯氏" in t:
        return EDU_THEORY["柯氏四層"]
    if "KSA" in t:
        return EDU_THEORY["職能KSA"]
    if "70-20-10" in t:
        return EDU_THEORY["70-20-10"]
    return EDU_THEORY["綜合"]


def edu_system(base: str, values: dict) -> str:
    kind = values.get("deliverable", "")
    formal = "專業" in values.get("tone", "")
    style = EDU_FORMAL if formal else EDU_HUMAN
    if kind.startswith("新人考核套件"):
        head = ("你是資深的教育訓練設計師與人資顧問，使用繁體中文。依需求只輸出『考核套件』，不要輸出課程講義。"
                "開頭先用 3 句話說明這份考核的目的與使用方式（給主管看）。")
        return head + style + EDU_ASSESS + theory_block(values)
    if kind.startswith("只要檢核清單"):
        return ("你是資深的教育訓練設計師，使用繁體中文。只輸出一份可列印、可打勾的新人檢核清單："
                "分『第 1 天／第 1 週／第 1 個月』，每項以『☐』開頭，表格欄位：項目｜驗收標準（具體、可觀察）｜完成日期｜主管簽名，"
                "至少 20 項，最後附簽核欄。公司沒有提供的規定請標註『（建議值，請依公司調整）』。" + style)
    out = base + style + theory_block(values)
    if kind.startswith("教材＋考核套件"):
        out += EDU_ASSESS
    return out


TEXT_MODULES = {
    "seo": {
        "name": "AI SEO 生成",
        "desc": "輸入頁面主題與關鍵字，產生 SEO 標題、描述、大綱與文章。可選用產業模板，讓內容更貼近產業。",
        "max_tokens": 2500,
        "fields": [
            {"key": "business", "label": "店名／品牌", "type": "text", "placeholder": "例：山嵐服飾"},
            {"key": "industry", "label": "產業", "type": "text", "placeholder": "例：女裝服飾店"},
            {"key": "page_type", "label": "頁面類型", "type": "select",
             "options": ["首頁", "服務／商品頁", "部落格文章", "關於我們"]},
            {"key": "topic", "label": "頁面主題", "type": "text", "placeholder": "例：春季穿搭推薦"},
            {"key": "keywords", "label": "目標關鍵字（逗號分隔）", "type": "text",
             "placeholder": "例：台南女裝, 通勤穿搭"},
            {"key": "industry_tpl", "label": "產業知識模板（可選）", "type": "tpl", "special": True},
        ],
        "system": (
            "你是台灣的資深 SEO 編輯，使用繁體中文與臺灣用語。直接輸出成品，不要任何開場白、自我介紹或結語。"
            "嚴格依下列格式輸出 Markdown，每段一定以『## 』開頭，標題文字照寫，不要加括號說明：\n"
            "## SEO 標題\n（一行，24-32 個字，主關鍵字放前段，語句通順，不要堆疊關鍵字）\n"
            "## Meta 描述\n（一段，70-90 個字，含主關鍵字與行動呼籲）\n"
            "## H1\n（一行）\n"
            "## 文章大綱\n（每行以『H2：』或『H3：』開頭）\n"
            "## 內文\n（約 600 字，依『頁面類型』撰寫：首頁介紹店家與主要服務；服務／商品頁說明內容、流程與適合對象；關於我們寫理念、特色與服務；部落格文章寫實用知識）\n"
            "## 建議的內部連結與相關關鍵字\n（條列）\n"
            "規則：每個關鍵字在標題、描述、H1 各最多出現一次，內文自然出現 2-3 次。"
            "只能使用客戶資料中的事實，不要新增資料沒提到的材料、設施、價格、統計、獎項；"
            "不要使用『功效、療效、治療、改善、保證』等字眼，也不要宣稱健康或身心益處。"
        ),
        "user": "店名／品牌：{business}\n產業：{industry}\n頁面類型：{page_type}\n主題：{topic}\n目標關鍵字：{keywords}",
    },
    "edu": {
        "name": "AI 教材生成",
        "desc": "產生課綱、講義與練習題。可選一個知識庫當資料來源，直接做出企業的新人到職訓練或職務交接教材。",
        "max_tokens": 3500,
        "fields": [
            {"key": "edu_type", "label": "教材類型", "type": "select",
             "options": ["一般課程教材", "新人到職訓練教材", "職務交接 SOP 教材"]},
            {"key": "deliverable", "label": "要產出什麼", "type": "select",
             "options": ["教材＋練習（完整課程）", "新人考核套件（檢核表＋評分表＋小測驗）", "只要檢核清單（可列印打勾）", "教材＋考核套件（內容較長）"]},
            {"key": "tone", "label": "語氣", "type": "select", "options": ["親切，像前輩帶新人", "專業正式"]},
            {"key": "theory", "label": "管理理論架構", "type": "select",
             "options": ["綜合搭配（建議）", "柯氏四層評估為主", "職能模型 KSA＋BARS 為主", "70-20-10＋情境領導為主", "不特別套用理論"]},
            {"key": "topic", "label": "主題／職務", "type": "text",
             "placeholder": "例：門市新進店員到職訓練 或 用 LINE 官方帳號經營小店"},
            {"key": "audience", "label": "學員對象", "type": "text", "placeholder": "例：剛到職的新進店員"},
            {"key": "hours", "label": "課程總時數", "type": "text", "placeholder": "例：3 小時"},
            {"key": "level", "label": "難度", "type": "select", "options": ["入門", "進階", "實作工作坊"]},
            {"key": "extra", "label": "其他要求（可留空）", "type": "textarea",
             "placeholder": "例：多用生活化例子、每單元要有一個小活動"},
            {"key": "kb_name", "label": "資料來源知識庫（可選）", "type": "kb", "special": True},
            {"key": "industry_tpl", "label": "產業知識模板（可選）", "type": "tpl", "special": True},
        ],
        "system": (
            "你是資深的教育訓練設計師，使用繁體中文與臺灣用語。直接輸出成品，不要任何開場白、說明或結語。"
            "這是一份可以直接拿來帶新人的內部講義，要寫到『照著做就會』的深度，不要只是把資料重新條列。依需求輸出 Markdown，段落如下：\n"
            "## 課程名稱\n（一行）\n"
            "## 學習目標\n（3-5 點，每點寫成『在什麼情境下，能做到什麼，做到什麼標準』）\n"
            "## 單元規劃\n（表格：單元｜時間｜重點｜學習方式；學習方式寫『課堂講解／前輩示範／實際上線演練』）\n"
            "## 各單元講義\n每個單元用『### 單元 N：名稱』開頭，並依序包含以下小段，小段標題用『**【小段名稱】**』：\n"
            "**【本單元目標】**（1-2 句，可觀察的行為）\n"
            "**【情境開場】**（一個真實會遇到的場景）\n"
            "**【標準作業流程】**（編號步驟，每步寫：做什麼 → 怎麼做 → 完成標準；至少 4 步）\n"
            "**【標準話術】**（至少 2 組，格式『客人：…』下一行『你：…』）\n"
            "**【常見錯誤與正確做法】**（表格：常見錯誤｜為什麼不行｜正確做法，至少 3 列）\n"
            "**【特殊狀況與回報主管】**（條列：遇到什麼情況、怎麼先處理、何時一定要找主管）\n"
            "**【實作演練】**（角色扮演腳本＋評分要點，評分要點以『☐』開頭）\n"
            "**【前輩小提醒】**、**【一句話記住】**\n"
            "## 第一週帶訓時程\n（表格：天數｜上午｜下午｜當天驗收）\n"
            "## 課後練習\n（5 題情境題，每題附參考答案與評分重點）\n"
            "## 評量方式\n"
            "## 需店家補充的資料\n（條列：教材中標註需補充的項目，以及建議店家提供的 SOP 或規定）\n"
            "若教材類型是『新人到職訓練教材』或『職務交接 SOP 教材』，單元依『職務與角色、日常工作流程（開店、營業中、打烊）、顧客服務與常見狀況、工具與系統、檢核與交接』安排。\n"
            "規則：只能使用提供的資料；資料沒有寫的規定、數字、流程不可以自己訂，"
            "需要時請寫成『建議做法（請依店內規定調整）』，或標註『【需店家補充：…】』。"
            "不要使用數學符號或 LaTeX（例如 $\\rightarrow$），箭頭直接用『→』。"
            "語言要符合學員程度，專有名詞第一次出現時附白話解釋。"
        ),
        "user": "教材類型：{edu_type}\n產出內容：{deliverable}\n語氣：{tone}\n管理理論：{theory}\n主題／職務：{topic}\n學員對象：{audience}\n總時數：{hours}\n難度：{level}\n其他要求：{extra}",
    },
    "industry": {
        "name": "AI 產業知識整理",
        "desc": "把零散的產業資料、筆記或店家口述，整理成一份「產業知識卡」：概況、客群、營運重點、術語、FAQ、SEO 關鍵字、社群貼文與待補清單，每一項都標示來源。可存成「產業模板」，讓 SEO、教材等模組共用同一份產業知識。",
        "max_tokens": 6000,
        "fields": [
            {"key": "industry", "label": "產業", "type": "text", "placeholder": "例：服飾店"},
            {"key": "purpose", "label": "用途", "type": "select",
             "options": ["社群與網站內容", "給客戶看的介紹", "內部教育訓練"]},
            {"key": "material", "label": "原始資料（貼上文章、筆記或店家口述，短短幾句也可以）", "type": "textarea",
             "placeholder": "例：晚上是人潮最多的時段；客人多是附近上班族；常被問能不能修改褲長…"},
        ],
        "system": (
            "你是產業顧問兼知識編輯。任務：把使用者提供的零散資料，整理成一份可重複使用的「產業知識卡」，"
            "給網站文案、SEO、AI 客服與員工教材共用。使用繁體中文（臺灣用語），不要使用 LaTeX 或數學符號。\n"
            "規則：\n"
            "1. 原始資料再少，也要產出完整的知識卡：資料沒寫到的部分，用該產業的一般常識補足。\n"
            "2. 每一筆內容都要在「來源」欄標示：資料＝原始資料明確寫到；常識＝一般產業常識，需店家確認；"
            "待補＝必須由店家提供的具體資訊。\n"
            "3. 不可編造具體數字、價格、店名、地址、證照或得獎紀錄；這類資訊一律標「待補」，並列入待補資料清單。\n"
            "4. 禁止寫「資料未提及，需補充」這類空白內容；也不要寫開場白、自我說明或結語。\n"
            "5. 依用途調整份量：社群與網站內容→客群輪廓與內容素材寫得最完整；給客戶看的介紹→產業概況與 FAQ 寫得最完整；"
            "內部教育訓練→營運關鍵知識、術語與用語提醒寫得最完整。\n"
            "6. 不寫療效、功效、保證有效等誇大或違反廣告法規的說法。\n"
            "7. 表格一律用 Markdown 表格，每格內容精簡（40 字內），不要在表格內換行。\n"
            "嚴格依照下列格式與標題輸出：\n"
            "## 知識卡名稱：（產業）產業知識卡\n"
            "一句話定位（30 字內，說明這個產業提供顧客什麼價值）\n\n"
            "## 一、產業概況\n"
            "| 項目 | 內容 | 來源 |\n（列：主要客群、消費動機、尖峰時段與旺季、主力商品或服務、價格帶、主要銷售通路，共 6 列）\n\n"
            "## 二、客群輪廓\n"
            "| 客群 | 主要需求 | 常見疑慮 | 溝通重點 | 來源 |\n（3 到 4 列）\n\n"
            "## 三、營運關鍵知識\n"
            "| 主題 | 重點說明 | 可以怎麼用 | 來源 |\n（6 到 8 列；「可以怎麼用」寫成：網站／客服／教材／社群 其中之一或多個，加一句具體做法）\n\n"
            "## 四、術語表\n"
            "| 術語 | 白話說明 | 使用情境 |\n（6 到 10 列，挑顧客或新進員工最常遇到的詞）\n\n"
            "## 五、常見問題 FAQ\n"
            "| 顧客問題 | 建議回答 | 來源 |\n（8 列；需要店家資料才能回答的，回答寫「依門市公告為準」並標待補）\n\n"
            "## 六、內容素材\n"
            "### SEO 關鍵字\n"
            "| 關鍵字 | 搜尋意圖 | 建議放在哪一頁 |\n（8 列，搜尋意圖寫：了解／比較／購買／在地 其中之一）\n"
            "### 社群貼文\n"
            "#### 貼文一：（主題）\n（貼文內文 60 到 100 字）\n（3 到 5 個 hashtag）\n"
            "#### 貼文二：（主題）\n……\n#### 貼文三：（主題）\n……\n\n"
            "## 七、用語提醒\n"
            "| 避免的說法 | 建議改成 | 原因 |\n（4 到 6 列）\n\n"
            "## 八、待補資料清單\n"
            "每項一行，格式：☐ 需要店家提供的資料 —— 用在哪裡（5 到 8 項）\n"
        ),
        "user": "產業：{industry}\n用途：{purpose}\n\n原始資料：\n{material}",
    },
}


class TextReq(BaseModel):
    inputs: dict
    model: Optional[str] = None


def kb_context(kb_name: str, query: str, k: int = 8, limit: int = 6000) -> str:
    """Text from a knowledge base for grounding: whole KB when small, else top matches."""
    kb = load_kb(kb_name)
    if not kb["chunks"]:
        raise HTTPException(404, f"知識庫「{kb_name}」是空的或不存在")
    docs = [c for c in kb["chunks"] if c.get("type") == "doc"] or kb["chunks"]
    if sum(len(c["text"]) for c in docs) <= limit:
        picked = docs
    else:
        picked, _, _ = retrieve_smart(kb, query, k)
        picked = picked or docs[:k]
    out, total = [], 0
    for i, c in enumerate(picked):
        if total + len(c["text"]) > limit:
            break
        out.append(f"[資料{i + 1}] {c['text']}")
        total += len(c["text"])
    return "\n\n".join(out)


@app.post("/api/text/{module}", dependencies=[Depends(check_heavy)])
def api_text(module: str, req: TextReq):
    m = TEXT_MODULES.get(module)
    if not m:
        raise HTTPException(404, "沒有這個模組")
    t0 = time.time()
    model = pick_model(module, req.model)
    inputs = dict(req.inputs)
    tpl_name = str(inputs.get("industry_tpl", "") or "").strip()
    kb_name = str(inputs.get("kb_name", "") or "").strip()
    values = {
        f["key"]: str(inputs.get(f["key"], "")).strip() or "（未提供）"
        for f in m["fields"]
        if not f.get("special")
    }
    user = m["user"].format(**values)
    system = m["system"]
    max_tokens = m["max_tokens"]
    if module == "edu":
        system = edu_system(system, values)
        max_tokens = 8000 if values.get("deliverable", "").startswith("教材＋考核") else 6500
    tpl = load_industry_tpl(tpl_name) if tpl_name else ""
    if tpl:
        user += TPL_NOTE + tpl
    if kb_name:
        query = " ".join(v for v in values.values() if v != "（未提供）")[:200]
        user += "\n\n【企業資料】（請以這份資料為依據編寫，沒有的內容標註『需補充』）\n" + kb_context(kb_name, query)
        if module == "edu":
            system += EDU_KB_ADDENDUM
    try:
        out = call_llm(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=max_tokens,
            model=model,
        )
        log_usage(module, True, time.time() - t0, {"chars": len(out), "model": model, "kb": bool(kb_name), "tpl": bool(tpl)})
        return {"text": out}
    except HTTPException:
        log_usage(module, False, time.time() - t0, {"model": model})
        raise


# --------------------------------------------------------------------------
# Embedding (vector search) helpers
# --------------------------------------------------------------------------
_embed_state = {"url": None, "fail_until": 0.0, "last_error": ""}


def api_base_candidates():
    """Guess the API root from the chat URL (…/chat/completions -> …)."""
    u = API_URL.rstrip("/")
    for suf in ("/chat/completions", "/completions", "/chat"):
        if u.endswith(suf):
            return [u[: -len(suf)]]
    p = urlsplit(u)
    root = f"{p.scheme}://{p.netloc}"
    return [u.rsplit("/", 1)[0], root + "/v1", root]


def dedupe(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def embed_candidates():
    if EMBED_URL:
        return [EMBED_URL]
    return dedupe([b + s for b in api_base_candidates() for s in ("/embeddings",)] + [b + "/embed" for b in api_base_candidates()[:1]])


def parse_vectors(j, n: int):
    """Accept OpenAI-style {"data":[{"embedding":[..]}]} and a few other common shapes."""
    items = None
    if isinstance(j, dict):
        for key in ("data", "embeddings", "vectors", "result", "output"):
            v = j.get(key)
            if isinstance(v, list):
                items = v
                break
            if isinstance(v, dict):
                for k2 in ("embeddings", "data", "vectors"):
                    if isinstance(v.get(k2), list):
                        items = v[k2]
                        break
                if items is not None:
                    break
        if items is None and isinstance(j.get("embedding"), list):
            items = [j["embedding"]]
    elif isinstance(j, list):
        items = j
    if not items:
        return None
    if all(isinstance(it, dict) and "index" in it for it in items):
        items = sorted(items, key=lambda it: it["index"])
    vecs = []
    for it in items:
        if isinstance(it, dict):
            it = it.get("embedding") or it.get("vector")
        if not (isinstance(it, list) and it and isinstance(it[0], (int, float))):
            return None
        vecs.append([float(x) for x in it])
    return vecs if len(vecs) == n else None


def embed_texts(texts):
    """Return list of vectors, or None when embedding is unavailable (caller falls back to keywords)."""
    if not API_KEY or not texts:
        return None
    if time.time() < _embed_state["fail_until"]:
        return None
    urls = [_embed_state["url"]] if _embed_state["url"] else embed_candidates()
    last = ""
    for url in urls:
        out, ok = [], True
        for i in range(0, len(texts), 16):
            batch = texts[i : i + 16]
            res = raw_post(url, {"model": EMBED_MODEL, EMBED_INPUT_KEY: batch})
            vecs = parse_vectors(res["json"], len(batch)) if res["status"] == 200 else None
            if vecs is None:
                last = f"{url} -> {res['status']} {res['text'][:200]}"
                ok = False
                break
            out += vecs
        if ok:
            _embed_state["url"] = url
            _embed_state["last_error"] = ""
            return out
    _embed_state["last_error"] = last
    _embed_state["fail_until"] = time.time() + 60  # do not hammer a broken endpoint
    return None


def cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def ensure_vectors(kb: dict):
    """Embed any chunk that has no vector yet. Returns (all_chunks_have_vectors, changed)."""
    changed = False
    if kb.get("embed_model") != EMBED_MODEL and any("vec" in c for c in kb["chunks"]):
        for c in kb["chunks"]:
            c.pop("vec", None)
        changed = True
    missing = [c for c in kb["chunks"] if "vec" not in c]
    if missing:
        vecs = embed_texts([c["text"] for c in missing])
        if vecs is None:
            return False, changed
        for c, v in zip(missing, vecs):
            c["vec"] = [round(x, 5) for x in v]
        kb["embed_model"] = EMBED_MODEL
        changed = True
    return True, changed


# --------------------------------------------------------------------------
# Reranker helpers
# --------------------------------------------------------------------------
_rerank_state = {"url": None, "fail_until": 0.0}


def rerank_candidates():
    if RERANK_URL:
        return [RERANK_URL]
    return dedupe([b + s for b in api_base_candidates() for s in ("/rerank", "/reranking")])


def parse_rerank(j, n: int):
    items = None
    if isinstance(j, dict):
        for key in ("results", "data", "rankings"):
            if isinstance(j.get(key), list):
                items = j[key]
                break
    elif isinstance(j, list):
        items = j
    if not items:
        return None
    out = []
    for it in items:
        if not isinstance(it, dict):
            return None
        idx = it.get("index", it.get("id"))
        sc = it.get("relevance_score", it.get("score"))
        if not isinstance(idx, int) or not isinstance(sc, (int, float)) or not (0 <= idx < n):
            return None
        out.append((idx, float(sc)))
    return sorted(out, key=lambda x: x[1], reverse=True) if out else None


def rerank_docs(query: str, docs):
    """Return [(index, score)] best first, or None when the reranker is unavailable."""
    if not RERANK_ENABLED or not API_KEY or len(docs) < 2:
        return None
    if time.time() < _rerank_state["fail_until"]:
        return None
    urls = [_rerank_state["url"]] if _rerank_state["url"] else rerank_candidates()
    for url in urls:
        res = raw_post(url, {"model": RERANK_MODEL, "query": query, "documents": docs, "top_n": len(docs)}, timeout=30)
        parsed = parse_rerank(res["json"], len(docs)) if res["status"] == 200 else None
        if parsed:
            _rerank_state["url"] = url
            return parsed
    _rerank_state["fail_until"] = time.time() + 120
    return None


# --------------------------------------------------------------------------
# Modules 3 & 4: knowledge base + customer-service chat
# --------------------------------------------------------------------------
def kb_path(name: str) -> Path:
    return KB_DIR / f"{safe_name(name)}.json"


def load_kb(name: str) -> dict:
    p = kb_path(name)
    if not p.exists():
        return {"name": name, "chunks": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_kb(kb: dict):
    kb_path(kb["name"]).write_text(json.dumps(kb, ensure_ascii=False), encoding="utf-8")


def chunk_text(text: str, size: int = 400):
    paras = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        # hard-split very long paragraphs
        while len(p) > size * 1.5:
            cut = p.rfind("。", 0, size)
            cut = cut + 1 if cut > size // 2 else size
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(p[:cut])
            p = p[cut:].strip()
        if len(cur) + len(p) + 1 <= size:
            cur = (cur + "\n" + p).strip()
        else:
            if cur:
                chunks.append(cur)
            cur = p
    if cur:
        chunks.append(cur)
    return chunks


def grams(s: str):
    s = re.sub(r"[\W_]+", "", s.lower())
    if len(s) < 2:
        return set(s)
    return {s[i : i + 2] for i in range(len(s) - 1)}


def retrieve(kb: dict, question: str, k: int = 4):
    q = grams(question)
    if not q:
        return []
    scored = []
    for c in kb["chunks"]:
        g = grams(c["text"])
        if not g:
            continue
        overlap = len(q & g)
        if overlap == 0:
            continue
        score = overlap / math.sqrt(len(g))
        if c.get("type") == "faq":
            score *= 1.3  # FAQ entries are already question-shaped
        scored.append((score, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored[:k]]


def retrieve_smart(kb: dict, question: str, k: int = 4):
    """Vector search when embeddings work; otherwise (or if nothing matches) keyword search.
    Returns (hits, mode, scores)."""
    ok, changed = ensure_vectors(kb)
    if changed:
        save_kb(kb)
    if ok:
        qv = embed_texts([question])
        if qv:
            scored = sorted(((cosine(qv[0], c["vec"]), c) for c in kb["chunks"]), key=lambda x: x[0], reverse=True)
            top = [(s, c) for s, c in scored[:k] if s >= EMBED_MIN_SIM]
            if top:
                return [c for _, c in top], "vector", [round(s, 3) for s, _ in top]
    return retrieve(kb, question, k), "keyword", []


def extract_text(filename: str, raw: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext in (".txt", ".md", ".csv"):
        for enc in ("utf-8", "utf-8-sig", "big5", "cp950"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="ignore")
    if ext == ".pdf":
        from io import BytesIO

        from pypdf import PdfReader

        reader = PdfReader(BytesIO(raw))
        return "\n\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".docx":
        from io import BytesIO

        import docx

        d = docx.Document(BytesIO(raw))
        return "\n\n".join(p.text for p in d.paragraphs if p.text.strip())
    raise HTTPException(400, f"不支援的檔案格式 {ext}（支援 txt / md / csv / pdf / docx）")


FAQ_SYSTEM = (
    "你是客服知識庫編輯，使用繁體中文。只依據提供的資料，整理成 8 組常見問答。"
    "嚴格使用以下格式，每組之間空一行，不要加其他文字：\nQ: 問題\nA: 答案（1-3 句）\n"
    "資料沒有的資訊不要編造。"
)


@app.post("/api/kb/upload", dependencies=[Depends(check_heavy)])
async def api_kb_upload(
    kb_name: str = Form(...),
    text: str = Form(default=""),
    make_faq: bool = Form(default=True),
    model: str = Form(default=""),
    file: Optional[UploadFile] = File(default=None),
):
    t0 = time.time()
    faq_model = pick_model("kb_faq", model or None)
    src = "貼上文字"
    content = text.strip()
    if file is not None and file.filename:
        raw = await file.read()
        content = extract_text(file.filename, raw).strip() + ("\n\n" + content if content else "")
        src = file.filename
    if not content:
        raise HTTPException(400, "請上傳檔案或貼上文字")
    kb = load_kb(kb_name)
    kb["name"] = kb_name
    new_chunks = [{"text": c, "src": src, "type": "doc"} for c in chunk_text(content)]
    kb["chunks"].extend(new_chunks)
    faq_md = ""
    faq_count = 0
    try:
        if make_faq:
            faq_md = call_llm(
                [
                    {"role": "system", "content": FAQ_SYSTEM},
                    {"role": "user", "content": "資料：\n" + content[:8000]},
                ],
                max_tokens=1800,
                temperature=0.3,
                model=faq_model,
            )
            for block in re.split(r"\n\s*\n", faq_md):
                if re.search(r"^Q[:：]", block.strip()) and re.search(r"\nA[:：]", block):
                    kb["chunks"].append({"text": block.strip(), "src": src + "（整理的 FAQ）", "type": "faq"})
                    faq_count += 1
        vec_ok, _ = ensure_vectors(kb)
        save_kb(kb)
        log_usage("kb", True, time.time() - t0, {"chunks": len(new_chunks), "faq": faq_count, "vector": vec_ok, "model": faq_model if make_faq else None})
    except HTTPException:
        save_kb(kb)  # keep the uploaded text even if FAQ generation failed
        log_usage("kb", False, time.time() - t0, {"model": faq_model})
        raise
    return {
        "kb_name": kb_name,
        "added_chunks": len(new_chunks),
        "faq_count": faq_count,
        "total_chunks": len(kb["chunks"]),
        "faq_markdown": faq_md,
    }


@app.get("/api/kb/list", dependencies=[Depends(check_auth)])
def api_kb_list():
    out = []
    for p in sorted(KB_DIR.glob("*.json")):
        kb = json.loads(p.read_text(encoding="utf-8"))
        out.append(
            {
                "name": kb["name"],
                "chunks": len(kb["chunks"]),
                "faq": sum(1 for c in kb["chunks"] if c.get("type") == "faq"),
            }
        )
    return out


class ChatReq(BaseModel):
    kb_name: str
    question: str
    history: list = []
    model: Optional[str] = None


CHAT_SYSTEM = (
    "你是企業的線上客服助理，使用繁體中文，語氣親切簡潔。"
    "只能根據【參考資料】回答。參考資料沒有答案時，請直接說『這部分我不太確定，建議您聯絡專人協助』，"
    "不要猜測或編造。回答最後用 [1]、[2] 標註引用了哪幾段參考資料。"
)


@app.post("/api/chat", dependencies=[Depends(check_heavy)])
def api_chat(req: ChatReq):
    t0 = time.time()
    model = pick_model("chat", req.model)
    kb = load_kb(req.kb_name)
    if not kb["chunks"]:
        raise HTTPException(404, "這個知識庫是空的或不存在")
    hits, mode, scores = retrieve_smart(kb, req.question, 8 if RERANK_ENABLED else 4)
    if len(hits) > 1:
        rr = rerank_docs(req.question, [c["text"] for c in hits])
        if rr:
            hits = [hits[i] for i, _ in rr[:4]]
            scores = [round(s, 3) for _, s in rr[:4]]
            mode += "+rerank"
        else:
            hits, scores = hits[:4], scores[:4]
    else:
        hits, scores = hits[:4], scores[:4]
    if not hits:
        log_usage("chat", True, time.time() - t0, {"hit": 0, "mode": mode, "model": model})
        return {"answer": "這部分我不太確定，建議您聯絡專人協助。", "sources": []}
    ref = "\n\n".join(f"[{i+1}] {c['text']}" for i, c in enumerate(hits))
    messages = [{"role": "system", "content": CHAT_SYSTEM + "\n\n【參考資料】\n" + ref}]
    for h in req.history[-6:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": str(h["content"])})
    messages.append({"role": "user", "content": req.question})
    try:
        ans = call_llm(messages, max_tokens=600, temperature=0.2, model=model)
        log_usage("chat", True, time.time() - t0, {"hit": len(hits), "mode": mode, "model": model})
    except HTTPException:
        log_usage("chat", False, time.time() - t0, {"model": model})
        raise
    return {
        "answer": ans,
        "sources": [
            {"n": i + 1, "src": c["src"], "text": c["text"][:200]}
            for i, c in enumerate(hits)
        ],
    }


# --------------------------------------------------------------------------
# Model comparison
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Meta + static
# --------------------------------------------------------------------------
@app.get("/api/meta", dependencies=[Depends(check_auth)])
def api_meta():
    cfg = load_models_cfg()
    return {
        "templates": list_templates(),
        "text_modules": {
            k: {"name": v["name"], "desc": v["desc"], "fields": v["fields"]} for k, v in TEXT_MODULES.items()
        },
        "models": [m for m in cfg["models"] if m.get("group") != "待申請"],
        "routing": cfg["routing"],
        "configured": bool(API_URL and API_KEY),
    }


@app.get("/api/health")
def api_health():
    return {"ok": True}


# --------------------------------------------------------------------------
# Public lead-gen planner ("AI 智能架站企劃師"): LINE login, free quota, lead log
# Uses the same LLM backend/model routing as the other modules.
# --------------------------------------------------------------------------
import base64
import hashlib
import hmac
import secrets
import threading
from urllib.parse import quote, urlencode

from fastapi.responses import JSONResponse, RedirectResponse

LEAD_DIR = DATA / "leads"          # per-site: quota.json stays here
LEAD_DIR.mkdir(parents=True, exist_ok=True)
# LEADS_FILE lets several sites on one VPS write to one shared lead list (e.g. an industry site -> main site's file).
LEADS_FILE = Path(os.environ.get("LEADS_FILE", "").strip() or (LEAD_DIR / "leads.jsonl"))
LEADS_FILE.parent.mkdir(parents=True, exist_ok=True)
SITE_LABEL = os.environ.get("SITE_LABEL", "主站").strip() or "主站"


def _append_lead(rec: dict) -> None:
    """Append one JSON line; an exclusive file lock keeps two sites from interleaving writes."""
    import fcntl
    line = (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(str(LEADS_FILE), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, line)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
LINE_CHANNEL_ID = os.environ.get("LINE_CHANNEL_ID", "")
LINE_CHANNEL_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
LINE_OA_ID = os.environ.get("LINE_OA_ID", "@your_line_oa")
# "result": generate without login; LINE login is asked when the visitor downloads or applies (default).
# "generate": the old behaviour, LINE login before generating.
LINE_LOGIN_AT = os.environ.get("LINE_LOGIN_AT", "result").strip() or "result"
LINE_BOT_PROMPT = os.environ.get("LINE_BOT_PROMPT", "aggressive").strip()   # add-friend prompt at login: aggressive / normal / empty
LINE_MESSAGING_TOKEN = os.environ.get("LINE_MESSAGING_TOKEN", "").strip()   # OA channel access token, to push the blueprint link


def _line_on() -> bool:
    return bool(LINE_CHANNEL_ID and LINE_CHANNEL_SECRET)
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")  # e.g. https://planner.example.com
LEAD_FREE_LIMIT = int(os.environ.get("LEAD_FREE_LIMIT", "2"))
LEAD_IP_DAILY = int(os.environ.get("LEAD_IP_DAILY", "12"))  # extra cap per IP per day (anti-abuse)
SESSION_SECRET = (os.environ.get("SESSION_SECRET") or hashlib.sha256((APP_PASSWORD + API_KEY + "planner").encode()).hexdigest()).encode()
_lead_lock = threading.Lock()
_ip_hits = defaultdict(list)
_planner_rate = defaultdict(list)


def _sign(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode().rstrip("=")
    sig = hmac.new(SESSION_SECRET, body.encode(), hashlib.sha256).hexdigest()[:32]
    return body + "." + sig


def _unsign(token: str) -> Optional[dict]:
    try:
        body, sig = token.rsplit(".", 1)
        good = hmac.new(SESSION_SECRET, body.encode(), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if data.get("exp", 0) < time.time():
            return None
        return data
    except Exception:
        return None


def _quota_load() -> dict:
    p = LEAD_DIR / "quota.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def _quota_save(q: dict) -> None:
    (LEAD_DIR / "quota.json").write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")


def _line_redirect_uri(request: Request) -> str:
    base = PUBLIC_BASE_URL or str(request.base_url).rstrip("/")
    return base + "/api/planner/line/callback"


@app.get("/planner")
def planner_page():
    return FileResponse(BASE / "static" / "planner.html")


PLANNER_TRACK = os.environ.get("PLANNER_TRACK", "").strip()          # "regulated" forces the base template for every lead
PLANNER_INDUSTRY = os.environ.get("PLANNER_INDUSTRY", "").strip()    # fixed industry; hides the industry question
PLANNER_GO_TEXT = os.environ.get("PLANNER_GO_TEXT", "").strip()      # text of the generate button
PLANNER_CTA_TEXT = os.environ.get("PLANNER_CTA_TEXT", "").strip()    # text of the "send to our LINE" button
PLANNER_LINE_NOTE = os.environ.get("PLANNER_LINE_NOTE", "").strip()  # last line of the pre-filled LINE message
PLANNER_TITLE = os.environ.get("PLANNER_TITLE", "").strip()          # page heading
# Pre-filled LINE message. Placeholders: {city} {company} {colors} {ref}
PLANNER_LINE_TEMPLATE = os.environ.get("PLANNER_LINE_TEMPLATE", "").strip() or \
    "您好，我是{city}{company}，我想請專人協助開通0元試用網站，我的色碼是{colors}，藍圖編號是{ref}"


def planner_line_text(rec: dict) -> str:
    cols = "、".join(c.get("hex", "") for c in (rec.get("colors") or []) if isinstance(c, dict))
    vals = {"city": rec.get("city") or (rec.get("input") or {}).get("city", ""), "company": rec.get("company", ""),
            "colors": cols, "ref": rec.get("ref", "")}
    return re.sub(r"\{(city|company|colors|ref)\}", lambda m: vals[m.group(1)], PLANNER_LINE_TEMPLATE)


@app.get("/q/{ref}")
def planner_line_short(ref: str):
    """Short link used by the desktop QR code: opens LINE on the phone with the message already typed."""
    ref = re.sub(r"[^A-Za-z0-9]", "", ref)[:12]
    oa = quote(LINE_OA_ID, safe="")
    for r in reversed(_read_leads()):
        if r.get("ref") == ref:
            return RedirectResponse(f"https://line.me/R/oaMessage/{oa}/?" + quote(planner_line_text(r), safe=""))
    return RedirectResponse(f"https://line.me/R/ti/p/{oa}")


@app.get("/api/planner/config")
def planner_config():
    feats = [{"id": f["id"], "label": f["label"]} for f in load_routes()["features"]]  # never expose internal names
    return {"line_login": _line_on(), "login_at": LINE_LOGIN_AT if _line_on() else "", "oa_id": LINE_OA_ID, "limit": LEAD_FREE_LIMIT, "features": feats,
            "sdg": [{"n": k, "name": v} for k, v in SDG_NAMES.items()],
            # per-site wording (lets a second copy of the platform run as a dedicated landing page)
            "fixed_industry": bool(PLANNER_INDUSTRY), "go_text": PLANNER_GO_TEXT, "cta_text": PLANNER_CTA_TEXT,
            "line_note": PLANNER_LINE_NOTE, "title": PLANNER_TITLE, "line_template": PLANNER_LINE_TEMPLATE}


@app.get("/api/planner/line/login")
def planner_line_login(request: Request, ref: str = "", act: str = "", did: str = ""):
    if not _line_on():
        raise HTTPException(400, "LINE 登入尚未設定")
    clean = lambda v, n: re.sub(r"[^A-Za-z0-9_-]", "", v or "")[:n]
    state = _sign({"n": secrets.token_hex(8), "exp": time.time() + 600, "ref": clean(ref, 12), "act": clean(act, 8), "did": clean(did, 64)})
    params = {"response_type": "code", "client_id": LINE_CHANNEL_ID, "redirect_uri": _line_redirect_uri(request),
              "state": state, "scope": "profile openid"}
    if LINE_BOT_PROMPT in ("aggressive", "normal"):
        params["bot_prompt"] = LINE_BOT_PROMPT  # asks the visitor to add the linked LINE Official Account as a friend
    return RedirectResponse("https://access.line.me/oauth2/v2.1/authorize?" + urlencode(params))


@app.get("/api/planner/line/callback")
def planner_line_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    st = _unsign(state) or {}
    if error or not code or not st:
        return RedirectResponse("/planner#err=login")
    try:
        r = requests.post("https://api.line.me/oauth2/v2.1/token", data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": _line_redirect_uri(request),
            "client_id": LINE_CHANNEL_ID, "client_secret": LINE_CHANNEL_SECRET}, timeout=20)
        tj = r.json()
        idt, access = tj.get("id_token"), tj.get("access_token", "")
        v = requests.post("https://api.line.me/oauth2/v2.1/verify", data={"id_token": idt, "client_id": LINE_CHANNEL_ID}, timeout=20).json()
        sub = v.get("sub")
        if not sub:
            raise ValueError("no sub")
    except Exception:
        return RedirectResponse("/planner#err=login")
    name = v.get("name", "")
    tok = _sign({"uid": "line:" + sub, "name": name, "exp": time.time() + 7 * 86400})
    friend = None
    try:  # needs the LINE Official Account to be linked to this LINE Login channel
        fr = requests.get("https://api.line.me/friendship/v1/status", headers={"Authorization": "Bearer " + access}, timeout=10)
        if fr.ok:
            friend = bool(fr.json().get("friendFlag"))
    except Exception:
        pass
    pushed = False
    ref = st.get("ref", "")
    if ref:
        rec = _update_lead(ref, lambda x: x.get("uid") in ("anon:" + st.get("did", ""), "line:" + sub),
                           {"uid": "line:" + sub, "name": name, "verified": True, "friend": friend,
                            "linked_at": time.strftime("%Y-%m-%d %H:%M:%S")})
        if rec and friend:
            base = PUBLIC_BASE_URL or str(request.base_url).rstrip("/")
            vt = _sign({"v": ref, "exp": time.time() + 180 * 86400})
            pushed = _line_push(sub, f"【{rec.get('company', '')} 的網站藍圖 #{ref}】\n感謝使用對蹠點架站企劃師！\n\n"
                                     f"查看你的網站藍圖：\n{base}/planner#view={quote(vt)}\n\n"
                                     "想申請 0 元試用網站，直接回覆這則訊息，專人會與你聯繫 😊")
            if pushed:
                _update_lead(ref, lambda x: True, {"pushed": True})
    frag = urlencode({"tok": tok, "ref": ref, "act": st.get("act", ""), "f": "1" if friend else ("0" if friend is False else ""), "p": "1" if pushed else ""})
    return RedirectResponse("/planner#" + frag)


def _line_push(user_id: str, text: str) -> bool:
    if not LINE_MESSAGING_TOKEN:
        return False
    try:
        r = requests.post("https://api.line.me/v2/bot/message/push", headers={"Authorization": "Bearer " + LINE_MESSAGING_TOKEN},
                          json={"to": user_id, "messages": [{"type": "text", "text": text[:4900]}]}, timeout=15)
        if not r.ok:
            print(f"[planner] LINE push failed: {r.status_code} {r.text[:200]}", flush=True)
        return r.ok
    except Exception as e:
        print(f"[planner] LINE push error: {e}", flush=True)
        return False


def _update_lead(ref: str, allow, changes: dict) -> Optional[dict]:
    """Update the newest lead with this ref in place (same inode, under the same lock _append_lead uses)."""
    import fcntl
    if not ref or not LEADS_FILE.exists():
        return None
    with open(LEADS_FILE, "r+", encoding="utf-8") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            lines = f.read().split("\n")
            for i in range(len(lines) - 1, -1, -1):
                if f'"ref": "{ref}"' not in lines[i]:
                    continue
                try:
                    rec = json.loads(lines[i])
                except ValueError:
                    continue
                if rec.get("ref") != ref or not allow(rec):
                    return None
                rec.update(changes)
                lines[i] = json.dumps(rec, ensure_ascii=False)
                f.seek(0)
                f.write("\n".join(lines))
                f.truncate()
                return rec
            return None
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@app.get("/api/planner/blueprint")
def planner_blueprint(t: str = ""):
    """Read-only blueprint for the link pushed to the visitor's LINE."""
    d = _unsign(t or "")
    ref = (d or {}).get("v")
    if not ref:
        raise HTTPException(404, "連結已失效")
    for r in reversed(_read_leads()):
        if r.get("ref") == ref and isinstance(r.get("site"), dict):
            inp = r.get("input", {})
            return {"result": {"ref": ref, "track": r.get("track"), "company": r.get("company"), "city": r.get("city", ""), "industry": r.get("industry"),
                               "hours": inp.get("hours", ""), "features": r.get("features") or inp.get("features", []),
                               "colors": r.get("colors"), "color_reason": r.get("color_reason", ""), "site": r["site"],
                               "edu": r.get("edu", {}), "sdg": r.get("sdg", []), "missing": [], "oa_id": LINE_OA_ID,
                               "headline": r.get("headline", "")}}
    raise HTTPException(404, "找不到這份藍圖")


def _planner_identity(request: Request, token: str, device_id: str) -> dict:
    """Return {uid, name, verified}. With LINE configured a valid LINE token is required."""
    d = _unsign(token) if (token and _line_on()) else None
    if d and str(d.get("uid", "")).startswith("line:"):
        return {"uid": d["uid"], "name": d.get("name", ""), "verified": True}
    if _line_on() and LINE_LOGIN_AT == "generate":
        raise HTTPException(401, "請先使用 LINE 登入")
    did = re.sub(r"[^A-Za-z0-9_-]", "", device_id or "")[:64]
    if len(did) < 8:
        raise HTTPException(400, "缺少裝置識別，請重新整理頁面")
    return {"uid": "anon:" + did, "name": "", "verified": False}


@app.get("/api/planner/quota")
def planner_quota(request: Request, x_planner_token: str = Header(default=""), device_id: str = ""):
    me = _planner_identity(request, x_planner_token, device_id)
    used = _quota_load().get(me["uid"], 0)
    return {"used": used, "limit": LEAD_FREE_LIMIT, "left": max(0, LEAD_FREE_LIMIT - used), "name": me["name"]}


BASIC_KEYWORDS = ("小農", "農", "伴手禮", "餐飲", "餐廳", "咖啡", "烘焙", "麵包", "甜點", "茶", "美食", "小吃", "體驗", "課程", "民宿")
PLUGIN_MAP = {"booking": "表單", "chat": "數位聯繫入口", "social": "社群整合工具"}
PALETTES = {  # order = 主色, 輔色, 強調色, 深色, 淺背景
    "溫暖大地": ["#8B5E3C", "#C58B5B", "#5B7553", "#3B2A1E", "#FBF6EE"],
    "商務藏青": ["#2B4C7E", "#8FA3BF", "#C9A227", "#14213D", "#F5F7FA"],
    "科技藍": ["#0B5FFF", "#7FDBFF", "#1E90FF", "#0A2540", "#F2F8FF"],
    "精品美學": ["#B08D57", "#E8DCCB", "#8C6F6F", "#2B2B2B", "#FAF8F5"],
}


def route_template(industry: str, features: list) -> str:
    feats = set(features or [])
    plugins = []
    if "booking" in feats:
        plugins.append(PLUGIN_MAP["booking"])
    if "chat" in feats:
        plugins.append(PLUGIN_MAP["chat"])
    if "social" in feats:
        plugins.append(PLUGIN_MAP["social"])
    basic = any(k in industry for k in BASIC_KEYWORDS) or "products" in feats
    if basic:
        p = plugins or ["表單", "數位聯繫入口", "社群整合工具"]
        return "適合類型：商品／活動型（自建模板 tpl-basic）＋ " + " + ".join(p)
    return "適合類型：專業服務／商務型" + (" ＋ " + " + ".join(plugins) if plugins else "")


PALETTE_SYSTEM = (
    "你是台灣頂尖的品牌視覺顧問。依客戶資料與色調風格，只輸出一個 JSON 物件，不要任何其他文字："
    "{\"colors\":[{\"hex\":\"#RRGGBB\",\"name\":\"色名\",\"role\":\"用途\"}共5組（主色、輔色、強調色、深色、淺背景）],\"color_reason\":\"50字內配色理由\"}。"
    "配色要符合色調風格與產業，深色與淺背景要有足夠對比。"
)


def _valid_hex(h) -> bool:
    return isinstance(h, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", h.strip() or "") is not None


def _palette_clean(res: dict, tone: str) -> dict:
    cols = res.get("colors") if isinstance(res.get("colors"), list) else []
    cols = [c for c in cols if isinstance(c, dict) and _valid_hex(c.get("hex"))][:5]
    if len(cols) < 5:  # fall back to the preset palette for this tone
        cols = [{"hex": h, "name": "建議色", "role": r} for h, r in zip(PALETTES.get(tone, PALETTES["溫暖大地"]), ["主色", "輔色", "強調色", "深色", "淺背景"])]
    return {"colors": [{"hex": c["hex"].upper(), "name": str(c.get("name", ""))[:12], "role": str(c.get("role", ""))[:12]} for c in cols[:5]],
            "color_reason": str(res.get("color_reason", ""))[:200]}


def _field_kind(label: str) -> str:
    if "按鈕" in label or "CTA" in label.upper():
        return "button"
    if "眉標" in label:
        return "eyebrow"
    if "標題" in label or "主標" in label or label.endswith("標語") or "小標" in label:
        return "title"
    return "text"


def planner_templates() -> list:
    names = [n.strip() for n in os.environ.get("PLANNER_TEMPLATES", "").split(",") if n.strip()]
    avail = list_templates()
    return ([n for n in names if n in avail] or avail)[:4]


ROUTES_DEFAULT = BASE / "planner_routes.json"
ROUTES_FILE = DATA / "planner_routes.json"  # live copy, kept out of install zips so edits survive updates
DEFAULT_FEATURES = [{"id": "products", "label": "精選商品展示"}, {"id": "booking", "label": "24 小時線上預約日曆"},
                    {"id": "chat", "label": "多渠道浮動客服"}, {"id": "social", "label": "社群動態自動同步牆"}]


def load_routes() -> dict:
    """Read data/planner_routes.json (seeded from the shipped default). Never raises."""
    try:
        if ROUTES_DEFAULT.exists():
            ship = ROUTES_DEFAULT.read_text(encoding="utf-8")
            if not ROUTES_FILE.exists():
                ROUTES_FILE.write_text(ship, encoding="utf-8")
            else:
                try:
                    live_v = int(json.loads(ROUTES_FILE.read_text(encoding="utf-8")).get("version", 1))
                except Exception:
                    live_v = 0
                if int(json.loads(ship).get("version", 1)) > live_v:  # newer shipped schema: back up and replace
                    (DATA / "planner_routes.bak.json").write_text(ROUTES_FILE.read_text(encoding="utf-8"), encoding="utf-8")
                    ROUTES_FILE.write_text(ship, encoding="utf-8")
        cfg = json.loads(ROUTES_FILE.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            raise ValueError("not an object")
    except Exception as e:
        print(f"[planner] routes config unreadable, using defaults: {e}", flush=True)
        cfg = {}
    feats = [f for f in cfg.get("features", []) if isinstance(f, dict) and f.get("id") and f.get("label")] or DEFAULT_FEATURES
    tpls = [t for t in cfg.get("templates", []) if isinstance(t, dict) and (t.get("set") or t.get("pages"))]
    return {"features": feats, "templates": tpls, "default_set": cfg.get("default_set", ""),
            "regulated_keywords": [k for k in cfg.get("regulated_keywords", []) if isinstance(k, str) and k.strip()]}


def _set_pages(entry: dict, avail: list) -> list:
    """Stems for one template entry: explicit pages, else <set> + <set>-* in templates/."""
    if entry.get("pages"):
        stems = [p for p in entry["pages"] if p in avail]
    else:
        base = entry.get("set", "")
        stems = [a for a in avail if a == base] + sorted(a for a in avail if a.startswith(base + "-"))
    return stems[:4]


def choose_route(industry: str, features: list) -> dict:
    """Pick the template set that best fits industry + requested features."""
    cfg = load_routes()
    avail = list_templates()
    want = set(features or [])
    best, best_score = None, None
    for t in cfg["templates"]:
        stems = _set_pages(t, avail)
        if not stems:
            continue
        has = set(t.get("features", []))
        ind_hit = any(k and k in industry for k in t.get("industries", []))
        score = (3 if ind_hit else 0) + len(want & has) - 0.5 * len(want - has)
        if best_score is None or score > best_score:
            best, best_score = dict(t, stems=stems, ind_hit=ind_hit), score
    if best is None or (best_score <= 0 and not best["ind_hit"]):
        d = next((t for t in cfg["templates"] if t.get("set") == cfg["default_set"] and _set_pages(t, avail)), None)
        if d:
            best = dict(d, stems=_set_pages(d, avail), ind_hit=False)
        elif best is None:
            best = {"set": "", "name": "預設", "features": [], "stems": planner_templates(), "ind_hit": False}
    label = {f["id"]: f.get("internal") or f["label"] for f in cfg["features"]}
    missing = [label.get(f, f) for f in features if f not in set(best.get("features", []))]
    note = f"套用模板：{best.get('name') or best.get('set')}（{'、'.join(best['stems'])}）"
    note += "；行業" + ("符合" if best["ind_hit"] else "未命中，依功能／預設選擇")
    if missing:
        note += "；需另外加裝：" + "、".join(missing)
    if best.get("note"):
        note += "；備註：" + str(best["note"])
    return {"stems": best["stems"], "name": best.get("name") or best.get("set", ""), "note": note}


REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I to avoid misreading


def new_ref() -> str:
    return "".join(secrets.choice(REF_ALPHABET) for _ in range(6))


class PlannerReq(BaseModel):
    industry: str = ""
    company: str
    city: str = ""
    usp: str = ""
    hours: str = ""
    tone: str = "溫暖大地"
    features: list = []
    sdg: list = []
    device_id: str = ""


SDG_NAMES = {1: "消除貧窮", 2: "終結飢餓", 3: "健康與福祉", 4: "優質教育", 5: "性別平權", 6: "潔淨水與衛生",
             7: "可負擔的潔淨能源", 8: "合適的工作及經濟成長", 9: "工業化、創新及基礎建設", 10: "減少不平等",
             11: "永續城鄉", 12: "負責任的消費與生產", 13: "氣候行動", 14: "保育海洋生態", 15: "保育陸域生態",
             16: "和平、正義及健全制度", 17: "多元夥伴關係"}
REG_BASE_FEATURES = {"products", "booking", "social", "cart"}  # already part of the fixed base template; anything else = paid extra

_RULES = ("規則：店家資料優先；不可編造證照、得獎、年資、媒體報導；不可宣稱醫療或療效；價格一律是『建議值』；繁體中文、親切專業。"
          "只輸出一個 JSON 物件，不要任何其他文字、不要 markdown。")
PL_SITE1_SYSTEM = ("你是台灣在地小店的網站文案企劃。依店家資料撰寫網站主要文案。" + _RULES +
    "格式：{\"hero\":{\"eyebrow\":\"4-8字\",\"title\":\"14-22字主標\",\"subtitle\":\"30-45字\",\"cta\":\"2-5字\"},"
    "\"services\":[{\"title\":\"4-8字\",\"desc\":\"20-30字\"}共3項],"
    "\"about\":{\"title\":\"8-14字\",\"story\":\"80-120字\",\"values\":[{\"title\":\"4-6字\",\"desc\":\"15-25字\"}共3項]},"
    "\"seo\":{\"title\":\"32字內搜尋標題\",\"desc\":\"60-80字搜尋描述\"}}")
PL_SITE2_SYSTEM = ("你是台灣在地小店的商品與活動企劃。依店家資料規劃網站上的商品與活動。" + _RULES +
    "格式：{\"products\":[{\"name\":\"4-10字\",\"price\":\"NT$ 數字\",\"desc\":\"12-20字\",\"tag\":\"2-4字\"}共8項],"
    "\"events\":[{\"name\":\"4-8字活動名稱\",\"price\":\"NT$ 數字\",\"time\":\"HH:MM–HH:MM\",\"place\":\"地點／名額，12字內\"}共3項]}")
PL_KB_SYSTEM = ("你是台灣小店的顧客服務人員。依店家資料撰寫常見問題與線上客服示範。" + _RULES +
    "不確定的資訊（如停車、退換貨細節）回答要寫『請以店家公告為準』。"
    "格式：{\"faq\":[{\"q\":\"顧客常問的問題\",\"a\":\"40-70字回答\"}共5題],"
    "\"chat\":[{\"q\":\"顧客在線上客服會問的一句話\",\"a\":\"AI 客服 30-50字回覆\"}共2組],"
    "\"newsletter\":{\"title\":\"8-14字\",\"desc\":\"20-30字\"}}")
PL_FB_SYSTEM = ("你是台灣小店的社群小編。依店家資料撰寫 Facebook 粉絲專頁內容。" + _RULES +
    "格式：{\"fb_bio\":\"粉絲專頁簡介，2-3行，每行15-30字，用\\n分行\","
    "\"fb_posts\":[{\"text\":\"60-120字貼文，分3-5行（用\\n分行），可用emoji當條列符號（如✅📍🎁）\",\"days_ago\":1到40的整數}共5則]}")
PL_EDU_SYSTEM = (
    "你是企業內訓教材設計師，熟悉 Bloom 認知層次與 70-20-10 學習法，但不要寫出理論名稱以外的編造引用。"
    "依店家資料設計一份『新進人員入門教材』大綱，只輸出一個 JSON 物件："
    "{\"edu\":{\"title\":\"教材名稱\",\"audience\":\"適用對象\",\"units\":[{\"title\":\"單元名稱\",\"goal\":\"學習目標 20字內\",\"points\":[\"重點1\",\"重點2\"],\"quiz\":\"一題小測驗問題\"}共3單元]}"
    "SDG_PART}"
)


PLANNER_FALLBACK_MODEL = os.environ.get("PLANNER_FALLBACK_MODEL", "gemma-4-31B-it")
PLANNER_CALL_TIMEOUT = float(os.environ.get("PLANNER_CALL_TIMEOUT", "75"))


def _llm_json(system: str, user: str, model: str, max_tokens: int, deadline: float = 0) -> Optional[dict]:
    """Two tries at most: the routed model, then the fallback model. Never runs past `deadline`."""
    deadline = deadline or (time.time() + 150)
    models = [model] + ([PLANNER_FALLBACK_MODEL] if PLANNER_FALLBACK_MODEL and PLANNER_FALLBACK_MODEL != model else [model])
    for m in models:
        left = deadline - time.time()
        if left < 15:
            break
        try:
            raw = call_llm([{"role": "system", "content": system}, {"role": "user", "content": user}],
                           max_tokens=max_tokens, temperature=0.7, model=m, timeout=min(PLANNER_CALL_TIMEOUT, left))
            d = parse_json_loose(raw)
            if isinstance(d, dict):
                return d
        except Exception as e:
            print(f"[planner] llm block failed ({m}): {type(e).__name__}: {str(getattr(e, 'detail', e))[:120]}", flush=True)
    return None


def _s(v, n=200) -> str:
    return str(v if v is not None else "").strip()[:n]


def _lst(v, n) -> list:
    return [x for x in v if isinstance(x, dict)][:n] if isinstance(v, list) else []


def _event_dates(n_events: int) -> list:
    """Upcoming dates (Asia/Taipei) spread over the next weeks, cycling through the events."""
    import datetime as _dt
    today = _dt.datetime.utcnow() + _dt.timedelta(hours=8)
    offs = [1, 2, 3, 6, 9, 13, 16]
    out = []
    for i, o in enumerate(offs):
        d = (today + _dt.timedelta(days=o)).date()
        out.append({"date": d.isoformat(), "ev": i % max(1, n_events)})
    return out


def _clean_site(a: dict, b: dict, company: str) -> dict:
    a, b = a or {}, b or {}
    h = a.get("hero") if isinstance(a.get("hero"), dict) else {}
    site = {
        "hero": {"eyebrow": _s(h.get("eyebrow"), 20) or "歡迎光臨", "title": _s(h.get("title"), 40) or company,
                 "subtitle": _s(h.get("subtitle"), 90), "cta": _s(h.get("cta"), 10) or "了解更多"},
        "services": [{"title": _s(x.get("title"), 16), "desc": _s(x.get("desc"), 60)} for x in _lst(a.get("services"), 3)],
        "products": [{"name": _s(x.get("name"), 20), "price": _s(x.get("price"), 16), "desc": _s(x.get("desc"), 40), "tag": _s(x.get("tag"), 8)} for x in _lst(a.get("products"), 8)],
        "events": [{"name": _s(x.get("name"), 16), "price": _s(x.get("price"), 16), "time": _s(x.get("time"), 16), "place": _s(x.get("place"), 24)} for x in _lst(a.get("events"), 3)],
        "seo": {"title": _s((a.get("seo") or {}).get("title"), 40), "desc": _s((a.get("seo") or {}).get("desc"), 120)},
    }
    ab = a.get("about") if isinstance(a.get("about"), dict) else {}
    site["about"] = {"title": _s(ab.get("title"), 30), "story": _s(ab.get("story"), 240),
                     "values": [{"title": _s(x.get("title"), 12), "desc": _s(x.get("desc"), 50)} for x in _lst(ab.get("values"), 3)]}
    site["schedule"] = _event_dates(len(site["events"]))
    site["faq"] = [{"q": _s(x.get("q"), 60), "a": _s(x.get("a"), 160)} for x in _lst(b.get("faq"), 5) if x.get("q")]
    site["chat"] = [{"q": _s(x.get("q"), 60), "a": _s(x.get("a"), 120)} for x in _lst(b.get("chat"), 2) if x.get("q")]
    site["fb_bio"] = _s(b.get("fb_bio"), 160)
    site["fb_posts"] = [{"text": _s(x.get("text"), 320), "days_ago": max(1, min(60, int(x.get("days_ago") or 3) if str(x.get("days_ago", "")).isdigit() else 3))} for x in _lst(b.get("fb_posts"), 5)]
    c = b.get("calc") if isinstance(b.get("calc"), dict) else {}
    site["calc"] = {"title": _s(c.get("title"), 20) or "線上快速試算", "fields": [_s(f, 16) for f in (c.get("fields") or [])[:3] if f] or ["項目", "數量"],
                    "result": _s(c.get("result"), 16) or "預估金額", "note": _s(c.get("note"), 40)}
    nl = b.get("newsletter") if isinstance(b.get("newsletter"), dict) else {}
    site["newsletter"] = {"title": _s(nl.get("title"), 24) or "訂閱最新消息", "desc": _s(nl.get("desc"), 60)}
    return site



# ---- Regulated-industry compliance (e.g. health-related businesses): no efficacy claims, no medical advice ----
REG_SITE_RULES = (
    "\n【法規限制，必須遵守】此店家屬於受廣告法規規範的產業。所有文字（含主標、商品、活動、關於、SEO）"
    "不可提到療效、功效、治療、改善、保證有效等字眼，也不可宣稱任何健康或身體上的益處。"
    "商品與活動請以一般生活用品、文創小物、體驗課程與門市服務為主。"
)
REG_KB_RULES = (
    "\n【法規限制，必須遵守】此店家不得提供醫療或健康建議。FAQ、客服、貼文不可提到療效、功效、症狀或疾病；"
    "顧客問到身體狀況時，一律回答『個人身體狀況請諮詢專業醫療人員』。"
)
REG_EDU_RULES = (
    "\n【法規限制，必須遵守】教材只能是門市服務類：接待與應對、結帳與包裝、商品陳列、活動帶領、環境衛生、顧客資料保護，"
    "以及『遇到身體健康相關問題時，禮貌轉介給專業人員』的應對方式。不可教授任何醫療或療效相關知識。"
)
REG_BANNED = ["療效", "功效", "治療", "治癒", "根治", "改善", "保證有效", "最有效", "無副作用", "症狀", "疾病",
              "抗癌", "降血壓", "降血糖", "處方", "劑量", "服用"]
REG_SAFE_PRODUCTS = [("節氣香包", "手作香包，送禮自用皆宜", "季節限定"), ("手作茶具組", "品茶好器，簡約實用", "招牌推薦"),
                     ("伴手禮禮盒", "精緻包裝，適合送禮", "送禮精選"), ("保溫隨行杯", "日常隨身，保溫好用", "熱銷"),
                     ("文創帆布袋", "店家原創設計", "家居"), ("品茶體驗券", "來店體驗品茶時光", "熱銷"),
                     ("保溫隨行壺", "居家外出都好用", "招牌推薦"), ("節氣明信片組", "收藏節氣之美", "季節限定")]


def _reg_hits(obj, company: str) -> list:
    """Banned words found anywhere in a JSON-like object (store name excluded)."""
    text = json.dumps(obj, ensure_ascii=False).replace(company, "")
    return sorted({w for w in REG_BANNED if w in text})


def _reg_ok(x, company) -> bool:
    return not _reg_hits(x, company)


def _reg_sanitize(site: dict, edu: dict, company: str) -> int:
    """Last line of defence: drop or replace anything still containing banned words. Returns number of fixes."""
    n = 0
    for key in ("events", "faq", "chat", "fb_posts"):
        keep = [x for x in site.get(key, []) if _reg_ok(x, company)]
        n += len(site.get(key, [])) - len(keep)
        site[key] = keep
    prods = []
    for p in site.get("products", []):
        if _reg_ok(p, company):
            prods.append(p)
        else:
            n += 1
    for name, desc, tag in REG_SAFE_PRODUCTS:
        if len(prods) >= 8:
            break
        if all(p["name"] != name for p in prods):
            prods.append({"name": name, "price": "NT$ 建議值", "desc": desc, "tag": tag})
    site["products"] = prods[:8]
    if not site["events"]:
        site["events"] = [{"name": "品茶分享會", "price": "NT$ 建議值", "time": "14:00–16:00", "place": "本店／名額 10 人"}]
        site["schedule"] = _event_dates(1)
    safe = {"hero": {"title": f"歡迎來到{company}", "subtitle": "來店坐坐、喝杯茶，感受在地的生活步調。"},
            "about": {"title": "關於我們", "story": "我們是在地經營的小店，歡迎來店坐坐，認識我們。"},
            "seo": {"title": f"{company}｜官方網站", "desc": f"{company} 官方網站：門市資訊、活動日曆與最新消息。"}}
    for sec, fields in safe.items():
        for k, v in fields.items():
            if not _reg_ok(site.get(sec, {}).get(k, ""), company):
                site[sec][k] = v
                n += 1
    if "values" in site.get("about", {}):
        keep = [v for v in site["about"]["values"] if _reg_ok(v, company)]
        n += len(site["about"]["values"]) - len(keep)
        site["about"]["values"] = keep
    for k in ("fb_bio",):
        if not _reg_ok(site.get(k, ""), company):
            site[k] = f"{company}\n歡迎來店坐坐，追蹤我們掌握最新活動"
            n += 1
    for k in ("services",):
        keep = [v for v in site.get(k, []) if _reg_ok(v, company)]
        n += len(site.get(k, [])) - len(keep)
        site[k] = keep
    if edu:
        keep = [u for u in edu.get("units", []) if _reg_ok(u, company)]
        n += len(edu.get("units", [])) - len(keep)
        edu["units"] = keep
        if not _reg_ok(edu.get("title", ""), company):
            edu["title"] = "門市服務入門教材"
            n += 1
    return n

def is_regulated(industry: str) -> bool:
    cfg = load_routes()
    kws = cfg.get("regulated_keywords") or ["保健", "健康食品", "醫療器材"]
    return any(k and k in industry for k in kws)


@app.post("/api/planner/generate")
def planner_generate(req: PlannerReq, request: Request, x_planner_token: str = Header(default=""),
                     x_app_password: Optional[str] = Header(default=None)):
    ip = client_ip(request)
    # Opened from the admin page (correct admin password): no free-try quota, not counted.
    staff = (not ADMIN_DISABLED) and bool(x_app_password) and bool(APP_PASSWORD) and hmac.compare_digest(x_app_password, APP_PASSWORD)
    now = time.time()
    recent = [t for t in _planner_rate[ip] if now - t < 60]
    if len(recent) >= 6:
        raise HTTPException(429, "使用太頻繁，請稍後再試")
    _planner_rate[ip] = recent + [now]
    me = {"uid": "staff", "name": "後台", "verified": True} if staff else _planner_identity(request, x_planner_token, req.device_id)
    industry, company = (PLANNER_INDUSTRY or req.industry.strip())[:40], req.company.strip()[:60]  # a fixed industry always wins
    city = req.city.strip()[:10]
    if not industry or not company or not city:
        raise HTTPException(400, "請填寫行業、縣市與店名")
    day = time.strftime("%Y-%m-%d")
    with _lead_lock:
        q = _quota_load()
        if not staff and q.get(me["uid"], 0) >= LEAD_FREE_LIMIT:
            raise HTTPException(402, "免費體驗次數已用完，歡迎聯繫對蹠點專人服務")
        iph = [t for t in _ip_hits[ip] if t.startswith(day)]
        if not staff and len(iph) >= LEAD_IP_DAILY:
            raise HTTPException(429, "今日體驗次數已達上限，請明天再試或聯繫對蹠點專人服務")
    tone = req.tone if req.tone in PALETTES else "溫暖大地"
    cfg = load_routes()
    fmap = {f["id"]: f["label"] for f in cfg["features"]}
    internal = {f["id"]: f.get("internal") or f["label"] for f in cfg["features"]}
    feats = [f for f in req.features if f in fmap]
    sdg_user = sorted({int(x) for x in (req.sdg or []) if str(x).isdigit() and 1 <= int(x) <= 17})[:6]
    track = "regulated" if (PLANNER_TRACK == "regulated" or is_regulated(industry)) else "general"
    t0 = time.time()
    model = os.environ.get("PLANNER_MODEL") or pick_model("site", None)
    info = (f"行業：{industry}\n店名：{company}\n所在縣市：{city}\n特色：{req.usp[:300] or '未提供'}\n營業時間：{req.hours[:100] or '未提供'}\n"
            f"品牌色調：{tone}\n網站功能：{'、'.join(fmap[f] for f in feats) or '基本介紹'}")
    if track == "regulated":  # free-text answers must not steer the copy to another industry
        info += (f"\n【重要】這個網站只為『{industry}』門市規劃。店家特色若提到其他行業、產品或服務，一律忽略，"
                 "所有內容仍以此門市（一般商品、活動、門市服務）撰寫。")

    def do_palette():
        user = f"行業：{industry}\n公司名稱：{company}\n特色：{req.usp[:200]}\n色調風格：{tone}"
        d = _llm_json(PALETTE_SYSTEM, user, model, 600)
        return _palette_clean(d or {}, tone)

    reg = track == "regulated"
    deadline = time.time() + float(os.environ.get("PLANNER_DEADLINE", "150"))
    sdg_part = "" if sdg_user else (",\"sdg\":[與此店家業務真正相關的聯合國永續發展目標編號，0到6個整數，沒有明確關聯就給空陣列]")
    blocks = {  # name: (system prompt, max_tokens) -- small parallel calls finish faster than one big one
        "site1": (PL_SITE1_SYSTEM + (REG_SITE_RULES if reg else ""), 1200),
        "site2": (PL_SITE2_SYSTEM + (REG_SITE_RULES if reg else ""), 1200),
        "kb": (PL_KB_SYSTEM + (REG_KB_RULES if reg else ""), 1200),
        "fb": (PL_FB_SYSTEM + (REG_KB_RULES if reg else ""), 1400),
        "edu": (PL_EDU_SYSTEM.replace("SDG_PART", sdg_part) + (REG_EDU_RULES if reg else ""), 1200),
    }
    with ThreadPoolExecutor(max_workers=len(blocks) + 1) as ex:
        fp = ex.submit(do_palette)
        futs = {k: ex.submit(_llm_json, v[0], info, model, v[1], deadline) for k, v in blocks.items()}
        out = {k: f.result() for k, f in futs.items()}
        palette = fp.result()
    compliance = ""
    if reg:  # one rewrite for blocks that still use banned wording, only if there is time left
        retry = {k: _reg_hits(d, company) for k, d in out.items() if d and _reg_hits(d, company)}
        if retry and deadline - time.time() > 40:
            print(f"[planner] compliance rewrite: {retry}", flush=True)
            with ThreadPoolExecutor(max_workers=len(retry)) as ex:
                f2 = {k: ex.submit(_llm_json, blocks[k][0] + f"\n上一版出現不允許的字詞：{'、'.join(h)}。請完全避開這些字詞與相關內容後重寫。",
                                   info, model, blocks[k][1], deadline) for k, h in retry.items()}
                for k, f in f2.items():
                    nd = f.result()
                    if nd:
                        out[k] = nd
    if not out["site1"]:
        log_usage("planner", False, time.time() - t0, {"model": model})
        raise HTTPException(502, "系統目前比較忙碌，這次沒有成功，請稍後再試一次（不會扣除體驗次數）")
    missing = []
    if not out["site2"]:
        missing.append("商品與活動文案")
        out["site2"] = {"products": [{"name": f"商品名稱 {i}", "price": "NT$ 380", "desc": "一句話介紹這個商品的特色", "tag": "熱銷"} for i in range(1, 9)],
                        "events": [{"name": f"活動名稱 {i}", "price": "NT$ 400", "time": "14:00–16:00", "place": "本店／名額 10 人"} for i in range(1, 4)]}
    if not out["kb"]:
        missing.append("常見問題與客服示範")
    if not out["fb"]:
        missing.append("FB 貼文")
    if not out["edu"]:
        missing.append("教材試用")
    a = dict(out["site1"], **out["site2"])
    b = dict(out["kb"] or {}, **(out["fb"] or {}))
    c = out["edu"]
    site = _clean_site(a, b, company)
    c = c or {}
    e = c.get("edu") if isinstance(c.get("edu"), dict) else {}
    edu = {"title": _s(e.get("title"), 40), "audience": _s(e.get("audience"), 40),
           "units": [{"title": _s(u.get("title"), 24), "goal": _s(u.get("goal"), 40),
                      "points": [_s(p, 40) for p in (u.get("points") or [])[:3] if p], "quiz": _s(u.get("quiz"), 80)} for u in _lst(e.get("units"), 3)]}
    if reg:
        fixed = _reg_sanitize(site, edu, company)
        compliance = "通過" if not fixed else f"已自動移除／替換 {fixed} 處不合規內容"
    if sdg_user:
        sdg, sdg_src = sdg_user, "user"
    else:
        raw_sdg = c.get("sdg") if isinstance(c.get("sdg"), list) else []
        sdg = sorted({int(x) for x in raw_sdg if str(x).isdigit() and 1 <= int(x) <= 17})[:6]
        sdg_src = "ai"
    ref = new_ref()
    result = {"ref": ref, "track": track, "company": company, "city": city, "industry": industry, "hours": req.hours[:100],
              "features": feats, "colors": palette["colors"], "color_reason": palette["color_reason"],
              "site": site, "edu": edu, "sdg": sdg, "missing": missing, "oa_id": LINE_OA_ID,
              "headline": site["hero"]["title"]}
    extras = [f for f in feats if f not in REG_BASE_FEATURES] if track == "regulated" else []
    if track == "regulated":
        note = "類型：基礎模板（固定頁：首頁／商城／活動日曆／我的商店後台）"
        note += "；加購功能：" + ("、".join(internal[f] for f in extras) if extras else "無")
    else:
        note = "類型：一般店家；勾選功能：" + ("、".join(internal[f] for f in feats) or "無")
    note += "；FB 動態牆：" + ("有（含在基礎模板）" if track == "regulated" and "social" in feats else "有" if "social" in feats else "無")
    note += "；聯繫我們頁：" + ("有" if "form" in feats else "無")
    if reg:
        note += f"；法規字詞檢查：{compliance}"
    note += f"；SDG：{'、'.join(str(x) for x in sdg) or '無'}（{'店家自選' if sdg_src == 'user' else 'AI 建議'}）"
    with _lead_lock:
        q = _quota_load()
        if not missing and not staff:  # a partial result does not use up a free try
            q[me["uid"]] = q.get(me["uid"], 0) + 1
            _quota_save(q)
        if not staff:
            _ip_hits[ip].append(day + str(time.time()))
        rec = {"ref": ref, "source": "後台" if staff else SITE_LABEL, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "uid": me["uid"], "name": me["name"], "verified": me["verified"],
               "industry": industry, "company": company, "city": city, "track": track, "features": feats, "extras": extras,
               "input": {"city": city, "usp": req.usp[:300], "hours": req.hours[:100], "tone": tone, "features": feats, "sdg": sdg_user},
               "headline": result["headline"], "colors": palette["colors"], "color_reason": palette["color_reason"],
               "site": site, "edu": edu, "sdg": sdg, "sdg_source": sdg_src,
               "internal_template_note": note, "model": model, "ip": ip, "missing": missing}
        _append_lead(rec)
    log_usage("planner", True, time.time() - t0, {"model": model, "verified": me["verified"], "track": track})
    used = q.get(me["uid"], 0)
    if staff:
        return {"result": result, "used": 0, "left": LEAD_FREE_LIMIT, "limit": LEAD_FREE_LIMIT, "staff": True}
    return {"result": result, "used": used, "left": max(0, LEAD_FREE_LIMIT - used), "limit": LEAD_FREE_LIMIT}


def _read_leads() -> list:
    p = LEADS_FILE
    out = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


# Optional secret path for the admin page (e.g. ADMIN_PATH=console-k7x2q9). The password still protects every API.
ADMIN_PATH = os.environ.get("ADMIN_PATH", "").strip().strip("/")
if ADMIN_PATH or ADMIN_DISABLED:
    @app.middleware("http")
    async def hide_admin_static(request: Request, call_next):
        if request.url.path in ("/static/index.html", "/static/index.htm"):
            return Response(status_code=404)
        return await call_next(request)

    if ADMIN_PATH and not ADMIN_DISABLED:
        @app.get("/" + ADMIN_PATH)
        def admin_index():
            return FileResponse(BASE / "static" / "index.html")

    @app.get("/")
    def public_root():
        return RedirectResponse("/planner")
else:
    @app.get("/")
    def index():
        return FileResponse(BASE / "static" / "index.html")
