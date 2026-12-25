import base64, json, os, re
from flask import Flask, jsonify, render_template_string, request, send_from_directory
from google import genai
from google.genai import types

app = Flask(__name__)
MODEL_NAME = "gemini-3.5-flash"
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
    return render_template_string("""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Translate Glass</title>
  <link rel="apple-touch-icon" sizes="180x180" href="/icon.jpg">
  <style>
    :root {  
      --bg1: #160d29;
      --bg2: #2b164d;
      --glass: rgba(255, 255, 255, 0.12);
      --border: rgba(255, 255, 255, 0.22);
      --text: #f5f3ff;
      --muted: #c4b5fd;
      --accent: #8b5cf6;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      color: var(--text);
 background-color: #160d29;     
 background-image: linear-gradient(rgba(14, 10, 26, 0.55),rgba(14, 10, 26, 0.65)), url("/bg-dark.jpg");       
 background-repeat: repeat;       
 background-size: 280px auto;       
      padding: 18px;
    }
    body.light-theme { background-color: #e9e4ff; background-image: linear-gradient(rgba(245, 242, 255, 0.55), rgba(235, 228, 255, 0.65)), url("/bg-light.jpg"); color: #1b1630; }
    .app {
      max-width: 720px;
      margin: 0 auto;
      display: grid;
      gap: 14px;
    }
    .card {
      background: var(--glass);
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border: 1px solid var(--border);
      border-radius: 22px;
      padding: 16px;
    }
    .top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 18px;
    }
    .brand img {
      width: 34px;
      height: 34px;
      border-radius: 10px;
      object-fit: cover;
    }
    .controls {
      display: grid;
      grid-template-columns: 1fr auto 1fr;
      gap: 8px;
      margin-top: 12px;
    }
    select, button, textarea {
      font: inherit;
      color: inherit;
      border-radius: 14px;
      border: 1px solid var(--border);
      background: rgba(15, 10, 30, 0.55);
    }
    select, button { padding: 10px 12px; }
    button { cursor: pointer; }
    button.primary {
      background: var(--accent);
      border-color: transparent;
      font-weight: 600;
    }
    textarea {
      width: 100%;
      min-height: 120px;
      padding: 12px;
      resize: vertical;
      margin-top: 10px;
    }
    .row {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      margin-top: 10px;
      align-items: center;
    }
    .out {
      margin-top: 10px;
      padding: 12px;
      border-radius: 14px;
      background: rgba(15, 10, 30, 0.45);
      border: 1px solid var(--border);
      min-height: 64px;
      white-space: pre-wrap;
    }
    .sub { color: var(--muted); font-size: 13px; margin-top: 6px; }
  </style>
</head>
<body>
  <div class="app">
    <div class="card">
      <div class="top">
        <div class="brand">
          <img src="/icon.jpg" alt="icon">
          <span>Translate Glass</span>
        </div>
        <button type="button" id="swapBtn">⇄</button>
<button type="button" id="themeBtn"Тема</button>        
      </div>
      <div class="controls">
        <select id="srcLang"><option value="auto">Авто</option></select>
        <span style="align-self:center">→</span>
        <select id="dstLang"></select>
      </div>
      <textarea id="srcText" placeholder="Введите текст для перевода..."></textarea>
      <div class="row">
        <button type="button" class="primary" id="trBtn">Перевести</button>
        <button type="button" id="clearBtn">Очистить</button>
        <button type="button" id="speakBtn">Озвучить</button>
        <label style="cursor:pointer">
          <span class="row" style="margin:0;padding:10px 12px;border:1px solid var(--border);border-radius:14px;background:rgba(15,10,30,0.55)">Фото</span>
          <input type="file" id="imgInput" accept="image/*" hidden>
        </label>
      </div>
      <div class="out" id="outText">Перевод появится здесь</div>
      <div class="sub" id="altText"></div>
    </div>
  </div>
  <script>
    const LANGS = [["en","English"],["ru","Русский"],["uz","Oʻzbek"],["de","Deutsch"],["fr","Français"],["es","Español"],["zh","中文"],["ja","日本語"],["ko","한국어"],["ar","العربية"]];
    const srcSel = document.getElementById("srcLang");
    const dstSel = document.getElementById("dstLang");
    for (const [c, n] of LANGS) {
      srcSel.add(new Option(n, c));
      dstSel.add(new Option(n, c));
    }
    dstSel.value = {{ ui|tojson }} === "ru" ? "en" : "ru";

    document.getElementById("swapBtn").onclick = () => {
      if (srcSel.value === "auto") return;
      const t = srcSel.value; srcSel.value = dstSel.value; dstSel.value = t;
    };
    document.getElementById("clearBtn").onclick = () => {
      document.getElementById("srcText").value = "";
      document.getElementById("outText").textContent = "Перевод появится здесь";
      document.getElementById("altText").textContent = "";
    };
    document.getElementById("trBtn").onclick = async () => {
      const text = document.getElementById("srcText").value.trim();
      if (!text) return;
      document.getElementById("outText").textContent = "Перевожу...";
      const r = await fetch("/api/translate", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({text, src: srcSel.value, dst: dstSel.value, glossary: []})
      });
      const j = await r.json();
      document.getElementById("outText").textContent = j.translation || j.error || "";
      document.getElementById("altText").textContent = (j.alternatives && j.alternatives.length) ? "Альтернативы: " + j.alternatives.join(" · ") : "";
    };
    document.getElementById("speakBtn").onclick = () => {
      const t = document.getElementById("outText").textContent;
      if (!t || !window.speechSynthesis) return;
      const u = new SpeechSynthesisUtterance(t);
      u.lang = dstSel.value;
      speechSynthesis.speak(u);
    };
    document.getElementById("imgInput").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = async () => {
      const b64 = String(reader.result).split(",")[1] || "";
      document.getElementById("outText").textContent = "Распознаю...";
      const r = await fetch("/api/vision", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({image_base64: b64, mime_type: f.type || "image/jpeg", dst: dstSel.value})
      });
      const j = await r.json();
      document.getElementById("srcText").value = j.text || "";
      document.getElementById("outText").textContent = j.translation || j.error || "";
     };
     };
      reader.readAsDataURL(f);
      document.addEventListener("DOMContentLoaded", () => { const themeBtn = document.getElementById("themeBtn"); const savedTheme = localStorage.getItem("tg_theme"); if (savedTheme === "light") document.body.classList.add("light-theme"); if (themeBtn) themeBtn.onclick = () => { document.body.classList.toggle("light-theme");  localStorage.setItem("tg_theme", document.body.classList.contains("light-theme") ? "light" : "dark"); }; });
  
  </script>
</body>
</html>""", ui=ui)  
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
@app.route("/bg-dark.jpg")
def bg_dark_jpg():
    return send_from_directory(".","bg-dark.jpg", mimetype="image/jpeg")
@app.route("/bg-light.jpg")
def bg_light_jpg():
    return send_from_directory(".", "bg-light.jpg", mimetype="image/jpeg")
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))





