import base64
import json
import os
import re
import urllib.parse
import urllib.request
from flask import Flask, jsonify, render_template_string, request, send_from_directory
from google import genai
from google.genai import types

app = Flask(__name__)
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

LANGUAGES_77 = [
    ("en", "English"), ("ru", "Русский"), ("uz", "O'zbek"), ("kk", "Қазақша"),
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
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if m:
            try:
                data = json.loads(m.group(0))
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


def translate_with_mymemory(text: str, src: str, dst: str) -> dict:
    src_code = (src or "auto").strip().lower()
    dst_code = (dst or "en").strip().lower()
    if src_code == "auto":
        src_code = "ru" if re.search(r"[А-Яа-яЁё]", text) else "en"
    if src_code == dst_code:
        return {"translation": text, "transliteration": "", "alternatives": [], "engine": "mymemory"}

    q = {"q": text, "langpair": f"{src_code}|{dst_code}"}
    mm_email = (os.getenv("MYMEMORY_EMAIL") or "").strip()
    if mm_email:
        q["de"] = mm_email

    url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": "TranslateGlass/2.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if str(data.get("responseStatus")) == "429":
        raise RuntimeError("MyMemory 429")
    main_tr = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if not main_tr:
        raise RuntimeError("Empty MyMemory")

    alts, seen = [], {main_tr.lower()}
    for m in data.get("matches") or []:
        c = str(m.get("translation") or "").strip()
        if c and c.lower() not in seen and len(alts) < 4:
            alts.append(c)
            seen.add(c.lower())
    return {"translation": main_tr, "transliteration": "", "alternatives": alts, "engine": "mymemory"}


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
      --glass: rgba(255, 255, 255, 0.11);
      --glass-input: rgba(255, 255, 255, 0.08);
      --glass-strong: rgba(20, 24, 34, 0.76);
      --border: rgba(255, 255, 255, 0.24);
      --highlight: rgba(255, 255, 255, 0.52);
      --glint: rgba(255, 255, 255, 0.16);
      --text: #f7f9fd;
      --muted: rgba(247, 249, 253, 0.64);
      --line: rgba(255, 255, 255, 0.18);
      --chip: rgba(255, 255, 255, 0.15);
      --bg-base: #060709;
      --bg-tint: radial-gradient(circle at 50% 0%, rgba(255, 255, 255, 0.06), rgba(6, 7, 9, 0.92) 72%);
    }
    body.light-theme {
      --glass: rgba(255, 255, 255, 0.62);
      --glass-input: rgba(255, 255, 255, 0.46);
      --glass-strong: rgba(255, 255, 255, 0.86);
      --border: rgba(255, 255, 255, 0.82);
      --highlight: rgba(255, 255, 255, 0.98);
      --glint: rgba(255, 255, 255, 0.40);
      --text: #0f1624;
      --muted: rgba(15, 22, 36, 0.64);
      --line: rgba(15, 22, 36, 0.15);
      --chip: rgba(255, 255, 255, 0.72);
      --bg-base: #e6edf8;
      --bg-tint: radial-gradient(circle at 25% 10%, rgba(255, 255, 255, 0.72), rgba(212, 225, 244, 0.82) 75%);
    }
    body[data-bg="green"] { --bg-base: #051810; --bg-tint: radial-gradient(circle at 25% 8%, rgba(34, 166, 104, 0.66), rgba(4, 20, 13, 0.92) 72%); }
    body[data-bg="blue"] { --bg-base: #051224; --bg-tint: radial-gradient(circle at 25% 8%, rgba(36, 124, 228, 0.66), rgba(4, 14, 30, 0.92) 72%); }
    body[data-bg="purple"] { --bg-base: #130824; --bg-tint: radial-gradient(circle at 25% 8%, rgba(145, 68, 224, 0.64), rgba(16, 6, 30, 0.93) 72%); }
    body[data-bg="deep-purple"] { --bg-base: #070212; --bg-tint: radial-gradient(circle at 50% 6%, rgba(56, 14, 108, 0.72), rgba(5, 2, 14, 0.97) 72%); }
    body[data-bg="orange"] { --bg-base: #1f0e04; --bg-tint: radial-gradient(circle at 25% 8%, rgba(228, 112, 30, 0.64), rgba(24, 10, 3, 0.93) 72%); }
    body[data-bg="red"] { --bg-base: #1f060c; --bg-tint: radial-gradient(circle at 25% 8%, rgba(214, 46, 78, 0.64), rgba(26, 4, 10, 0.93) 72%); }
    body[data-bg="yellow"] { --bg-base: #1f1903; --bg-tint: radial-gradient(circle at 25% 8%, rgba(235, 192, 28, 0.62), rgba(26, 20, 3, 0.93) 72%); }
    body[data-bg="pink"] { --bg-base: #220718; --bg-tint: radial-gradient(circle at 25% 8%, rgba(236, 76, 158, 0.62), rgba(28, 5, 19, 0.93) 72%); }

    * { box-sizing: border-box; }
    body {
      margin: 0; min-height: 100dvh;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif;
      color: var(--text); background-color: var(--bg-base);
      background-image:
        var(--bg-tint),
        url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120'%3E%3Cg fill='none' stroke='rgba(255,255,255,0.08)' stroke-width='1'%3E%3Cpath d='M16 28l18-10-4 18-7-4z'/%3E%3Ccircle cx='82' cy='24' r='9'/%3E%3Cpath d='M78 24h8M82 20v8'/%3E%3Cpath d='M24 84c6-8 16-8 22 0'/%3E%3Crect x='74' y='74' width='20' height='14' rx='4'/%3E%3C/g%3E%3C/svg%3E"),
        var(--bg-photo, url("/bg-dark.jpg"));
      background-size: cover, 120px 120px, cover;
      background-position: center, 0 0, center;
      background-attachment: fixed;
      padding: 14px 14px calc(120px + env(safe-area-inset-bottom));
      display: flex; justify-content: center; overflow-x: hidden;
    }
    body.light-theme {
      background-image:
        var(--bg-tint),
        url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120'%3E%3Cg fill='none' stroke='rgba(15,22,36,0.08)' stroke-width='1'%3E%3Cpath d='M16 28l18-10-4 18-7-4z'/%3E%3Ccircle cx='82' cy='24' r='9'/%3E%3Crect x='74' y='74' width='20' height='14' rx='4'/%3E%3C/g%3E%3C/svg%3E"),
        var(--bg-photo, url("/bg-light.jpg"));
    }
    .wrap { width: 100%; max-width: 450px; display: flex; flex-direction: column; gap: 12px; }
    .top { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
    .glass-surface {
      position: relative; isolation: isolate; transform: translateZ(0);
      background: linear-gradient(155deg, var(--glint) 0%, transparent 45%), var(--glass);
      border: 1px solid var(--border);
      box-shadow: inset 0 1.5px 0 var(--highlight), 0 18px 42px rgba(0, 0, 0, 0.36);
      backdrop-filter: blur(28px) saturate(170%); -webkit-backdrop-filter: blur(28px) saturate(170%);
      overflow: hidden;
    }
    .glass-pill { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 999px; }
    .btn-ic, .btn-round {
      color: var(--text); display: inline-flex; align-items: center; justify-content: center;
      cursor: pointer; font: inherit; border-radius: 999px;
    }
    .btn-ic { width: 42px; height: 42px; font-size: 17px; }
    .glass-pill .btn-ic { border: 0; background: transparent; backdrop-filter: none; box-shadow: none; width: 38px; height: 34px; }
    .glass-pill .btn-ic.on { background: var(--chip); border: 1px solid var(--border); }
    .palette {
      display: flex; align-items: center; gap: 9px; padding: 8px 12px; border-radius: 999px;
      overflow-x: auto; scrollbar-width: none;
    }
    .palette::-webkit-scrollbar { display: none; }
    .swatch { flex: 0 0 auto; width: 24px; height: 24px; border-radius: 999px; cursor: pointer; border: 2px solid rgba(255,255,255,0.65); padding: 0; }
    .swatch[data-bg="dark"] { background: #060709; }
    .swatch[data-bg="light"] { background: #eef3fb; }
    .swatch[data-bg="green"] { background: #19945c; }
    .swatch[data-bg="blue"] { background: #1e73db; }
    .swatch[data-bg="purple"] { background: #8c3be0; }
    .swatch[data-bg="deep-purple"] { background: #26094d; }
    .swatch[data-bg="orange"] { background: #de6a1d; }
    .swatch[data-bg="red"] { background: #cf2d4d; }
    .swatch[data-bg="yellow"] { background: #ebc21c; }
    .swatch[data-bg="pink"] { background: #ec4c9e; }
    .swatch.active { transform: scale(1.16); box-shadow: 0 0 0 2px #fff; }
    .card { border-radius: 30px; padding: 16px; }
    .src-box {
      position: relative; padding: 12px 14px 14px; border-radius: 22px;
      background: linear-gradient(180deg, rgba(255,255,255,0.14), rgba(255,255,255,0.03)), var(--glass-input);
      border: 1px solid var(--border); box-shadow: inset 0 1px 0 var(--highlight);
      backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px);
    }
    textarea {
      width: 100%; min-height: 104px; border: 0; outline: 0; resize: none;
      background: transparent; color: var(--text); font: inherit; font-size: 26px; line-height: 1.24; padding-right: 38px;
    }
    textarea::placeholder { color: var(--muted); }
    .x-btn { position: absolute; top: 10px; right: 10px; width: 30px; height: 30px; border-radius: 999px; border: 0; background: var(--chip); color: var(--text); cursor: pointer; }
    .dst-box { padding: 16px 4px 2px; display: flex; flex-direction: column; gap: 12px; }
    .out-main { font-size: 28px; font-weight: 600; line-height: 1.22; min-height: 44px; word-break: break-word; }
    .out-sub { font-size: 14px; color: var(--muted); }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; }
    .chip { border: 1px solid var(--border); background: var(--chip); color: var(--text); border-radius: 999px; padding: 8px 14px; font-size: 14px; cursor: pointer; }
    .actions { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-top: 4px; }
    .actions-g { display: flex; align-items: center; gap: 8px; }
    .media { display: flex; justify-content: center; gap: 16px; }
    .btn-round { width: 54px; height: 54px; font-size: 20px; }
    .btn-ic svg, .btn-round svg { width: 22px; height: 22px; stroke: currentColor; fill: none; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
    .learn, .account { display: none; flex-direction: column; gap: 10px; padding-top: 12px; border-top: 1px solid var(--line); }
    .learn.open, .account.open { display: flex; }
    .inp { width: 100%; padding: 10px 12px; border-radius: 14px; border: 1px solid var(--border); background: var(--glass-input); color: var(--text); font: inherit; font-size: 14px; }
    .history-screen {
      position: fixed; inset: 0; z-index: 120; display: none; flex-direction: column; gap: 14px;
      padding: calc(18px + env(safe-area-inset-top)) 16px calc(24px + env(safe-area-inset-bottom));
      background: var(--glass-strong); backdrop-filter: blur(34px) saturate(180%); -webkit-backdrop-filter: blur(34px) saturate(180%);
      overflow-y: auto;
    }
    .history-screen.open { display: flex; }
    .hist-top { display: flex; align-items: center; justify-content: space-between; max-width: 450px; width: 100%; margin: 0 auto; }
    .hist-list { display: flex; flex-direction: column; gap: 10px; max-width: 450px; width: 100%; margin: 0 auto; }
    .hist-item { padding: 12px 14px; border-radius: 18px; background: var(--chip); border: 1px solid var(--border); cursor: pointer; }
    .hist-src { color: var(--muted); font-size: 12px; margin-bottom: 4px; }
    .dock {
      position: fixed; left: 14px; right: 14px; bottom: calc(14px + env(safe-area-inset-bottom));
      max-width: 450px; margin: 0 auto; display: grid; grid-template-columns: 1fr auto 1fr; gap: 10px; align-items: center; z-index: 50;
    }
    .sel, .swap {
      height: 50px; border-radius: 999px; background: var(--glass-strong); border: 1px solid var(--border);
      color: var(--text); box-shadow: inset 0 1.5px 0 var(--highlight), 0 14px 34px rgba(0,0,0,0.38);
      backdrop-filter: blur(28px); -webkit-backdrop-filter: blur(28px); font: inherit; font-size: 15px; font-weight: 500;
    }
    .sel { width: 100%; padding: 0 14px; text-align: center; outline: 0; }
    .swap { width: 50px; font-size: 19px; cursor: pointer; }
    .hint { font-size: 13px; color: var(--muted); min-height: 18px; word-break: break-word; }
    .glass-modal {
      position: fixed; inset: 0; z-index: 250;
      display: none; align-items: center; justify-content: center; padding: 20px;
      background: rgba(0, 0, 0, 0.35);
      backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
    }
    .glass-modal.open { display: flex; }
    .glass-modal-card {
      width: 100%; max-width: 340px; padding: 20px; border-radius: 26px;
      background: linear-gradient(160deg, rgba(255,255,255,0.22), rgba(255,255,255,0.06));
      border: 1px solid rgba(255,255,255,0.34);
      box-shadow: inset 0 1px 0 rgba(255,255,255,0.55), 0 24px 60px rgba(0,0,0,0.5);
      backdrop-filter: blur(32px) saturate(180%); -webkit-backdrop-filter: blur(32px) saturate(180%);
      color: #f7f9fd;
    }
    .glass-modal-text { font-size: 16px; line-height: 1.4; margin-bottom: 18px; }
    .glass-modal-actions { display: flex; gap: 10px; }
    .glass-btn {
      flex: 1; height: 44px; border-radius: 999px; border: 1px solid rgba(255,255,255,0.28);
      background: rgba(255,255,255,0.14); color: #fff; font: inherit; font-weight: 600; cursor: pointer;
    }
    .glass-btn.danger { color: #ff6b7a; background: rgba(255, 75, 95, 0.16); }
    .snap-canvas { position: fixed; inset: 0; pointer-events: none; z-index: 240; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <button class="btn-ic glass-surface" id="accountBtn" type="button" aria-label="Account">
        <svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 20a8 8 0 0 1 16 0"/></svg>
      </button>
      <div class="glass-pill glass-surface">
        <button class="btn-ic on" id="mTr" type="button" aria-label="Translate">文A</button>
        <button class="btn-ic" id="mAlt" type="button" aria-label="Variants">✦</button>
        <button class="btn-ic" id="mLearn" type="button" aria-label="Learn">🎓</button>
      </div>
      <button class="btn-ic glass-surface" id="bookmarkBtn" type="button" aria-label="History">
        <svg viewBox="0 0 24 24"><path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z"/></svg>
      </button>
    </div>

    <div class="palette glass-surface" id="palette">
      <button class="swatch active" type="button" data-bg="dark" aria-label="Black"></button>
      <button class="swatch" type="button" data-bg="light" aria-label="Light"></button>
      <button class="swatch" type="button" data-bg="green" aria-label="Green"></button>
      <button class="swatch" type="button" data-bg="blue" aria-label="Blue"></button>
      <button class="swatch" type="button" data-bg="purple" aria-label="Purple"></button>
      <button class="swatch" type="button" data-bg="deep-purple" aria-label="Deep purple"></button>
      <button class="swatch" type="button" data-bg="orange" aria-label="Orange"></button>
      <button class="swatch" type="button" data-bg="red" aria-label="Red"></button>
      <button class="swatch" type="button" data-bg="yellow" aria-label="Yellow"></button>
      <button class="swatch" type="button" data-bg="pink" aria-label="Pink"></button>
    </div>

    <div class="card glass-surface">
      <div class="src-box">
        <textarea id="srcText" placeholder="..."></textarea>
        <button class="x-btn" id="clearBtn" type="button" aria-label="Clear">✕</button>
      </div>
      <div class="dst-box">
        <div class="out-main" id="outText"></div>
        <div class="out-sub" id="outSub"></div>
        <div class="chips" id="chips"></div>
        <div class="actions">
          <div class="actions-g">
            <button class="btn-ic glass-surface" id="speakBtn" type="button" aria-label="Speak">
              <svg viewBox="0 0 24 24"><path d="M11 5L6 9H3v6h3l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 6a8.5 8.5 0 0 1 0 12"/></svg>
            </button>
            <button class="chip" id="altToggle" type="button">✦</button>
          </div>
          <div class="actions-g">
            <button class="btn-ic glass-surface" id="themeBtn" type="button" aria-label="Theme">◐</button>
            <button class="btn-ic glass-surface" id="copyOut" type="button" aria-label="Copy">
              <svg viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>
            </button>
          </div>
        </div>
        <div class="account" id="accountBox">
          <input class="inp" id="accName" type="text" placeholder="Имя / профиль">
          <input class="inp" id="accEmail" type="email" placeholder="Email">
          <button class="chip" id="saveAccount" type="button">Сохранить</button>
        </div>
        <div class="learn" id="learnBox">
          <div class="hint" id="learnPrompt"></div>
          <div class="chips">
            <button class="chip" id="newTask" type="button">▶</button>
            <button class="chip" id="recBtn" type="button">🎙</button>
          </div>
          <div class="hint" id="learnOut"></div>
        </div>
      </div>
    </div>

    <div class="media">
      <label class="btn-round glass-surface" aria-label="Gallery">
        <svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="3"/><circle cx="9" cy="10" r="1.5"/><path d="M21 15l-5-5-6 6"/></svg>
        <input type="file" id="fGal" accept="image/*" hidden>
      </label>
      <label class="btn-round glass-surface" aria-label="Camera">
        <svg viewBox="0 0 24 24"><path d="M4 8h3l2-3h6l2 3h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z"/><circle cx="12" cy="13" r="3.5"/></svg>
        <input type="file" id="fCam" accept="image/*" capture="environment" hidden>
        <div class="glass-modal" id="clearConfirmModal" aria-hidden="true">
    <div class="glass-modal-card">
      <div class="glass-modal-text">
        История переводов будет удалена. Это никак не повлияет на сохраненные переводы.
      </div>
      <div class="glass-modal-actions">
        <button type="button" class="glass-btn cancel" id="cancelClearBtn">Отмена</button>
        <button type="button" class="glass-btn danger" id="confirmClearBtn">Очистить</button>
      </div>
    </div>
  </div>
      </label>
      <button class="btn-round glass-surface" id="micBtn" type="button" aria-label="Mic">
        <svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/><path d="M8 21h8"/></svg>
      </button>
      <label class="btn-round glass-surface" aria-label="File">
        <svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>
        <input type="file" id="fAny" accept="image/*,.txt" hidden>
      </label>
    </div>

    <div class="hint" id="status"></div>
  </div>

  <div class="history-screen" id="historyScreen" aria-label="History">
    <div class="hist-top">
      <button class="btn-ic glass-surface" id="closeHistory" type="button" aria-label="Back">✕</button>
      <strong>История (24ч)</strong>
      <button class="btn-ic glass-surface" id="clearHistory" type="button" aria-label="Delete all">
        <svg viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>
      </button>
    </div>
    <div class="hist-list" id="historyList"></div>
  </div>

  <div class="dock" id="dock">
    <select class="sel" id="srcLang"></select>
    <button class="swap" id="swapBtn" type="button" aria-label="Swap">⇄</button>
    <select class="sel" id="dstLang"></select>
  </div>

  <script>
    const LANGS = {{ langs|tojson }};
    const srcSel = document.getElementById("srcLang");
    const dstSel = document.getElementById("dstLang");
    const srcText = document.getElementById("srcText");
    const outText = document.getElementById("outText");
    const outSub = document.getElementById("outSub");
    const chips = document.getElementById("chips");
    const statusEl = document.getElementById("status");
    const learnBox = document.getElementById("learnBox");
    const accountBox = document.getElementById("accountBox");
    const historyScreen = document.getElementById("historyScreen");
    const historyList = document.getElementById("historyList");

    srcSel.add(new Option("Auto", "auto"));
    LANGS.forEach(([code, label]) => {
      srcSel.add(new Option(label, code));
      dstSel.add(new Option(label, code));
    });
    srcSel.value = "auto";
    dstSel.value = "en";

    let lastAlts = [], showAlts = true, timer = null, lastSentKey = "";
    const CACHE_KEY = "tg_cache_v7";
    const HIST_KEY = "tg_history_24h_v1";
    const ACC_KEY = "tg_account_v1";
    const HISTORY_TTL_MS = 24 * 60 * 60 * 1000;

    try {
      const acc = JSON.parse(localStorage.getItem(ACC_KEY) || "{}");
      document.getElementById("accName").value = acc.name || "";
      document.getElementById("accEmail").value = acc.email || "";
    } catch (e) {}

    document.getElementById("accountBtn").onclick = () => {
      learnBox.classList.remove("open");
      accountBox.classList.toggle("open");
    };
    document.getElementById("saveAccount").onclick = () => {
      try {
        localStorage.setItem(ACC_KEY, JSON.stringify({
          name: document.getElementById("accName").value.trim(),
          email: document.getElementById("accEmail").value.trim()
        }));
        statusEl.textContent = "✓";
      } catch (e) {}
    };

    function getCache() { try { return JSON.parse(localStorage.getItem(CACHE_KEY) || "{}"); } catch (e) { return {}; } }
    function setCache(key, val) {
      try {
        const c = getCache(); c[key] = val;
        const keys = Object.keys(c); if (keys.length > 120) delete c[keys[0]];
        localStorage.setItem(CACHE_KEY, JSON.stringify(c));
      } catch (e) {}
    }

    function getHistory() {
      try {
        document.getElementById("clearHistory").onclick = () => openClearConfirm();
        
        
        
        return fresh;
      } catch (e) { return []; }
    }
    function pushHistory(src, dst, translation) {
      if (!src || !translation) return;
      try {
        const list = getHistory().filter((x) => !(x.src === src && x.dst === dst));
        list.unshift({ src, dst, translation, savedAt: Date.now() });
        localStorage.setItem(HIST_KEY, JSON.stringify(list.slice(0, 100)));
      } catch (e) {}
    }
    function renderHistory() {
      const list = getHistory();
      historyList.innerHTML = "";
      if (!list.length) { historyList.innerHTML = '<div class="hint">История пуста</div>'; return; }
      list.forEach((item) => {
        const row = document.createElement("div");
        row.className = "hist-item";
        row.innerHTML = `<div class="hist-src">${item.src}</div><div>${item.translation}</div>`;
        row.onclick = () => {
          srcText.value = item.src; outText.textContent = item.translation;
          historyScreen.classList.remove("open");
        };
        historyList.appendChild(row);
      });
    }
    setInterval(getHistory, 60 * 1000);

    document.getElementById("bookmarkBtn").onclick = () => { renderHistory(); historyScreen.classList.add("open"); };
    document.getElementById("closeHistory").onclick = () => historyScreen.classList.remove("open");
    document.getElementById("clearHistory").onclick = () => {
      try { localStorage.removeItem(HIST_KEY); } catch (e) {}
      renderHistory();
    };

    function applyBg(mode) {
      const val = mode || "dark";
      document.body.classList.toggle("light-theme", val === "light");
      if (val === "dark" || val === "light") document.body.removeAttribute("data-bg");
      else document.body.setAttribute("data-bg", val);
      document.querySelectorAll("#palette .swatch").forEach((el) => el.classList.toggle("active", el.dataset.bg === val));
      try { localStorage.setItem("tg_bg", val); } catch (e) {}
    }
    let savedBg = "dark";
    try { savedBg = localStorage.getItem("tg_bg") || "dark"; } catch (e) {}
    applyBg(savedBg);
    document.querySelectorAll("#palette .swatch").forEach((btn) => { btn.onclick = () => applyBg(btn.dataset.bg); });
    document.getElementById("themeBtn").onclick = () => applyBg(document.body.classList.contains("light-theme") ? "dark" : "light");

    function drawAlts(list) {
      lastAlts = Array.isArray(list) ? list.slice(0, 4) : [];
      chips.innerHTML = "";
      if (!showAlts) return;
      lastAlts.forEach((item) => {
        const b = document.createElement("button");
        b.type = "button"; b.className = "chip"; b.textContent = item;
        b.onclick = () => { outText.textContent = item; };
        chips.appendChild(b);
      });
    }

    async function translateNow(force = false) {
      const text = srcText.value.trim();
      if (!text) { outText.textContent = ""; outSub.textContent = ""; drawAlts([]); statusEl.textContent = ""; lastSentKey = ""; return; }
      const key = `${srcSel.value}|${dstSel.value}|${text}`;
      if (!force && key === lastSentKey) return;
      lastSentKey = key;

      const cached = getCache()[key];
      if (!force && cached) {
        outText.textContent = cached.translation || ""; outSub.textContent = cached.transliteration || "";
        drawAlts(cached.alternatives || []); pushHistory(text, dstSel.value, cached.translation || "");
        statusEl.textContent = ""; return;
      }

      statusEl.textContent = "...";
      try {
        const r = await fetch("/api/translate", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, src: srcSel.value, dst: dstSel.value, glossary: [] })
        });
        const j = await r.json();
        if (!r.ok) { statusEl.textContent = j.error || "Error"; return; }
        outText.textContent = j.translation || ""; outSub.textContent = j.transliteration || "";
        drawAlts(j.alternatives || []); setCache(key, j); pushHistory(text, dstSel.value, j.translation || "");
        statusEl.textContent = "";
      } catch (e) { statusEl.textContent = "Network"; }
    }

    srcText.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => translateNow(false), 750); });
    srcSel.onchange = () => translateNow(true);
    dstSel.onchange = () => translateNow(true);

    document.getElementById("clearBtn").onclick = () => {
      srcText.value = ""; outText.textContent = ""; outSub.textContent = ""; drawAlts([]); statusEl.textContent = ""; lastSentKey = "";
    };
    document.getElementById("swapBtn").onclick = () => {
      const a = srcSel.value, b = dstSel.value;
      srcSel.value = b === "auto" ? "en" : b; dstSel.value = a === "auto" ? "ru" : a;
      if (outText.textContent.trim()) { srcText.value = outText.textContent.trim(); translateNow(true); }
    };
    document.getElementById("altToggle").onclick = () => { showAlts = !showAlts; drawAlts(lastAlts); };
    document.getElementById("mTr").onclick = () => { accountBox.classList.remove("open"); learnBox.classList.remove("open"); showAlts = true; drawAlts(lastAlts); };
    document.getElementById("mAlt").onclick = () => { accountBox.classList.remove("open"); learnBox.classList.remove("open"); showAlts = true; drawAlts(lastAlts); translateNow(true); };
    document.getElementById("mLearn").onclick = () => { accountBox.classList.remove("open"); learnBox.classList.toggle("open"); };

    async function copyVal(v) {
      const text = String(v || "").trim();
      if (!text) { statusEl.textContent = "Нет перевода"; return; }
      try {
        if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); statusEl.textContent = "✓"; return; }
      } catch (e) {}
      try {
        const ta = document.createElement("textarea");
        ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
        document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, text.length);
        const ok = document.execCommand("copy"); document.body.removeChild(ta);
        statusEl.textContent = ok ? "✓" : "Ошибка копирования";
      } catch (e) { statusEl.textContent = "Ошибка копирования"; }
    }
    document.getElementById("copyOut").onclick = () => copyVal(outText.textContent);
    document.getElementById("speakBtn").onclick = () => {
      const t = outText.textContent.trim();
      if (!t || !window.speechSynthesis) return;
      const u = new SpeechSynthesisUtterance(t); u.lang = dstSel.value; window.speechSynthesis.speak(u);
    };

    async function sendImage(file) {
      statusEl.textContent = "...";
      const reader = new FileReader();
      reader.onload = async () => {
        const b64 = String(reader.result).split(",")[1] || "";
        const r = await fetch("/api/vision", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ image_base64: b64, mime_type: file.type || "image/jpeg", dst: dstSel.value })
        });
        const j = await r.json();
        if (j.detected_text) srcText.value = j.detected_text;
        if (j.translation) outText.textContent = j.translation;
        statusEl.textContent = j.error || "";
      };
      reader.readAsDataURL(file);
    }
    ["fGal", "fCam", "fAny"].forEach((id) => {
      const el = document.getElementById(id);
      el.onchange = async () => {
        const f = el.files && el.files[0]; if (!f) return;
        if (f.type && f.type.startsWith("image/")) sendImage(f);
        else { srcText.value = await f.text(); translateNow(true); }
      };
    });

    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    document.getElementById("micBtn").onclick = () => {
      if (!SR) return;
      const rec = new SR(); rec.lang = srcSel.value === "auto" ? "ru-RU" : srcSel.value;
      rec.onresult = (e) => { srcText.value = e.results[0][0].transcript; translateNow(true); };
      rec.start();
    };

    let targetPhrase = "Hello";
    document.getElementById("newTask").onclick = async () => {
      const r = await fetch("/api/learn/task", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ src: srcSel.value, dst: dstSel.value, level: "beginner" })
      });
      const j = await r.json();
      targetPhrase = j.target_phrase || "Hello";
      document.getElementById("learnPrompt").textContent = `${j.prompt || ""} ${targetPhrase}`.trim();
    };

    let recorder = null, chunks = [];
    document.getElementById("recBtn").onclick = async () => {
    const clearModal = document.getElementById("clearConfirmModal");
    const cancelClearBtn = document.getElementById("cancelClearBtn");
    const confirmClearBtn = document.getElementById("confirmClearBtn");

    function openClearConfirm() {
      if (clearModal) { clearModal.classList.add("open"); clearModal.setAttribute("aria-hidden", "false"); }
    }
    function closeClearConfirm() {
      if (clearModal) { clearModal.classList.remove("open"); clearModal.setAttribute("aria-hidden", "true"); }
    }

    function dissolveHistoryWithSand(onDone) {
      const items = Array.from(document.querySelectorAll("#historyList .hist-item"));
      if (!items.length) { onDone(); return; }

      const canvas = document.createElement("canvas");
      canvas.className = "snap-canvas";
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
      document.body.appendChild(canvas);
      const ctx = canvas.getContext("2d");

      const particles = [];
      items.forEach((el) => {
        const r = el.getBoundingClientRect();
        if (!r.width || !r.height) return;
        const count = Math.min(90, Math.floor((r.width * r.height) / 420));
        for (let i = 0; i < count; i++) {
          particles.push({
            x: r.left + Math.random() * r.width,
            y: r.top + Math.random() * r.height,
            vx: (Math.random() - 0.35) * 3.2,
            vy: -0.6 - Math.random() * 2.2,
            size: 1.2 + Math.random() * 2.4,
            alpha: 0.9,
            color: Math.random() > 0.5 ? "rgba(255,255,255," : "rgba(210,220,245,"
          });
        }
        el.style.transition = "opacity 0.45s ease, transform 0.45s ease";
        el.style.opacity = "0";
        el.style.transform = "scale(0.96)";
      });

      let frame = 0;
      const maxFrames = 38;
      function tick() {
        frame++;
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        for (const p of particles) {
          p.x += p.vx;
          p.y += p.vy;
          p.vy += 0.06;
          p.alpha = Math.max(0, 1 - frame / maxFrames);
          ctx.fillStyle = p.color + p.alpha + ")";
          ctx.fillRect(p.x, p.y, p.size, p.size);
        }
        if (frame < maxFrames) {
          requestAnimationFrame(tick);
        } else {
          canvas.remove();
          onDone();
        }
      }
      requestAnimationFrame(tick);
    }

    if (cancelClearBtn) cancelClearBtn.onclick = closeClearConfirm;
    if (clearModal) clearModal.onclick = (e) => { if (e.target === clearModal) closeClearConfirm(); };

    if (confirmClearBtn) {
      confirmClearBtn.onclick = () => {
        closeClearConfirm();
        dissolveHistoryWithSand(() => {
          try { localStorage.removeItem(HIST_KEY); } catch (e) {}
          if (typeof renderHistory === "function") renderHistory();
        });
      };
    }
      if (!recorder || recorder.state === "inactive") {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        chunks = []; recorder = new MediaRecorder(stream);
        recorder.ondataavailable = (e) => chunks.push(e.data);
        recorder.onstop = async () => {
          const blob = new Blob(chunks, { type: "audio/webm" });
          const reader = new FileReader();
          reader.onload = async () => {
            const b64 = String(reader.result).split(",")[1] || "";
            const r = await fetch("/api/learn/check", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ audio_base64: b64, mime_type: "audio/webm", target_phrase: targetPhrase, ui_lang: "{{ ui }}" })
            });
            const j = await r.json();
            document.getElementById("learnOut").textContent = j.feedback || j.error || "";
          };
          reader.readAsDataURL(blob);
        };
        recorder.start(); statusEl.textContent = "●";
      } else { recorder.stop(); statusEl.textContent = ""; }
    };

    const dock = document.getElementById("dock");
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
    d = request.get_json(silent=True) or {}
    text = str(d.get("text", "")).strip()
    src = str(d.get("src", "auto")).strip()
    dst = str(d.get("dst", "en")).strip()
    if not text:
        return jsonify({"error": "Empty text."}), 400
    mm_err = None
    try:
        return jsonify(translate_with_mymemory(text, src, dst))
    except Exception as e:
        mm_err = str(e)
    client = get_client()
    if not client:
        return jsonify({"error": f"MyMemory failed ({mm_err})"}), 502
    prompt = f"{format_glossary_prompt(d.get('glossary', []))}Translate from {src} to {dst}. Return JSON: translation, transliteration, alternatives.\n{text}"
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=prompt)
        p = extract_json_object(r.text or "")
        return jsonify({"translation": p.get("translation") or (r.text or "").strip(), "transliteration": p.get("transliteration", ""), "alternatives": p.get("alternatives", []), "engine": "gemini"})
    except Exception as e:
        return jsonify({"error": f"MyMemory: {mm_err}; Gemini: {e}"}), 502


@app.post("/api/vision")
def api_vision():
    client = get_client()
    if not client:
        return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    if not d.get("image_base64"):
        return jsonify({"error": "Missing image."}), 400
    try:
        part = types.Part.from_bytes(data=base64.b64decode(d["image_base64"]), mime_type=d.get("mime_type", "image/jpeg"))
        r = client.models.generate_content(model=MODEL_NAME, contents=[part, f"Extract text and translate to {d.get('dst', 'en')}. Return JSON: detected_text, translation."])
        p = extract_json_object(r.text or "")
        return jsonify({"detected_text": p.get("detected_text", ""), "translation": p.get("translation") or (r.text or "").strip()})
    except Exception as e:
        return jsonify({"error": f"Vision failed: {e}"}), 502


@app.post("/api/learn/task")
def api_learn_task():
    client = get_client()
    if not client:
        return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    d = request.get_json(silent=True) or {}
    try:
        r = client.models.generate_content(model=MODEL_NAME, contents=f"Short speaking task from {d.get('src', 'ru')} to {d.get('dst', 'en')} ({d.get('level', 'beginner')}). Return JSON: prompt, target_phrase.")
        p = extract_json_object(r.text or "")
        return jsonify({"prompt": p.get("prompt", "Say:"), "target_phrase": p.get("target_phrase", "Hello")})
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
        part = types.Part.from_bytes(data=base64.b64decode(d["audio_base64"]), mime_type=d.get("mime_type", "audio/webm"))
        r = client.models.generate_content(model=MODEL_NAME, contents=[part, f"Check pronunciation of '{d.get('target_phrase', '')}'. Return JSON: score, passed, feedback."])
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
    

      
      
      
      
  
      
      
    
    
      
      
      
      
      
    
      
      
      
    
      
        
        
        
      

  
      
      
    

   






