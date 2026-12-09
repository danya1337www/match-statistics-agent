Match Statistics Agent

Агент отвечает на вопросы о статистике Dota 2 и разбирает ход матча.
Данные поступают из OpenDota. Языковая модель работает локально через Ollama.

1. Запустить Ollama и выполнить ollama pull gpt-oss:20b.
2. Установить зависимости: python -m pip install -r requirements.txt.
3. Открыть консоль: python chat.py --account-id ACCOUNT_ID.

Для проверки ответов: python eval.py ACCOUNT_ID --runs 5.
Для Telegram задать TELEGRAM_BOT_TOKEN в окружении и запустить python telegram_bot.py.
Параметр OLLAMA_MODEL позволяет выбрать другую локальную модель.
