import logging
import os
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import requests

DATABASE = Path(__file__).with_name("telegram_accounts.sqlite3")
logger = logging.getLogger(__name__)
SYSTEM = (
    "Ты аналитик матчей. На общие вопросы об игре отвечай кратко, "
    "в 1–3 предложениях простым текстом. Сообщай только базовые факты, в которых "
    "уверен. Точные цифры и детали текущего патча требуют источника. "
    "Статистику игрока и факты о конкретном матче бери из инструментов. "
    "Для общего разбора вызывай get_match_timeline с review_only=true. "
    "Дай результат и K/D/A, затем выдели один отрезок для "
    "пересмотра. Если есть largest_five_minute_team_gold_loss, укажи его минуты, "
    "командный перевес до и после. Это разница между командами, а не трата золота. "
    "Упомяни одно событие из buildings_destroyed "
    "с его временем. Поле owner — чьё здание разрушено. Не добавляй сведения об "
    "убийствах героев или драках, когда журнал содержит только здания. Поясни, что игроку "
    "посмотреть в реплее. События и покупки сами по себе не доказывают причину "
    "поражения или стиль игры. time_seconds — секунды игрового времени. "
    "Если инструмент вернул parse_pending, сообщи, что сервис получил запрос "
    "и пользователь может позже спросить «Готов разбор?». При parse_data_unavailable "
    "скажи, что данные пока недоступны. В обоих случаях заверши ответ в этом сообщении. "
    "Если данных не хватает, скажи каких."
)
MATCH_REFERENCE = re.compile(
    r"(?:^|матч\w*\s+|/matches/)([0-9]{1,16})\b", re.IGNORECASE
)
PROFILE_LINK = re.compile(
    r"https?://(?:www\.)?opendota\.com/players/([0-9]{1,10})(?:/[^\s]*)?/?"
)


@dataclass
class Conversation:
    last_match_id: int | None = None
    history: list[dict[str, str]] = field(default_factory=list)


def reply_to(db, user_id, text, conversation, ask_agent):
    command, _, argument = text.partition(" ")
    account = db.execute(
        "SELECT account_id FROM accounts WHERE user_id = ?", (user_id,)
    ).fetchone()

    if command == "/start":
        return "Задай вопрос о статистике, пришли номер матча или ссылку на профиль."

    profile = PROFILE_LINK.fullmatch(text)
    number = int(text) if re.fullmatch(r"[0-9]{1,16}", text) else None
    if (
        command == "/account"
        or profile
        or (account is None and number is not None and number < 2**32)
    ):
        value = (
            profile[1]
            if profile
            else argument.strip()
            if command == "/account"
            else text
        )
        if not re.fullmatch(r"[0-9]{1,10}", value) or not 0 < int(value) < 2**32:
            return "Отправь /account и числовой идентификатор профиля."
        with db:
            db.execute(
                "INSERT INTO accounts (user_id, account_id) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET account_id = excluded.account_id",
                (user_id, int(value)),
            )
        return "Запомнил профиль. Можешь спрашивать о своей статистике."

    match = MATCH_REFERENCE.search(text)
    match_id = int(match[1]) if match else number
    if match_id is not None:
        if not 0 < match_id < 2**53:
            return "Пришли корректный ID матча."
        conversation.last_match_id = match_id
    if number is not None or re.fullmatch(
        r"https?://(?:www\.)?opendota\.com/matches/[0-9]+/?", text
    ):
        text = f"Кратко разбери матч {match_id} для меня по доступным данным."
    return ask_agent(text, account[0] if account else None, conversation)


def answer_question(run, question, account_id, conversation):
    context = SYSTEM
    if account_id is not None:
        context += f" Привязанный профиль пользователя: account_id={account_id}."
    if conversation.last_match_id is not None:
        context += (
            f" Последний упомянутый матч: match_id={conversation.last_match_id}. "
            "Используй этот ID для вопросов об этой игре. Если пользователь указал другой ID, "
            "следуй его запросу. Получай данные матча через get_match_timeline. "
            "Без известного account_id запроси общую сводку матча, пропустив account_id. "
            "Для общих вопросов об игре инструмент не нужен."
        )
    messages = [{"role": "system", "content": context}, *conversation.history]
    try:
        answer = run(question, messages)
    except Exception:
        logger.warning("Не удалось получить ответ от агента.")
        return "Сейчас не получается получить ответ. Попробуй ещё раз."
    if not answer:
        return "Агент вернул пустой ответ."
    conversation.history.extend(
        [
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ]
    )
    del conversation.history[:-6]
    return answer


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("Задай переменную окружения TELEGRAM_BOT_TOKEN.")

    from agent import run

    def ask_agent(question, account_id, conversation):
        return answer_question(run, question, account_id, conversation)

    conversations = {}
    with closing(sqlite3.connect(DATABASE)) as db, requests.Session() as session:
        db.execute(
            "CREATE TABLE IF NOT EXISTS accounts "
            "(user_id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL)"
        )

        def telegram(method, **payload):
            response = session.post(
                f"https://api.telegram.org/bot{token}/{method}",
                json=payload,
                timeout=40,
            )
            if response.status_code in (401, 404):
                raise SystemExit("Telegram отклонил токен бота.")
            if response.status_code == 409:
                raise SystemExit(
                    "Telegram уже обслуживается другим процессом или вебхуком."
                )
            data = response.json()
            if not data.get("ok"):
                raise ValueError(f"Telegram API: HTTP {response.status_code}")
            return data["result"]

        offset = None
        while True:
            try:
                updates = telegram(
                    "getUpdates", offset=offset, timeout=25, allowed_updates=["message"]
                )
                for update in updates:
                    message = update.get("message", {})
                    chat = message.get("chat", {})
                    text = message.get("text", "").strip()
                    if chat.get("type") == "private" and text:
                        user_id = message["from"]["id"]
                        conversation = conversations.setdefault(user_id, Conversation())
                        reply = reply_to(db, user_id, text, conversation, ask_agent)
                        reply = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", reply)
                        for start in range(0, len(reply), 4000):
                            telegram(
                                "sendMessage",
                                chat_id=chat["id"],
                                text=reply[start : start + 4000],
                            )
                    offset = update["update_id"] + 1
            except (requests.RequestException, ValueError):
                logger.warning("Ошибка связи с Telegram. Повтор через 3 секунды.")
                time.sleep(3)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        main()
    except KeyboardInterrupt:
        pass
