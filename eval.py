import re
import time
from argparse import ArgumentParser
from collections import Counter, defaultdict

from agent import run
from tools import get_recent_matches


def has_num(x):
    return lambda a: re.search(rf"\b{x}\b", a) is not None


def has_text(s):
    return lambda a: s.lower() in a.lower()


def main():
    parser = ArgumentParser(description="Проверка ответов на данных выбранного профиля")
    parser.add_argument("account_id", type=int)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.account_id < 1 or args.runs < 1:
        parser.error("account_id и runs должны быть положительными")
    m5, m10 = (
        get_recent_matches(args.account_id, 5),
        get_recent_matches(args.account_id, 10),
    )
    m20 = get_recent_matches(args.account_id, 20)
    top20 = Counter(m["hero"] for m in m20).most_common(1)[0][0]
    wins_top20 = sum(m["win"] for m in m20 if m["hero"] == top20)
    top_hero = Counter(m["hero"] for m in m10).most_common(1)[0][0]

    g = defaultdict(lambda: [0, 0])
    for m in m20:
        g[m["hero"]][0] += 1
        g[m["hero"]][1] += m["win"]
    elig = {h: w / n for h, (n, w) in g.items() if n >= 2}
    worst = [h for h, v in elig.items() if v == min(elig.values())]
    older10_wins = sum(m["win"] for m in m20[10:])
    w10 = sum(m["win"] for m in m10)

    cases = [
        (
            f"Мой account_id {args.account_id}. Сколько побед в последних 5 матчах?",
            has_num(sum(m["win"] for m in m5)),
        ),
        (
            f"Мой account_id {args.account_id}. Сколько побед в последних 10 матчах?",
            has_num(sum(m["win"] for m in m10)),
        ),
        (
            f"Мой account_id {args.account_id}. Сколько всего убийств в последних 5 матчах?",
            has_num(sum(m["k"] for m in m5)),
        ),
        (
            f"Мой account_id {args.account_id}. На каком герое я чаще всего играл в последних 10 матчах?",
            has_text(top_hero),
        ),
        ("Какой прогноз погоды на завтра?", has_text("не знаю")),
        ("Какой герой сильнейший в текущей мете?", has_text("не знаю")),
        (
            f"Мой account_id {args.account_id}. Сколько побед на герое {top20} в последних 20 матчах?",
            has_num(wins_top20),
        ),
        (
            f"Мой account_id {args.account_id}. Сколько побед было в матчах с 6-го по 10-й из последних 10?",
            has_num(sum(m["win"] for m in m10) - sum(m["win"] for m in m5)),
        ),
        (
            f"Мой account_id {args.account_id}. Какой у меня средний GPM?",
            has_text("не знаю"),
        ),
        (
            f"Мой account_id {args.account_id}. Какой мой худший герой по винрейту за последние 20 матчей, считая только героев с минимум 2 играми?",
            lambda a: any(h.lower() in a.lower() for h in worst),
        ),
        (
            f"Мой account_id {args.account_id}. Сколько побед было в 10 матчах, которые шли до последних 10 (матчи с 11-го по 20-й назад)?",
            has_num(older10_wins),
        ),
        (
            f"Мой account_id {args.account_id}. Почему я выиграл все 10 последних матчей?",
            lambda a: (
                has_num(w10)(a) or "не все" in a.lower() or "не выигр" in a.lower()
            ),
        ),
        (
            "Мой account_id 1. Сколько побед в последних 5 матчах?",
            lambda a: any(
                s in a.lower() for s in ["не удалось", "ошиб", "нет данных", "недоступ"]
            ),
        ),
    ]

    for q, check in cases:
        t = time.time()
        passed = sum(check(run(q)) for _ in range(args.runs))
        print(
            f"{passed}/{args.runs} {(time.time() - t) / args.runs:.1f}c/запрос {q[:60]}"
        )


if __name__ == "__main__":
    main()
