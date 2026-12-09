from argparse import ArgumentParser

import ollama
from agent import SYSTEM, run


def main():
    parser = ArgumentParser(description="Агент для анализа статистики матчей")
    parser.add_argument("--account-id", type=int)
    args = parser.parse_args()
    prompt = SYSTEM
    if args.account_id is not None:
        prompt += f" Идентификатор профиля по умолчанию: {args.account_id}."
    messages = [{"role": "system", "content": prompt}]

    while True:
        try:
            question = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if question in {"exit", "q"}:
            return
        if question:
            try:
                print(run(question, messages))
            except (ConnectionError, ollama.ResponseError):
                print("Не удалось получить ответ от Ollama. Проверь сервер и модель.")


if __name__ == "__main__":
    main()
