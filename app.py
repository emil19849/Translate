import base64, json, os, re
from flask import Flask, jsonify, render_template_string, request, send_from_directory
from google import genai
from google.genai import types

app = Flask(__name__)
MODEL_NAME = "gemini-2.5-flash"
LANGUAGES_77 = [
    ("en", "English"), ("ru", "Русский"), ("uz", "Oʻzbek"), ("kk", "Қазақша"),
    ("de", "Deutsch"), ("fr", "Français"), ("es", "Español"), ("zh", "中文"),
    ("ja", "日本語"), ("ko", "한국어"), ("ar", "العربية"), ("hi", "हिन्दी"),
    ("pt", "Português"), ("it", "Italiano"), ("tr", "Türkçe"), ("uk", "Українська"),
    ("pl", "Polski"), ("nl", "Nederlands"), ("sv", "Svenska"), ("no", "Norsk"),
    ("da", "Dansk"), ("fi", "Suomi"), ("cs", "Čeština"), ("sk", "Slovenčina"),
    ("hu", "Magyar"), ("ro", "Română"), ("bg", "Български"), ("el", "Ελληνικά"),
    ("he", "עברית"), ("th", "ไทย"), ("vi", "Tiếng Việt"), ("id", "Bahasa Indonesia"),
    ("ms", "Bahasa Melayu"), ("fa", "فارسی"), ("ur", "اردو"), ("bn", "বাংলা"),
    ("ta", "தமிழ்"), ("te", "తెలుగు"), ("mr", "मराठी"), ("gu", "ગુજરાતી"),
    ("kn", "ಕನ್ನಡ"), ("ml", "മലയാളം"), ("pa", "ਪੰਜਾਬੀ"), ("sw", "Kiswahili"),
    ("af", "Afrikaans"), ("sq", "Shqip"), ("am", "አማርኛ"), ("hy", "Հայերեն"),
    ("az", "Azərbaycan"), ("eu", "Euskara"), ("be", "Беларуская"), ("bs", "Bosanski"),
    ("ca", "Català"), ("hr", "Hrvatski"), ("et", "Eesti"), ("tl", "Filipino"),
    ("gl", "Galego"), ("ka", "ქართული"), ("is", "Íslenska"), ("ga", "Gaeilge"),
    ("lv", "Latviešu"), ("lt", "Lietuvių"), ("lb", "Lëtzebuergesch"), ("mk", "Македонски"),
    ("mg", "Malagasy"), ("mt", "Malti"), ("mn", "Монгол"), ("ne", "नेपाली"),
    ("ps", "پښتو"), ("sr", "Српски"), ("si", "සිංහල"), ("sl", "Slovenščina"),
    ("so", "Soomaali"), ("su", "Basa Sunda"), ("tg", "Тоҷикӣ"), ("tk", "Türkmen"),
    ("cy", "Cymraeg"), ("yi", "ייִדיש"), ("zu", "isiZulu"),
]
LEARNING_LANGS = [
    ("en", "English"), ("de", "Deutsch"), ("ru", "Русский"), ("fr", "Français"),
    ("es", "Español"), ("zh", "中文"), ("ja", "日本語"), ("ko", "한국어"),
]
CIS_CODES = {"ru", "uz", "kk", "be", "ky", "tg", "tk", "az", "hy", "ka", "md"}

def get_client():
    k = os.getenv("GEMINI_API_KEY", "").strip()
    return genai.Client(api_key=k) if k else None

def extract_json_object(text: str) -> dict:
    c = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    try: return json.loads(c)
    except Exception:
        m = re.search(r"\{.*\}", c, flags=re.DOTALL)
        if m:
            try: return json.loads(m.group(0))
            except Exception: pass
    return {}

def format_glossary_prompt(glossary: list) -> str:
    if not isinstance(glossary, list): return ""
    pairs = [f"- {i.get('src','').strip()} -> {i.get('dst','').strip()}{' [KEEP/BRAND]' if i.get('lock') else ''}"
             for i in glossary[:20] if isinstance(i, dict) and i.get("src") and i.get("dst")]
    return ("Glossary rules:\n" + "\n".join(pairs) + "\n") if pairs else ""

def detect_default_ui_lang(h: str) -> str:
    for p in (h or "").split(","):
        code = p.split(";")[0].strip().lower().split("-")[0]
        if code in CIS_CODES: return "ru"
        if code == "en": return "en"
    return "en"
@app.get("/")
def index():
    ui = detect_default_ui_lang(request.headers.get("Accept-Language", ""))
    return render_template_string("""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Translate Glass</title><link rel="apple-touch-icon" sizes="180x180" href="/icon.jpg"><link rel="icon" href=/icon.jpg"></head><body><h3>Translate Glass API ready</h3><p>UI: {{ui}}</p></body></html>""", ui=ui))

@app.post("/api/translate")
def api_translate():
    client = get_client()
    if not client: return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    text = str(d.get("text", "")).strip()
    if not text: return jsonify({"error": "Empty text."}), 400
    prompt = f"{format_glossary_prompt(d.get('glossary', []))}Translate {d.get('src','auto')}->{d.get('dst','en')}. JSON: translation, transliteration, why, alternatives.\n{text}"
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=prompt)
        p = extract_json_object(r.text or "")
        return jsonify({"translation": p.get("translation") or (r.text or "").strip(), "transliteration": p.get("transliteration", ""), "why": p.get("why", ""), "alternatives": p.get("alternatives", [])})
    except Exception as e: return jsonify({"error": f"Translation failed: {e}"}), 502

@app.post("/api/refine")
def api_refine():
    client = get_client()
    if not client: return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    prompt = f"{format_glossary_prompt(d.get('glossary', []))}Tone {d.get('tone','natural')}. JSON: refined, note.\n{d.get('text','')}"
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=prompt)
        p = extract_json_object(r.text or "")
        return jsonify({"refined": p.get("refined") or (r.text or "").strip(), "note": p.get("note", "")})
    except Exception as e: return jsonify({"error": f"Refine failed: {e}"}), 502

@app.post("/api/vision")
def api_vision():
    client = get_client()
    if not client: return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    if not d.get("image_base64"): return jsonify({"error": "Missing image."}), 400
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=[types.Part.from_bytes(data=base64.b64decode(d["image_base64"]), mime_type=d.get("mime_type","image/jpeg")), f"Extract and translate to {d.get('dst','en')}. JSON: detected_text, translation."])
        p = extract_json_object(r.text or "")
        return jsonify({"detected_text": p.get("detected_text", ""), "translation": p.get("translation", "")})
    except Exception as e: return jsonify({"error": f"Vision failed: {e}"}), 502

@app.post("/api/learn/task")
def api_learn_task():
    client = get_client()
    if not client: return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=f"Short task {d.get('src','ru')}->{d.get('dst','en')} ({d.get('level','beginner')}). JSON: prompt, target_phrase, transliteration.")
        p = extract_json_object(r.text or "")
        return jsonify({"prompt": p.get("prompt", "Say:"), "target_phrase": p.get("target_phrase", "Hello"), "transliteration": p.get("transliteration", "")})
    except Exception as e: return jsonify({"error": f"Task failed: {e}"}), 502

@app.post("/api/learn/check")
def api_learn_check():
    client = get_client()
    if not client: return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    if not d.get("audio_base64"): return jsonify({"error": "No audio recorded."}), 400
    ui = str(d.get("ui_lang", "en"))
    retry = "Попробуйте ещё раз произнести" if ui == "ru" else "Try speaking again"
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=[types.Part.from_bytes(data=base64.b64decode(d["audio_base64"]), mime_type=d.get("mime_type","audio/webm")), f"Check '{d.get('target_phrase','')}' in {d.get('lang','en')} ({ui}). JSON: score, passed, feedback. If false include '{retry}'."])
        p = extract_json_object(r.text or "")
        score = int(p.get("score", 0) or 0)
        passed = bool(p.get("passed", score >= 70))
        fb = str(p.get("feedback", "")).strip()
        if not passed and retry.lower() not in fb.lower(): fb = f"{retry}. {fb}".strip()
        return jsonify({"score": score, "passed": passed, "feedback": fb or retry})
    except Exception as e: return jsonify({"error": f"Speech check failed: {e}"}), 502
@app.route("/icon.jpg")
def icon_jpg():
    return send_from_directory(".", "icon.jpg", mimetype="image/jpeg")
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
