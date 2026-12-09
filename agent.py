import json
import os

import ollama
from tools import get_hero_stats, get_match_timeline, get_recent_matches, get_summary

MODEL = os.environ.get("OLLAMA_MODEL", "gpt-oss:20b")
SYSTEM = "Ты аналитик матчей. Отвечай только по данным инструментов. Если вопрос не про данные игрока или данных нет, ответь: «Не знаю, у меня нет такого тула». Не используй свои знания."
TOOLS = {
    f.__name__: f
    for f in (get_recent_matches, get_summary, get_hero_stats, get_match_timeline)
}


def run(question, messages=None):
    if messages is None:
        messages = [{"role": "system", "content": SYSTEM}]
    messages.append({"role": "user", "content": question})
    for _ in range(5):
        r = ollama.chat(model=MODEL, messages=messages, tools=list(TOOLS.values()))
        messages.append(r.message)
        if not r.message.tool_calls:
            return r.message.content
        for call in r.message.tool_calls:
            try:
                result = TOOLS[call.function.name](**call.function.arguments)
            except Exception as e:
                result = {"error": str(e)}
            messages.append(
                {
                    "role": "tool",
                    "tool_name": call.function.name,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    return "Не удалось получить ответ за пять вызовов модели."
