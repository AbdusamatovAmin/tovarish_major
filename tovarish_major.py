import os
import re
import json
import logging
import random
from functools import wraps
from flask import Flask, request, jsonify, render_template_string

# ==================== ЛОГИРОВАНИЕ ====================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger(__name__)

# ==================== NLP и токенизация ====================
try:
    import nltk
    nltk.data.find('tokenizers/punkt')
except LookupError:
    nltk.download('punkt')
from nltk.tokenize import word_tokenize

import pymorphy3
morph = pymorphy3.MorphAnalyzer()

def get_lemma(word):
    return morph.parse(word)[0].normal_form

def tokenize_and_lemmatize(text):
    cleaned = re.sub(r'[^\w\s]', '', text.lower())
    try:
        tokens = word_tokenize(cleaned, language='russian')
    except:
        tokens = cleaned.split()
    return [(t, get_lemma(t)) for t in tokens if t.isalpha()]

# ==================== СЛОВАРИ ЗАПРЕЩЁННЫХ СЛОВ ====================
HARD_BAN_LEMMAS = {
    # мат и прямые оскорбления
    "хуй", "пизда", "ебать", "блядь", "блять", "сука", "мудак", "гондон",
    "залупа", "хер", "дрочить", "срать", "ссать", "уёбок", "пидор", "пидорас",
    "педераст", "ахуеть", "охуеть", "нахуй", "похуй", "заебал", "ебаный",
    "выебон", "пиздец", "хуйня", "херня", "мудило", "чмо", "дебил", "идиот",
    "кретин", "шизофреник", "шизик", "даун", "гнида", "тварь", "урод",
    "выродок", "ничтожество", "мразь", "сволочь", "свинота", "мерзавец",
    "подонок", "паразит", "шавка", "ублюдок",
    # политические оскорбления
    "путлер", "рашист", "русофоб", "кремлядь", "ватник",
    # межнациональная рознь
    "жид", "жидовня", "черножопый", "черномазый", "чурка", "чурбан",
    "хач", "хачик", "азер", "азербот", "армяшка", "хохол", "москаль",
    "кацап", "кацапня", "бульбаш", "лабас", "чурек", "косоглазый",
    "узкоглазый",
    # экстремизм
    "фашист", "нацист", "зига", "хайль", "расист"
}

CONTEXT_DEPENDENT_LEMMAS = {
    "укроп", "бандеровец", "бандерлоги", "совок", "пёс"
}

NEGATIVE_CONTEXT_LEMMAS = {
    "проклятый", "чёртов", "чортов", "ненавистный", "мерзкий", "гадкий",
    "отвратительный", "грязный", "тупой", "глупый", "смердячий", "вонючий",
    "поганый", "скотский", "злой", "бешеный", "проклинать", "ненавидеть",
    "убить", "уничтожить", "раздавить", "расстрелять", "повесить",
    "сжечь", "закопать", "стереть", "ликвидировать"
}

BANNED_PHRASE_PATTERNS = [
    re.compile(r"ах\s+ты\s+\S*(" + "|".join(
        ["хохол", "укроп", "москаль", "кацап", "жид", "чурка", "хач", "ватник",
         "сволочь", "гнида", "тварь", "скотина", "ублюдок"]
    ) + r")", re.IGNORECASE),
    re.compile(r"слава\s+украине", re.IGNORECASE),
    re.compile(r"смерть\s+(" + "|".join(
        ["русн", "москал", "кацап", "ватник", "путин", "кремл"]
    ) + r")", re.IGNORECASE),
    re.compile(r"(" + "|".join(["утопить", "сжечь", "повесить"]) + r")\s+всех\s+(" +
              "|".join(["русских", "хохлов", "москалей", "кацапов", "жидов"]) + r")",
              re.IGNORECASE),
]

# ==================== ФИЛЬТРАЦИЯ ====================
def filter_message(text: str) -> dict:
    lemmatized = tokenize_and_lemmatize(text)
    lemmas = [lemma for _, lemma in lemmatized]

    for lemma in lemmas:
        if lemma in HARD_BAN_LEMMAS:
            logger.info(f"Blocked by hard ban: '{text}'")
            return {"approved": False,
                    "reason": "🚫 Кажется, Ваше сообщение не очень дружелюбно звучит. Давайте перефразируем?"}

    for pattern in BANNED_PHRASE_PATTERNS:
        if pattern.search(text):
            logger.info(f"Blocked by phrase pattern: '{text}'")
            return {"approved": False,
                    "reason": "🚫 Кажется, Ваше сообщение не очень дружелюбно звучит. Давайте перефразируем?"}

    for i, (_, lemma) in enumerate(lemmatized):
        if lemma in CONTEXT_DEPENDENT_LEMMAS:
            start = max(0, i - 2)
            end = min(len(lemmatized), i + 3)
            window_lemmas = [l for _, l in lemmatized[start:end]]
            if any(l in NEGATIVE_CONTEXT_LEMMAS for l in window_lemmas):
                logger.info(f"Blocked by context: '{text}'")
                return {"approved": False,
                        "reason": "🚫 Кажется, Ваше сообщение не очень дружелюбно звучит. Давайте перефразируем?"}

    logger.info(f"Approved: '{text}'")
    return {"approved": True}

# ==================== ЧАТ-БОТ ====================
CHAT_RESPONSES = {
    "приветствие": {
        "patterns": ["привет", "здравствуй", "добрый день", "здарова", "хай", "приветствую"],
        "responses": [
            "Здравия желаю, товарищ! 😊",
            "Привет-привет! Как служба?",
            "Доброго времени суток! Чем могу помочь?",
            "Рад видеть! Рассказывай, что нового."
        ]
    },
    "как_дела": {
        "patterns": ["как дела", "как настроение", "как ты", "как жизнь"],
        "responses": [
            "На посту всё отлично! У тебя как?",
            "Боевой настрой! А у тебя?",
            "Всё путём. Жалоб нет. А твои как?"
        ]
    },
    "кто_ты": {
        "patterns": ["кто ты", "ты кто", "что ты такое", "как тебя зовут"],
        "responses": [
            "Я Товарищ Майор – дружелюбный ИИ-помощник с погонами. Слежу за порядком в чате и могу поболтать! 😉",
            "Товарищ Майор к вашим услугам! Помогаю, советую, иногда шучу.",
        ]
    },
    "шутка": {
        "patterns": ["расскажи анекдот", "шутка", "юмор", "пошути", "смешное"],
        "responses": [
            "Почему программисты не ходят в лес? Там нет нормального интернета!",
            "Как называется боязнь попасть в Кремль? Кремлефобия. Но у нас не тот случай!",
            "В армии главное – не скорость, а смекалка. Остальное приложится!",
        ]
    },
    "полезное": {
        "patterns": ["что ты умеешь", "помощь", "команды"],
        "responses": [
            "Я могу проверять сообщения на дружелюбность, отвечать на вопросы, шутить и подбадривать!",
            "Могу фильтровать сообщения перед отправкой – чтобы в чате царила вежливость и закон."
        ]
    },
    "прощание": {
        "patterns": ["пока", "до свидания", "увидимся", "бай"],
        "responses": [
            "До связи, товарищ! Береги себя.",
            "Честь имею! Возвращайся скорее.",
            "Пока-пока! Хорошего дня!"
        ]
    },
    "непонятно": {
        "patterns": [],
        "responses": [
            "Не совсем понял, можешь перефразировать?",
            "Я простой майор, такие сложные слова не всегда разумею 😅 Давай попроще?",
            "Это что-то секретное? А я без допуска пока... Шучу, рассказывай яснее!"
        ]
    }
}

def simple_chat_reply(user_message: str) -> str:
    msg_clean = re.sub(r'[^\w\s]', '', user_message.lower())
    input_lemmas = {lemma for _, lemma in tokenize_and_lemmatize(msg_clean)}
    best_intent = "непонятно"
    max_matches = 0
    for intent, data in CHAT_RESPONSES.items():
        for pattern in data["patterns"]:
            pattern_lemmas = {lemma for _, lemma in tokenize_and_lemmatize(pattern)}
            common = pattern_lemmas & input_lemmas
            if len(common) > max_matches:
                max_matches = len(common)
                best_intent = intent
    reply = random.choice(CHAT_RESPONSES[best_intent]["responses"])
    logger.info(f"Chat: '{user_message}' → intent '{best_intent}'")
    return reply

# ==================== FLASK ПРИЛОЖЕНИЕ ====================
app = Flask(__name__)

# ---------- Аутентификация ----------
API_KEY = os.environ.get('API_KEY')

def require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if API_KEY:
            key = request.headers.get('X-API-Key') or request.args.get('api_key')
            if not key or key != API_KEY:
                logger.warning("Unauthorized access attempt")
                return jsonify({"error": "Unauthorized"}), 401
        return f(*args, **kwargs)
    return decorated

# ---------- Веб-интерфейс ----------
HTML_PAGE = """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Товарищ Майор</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #2b5876, #4e4376);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .container {
            width: 100%;
            max-width: 600px;
            background: rgba(255, 255, 255, 0.95);
            border-radius: 20px;
            box-shadow: 0 15px 35px rgba(0,0,0,0.3);
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }
        .header {
            background: #1e3c5a;
            color: white;
            padding: 20px;
            text-align: center;
            font-size: 1.8em;
            font-weight: bold;
            letter-spacing: 1px;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 12px;
        }
        .header span { font-size: 1.4em; }
        .tabs {
            display: flex;
            background: #f0f0f0;
            border-bottom: 1px solid #ddd;
        }
        .tab {
            flex: 1;
            text-align: center;
            padding: 12px;
            cursor: pointer;
            font-weight: 600;
            color: #555;
            transition: 0.3s;
            border-bottom: 3px solid transparent;
        }
        .tab.active { color: #1e3c5a; border-bottom-color: #1e3c5a; background: white; }
        .content {
            padding: 20px;
            display: none;
            flex-direction: column;
            gap: 15px;
        }
        .content.active { display: flex; }
        .messages-box {
            flex: 1;
            min-height: 250px;
            max-height: 350px;
            overflow-y: auto;
            background: #f9f9f9;
            border-radius: 10px;
            padding: 15px;
            border: 1px solid #eee;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        .msg-bubble {
            max-width: 80%;
            padding: 10px 15px;
            border-radius: 18px;
            line-height: 1.4;
            word-wrap: break-word;
        }
        .user-msg {
            align-self: flex-end;
            background: #dcf8c6;
            border-bottom-right-radius: 4px;
        }
        .bot-msg {
            align-self: flex-start;
            background: #ffffff;
            border: 1px solid #ddd;
            border-bottom-left-radius: 4px;
        }
        .input-group {
            display: flex;
            gap: 10px;
        }
        .input-group input {
            flex: 1;
            padding: 12px;
            border-radius: 25px;
            border: 1px solid #ccc;
            font-size: 1rem;
        }
        .btn {
            padding: 12px 25px;
            background: #1e3c5a;
            color: white;
            border: none;
            border-radius: 25px;
            cursor: pointer;
            font-weight: 600;
            transition: background 0.3s;
        }
        .btn:hover { background: #2a5580; }
        .result-card {
            background: #f0f4f8;
            border-radius: 10px;
            padding: 15px;
            margin-top: 10px;
            border-left: 5px solid #ccc;
        }
        .approved { border-color: #4caf50; background: #e8f5e9; }
        .blocked { border-color: #f44336; background: #ffebee; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <span>⭐</span> Товарищ Майор <span>⭐</span>
        </div>
        <div class="tabs">
            <div class="tab active" data-tab="chat">💬 Чат</div>
            <div class="tab" data-tab="filter">🔍 Проверка</div>
        </div>
        <div id="chat-content" class="content active">
            <div class="messages-box" id="chat-messages">
                <div class="msg-bubble bot-msg">Здравия желаю! Я Товарищ Майор. Можем поговорить или проверить сообщение.</div>
            </div>
            <div class="input-group">
                <input type="text" id="chat-input" placeholder="Введите сообщение..." autocomplete="off">
                <button class="btn" id="chat-send">📨</button>
            </div>
        </div>
        <div id="filter-content" class="content">
            <div class="input-group">
                <input type="text" id="filter-input" placeholder="Сообщение для проверки..." autocomplete="off">
                <button class="btn" id="filter-check">🔎 Проверить</button>
            </div>
            <div id="filter-result"></div>
        </div>
    </div>

    <script>
        document.querySelectorAll('.tab').forEach(tab => {
            tab.addEventListener('click', function() {
                document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
                document.querySelectorAll('.content').forEach(c => c.classList.remove('active'));
                this.classList.add('active');
                document.getElementById(this.dataset.tab + '-content').classList.add('active');
            });
        });

        document.getElementById('chat-send').addEventListener('click', sendChat);
        document.getElementById('chat-input').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') sendChat();
        });

        function sendChat() {
            const input = document.getElementById('chat-input');
            const msg = input.value.trim();
            if (!msg) return;
            addMessage('user', msg);
            input.value = '';
            fetch('/chat', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({message: msg})
            })
            .then(res => res.json())
            .then(data => addMessage('bot', data.reply))
            .catch(() => addMessage('bot', '⚠️ Ошибка связи.'));
        }

        function addMessage(sender, text) {
            const box = document.getElementById('chat-messages');
            const div = document.createElement('div');
            div.className = 'msg-bubble ' + (sender === 'user' ? 'user-msg' : 'bot-msg');
            div.textContent = text;
            box.appendChild(div);
            box.scrollTop = box.scrollHeight;
        }

        document.getElementById('filter-check').addEventListener('click', checkFilter);
        document.getElementById('filter-input').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') checkFilter();
        });

        function checkFilter() {
            const input = document.getElementById('filter-input');
            const msg = input.value.trim();
            if (!msg) return;
            fetch('/filter', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({message: msg})
            })
            .then(res => res.json())
            .then(data => {
                const resultDiv = document.getElementById('filter-result');
                if (data.approved) {
                    resultDiv.innerHTML = `<div class="result-card approved">✅ Сообщение дружелюбное, можно отправлять.</div>`;
                } else {
                    resultDiv.innerHTML = `<div class="result-card blocked">${data.reason}</div>`;
                }
            })
            .catch(() => {
                document.getElementById('filter-result').innerHTML = '<div class="result-card blocked">⚠️ Ошибка проверки.</div>';
            });
        }
    </script>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(HTML_PAGE)

@app.route('/health')
def health():
    return jsonify({"status": "ok"}), 200

@app.route('/filter', methods=['POST'])
@require_api_key
def filter_endpoint():
    try:
        data = request.get_json(force=True)
        if not data or 'message' not in data:
            return jsonify({"error": "Missing 'message' field"}), 400
        result = filter_message(data['message'])
        return jsonify(result)
    except Exception as e:
        logger.error(f"Error in /filter: {e}")
        return jsonify({"error": "Internal server error"}), 500

@app.route('/chat', methods=['POST'])
@require_api_key
def chat_endpoint():
    try:
        data = request.get_json(force=True)
        msg = data.get('message', '')
        if not msg:
            return jsonify({"reply": "Молчание – золото, но я готов слушать."})
        reply = simple_chat_reply(msg)
        return jsonify({"reply": reply})
    except Exception as e:
        logger.error(f"Error in /chat: {e}")
        return jsonify({"error": "Internal server error"}), 500

# ==================== ЗАПУСК ====================
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    debug_mode = os.environ.get('FLASK_DEBUG', '0').lower() in ('1', 'true', 'yes')
    if debug_mode:
        logger.info("Starting Flask development server")
        app.run(host='0.0.0.0', port=port, debug=True)
    else:
        from waitress import serve
        logger.info(f"Starting Waitress production server on port {port}")
        serve(app, host='0.0.0.0', port=port)