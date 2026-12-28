import base64
import json
import os
import re
from flask import Flask, jsonify, render_template_string, request, send_from_directory
from google import genai
from google.genai import types

app = Flask(__name__)
MODEL_NAME = "gemini-3.5-flash"

LANGUAGES_77 = [
    ("auto", "Авто"),
    ("en", "English"),
    ("ru", "Русский"),
    ("uz", "O'zbek"),
    ("kk", "Қазақша"),
    ("de", "Deutsch"),
    ("fr", "Français"),
    ("es", "Español"),
    ("zh", "中文"),
    ("ja", "日本語"),
    ("ko", "한국어"),
    ("ar", "العربية"),
    ("hi", "हिन्दी"),
    ("pt", "Português"),
    ("it", "Italiano"),
    ("tr", "Türkçe"),
    ("uk", "Українська"),
    ("pl", "Polski"),
    ("nl", "Nederlands"),
    ("sv", "Svenska"),
    ("no", "Norsk"),
    ("da", "Dansk"),
    ("fi", "Suomi"),
    ("cs", "Čeština"),
    ("sk", "Slovenčina"),
    ("hu", "Magyar"),
    ("ro", "Română"),
    ("bg", "Български"),
    ("el", "Ελληνικά"),
    ("he", "עברית"),
    ("th", "ไทย"),
    ("vi", "Tiếng Việt"),
    ("id", "Bahasa Indonesia"),
    ("ms", "Bahasa Melayu"),
    ("fa", "فارسی"),
    ("ur", "اردو"),
    ("bn", "বাংলা"),
    ("ta", "தமிழ்"),
    ("te", "తెలుగు"),
    ("mr", "मराठी"),
    ("gu", "ગુજરાતી"),
    ("kn", "ಕನ್ನಡ"),
    ("ml", "മലയാളം"),
    ("pa", "ਪੰਜਾਬੀ"),
    ("sw", "Kiswahili"),
    ("af", "Afrikaans"),
    ("sq", "Shqip"),
    ("am", "አማርኛ"),
    ("hy", "Հայերեն"),
    ("az", "Azərbaycan"),
    ("eu", "Euskara"),
    ("be", "Беларуская"),
    ("bs", "Bosanski"),
    ("ca", "Català"),
    ("hr", "Hrvatski"),
    ("et", "Eesti"),
    ("tl", "Filipino"),
    ("gl", "Galego"),
    ("ka", "ქართული"),
    ("is", "Íslenska"),
    ("ga", "Gaeilge"),
    ("lv", "Latviešu"),
    ("lt", "Lietuvių"),
    ("lb", "Lëtzebuergesch"),
    ("mk", "Македонски"),
    ("mg", "Malagasy"),
    ("mt", "Malti"),
    ("mn", "Монгол"),
    ("ne", "नेपाली"),
    ("ps", "پښتو"),
    ("sr", "Српски"),
    ("si", "සිංහල"),
    ("sl", "Slovenščina"),
    ("so", "Soomaali"),
    ("su", "Basa Sunda"),
    ("tg", "Тоҷикӣ"),
    ("tk", "Türkmen"),
    ("cy", "Cymraeg"),
    ("yi", "ייִדיש"),
    ("zu", "isiZulu"),
]

CIS_CODES = {"ru", "uz", "kk", "be", "ky", "tg", "tk", "az", "hy", "ka", "md"}


def get_client():
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    return genai.Client(api_key=key) if key else None


def extract_json_object(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.MULTILINE)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else {}
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(0))
                return data if isinstance(data, dict) else {}
            except Exception:
                pass
    return {}


def format_glossary_prompt(glossary: list) -> str:
    if not isinstance(glossary, list):
        return ""
    pairs = [
        f"{item.get('src', '').strip()} -> {item.get('dst', '').strip()}"
        for item in glossary[:20]
        if isinstance(item, dict) and item.get("src") and item.get("dst")
    ]
    return ("Glossary rules:\n" + "\n".join(pairs) + "\n") if pairs else ""


def detect_default_ui_lang(header_value: str) -> str:
    for part in (header_value or "").split(","):
        code = part.split(";")[0].strip().lower().split("-")[0]
        if code in CIS_CODES:
            return "ru"
        if code == "en":
            return "en"
    return "en"


HTML_TEMPLATE = """<!doctype html>
<html lang="{{ ui }}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
  <title>Translate Glass</title>
  <link rel="icon" type="image/jpeg" href="/icon.jpg">
  <link rel="apple-touch-icon" sizes="180x180" href="/icon.jpg">
  <style>
    :root {
      --bg: #111318;
      --glass: rgba(34, 37, 45, 0.72);
      --glass-strong: rgba(46, 50, 60, 0.82);
      --border: rgba(255, 255, 255, 0.16);
      --text: #f5f7fb;
      --muted: #aeb6c7;
      --divider: rgba(255, 255, 255, 0.14);
      --chip-bg: rgba(255, 255, 255, 0.09);
    }
    body.light-theme {
      --bg: #e9eef7;
      --glass: rgba(255, 255, 255, 0.74);
      --glass-strong: rgba(255, 255, 255, 0.88);
      --border: rgba(18, 24, 38, 0.14);
      --text: #121826;
      --muted: #515c73;
      --divider: rgba(18, 24, 38, 0.12);
      --chip-bg: rgba(18, 24, 38, 0.06);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100dvh;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
      color: var(--text);
      background-color: var(--bg);
      background-image: linear-gradient(rgba(14, 17, 24, 0.62), rgba(14, 17, 24, 0.72)), url("/bg-dark.jpg");
      background-size: cover;
      background-position: center;
      background-attachment: fixed;
      padding: 16px 14px calc(118px + env(safe-area-inset-bottom));
      display: flex;
      justify-content: center;
    }
    body.light-theme {
      background-image: linear-gradient(rgba(238, 243, 252, 0.68), rgba(238, 243, 252, 0.78)), url("/bg-light.jpg");
    }
    .shell {
      width: 100%;
      max-width: 460px;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    .top-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }
    .pill-group {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 8px;
      border-radius: 999px;
      background: var(--glass);
      border: 1px solid var(--border);
      backdrop-filter: blur(20px);
      -webkit-backdrop-filter: blur(20px);
    }
    .icon-btn, .circle-btn {
      border: 1px solid var(--border);
      background: var(--glass);
      color: var(--text);
      backdrop-filter: blur(20px);
      -webkit-backdrop-filter: blur(20px);
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      transition: transform 0.14s ease, background 0.2s ease;
    }
    .icon-btn {
      width: 42px;
      height: 42px;
      border-radius: 999px;
      font-size: 18px;
    }
    .pill-group .icon-btn {
      border: none;
      background: transparent;
      backdrop-filter: none;
      width: 38px;
      height: 36px;
    }
    .pill-group .icon-btn.active {
      background: var(--chip-bg);
      border: 1px solid var(--border);
    }
    .icon-btn:active, .circle-btn:active, .chip:active, .dock-select:active {
      transform: scale(0.96);
    }
    .glass-card {
      border-radius: 28px;
      background: var(--glass);
      border: 1px solid var(--border);
      backdrop-filter: blur(24px);
      -webkit-backdrop-filter: blur(24px);
      padding: 18px;
      box-shadow: 0 18px 44px rgba(0, 0, 0, 0.28);
    }
    .src-wrap {
      position: relative;
      padding-bottom: 14px;
      border-bottom: 1px solid var(--divider);
    }
    textarea {
      width: 100%;
      min-height: 112px;
      border: none;
      outline: none;
      resize: none;
      background: transparent;
      color: var(--text);
      font: inherit;
      font-size: 26px;
      line-height: 1.25;
      padding-right: 40px;
    }
    textarea::placeholder { color: var(--muted); }
    .clear-x {
      position: absolute;
      top: 4px;
      right: 0;
      width: 30px;
      height: 30px;
      border-radius: 999px;
      border: none;
      background: var(--chip-bg);
      color: var(--text);
      cursor: pointer;
      font-size: 15px;
    }
    .dst-block {
      padding-top: 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .translation-text {
      font-size: 28px;
      font-weight: 600;
      line-height: 1.22;
      min-height: 44px;
      word-break: break-word;
    }
    .translit {
      font-size: 14px;
      color: var(--muted);
    }
    .chips {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .chip {
      border: 1px solid var(--border);
      background: var(--chip-bg);
      color: var(--text);
      border-radius: 999px;
      padding: 8px 14px;
      font-size: 14px;
      cursor: pointer;
    }
    .card-actions {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding-top: 6px;
    }
    .action-left, .action-right {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .alt-pill {
      border: 1px solid var(--border);
      background: var(--chip-bg);
      color: var(--text);
      border-radius: 999px;
      padding: 8px 14px;
      font-size: 14px;
      cursor: pointer;
    }
    .media-row {
      display: flex;
      justify-content: center;
      gap: 16px;
      margin-top: 4px;
    }
    .circle-btn {
      width: 54px;
      height: 54px;
      border-radius: 999px;
      font-size: 20px;
    }
    .learn-panel {
      display: none;
      flex-direction: column;
      gap: 12px;
      margin-top: 14px;
      padding-top: 14px;
      border-top: 1px solid var(--divider);
    }
    .learn-panel.open { display: flex; }
    .lang-dock {
      position: fixed;
      left: 14px;
      right: 14px;
      bottom: calc(14px + env(safe-area-inset-bottom));
      max-width: 460px;
      margin: 0 auto;
      display: grid;
      grid-template-columns: 1fr auto 1fr;
      gap: 10px;
      align-items: center;
      z-index: 40;
    }
    .dock-select {
      width: 100%;
      height: 50px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--glass-strong);
      color: var(--text);
      backdrop-filter: blur(22px);
      -webkit-backdrop-filter: blur(22px);
      padding: 0 16px;
      font-size: 15px;
      font-weight: 500;
      text-align: center;
      outline: none;
    }
    .swap-btn {
      width: 50px;
      height: 50px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--glass-strong);
      color: var(--text);
      backdrop-filter: blur(22px);
      -webkit-backdrop-filter: blur(22px);
      font-size: 19px;
      cursor: pointer;
    }
    .status-note {
      font-size: 13px;
      color: var(--muted);
      min-height: 18px;
    }
  </style>
</head>
<body>
  <div class="shell">
    <div class="top-bar">
      <button class="icon-btn" id="themeBtn" type="button" title="Тема">◐</button>
      <div class="pill-group">
        <button class="icon-btn active" id="modeTranslate" type="button" title="Перевод">文A</button>
        <button class="icon-btn" id="modeAlt" type="button" title="Варианты">✦</button>
        <button class="icon-btn" id="modeLearn" type="button" title="Практика">🎓</button>
      </div>
      <button class="icon-btn" id="copyAllBtn" type="button" title="Копировать">⧉</button>
    </div>

    <div class="glass-card">
      <div class="src-wrap">
        <textarea id="srcText" placeholder="Введите текст..."></textarea>
        <button class="clear-x" id="clearBtn" type="button" title="Очистить">✕</button>
      </div>

      <div class="dst-block">
        <div class="translation-text" id="outText"></div>
        <div class="translit" id="altMeta"></div>
        <div class="chips" id="altChips"></div>

        <div class="card-actions">
          <div class="action-left">
            <button class="icon-btn" id="speakBtn" type="button" title="Озвучить">🔊</button>
            <button class="alt-pill" id="toggleChipsBtn" type="button">Альтернативы</button>
          </div>
          <div class="action-right">
            <button class="icon-btn" id="pasteBtn" type="button" title="Вставить">📋</button>
            <button class="icon-btn" id="copyOutBtn" type="button" title="Копировать перевод">📄</button>
          </div>
        </div>

        <div class="learn-panel" id="learnPanel">
          <div class="status-note" id="learnPrompt">Нажмите «Новое задание», чтобы потренировать фразу.</div>
          <div class="chips">
            <button class="chip" id="newTaskBtn" type="button">Новое задание</button>
            <button class="chip" id="recBtn" type="button">🎙 Записать голос</button>
          </div>
          <div class="status-note" id="learnResult"></div>
        </div>
      </div>
    </div>

    <div class="media-row">
      <label class="circle-btn" title="Галерея">
        🖼
        <input type="file" id="galleryInput" accept="image/*" hidden>
      </label>
      <label class="circle-btn" title="Камера">
        📷
        <input type="file" id="cameraInput" accept="image/*" capture="environment" hidden>
      </label>
      <button class="circle-btn" id="micBtn" type="button" title="Голос">🎤</button>
      <label class="circle-btn" title="Файл">
        📁
        <input type="file" id="fileInput" accept="image/*,.txt" hidden>
      </label>
    </div>

    <div class="status-note" id="statusNote"></div>
  </div>

  <div class="lang-dock" id="langDock">
    <select class="dock-select" id="srcLang"></select>
    <button class="swap-btn" id="swapBtn" type="button" title="Поменять языки">⇄</button>
    <select class="dock-select" id="dstLang"></select>
  </div>

  <script>
    const LANGS = {{ langs|tojson }};
    const srcSel = document.getElementById("srcLang");
    const dstSel = document.getElementById("dstLang");
    const srcText = document.getElementById("srcText");
    const outText = document.getElementById("outText");
    const altMeta = document.getElementById("altMeta");
    const altChips = document.getElementById("altChips");
    const statusNote = document.getElementById("statusNote");
    const learnPanel = document.getElementById("learnPanel");

    LANGS.forEach(([code, label]) => {
      srcSel.add(new Option(label, code));
      if (code !== "auto") dstSel.add(new Option(label, code));
    });
    srcSel.value = "ru";
    dstSel.value = "en";

    let lastAlternatives = [];
    let showChips = true;
    let translateTimer = null;

    function setStatus(msg) {
      statusNote.textContent = msg || "";
    }

    function applyTheme(isLight) {
      document.body.classList.toggle("light-theme", Boolean(isLight));
      try { localStorage.setItem("tg_theme", isLight ? "light" : "dark"); } catch (e) {}
    }

    let savedTheme = false;
    try { savedTheme = localStorage.getItem("tg_theme") === "light"; } catch (e) {}
    applyTheme(savedTheme);

    document.getElementById("themeBtn").onclick = () => {
      applyTheme(!document.body.classList.contains("light-theme"));
    };

    function renderAlternatives(items) {
      lastAlternatives = Array.isArray(items) ? items.slice(0, 4) : [];
      altChips.innerHTML = "";
      if (!showChips || !lastAlternatives.length) return;
      lastAlternatives.forEach((alt) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "chip";
        btn.textContent = alt;
        btn.onclick = () => { outText.textContent = alt; };
        altChips.appendChild(btn);
      });
    }

    async function runTranslate() {
      const text = srcText.value.trim();
      if (!text) {
        outText.textContent = "";
        altMeta.textContent = "";
        renderAlternatives([]);
        setStatus("");
        return;
      }
      setStatus("Перевожу...");
      try {
        const res = await fetch("/api/translate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text,
            src: srcSel.value,
            dst: dstSel.value,
            glossary: []
          })
        });
        const data = await res.json();
        if (!res.ok) {
          setStatus(data.error || "Ошибка перевода");
          return;
        }
        outText.textContent = data.translation || "";
        altMeta.textContent = data.transliteration || "";
        renderAlternatives(data.alternatives || []);
        setStatus("");
      } catch (err) {
        setStatus("Ошибка сети");
      }
    }

    srcText.addEventListener("input", () => {
      clearTimeout(translateTimer);
      translateTimer = setTimeout(runTranslate, 450);
    });

    document.getElementById("clearBtn").onclick = () => {
      srcText.value = "";
      outText.textContent = "";
      altMeta.textContent = "";
      renderAlternatives([]);
      setStatus("");
    };

    document.getElementById("swapBtn").onclick = () => {
      const prevSrc = srcSel.value;
      const prevDst = dstSel.value;
      srcSel.value = prevDst;
      dstSel.value = prevSrc === "auto" ? "ru" : prevSrc;
      if (outText.textContent.trim()) {
        srcText.value = outText.textContent.trim();
        runTranslate();
      }
    };

    dstSel.onchange = runTranslate;
    srcSel.onchange = runTranslate;

    document.getElementById("toggleChipsBtn").onclick = () => {
      showChips = !showChips;
      renderAlternatives(lastAlternatives);
    };

    document.getElementById("modeTranslate").onclick = () => {
      learnPanel.classList.remove("open");
      showChips = true;
      renderAlternatives(lastAlternatives);
    };
    document.getElementById("modeAlt").onclick = () => {
      learnPanel.classList.remove("open");
      showChips = true;
      renderAlternatives(lastAlternatives);
      if (srcText.value.trim()) runTranslate();
    };
    document.getElementById("modeLearn").onclick = () => {
      learnPanel.classList.toggle("open");
    };

    async function copyText(val) {
      if (!val) return;
      try {
        await navigator.clipboard.writeText(val);
        setStatus("Скопировано");
      } catch (e) {
        setStatus("Не удалось скопировать");
      }
    }

    document.getElementById("copyOutBtn").onclick = () => copyText(outText.textContent.trim());
    document.getElementById("copyAllBtn").onclick = () => copyText(`${srcText.value.trim()}\n${outText.textContent.trim()}`.trim());

    document.getElementById("pasteBtn").onclick = async () => {
      try {
        srcText.value = await navigator.clipboard.readText();
        runTranslate();
      } catch (e) {
        setStatus("Вставьте текст вручную");
      }
    };

    document.getElementById("speakBtn").onclick = () => {
      const text = outText.textContent.trim();
      if (!text || !window.speechSynthesis) return;
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = dstSel.value;
      window.speechSynthesis.speak(utter);
    };

    async function handleImageFile(file) {
      if (!file) return;
      setStatus("Распознаю изображение...");
      const reader = new FileReader();
      reader.onload = async () => {
        const b64 = String(reader.result).split(",")[1] || "";
        const res = await fetch("/api/vision", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            image_base64: b64,
            mime_type: file.type || "image/jpeg",
            dst: dstSel.value
          })
        });
        const data = await res.json();
        if (data.detected_text) srcText.value = data.detected_text;
        if (data.translation) outText.textContent = data.translation;
        setStatus(data.error || "");
      };
      reader.readAsDataURL(file);
    }

    ["galleryInput", "cameraInput", "fileInput"].forEach((id) => {
      const input = document.getElementById(id);
      input.onchange = async () => {
        const file = input.files && input.files[0];
        if (!file) return;
        if (file.type && file.type.startsWith("image/")) {
          handleImageFile(file);
        } else {
          srcText.value = await file.text();
          runTranslate();
        }
      };
    });

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    document.getElementById("micBtn").onclick = () => {
      if (!SpeechRec) {
        setStatus("Голосовой ввод не поддерживается в этом браузере");
        return;
      }
      const rec = new SpeechRec();
      rec.lang = srcSel.value === "auto" ? "ru-RU" : srcSel.value;
      rec.onresult = (ev) => {
        srcText.value = ev.results[0][0].transcript;
        runTranslate();
      };
      rec.start();
    };

    let targetPhrase = "Hello";
    document.getElementById("newTaskBtn").onclick = async () => {
      setStatus("Готовлю задание...");
      const res = await fetch("/api/learn/task", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ src: srcSel.value, dst: dstSel.value, level: "beginner" })
      });
      const data = await res.json();
      targetPhrase = data.target_phrase || "Hello";
      document.getElementById("learnPrompt").textContent = `${data.prompt || "Скажите:"} ${targetPhrase}`;
      setStatus("");
    };

    let mediaRecorder = null;
    let audioChunks = [];
    document.getElementById("recBtn").onclick = async () => {
      if (!mediaRecorder || mediaRecorder.state === "inactive") {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        audioChunks = [];
        mediaRecorder = new MediaRecorder(stream);
        mediaRecorder.ondataavailable = (e) => audioChunks.push(e.data);
        mediaRecorder.onstop = async () => {
          const blob = new Blob(audioChunks, { type: "audio/webm" });
          const reader = new FileReader();
          reader.onload = async () => {
            const b64 = String(reader.result).split(",")[1] || "";
            const res = await fetch("/api/learn/check", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                audio_base64: b64,
                mime_type: "audio/webm",
                target_phrase: targetPhrase,
                ui_lang: "{{ ui }}"
              })
            });
            const data = await res.json();
            document.getElementById("learnResult").textContent = data.feedback || data.error || "";
          };
          reader.readAsDataURL(blob);
        };
        mediaRecorder.start();
        setStatus("Идёт запись... нажмите ещё раз для проверки");
      } else {
        mediaRecorder.stop();
      }
    };

    const dock = document.getElementById("langDock");
    function syncDock() {
      if (!dock || !window.visualViewport) return;
      const vv = window.visualViewport;
      const overlap = Math.max(0, window.innerHeight - (vv.height + vv.offsetTop));
      dock.style.bottom = `calc(${14 + overlap}px + env(safe-area-inset-bottom))`;
    }
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", syncDock);
      window.visualViewport.addEventListener("scroll", syncDock);
    }
    syncDock();
  </script>
</body>
</html>
"""


@app.get("/")
def index():
    ui = detect_default_ui_lang(request.headers.get("Accept-Language", ""))
    return render_template_string(HTML_TEMPLATE, ui=ui, langs=LANGUAGES_77)


@app.post("/api/translate")
def api_translate():
    client = get_client()
    if not client:
        return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    text = str(d.get("text", "")).strip()
    if not text:
        return jsonify({"error": "Empty text."}), 400
    prompt = (
        f"{format_glossary_prompt(d.get('glossary', []))}"
        f"Translate from {d.get('src', 'auto')} to {d.get('dst', 'en')}. "
        f"Return JSON with keys: translation, transliteration, alternatives (array of up to 4 short variants).\n{text}"
    )
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=prompt)
        p = extract_json_object(r.text or "")
        return jsonify({
            "translation": p.get("translation") or (r.text or "").strip(),
            "transliteration": p.get("transliteration", ""),
            "alternatives": p.get("alternatives", []),
        })
    except Exception as e:
        return jsonify({"error": f"Translation failed: {e}"}), 502


@app.post("/api/vision")
def api_vision():
    client = get_client()
    if not client:
        return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    if not d.get("image_base64"):
        return jsonify({"error": "Missing image."}), 400
    try:
        part = types.Part.from_bytes(
            data=base64.b64decode(d["image_base64"]),
            mime_type=d.get("mime_type", "image/jpeg"),
        )
        prompt = f"Extract text and translate to {d.get('dst', 'en')}. Return JSON: detected_text, translation."
        r = client.models.generate_content(model=MODEL_NAME, contents=[part, prompt])
        p = extract_json_object(r.text or "")
        return jsonify({
            "detected_text": p.get("detected_text", ""),
            "translation": p.get("translation") or (r.text or "").strip(),
        })
    except Exception as e:
        return jsonify({"error": f"Vision failed: {e}"}), 502


@app.post("/api/learn/task")
def api_learn_task():
    client = get_client()
    if not client:
        return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    try:
        prompt = (
            f"Short speaking task from {d.get('src', 'ru')} to {d.get('dst', 'en')} "
            f"({d.get('level', 'beginner')}). Return JSON: prompt, target_phrase."
        )
        r = client.models.generate_content(model=MODEL_NAME, contents=prompt)
        p = extract_json_object(r.text or "")
        return jsonify({
            "prompt": p.get("prompt", "Say:"),
            "target_phrase": p.get("target_phrase", "Hello"),
        })
    except Exception as e:
        return jsonify({"error": f"Task failed: {e}"}), 502


@app.post("/api/learn/check")
def api_learn_check():
    client = get_client()
    if not client:
        return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    if not d.get("audio_base64"):
        return jsonify({"error": "No audio recorded."}), 400
    ui = str(d.get("ui_lang", "en"))
    retry = "Попробуйте ещё раз произнести" if ui == "ru" else "Try speaking again"
    try:
        part = types.Part.from_bytes(
            data=base64.b64decode(d["audio_base64"]),
            mime_type=d.get("mime_type", "audio/webm"),
        )
        prompt = (
            f"Check pronunciation of '{d.get('target_phrase', '')}'. "
            f"Return JSON: score (0-100), passed (bool), feedback."
        )
        r = client.models.generate_content(model=MODEL_NAME, contents=[part, prompt])
        p = extract_json_object(r.text or "")
        score = int(p.get("score", 0) or 0)
        passed = bool(p.get("passed", score >= 70))
        fb = str(p.get("feedback", "")).strip()
        if not passed and retry.lower() not in fb.lower():
            fb = f"{retry}. {fb}".strip()
        return jsonify({"score": score, "passed": passed, "feedback": fb or retry})
    except Exception as e:
        return jsonify({"error": f"Speech check failed: {e}"}), 502


@app.get("/icon.jpg")
def icon_jpg():
    return send_from_directory(".", "icon.jpg", mimetype="image/jpeg")


@app.get("/bg-dark.jpg")
def bg_dark_jpg():
    return send_from_directory(".", "bg-dark.jpg", mimetype="image/jpeg")


@app.get("/bg-light.jpg")
def bg_light_jpg():
    return send_from_directory(".", "bg-light.jpg", mimetype="image/jpeg")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)))
    
    
    
      
      
      
     
       
       
       
      
    

      
      
      
      
  
      
      
    
    
      
      
      
      
      
    
      
      
      
    
      
        
        
        
      

  
      
      
    

   






