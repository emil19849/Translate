import base64, json, os, re, urllib.parse, urllib.request
from flask import Flask, jsonify, render_template_string, request, send_from_directory
from google import genai
from google.genai import types

app = Flask(__name__)
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
LANGUAGES_77 = [
    ("en","English"),("ru","Русский"),("uz","O'zbek"),("kk","Қазақша"),("de","Deutsch"),("fr","Français"),("es","Español"),("zh","中文"),("ja","日本語"),("ko","한국어"),("ar","العربية"),("hi","हिन्दी"),("pt","Português"),("it","Italiano"),("tr","Türkçe"),("uk","Українська"),("pl","Polski"),("nl","Nederlands"),("sv","Svenska"),("no","Norsk"),("da","Dansk"),("fi","Suomi"),("cs","Čeština"),("sk","Slovenčina"),("hu","Magyar"),("ro","Română"),("bg","Български"),("el","Ελληνικά"),("he","עברית"),("th","ไทย"),("vi","Tiếng Việt"),("id","Bahasa Indonesia"),("ms","Bahasa Melayu"),("fa","فارسی"),("ur","اردو"),("bn","বাংলা"),("ta","தமிழ்"),("te","తెలుగు"),("mr","मराठी"),("gu","ગુજરાતી"),("kn","ಕನ್ನಡ"),("ml","മലയാളം"),("pa","ਪੰਜਾਬੀ"),("sw","Kiswahili"),("af","Afrikaans"),("sq","Shqip"),("am","አማርኛ"),("hy","Հայերեն"),("az","Azərbaycan"),("eu","Euskara"),("be","Беларуская"),("bs","Bosanski"),("ca","Català"),("hr","Hrvatski"),("et","Eesti"),("tl","Filipino"),("gl","Galego"),("ka","ქართული"),("is","Íslenska"),("ga","Gaeilge"),("lv","Latviešu"),("lt","Lietuvių"),("lb","Lëtzebuergesch"),("mk","Македонски"),("mg","Malagasy"),("mt","Malti"),("mn","Монгол"),("ne","नेपाली"),("ps","پښتو"),("sr","Српски"),("si","සිංහල"),("sl","Slovenščina"),("so","Soomaali"),("su","Basa Sunda"),("tg","Тоҷикӣ"),("tk","Türkmen"),("cy","Cymraeg"),("yi","ייִדיש"),("zu","isiZulu"),
]
CIS_CODES = {"ru","uz","kk","be","ky","tg","tk","az","hy","ka","md"}

def get_client():
    k = (os.getenv("GEMINI_API_KEY") or "").strip()
    return genai.Client(api_key=k) if k else None

def extract_json(t):
    c = re.sub(r"^```(?:json)?\s*|\s*```$", "", (t or "").strip(), flags=re.M)
    try:
        d = json.loads(c)
        return d if isinstance(d, dict) else {}
    except Exception:
        m = re.search(r"\{.*\}", c, flags=re.S)
        if m:
            try: return json.loads(m.group(0))
            except Exception: pass
    return {}

def detect_default_ui_lang(h):
    for p in (h or "").split(","):
        code = p.split(";")[0].strip().lower().split("-")[0]
        if code in CIS_CODES: return "ru"
        if code == "en": return "en"
    return "en"

def translate_with_mymemory(text, src, dst):
    s, d = (src or "auto").strip().lower(), (dst or "en").strip().lower()
    if s == "auto": s = "ru" if re.search(r"[А-Яа-яЁё]", text) else "en"
    if s == d: return {"translation": text, "transliteration": "", "alternatives": [], "engine": "mymemory"}
    q = {"q": text, "langpair": f"{s}|{d}"}
    if (os.getenv("MYMEMORY_EMAIL") or "").strip(): q["de"] = os.getenv("MYMEMORY_EMAIL").strip()
    req = urllib.request.Request("https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(q), headers={"User-Agent": "TranslateGlass/2.5"})
    with urllib.request.urlopen(req, timeout=10) as r: data = json.loads(r.read().decode("utf-8"))
    if str(data.get("responseStatus")) == "429": raise RuntimeError("MyMemory 429")
    main_tr = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if not main_tr: raise RuntimeError("Empty MyMemory")
    alts, seen = [], {main_tr.lower()}
    for m in data.get("matches") or []:
        c = str(m.get("translation") or "").strip()
        if c and c.lower() not in seen and len(alts) < 4: alts.append(c); seen.add(c.lower())
    return {"translation": main_tr, "transliteration": "", "alternatives": alts, "engine": "mymemory"}

TG_PATTERN_CSS = "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160' viewBox='0 0 160 160'%3E%3Cg fill='none' stroke='%23ffffff' stroke-opacity='0.35' stroke-width='1.25' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M18 32c9-12 25-12 34 0-9 12-25 12-34 0z'/%3E%3Ccircle cx='35' cy='32' r='4'/%3E%3Ccircle cx='116' cy='30' r='14'/%3E%3Cpath d='M110 30l4 4 8-9'/%3E%3Cpath d='M24 114l24-11-9 24-5-7z'/%3E%3Cpath d='M86 92h28v19H86z'/%3E%3Cpath d='M93 92v-6h14v6'/%3E%3Cpath d='M138 122c0-10 16-10 16 0 0 9-8 15-8 19-8-4-8-10-8-19z'/%3E%3C/g%3E%3C/svg%3E\")"

HTML_TEMPLATE = """<!doctype html><html lang="{{ui}}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,viewport-fit=cover,interactive-widget=resizes-content"><title>Translate Glass</title><link rel="icon" type="image/jpeg" href="/icon.jpg"><style>
:root{--glass:rgba(255,255,255,.12);--glass-input:rgba(255,255,255,.09);--glass-strong:rgba(20,24,34,.84);--border:rgba(255,255,255,.26);--highlight:rgba(255,255,255,.55);--text:#f7f9fd;--muted:rgba(247,249,253,.68);--line:rgba(255,255,255,.18);--chip:rgba(255,255,255,.16);--bg:#060709;--tint:radial-gradient(circle at 50% 0%,rgba(255,255,255,.08),rgba(6,7,9,.94) 72%)}
body.light-theme{--glass:rgba(255,255,255,.64);--glass-input:rgba(255,255,255,.48);--glass-strong:rgba(255,255,255,.9);--border:rgba(255,255,255,.85);--highlight:rgba(255,255,255,.98);--text:#0f1624;--muted:rgba(15,22,36,.66);--line:rgba(15,22,36,.16);--chip:rgba(255,255,255,.74);--bg:#e6edf8;--tint:radial-gradient(circle at 25% 10%,rgba(255,255,255,.74),rgba(212,225,244,.84) 75%)}
body[data-bg="green"]{--bg:#051810;--tint:radial-gradient(circle at 25% 8%,rgba(34,166,104,.68),rgba(4,20,13,.93) 72%)}
body[data-bg="blue"]{--bg:#051224;--tint:radial-gradient(circle at 25% 8%,rgba(36,124,228,.68),rgba(4,14,30,.93) 72%)}
body[data-bg="purple"]{--bg:#130824;--tint:radial-gradient(circle at 25% 8%,rgba(145,68,224,.66),rgba(16,6,30,.94) 72%)}
body[data-bg="deep-purple"]{--bg:#070212;--tint:radial-gradient(circle at 50% 6%,rgba(56,14,108,.74),rgba(5,2,14,.97) 72%)}
body[data-bg="orange"]{--bg:#1f0e04;--tint:radial-gradient(circle at 25% 8%,rgba(228,112,30,.66),rgba(24,10,3,.94) 72%)}
body[data-bg="red"]{--bg:#1f060c;--tint:radial-gradient(circle at 25% 8%,rgba(214,46,78,.66),rgba(26,4,10,.94) 72%)}
body[data-bg="yellow"]{--bg:#1f1903;--tint:radial-gradient(circle at 25% 8%,rgba(235,192,28,.64),rgba(26,20,3,.94) 72%)}
body[data-bg="pink"]{--bg:#220718;--tint:radial-gradient(circle at 25% 8%,rgba(236,76,158,.68),rgba(28,5,19,.94) 72%)}
*{box-sizing:border-box}body{margin:0;min-height:100dvh;font-family:-apple-system,BlinkMacSystemFont,system-ui,sans-serif;color:var(--text);background:var(--bg) var(--tint);background-attachment:fixed;padding:14px 14px calc(120px + env(safe-area-inset-bottom));display:flex;justify-content:center;overflow-x:hidden;position:relative}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;opacity:.34;mix-blend-mode:screen;background-image:__TG_PATTERN__;background-size:160px 160px;background-repeat:repeat}
body.light-theme::before{opacity:.2;mix-blend-mode:multiply;filter:invert(1)}
.wrap{width:100%;max-width:450px;display:flex;flex-direction:column;gap:12px;position:relative;z-index:1}.top,.actions,.media,.chips,.hist-top{display:flex;align-items:center;gap:8px}.top,.actions,.hist-top{justify-content:space-between}.media{justify-content:center;gap:16px}.chips{flex-wrap:wrap}
.glass-surface{background:var(--glass);border:1px solid var(--border);box-shadow:inset 0 1.5px 0 var(--highlight),0 18px 42px rgba(0,0,0,.36);backdrop-filter:blur(28px) saturate(170%);-webkit-backdrop-filter:blur(28px) saturate(170%)}
.btn-ic,.btn-round{color:var(--text);display:inline-flex;align-items:center;justify-content:center;cursor:pointer;border-radius:999px}.btn-ic{width:42px;height:42px}.btn-round{width:54px;height:54px}
.glass-pill{display:inline-flex;padding:5px 10px;border-radius:999px}.glass-pill .btn-ic{border:0;background:0;box-shadow:none;width:38px;height:34px}.glass-pill .btn-ic.on{background:var(--chip);border:1px solid var(--border)}
.palette{display:flex;gap:9px;padding:8px 12px;border-radius:999px;overflow-x:auto;scrollbar-width:none}.palette::-webkit-scrollbar{display:none}
.swatch{flex:0 0 auto;width:24px;height:24px;border-radius:999px;border:2px solid rgba(255,255,255,.65);cursor:pointer;padding:0}
.swatch[data-bg="dark"]{background:#060709}.swatch[data-bg="light"]{background:#eef3fb}.swatch[data-bg="green"]{background:#19945c}.swatch[data-bg="blue"]{background:#1e73db}.swatch[data-bg="purple"]{background:#8c3be0}.swatch[data-bg="deep-purple"]{background:#26094d}.swatch[data-bg="orange"]{background:#de6a1d}.swatch[data-bg="red"]{background:#cf2d4d}.swatch[data-bg="yellow"]{background:#ebc21c}.swatch[data-bg="pink"]{background:#ec4c9e}.swatch.active{transform:scale(1.16);box-shadow:0 0 0 2px #fff}
.card{border-radius:30px;padding:16px}.src-box{position:relative;padding:12px 14px 14px;border-radius:22px;background:var(--glass-input);border:1px solid var(--border)}
textarea{width:100%;min-height:104px;border:0;outline:0;resize:none;background:0;color:var(--text);font:inherit;font-size:26px;padding-right:38px}.x-btn{position:absolute;top:10px;right:10px;width:30px;height:30px;border-radius:999px;border:0;background:var(--chip);color:var(--text);cursor:pointer}
.dst-box{padding:16px 4px 2px;display:flex;flex-direction:column;gap:12px}.out-main{font-size:28px;font-weight:600;min-height:44px;word-break:break-word}.out-sub{font-size:15px;color:var(--muted)}
.chip{border:1px solid var(--border);background:var(--chip);color:var(--text);border-radius:999px;padding:8px 14px;font-size:14px;cursor:pointer}.account,.learn{display:none;flex-direction:column;gap:10px;padding-top:12px;border-top:1px solid var(--line)}.account.open,.learn.open{display:flex}
.inp{width:100%;padding:10px 12px;border-radius:14px;border:1px solid var(--border);background:var(--glass-input);color:var(--text);font:inherit}
.history-screen{position:fixed;inset:0;z-index:120;display:none;flex-direction:column;gap:14px;padding:calc(18px + env(safe-area-inset-top)) 16px 24px;background:var(--glass-strong);backdrop-filter:blur(34px);overflow-y:auto}.history-screen.open{display:flex}
.hist-top,.hist-list{display:flex;flex-direction:column;gap:10px;max-width:450px;width:100%;margin:0 auto}.hist-item{padding:12px 14px;border-radius:18px;background:var(--chip);border:1px solid var(--border);cursor:pointer}.hist-src{color:var(--muted);font-size:12px}
.dock{position:fixed;left:14px;right:14px;bottom:calc(14px + env(safe-area-inset-bottom));max-width:450px;margin:0 auto;display:grid;grid-template-columns:1fr auto 1fr;gap:10px;z-index:50}
.sel,.swap{height:50px;border-radius:999px;background:var(--glass-strong);border:1px solid var(--border);color:var(--text);font:inherit;font-size:15px}.sel{padding:0 14px;text-align:center}.swap{width:50px;cursor:pointer}.hint{font-size:13px;color:var(--muted);min-height:18px;word-break:break-word}
.glass-modal{position:fixed;inset:0;z-index:250;display:none;align-items:center;justify-content:center;padding:20px;background:rgba(0,0,0,.35);backdrop-filter:blur(10px)}.glass-modal.open{display:flex}
.glass-modal-card{width:100%;max-width:340px;padding:20px;border-radius:26px;background:linear-gradient(160deg,rgba(255,255,255,.22),rgba(255,255,255,.06));border:1px solid rgba(255,255,255,.34);box-shadow:inset 0 1px 0 rgba(255,255,255,.55),0 24px 60px rgba(0,0,0,.5);backdrop-filter:blur(32px) saturate(180%);color:#f7f9fd}
.glass-modal-text{font-size:16px;line-height:1.4;margin-bottom:18px}.glass-modal-actions{display:flex;gap:10px}
.glass-btn{flex:1;height:44px;border-radius:999px;border:1px solid rgba(255,255,255,.28);background:rgba(255,255,255,.14);color:#fff;font:inherit;font-weight:600;cursor:pointer}.glass-btn.danger{color:#ff6b7a;background:rgba(255,75,95,.16)}
.snap-canvas{position:fixed;inset:0;pointer-events:none;z-index:240}
</style></head><body><div class="wrap">
<div class="top"><button class="btn-ic glass-surface" id="accountBtn" type="button" aria-label="Account"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="12" cy="8" r="4"/><path d="M4 20a8 8 0 0 1 16 0"/></svg></button><div class="glass-pill glass-surface"><button class="btn-ic on" id="mTr" type="button">文A</button><button class="btn-ic" id="mAlt" type="button">✦</button><button class="btn-ic" id="mLearn" type="button">🎓</button></div><button class="btn-ic glass-surface" id="bookmarkBtn" type="button" aria-label="History"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M6 4h12a1 1 0 0 1 1 1v15l-7-4-7 4V5a1 1 0 0 1 1-1z"/></svg></button></div>
<div class="palette glass-surface" id="palette"><button class="swatch active" data-bg="dark" type="button"></button><button class="swatch" data-bg="light" type="button"></button><button class="swatch" data-bg="green" type="button"></button><button class="swatch" data-bg="blue" type="button"></button><button class="swatch" data-bg="purple" type="button"></button><button class="swatch" data-bg="deep-purple" type="button"></button><button class="swatch" data-bg="orange" type="button"></button><button class="swatch" data-bg="red" type="button"></button><button class="swatch" data-bg="yellow" type="button"></button><button class="swatch" data-bg="pink" type="button"></button></div>
<div class="card glass-surface"><div class="src-box"><textarea id="srcText" placeholder="..."></textarea><button class="x-btn" id="clearBtn" type="button">✕</button></div><div class="dst-box"><div class="out-main" id="outText"></div><div class="out-sub" id="outSub"></div><div class="chips" id="chips"></div><div class="actions"><div class="chips"><button class="btn-ic glass-surface" id="speakBtn" type="button" aria-label="Speak"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M11 5L6 9H3v6h3l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg></button><button class="chip" id="altToggle" type="button">✦</button></div><div class="chips"><button class="btn-ic glass-surface" id="themeBtn" type="button" aria-label="Theme"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="12" cy="12" r="8"/><path d="M12 4v16a8 8 0 0 0 0-16z" fill="currentColor"/></svg></button><button class="btn-ic glass-surface" id="copyOut" type="button" aria-label="Copy"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg></button></div></div><div class="account" id="accountBox"><input class="inp" id="accName" placeholder="Имя"><input class="inp" id="accEmail" placeholder="Email"><button class="chip" id="saveAccount" type="button">Сохранить</button></div><div class="learn" id="learnBox"><div class="hint" id="learnPrompt"></div><div class="chips"><button class="chip" id="newTask" type="button">▶</button><button class="chip" id="recBtn" type="button">🎙</button></div><div class="hint" id="learnOut"></div></div></div></div>
<div class="media"><label class="btn-round glass-surface" aria-label="Gallery"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="5" width="18" height="14" rx="3"/><circle cx="9" cy="10" r="1.5"/><path d="M21 16l-5-5-6 6"/></svg><input type="file" id="fGal" accept="image/*" hidden></label><label class="btn-round glass-surface" aria-label="Camera"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 8h3l2-2h6l2 2h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z"/><circle cx="12" cy="14" r="3.2"/></svg><input type="file" id="fCam" accept="image/*" capture="environment" hidden></label><button class="btn-round glass-surface" id="micBtn" type="button" aria-label="Mic"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/></svg></button><label class="btn-round glass-surface" aria-label="File"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/></svg><input type="file" id="fAny" accept="image/*,.txt" hidden></label></div>
<div class="hint" id="status"></div></div>
<div class="history-screen" id="historyScreen"><div class="hist-top"><button class="btn-ic glass-surface" id="closeHistory" type="button">✕</button><strong>История (24ч)</strong><button class="btn-ic glass-surface" id="clearHistory" type="button"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/></svg></button></div><div class="hist-list" id="historyList"></div></div>
<div class="glass-modal" id="clearConfirmModal" aria-hidden="true"><div class="glass-modal-card"><div class="glass-modal-text">История переводов будет удалена. Это никак не повлияет на сохраненные переводы.</div><div class="glass-modal-actions"><button type="button" class="glass-btn" id="cancelClearBtn">Отмена</button><button type="button" class="glass-btn danger" id="confirmClearBtn">Очистить</button></div></div></div>
<div class="dock" id="dock"><select class="sel" id="srcLang"></select><button class="swap" id="swapBtn" type="button">⇄</button><select class="sel" id="dstLang"></select></div>
<script>
const LANGS={{langs|tojson}},srcSel=document.getElementById("srcLang"),dstSel=document.getElementById("dstLang"),srcText=document.getElementById("srcText"),outText=document.getElementById("outText"),outSub=document.getElementById("outSub"),chips=document.getElementById("chips"),statusEl=document.getElementById("status"),learnBox=document.getElementById("learnBox"),accountBox=document.getElementById("accountBox"),historyScreen=document.getElementById("historyScreen"),historyList=document.getElementById("historyList");
srcSel.add(new Option("Auto","auto"));LANGS.forEach(([c,l])=>{srcSel.add(new Option(l,c));dstSel.add(new Option(l,c))});srcSel.value="auto";dstSel.value="en";
let lastAlts=[],showAlts=true,timer=null,lastSentKey="",targetPhrase="Hello",recorder=null,chunks=[];
const CACHE_KEY="tg_cache_v7",HIST_KEY="tg_history_24h_v1",ACC_KEY="tg_account_v1",TTL=864e5;
try{const a=JSON.parse(localStorage.getItem(ACC_KEY)||"{}");accName.value=a.name||"";accEmail.value=a.email||""}catch(e){}
document.getElementById("accountBtn").onclick=()=>{learnBox.classList.remove("open");accountBox.classList.toggle("open")};
document.getElementById("saveAccount").onclick=()=>{try{localStorage.setItem(ACC_KEY,JSON.stringify({name:accName.value.trim(),email:accEmail.value.trim()}));statusEl.textContent="✓"}catch(e){}};
const getCache=()=>{try{return JSON.parse(localStorage.getItem(CACHE_KEY)||"{}")}catch(e){return{}}};
const setCache=(k,v)=>{try{const c=getCache();c[k]=v;const ks=Object.keys(c);if(ks.length>120)delete c[ks[0]];localStorage.setItem(CACHE_KEY,JSON.stringify(c))}catch(e){}};
const getHistory=()=>{try{const now=Date.now(),raw=JSON.parse(localStorage.getItem(HIST_KEY)||"[]");const fresh=(Array.isArray(raw)?raw:[]).filter(x=>x&&typeof x.savedAt==="number"&&now-x.savedAt<TTL);localStorage.setItem(HIST_KEY,JSON.stringify(fresh.slice(0,100)));return fresh}catch(e){return[]}};
const pushHistory=(src,dst,translation)=>{if(!src||!translation)return;try{const list=getHistory().filter(x=>!(x.src===src&&x.dst===dst));list.unshift({src,dst,translation,savedAt:Date.now()});localStorage.setItem(HIST_KEY,JSON.stringify(list.slice(0,100)))}catch(e){}};
const renderHistory=()=>{const list=getHistory();historyList.innerHTML="";if(!list.length){historyList.innerHTML='<div class="hint">История пуста</div>';return}list.forEach(item=>{const row=document.createElement("div");row.className="hist-item";row.innerHTML=`<div class="hist-src">${item.src}</div><div>${item.translation}</div>`;row.onclick=()=>{srcText.value=item.src;outText.textContent=item.translation;historyScreen.classList.remove("open")};historyList.appendChild(row)})};
setInterval(getHistory,6e4);
document.getElementById("bookmarkBtn").onclick=()=>{renderHistory();historyScreen.classList.add("open")};
document.getElementById("closeHistory").onclick=()=>historyScreen.classList.remove("open");
const clearModal=document.getElementById("clearConfirmModal"),cancelClearBtn=document.getElementById("cancelClearBtn"),confirmClearBtn=document.getElementById("confirmClearBtn");
const openClearConfirm=()=>{if(clearModal){clearModal.classList.add("open");clearModal.setAttribute("aria-hidden","false")}};
const closeClearConfirm=()=>{if(clearModal){clearModal.classList.remove("open");clearModal.setAttribute("aria-hidden","true")}};
function dissolveHistoryWithSand(onDone){
  const items=Array.from(document.querySelectorAll("#historyList .hist-item"));
  if(!items.length){onDone();return}
  const canvas=document.createElement("canvas");canvas.className="snap-canvas";canvas.width=innerWidth;canvas.height=innerHeight;document.body.appendChild(canvas);
  const ctx=canvas.getContext("2d"),particles=[];
  items.forEach(el=>{const r=el.getBoundingClientRect();if(!r.width||!r.height)return;const n=Math.min(90,Math.floor(r.width*r.height/420));for(let i=0;i<n;i++)particles.push({x:r.left+Math.random()*r.width,y:r.top+Math.random()*r.height,vx:(Math.random()-.35)*3.2,vy:-.6-Math.random()*2.2,s:1.2+Math.random()*2.4,c:Math.random()>.5?"rgba(255,255,255,":"rgba(210,220,245,"});el.style.transition="opacity .45s ease,transform .45s ease";el.style.opacity="0";el.style.transform="scale(.96)"});
  let f=0;const max=38;
  (function tick(){f++;ctx.clearRect(0,0,canvas.width,canvas.height);for(const p of particles){p.x+=p.vx;p.y+=p.vy;p.vy+=.06;ctx.fillStyle=p.c+Math.max(0,1-f/max)+")";ctx.fillRect(p.x,p.y,p.s,p.s)}f<max?requestAnimationFrame(tick):(canvas.remove(),onDone())})();
}
document.getElementById("clearHistory").onclick=openClearConfirm;
if(cancelClearBtn)cancelClearBtn.onclick=closeClearConfirm;
if(clearModal)clearModal.onclick=e=>{if(e.target===clearModal)closeClearConfirm()};
if(confirmClearBtn)confirmClearBtn.onclick=()=>{closeClearConfirm();dissolveHistoryWithSand(()=>{try{localStorage.removeItem(HIST_KEY)}catch(e){}renderHistory()})};
const applyBg=m=>{const v=m||"dark";document.body.classList.toggle("light-theme",v==="light");if(v==="dark"||v==="light")document.body.removeAttribute("data-bg");else document.body.setAttribute("data-bg",v);document.querySelectorAll("#palette .swatch").forEach(e=>e.classList.toggle("active",e.dataset.bg===v));try{localStorage.setItem("tg_bg",v)}catch(e){}};
try{applyBg(localStorage.getItem("tg_bg")||"dark")}catch(e){applyBg("dark")}
document.querySelectorAll("#palette .swatch").forEach(b=>b.onclick=()=>applyBg(b.dataset.bg));
document.getElementById("themeBtn").onclick=()=>applyBg(document.body.classList.contains("light-theme")?"dark":"light");
const drawAlts=l=>{lastAlts=(l||[]).slice(0,4);chips.innerHTML="";if(!showAlts)return;lastAlts.forEach(x=>{const b=document.createElement("button");b.type="button";b.className="chip";b.textContent=x;b.onclick=()=>outText.textContent=x;chips.appendChild(b)})};
async function translateNow(force=false){
  const t=srcText.value.trim();if(!t){outText.textContent="";outSub.textContent="";drawAlts([]);statusEl.textContent="";lastSentKey="";return}
  const k=`${srcSel.value}|${dstSel.value}|${t}`;if(!force&&k===lastSentKey)return;lastSentKey=k;
  const c=getCache()[k];if(!force&&c){outText.textContent=c.translation||"";outSub.textContent=c.transliteration||"";drawAlts(c.alternatives);pushHistory(t,dstSel.value,c.translation||"");statusEl.textContent="";return}
  statusEl.textContent="...";
  try{
    const r=await fetch("/api/translate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:t,src:srcSel.value,dst:dstSel.value,glossary:[]})});
    const j=await r.json();if(!r.ok){statusEl.textContent=j.error||"Error";return}
    outText.textContent=j.translation||"";outSub.textContent=j.transliteration||"";drawAlts(j.alternatives);setCache(k,j);pushHistory(t,dstSel.value,j.translation||"");statusEl.textContent="";
  }catch(e){statusEl.textContent="Network"}
}
srcText.addEventListener("input",()=>{clearTimeout(timer);timer=setTimeout(()=>translateNow(false),750)});
srcSel.onchange=dstSel.onchange=()=>translateNow(true);
document.getElementById("clearBtn").onclick=()=>{srcText.value=outText.textContent=outSub.textContent=lastSentKey=statusEl.textContent="";drawAlts([])};
document.getElementById("swapBtn").onclick=()=>{const a=srcSel.value,b=dstSel.value;srcSel.value=b==="auto"?"en":b;dstSel.value=a==="auto"?"ru":a;if(outText.textContent.trim()){srcText.value=outText.textContent.trim();translateNow(true)}};
document.getElementById("altToggle").onclick=()=>{showAlts=!showAlts;drawAlts(lastAlts)};
document.getElementById("mTr").onclick=()=>{accountBox.classList.remove("open");learnBox.classList.remove("open");showAlts=true;drawAlts(lastAlts)};
document.getElementById("mAlt").onclick=document.getElementById("mTr").onclick;
document.getElementById("mLearn").onclick=()=>{accountBox.classList.remove("open");learnBox.classList.toggle("open")};
async function copyVal(v){const t=String(v||"").trim();if(!t){statusEl.textContent="Нет перевода";return}try{if(navigator.clipboard&&window.isSecureContext){await navigator.clipboard.writeText(t);statusEl.textContent="✓";return}}catch(e){}try{const ta=document.createElement("textarea");ta.value=t;ta.setAttribute("readonly","");ta.style.position="fixed";ta.style.opacity="0";document.body.appendChild(ta);ta.select();const ok=document.execCommand("copy");document.body.removeChild(ta);statusEl.textContent=ok?"✓":"Ошибка"}catch(e){statusEl.textContent="Ошибка"}}
document.getElementById("copyOut").onclick=()=>copyVal(outText.textContent);
document.getElementById("speakBtn").onclick=()=>{const t=outText.textContent.trim();if(t&&window.speechSynthesis){const u=new SpeechSynthesisUtterance(t);u.lang=dstSel.value;window.speechSynthesis.speak(u)}};
async function sendImage(file){statusEl.textContent="...";const rd=new FileReader();rd.onload=async()=>{const b64=String(rd.result).split(",")[1]||"";const r=await fetch("/api/vision",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({image_base64:b64,mime_type:file.type||"image/jpeg",dst:dstSel.value})});const j=await r.json();if(j.detected_text)srcText.value=j.detected_text;if(j.translation)outText.textContent=j.translation;statusEl.textContent=j.error||""};rd.readAsDataURL(file)}
["fGal","fCam","fAny"].forEach(id=>{const el=document.getElementById(id);el.onchange=async()=>{const f=el.files&&el.files[0];if(!f)return;if(f.type&&f.type.startsWith("image/"))sendImage(f);else{srcText.value=await f.text();translateNow(true)}}});
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;document.getElementById("micBtn").onclick=()=>{if(!SR)return;const r=new SR();r.lang=srcSel.value==="auto"?"ru-RU":srcSel.value;r.onresult=e=>{srcText.value=e.results[0][0].transcript;translateNow(true)};r.start()};
document.getElementById("newTask").onclick=async()=>{const r=await fetch("/api/learn/task",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({src:srcSel.value,dst:dstSel.value,level:"beginner"})});const j=await r.json();targetPhrase=j.target_phrase||"Hello";document.getElementById("learnPrompt").textContent=`${j.prompt||""} ${targetPhrase}`.trim()};
document.getElementById("recBtn").onclick=async()=>{if(!recorder||recorder.state==="inactive"){const strm=await navigator.mediaDevices.getUserMedia({audio:true});chunks=[];recorder=new MediaRecorder(strm);recorder.ondataavailable=e=>chunks.push(e.data);recorder.onstop=async()=>{const blob=new Blob(chunks,{type:"audio/webm"});const rd=new FileReader();rd.onload=async()=>{const b64=String(rd.result).split(",")[1]||"";const r=await fetch("/api/learn/check",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({audio_base64:b64,mime_type:"audio/webm",target_phrase:targetPhrase,ui_lang:"{{ui}}"})});const j=await r.json();document.getElementById("learnOut").textContent=j.feedback||j.error||""};rd.readAsDataURL(blob)};recorder.start();statusEl.textContent="●"}else{recorder.stop();statusEl.textContent=""}};
const dock=document.getElementById("dock");function syncDock(){if(!dock||!window.visualViewport)return;const vv=window.visualViewport;const ov=Math.max(0,innerHeight-(vv.height+vv.offsetTop));dock.style.bottom=`calc(${14+ov}px + env(safe-area-inset-bottom))`}
if(window.visualViewport){visualViewport.addEventListener("resize",syncDock);visualViewport.addEventListener("scroll",syncDock)}syncDock();
</script></body></html>""".replace("__TG_PATTERN__", TG_PATTERN_CSS)

@app.get("/")
def index(): return render_template_string(HTML_TEMPLATE, ui=detect_default_ui_lang(request.headers.get("Accept-Language","")), langs=LANGUAGES_77)

@app.post("/api/translate")
def api_translate():
    d=request.get_json(silent=True) or {}; text=str(d.get("text","")).strip(); src=str(d.get("src","auto")).strip(); dst=str(d.get("dst","en")).strip()
    if not text: return jsonify({"error":"Empty text."}),400
    mm_err=None
    try: return jsonify(translate_with_mymemory(text,src,dst))
    except Exception as e: mm_err=str(e)
    cl=get_client()
    if not cl: return jsonify({"error":f"MyMemory failed ({mm_err})"}),502
    try:
        r=cl.models.generate_content(model=MODEL_NAME,contents=f"Translate {src}->{dst}. JSON: translation, transliteration, alternatives.\n{text}")
        p=extract_json(r.text or "")
        return jsonify({"translation":p.get("translation") or (r.text or "").strip(),"transliteration":p.get("transliteration",""),"alternatives":p.get("alternatives",[]),"engine":"gemini"})
    except Exception as e: return jsonify({"error":f"MyMemory: {mm_err}; Gemini: {e}"}),502

@app.post("/api/vision")
def api_vision():
    cl=get_client()
    if not cl: return jsonify({"error":"GEMINI_API_KEY missing"}),500
    d=request.get_json(silent=True) or {}
    if not d.get("image_base64"): return jsonify({"error":"Missing image"}),400
    try:
        part=types.Part.from_bytes(data=base64.b64decode(d["image_base64"]),mime_type=d.get("mime_type","image/jpeg"))
        r=cl.models.generate_content(model=MODEL_NAME,contents=[part,f"Extract text and translate to {d.get('dst','en')}. JSON: detected_text, translation."])
        p=extract_json(r.text or "")
        return jsonify({"detected_text":p.get("detected_text",""),"translation":p.get("translation") or (r.text or "").strip()})
    except Exception as e: return jsonify({"error":str(e)}),502

@app.post("/api/learn/task")
def api_learn_task():
    cl=get_client()
    if not cl: return jsonify({"error":"GEMINI_API_KEY missing"}),500
    d=request.get_json(silent=True) or {}
    try:
        r=cl.models.generate_content(model=MODEL_NAME,contents=f"Short speaking task {d.get('src','ru')}->{d.get('dst','en')}. JSON: prompt, target_phrase.")
        p=extract_json(r.text or "")
        return jsonify({"prompt":p.get("prompt","Say:"),"target_phrase":p.get("target_phrase","Hello")})
    except Exception as e: return jsonify({"error":str(e)}),502

@app.post("/api/learn/check")
def api_learn_check():
    cl=get_client()
    if not cl: return jsonify({"error":"GEMINI_API_KEY missing"}),500
    d=request.get_json(silent=True) or {}
    if not d.get("audio_base64"): return jsonify({"error":"No audio"}),400
    try:
        part=types.Part.from_bytes(data=base64.b64decode(d["audio_base64"]),mime_type=d.get("mime_type","audio/webm"))
        r=cl.models.generate_content(model=MODEL_NAME,contents=[part,f"Check pronunciation of '{d.get('target_phrase','')}'. JSON: score, passed, feedback."])
        p=extract_json(r.text or "")
        return jsonify({"score":int(p.get("score",0) or 0),"passed":bool(p.get("passed",False)),"feedback":p.get("feedback","")})
    except Exception as e: return jsonify({"error":str(e)}),502

@app.get("/<path:name>")
def static_jpg(name):
    if name in {"icon.jpg","bg-dark.jpg","bg-light.jpg"} and os.path.exists(name): return send_from_directory(".",name,mimetype="image/jpeg")
    return "",404

if __name__=="__main__": app.run(host="0.0.0.0",port=int(os.getenv("PORT",5000)))
      
      
      
      
  
      
      
    
    
      
      
      
      
      
    
      
      
      
    
      
        
        
        
      

  
      
      
    

   






