import os
from flask import Flask, request, jsonify, render_template_string
from google import genai

app = Flask(__name__)
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

HTML_PAGE = """
<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Переводчик</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 640px; margin: 24px auto; padding: 0 16px; background: #111; color: #eee; }
    textarea, select, button { width: 100%; font-size: 16px; margin-top: 10px; padding: 12px; border-radius: 10px; border: 1px solid #333; box-sizing: border-box; }
    textarea { min-height: 120px; background: #1c1c1c; color: #fff; }
    select { background: #1c1c1c; color: #fff; }
    button { background: #2ea043; color: #fff; font-weight: 600; border: none; }
    .out { margin-top: 16px; padding: 14px; background: #1c1c1c; border-radius: 10px; white-space: pre-wrap; min-height: 60px; }
  </style>
</head>
<body>
  <h2>Переводчик</h2>
  <select id="target">
    <option value="русский">Русский</option>
    <option value="английский">Английский</option>
    <option value="узбекский">Узбекский</option>
  </select>
  <textarea id="text" placeholder="Введите текст..."></textarea>
  <button onclick="translateText()">Перевести</button>
  <div class="out" id="result">Здесь появится перевод</div>
  <script>
    async function translateText() {
      const text = document.getElementById("text").value.trim();
      const target = document.getElementById("target").value;
      const out = document.getElementById("result");
      if (!text) return;
      out.textContent = "Перевожу...";
      const res = await fetch("/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, target })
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
    target = (data.get("target") or "русский").strip()
    if not text:
        return jsonify({"error": "Нет текста"}), 400
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=f"Переведи текст на {target}. Верни только перевод без пояснений:\n{text}",
    )
    return jsonify({"translation": response.text or ""})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
