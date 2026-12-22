


import os
from flask import Flask, request, jsonify, render_template_string
from google import genai

app = Flask(__name__)
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

HTML_PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Переводчик</title>
<style>
body { font-family: system-ui, sans-serif; max-width: 680px; margin: 24px auto; padding: 0 16px; background: #111; color: #eee; }
.row { display: flex; gap: 8px; align-items: center; margin-top: 10px; }
select, button { font-size: 16px; padding: 10px 12px; border-radius: 10px; border: 1px solid #333; background: #1c1c1c; color: #fff; }
select { flex: 1; }
textarea { width: 100%; min-height: 140px; font-size: 16px; margin-top: 10px; padding: 12px; border-radius: 10px; border: 1px solid #333; background: #1c1c1c; color: #fff; box-sizing: border-box; }
button.primary { width: 100%; margin-top: 10px; background: #2ea043; border: none; font-weight: 600; }
.out { margin-top: 16px; padding: 14px; background: #1c1c1c; border-radius: 10px; white-space: pre-wrap; min-height: 70px; }
</style>
</head>
<body>
<h2>Переводчик</h2>
<div class="row">
<select id="source">
<option value="auto" selected>Автоопределение</option>
<option value="ru">Русский</option>
<option value="en">Английский</option>
<option value="de">Немецкий</option>
<option value="fr">Французский</option>
<option value="es">Испанский</option>
<option value="uz">Узбекский</option>
</select>
<button type="button" onclick="swapLangs()">⇄</button>
<select id="target">
<option value="en" selected>Английский</option>
<option value="ru">Русский</option>
<option value="de">Немецкий</option>
<option value="fr">Французский</option>
<option value="es">Испанский</option>
<option value="uz">Узбекский</option>
</select>
</div>
<textarea id="text" placeholder="Введите текст..."></textarea>
<button class="primary" type="button" onclick="translateText()">Перевести</button>
<div class="out" id="result">Здесь появится перевод</div>
<script>
function swapLangs() {
const s = document.getElementById("source");
const t = document.getElementById("target");
if (s.value === "auto") {
s.value = t.value;
t.value = "ru";
return;
}
const tmp = s.value;
s.value = t.value;
t.value = tmp;
}
async function translateText() {
const text = document.getElementById("text").value;
const source = document.getElementById("source").value;
const target = document.getElementById("target").value;
const out = document.getElementById("result");
out.textContent = "Перевожу...";
const res = await fetch("/translate", {
method: "POST",
headers: { "Content-Type": "application/json" },
body: JSON.stringify({ text, source, target })
});
const data = await res.json();
out.textContent = data.translation || data.error || "Ошибка";
}
</script>
</body>
</html>
"""

@app.get("/")
def index():
return render_template_string(HTML_PAGE)

@app.post("/translate")
def translate():
data = request.get_json(silent=True) or {}
text = (data.get("text") or "").strip()
source = (data.get("source") or "auto").strip()
target = (data.get("target") or "ru").strip()
if not text:
return jsonify({"error": "Нет текста"}), 400

prompt = (
f"Translate the following text from {source} to {target}. "
"Return ONLY the translation without explanations or quotes.\n\n"
f"{text}"
)
response = client.models.generate_content(
model="gemini-3.5-flash-lite",
contents=prompt,
)
return jsonify({"translation": (response.text or "").strip()})

if __name__ == "__main__":
port = int(os.environ.get("PORT", 10000))
app.run(host="0.0.0.0", port=port)
