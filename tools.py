from functools import cache

import requests

API = "https://api.opendota.com/api"
parse_jobs: dict[int, str] = {}


def get_json(path):
    response = requests.get(f"{API}/{path}", timeout=15)
    response.raise_for_status()
    return response.json()


@cache
def hero_names():
    return {hero["id"]: hero["localized_name"] for hero in get_json("heroes")}


def get_recent_matches(account_id: int, limit: int = 10) -> list:
    """Последние матчи игрока: герой, победа, KDA, длительность в минутах."""
    data = get_json(f"players/{account_id}/recentMatches")
    if not isinstance(data, list) or not data:
        raise ValueError("нет данных по этому игроку")
    r = data[:limit]
    return [
        {
            "hero": hero_names().get(m["hero_id"]),
            "win": (m["player_slot"] < 128) == m["radiant_win"],
            "k": m["kills"],
            "d": m["deaths"],
            "a": m["assists"],
            "min": m["duration"] // 60,
        }
        for m in r
    ]


def get_summary(account_id: int, limit: int = 10) -> dict:
    """Готовая статистика по последним матчам игрока: число побед, поражений, сумма убийств, смертей и ассистов. Используй для вопросов «сколько»."""
    ms = get_recent_matches(account_id, limit)
    wins = sum(m["win"] for m in ms)
    return {
        "matches": len(ms),
        "wins": wins,
        "losses": len(ms) - wins,
        "kills": sum(m["k"] for m in ms),
        "deaths": sum(m["d"] for m in ms),
        "assists": sum(m["a"] for m in ms),
    }


def get_hero_stats(account_id: int, limit: int = 20) -> list:
    """Статистика по героям за последние матчи: игры, победы, винрейт, средний KDA. Для вопросов про лучших и худших героев."""
    stats = {}
    for m in get_recent_matches(account_id, limit):
        s = stats.setdefault(
            m["hero"],
            {"hero": m["hero"], "games": 0, "wins": 0, "k": 0, "d": 0, "a": 0},
        )
        s["games"] += 1
        s["wins"] += m["win"]
        s["k"] += m["k"]
        s["d"] += m["d"]
        s["a"] += m["a"]
    return [
        {
            "hero": s["hero"],
            "games": s["games"],
            "wins": s["wins"],
            "winrate": round(s["wins"] / s["games"], 2),
            "avg_kda": f"{s['k'] / s['games']:.1f}/{s['d'] / s['games']:.1f}/{s['a'] / s['games']:.1f}",
        }
        for s in stats.values()
    ]


def request_match_parse(match_id: int) -> dict:
    job_id = parse_jobs.get(match_id)
    if job_id is None:
        response = requests.post(f"{API}/request/{match_id}", timeout=15)
        response.raise_for_status()
        job_id = str(response.json()["job"]["jobId"])
        parse_jobs[match_id] = job_id
    else:
        response = requests.get(f"{API}/request/{job_id}", timeout=15)
        response.raise_for_status()
        if response.json() is None:
            del parse_jobs[match_id]
            return {
                "match_id": match_id,
                "status": "parse_data_unavailable",
                "message": "Задание исчезло из очереди, а данных матча ещё нет в API.",
            }
    return {
        "match_id": match_id,
        "status": "parse_pending",
        "job_id": job_id,
        "message": "Сервис принял запрос на разбор матча. Можно проверить позже.",
    }


def get_match_timeline(
    match_id: int, account_id: int | None = None, review_only: bool = False
) -> dict:
    """Данные матча и игрока. Для общего разбора передай review_only=true. Для вопросов о фарме и покупках оставь false. Если реплей ещё не разобран, запрашивает парсинг."""
    response = requests.get(f"{API}/matches/{match_id}", timeout=15)
    if response.status_code == 404:
        raise ValueError(f"Матч {match_id} не найден")
    response.raise_for_status()
    match = response.json()

    players = match.get("players")
    if not players:
        raise ValueError(f"Сервис не вернул участников матча {match_id}")
    if not match.get("version"):
        return request_match_parse(match_id)
    parse_jobs.pop(match_id, None)
    if account_id is None:
        return {
            "match_id": match_id,
            "duration_seconds": match.get("duration"),
            "winner": "Radiant" if match["radiant_win"] else "Dire",
            "radiant_gold_lead_by_minute": match.get("radiant_gold_adv"),
            "players": [
                {
                    "team": "Radiant" if p["player_slot"] < 128 else "Dire",
                    "hero": hero_names().get(p["hero_id"]),
                    "kills": p.get("kills"),
                    "deaths": p.get("deaths"),
                    "assists": p.get("assists"),
                    "gold_per_min": p.get("gold_per_min"),
                }
                for p in players
            ],
        }

    player = next((p for p in players if p.get("account_id") == account_id), None)
    if player is None:
        raise ValueError(
            f"Игрок {account_id} не найден среди видимых участников матча {match_id}"
        )

    timeline = [
        {"time_seconds": t, "last_hits": lh, "gold": gold, "xp": xp}
        for t, lh, gold, xp in zip(
            player.get("times") or [],
            player.get("lh_t") or [],
            player.get("gold_t") or [],
            player.get("xp_t") or [],
        )
    ]
    if not timeline:
        raise ValueError(f"Пока нет поминутных данных для матча {match_id}")

    is_radiant = player["player_slot"] < 128
    gold_lead = [
        lead if is_radiant else -lead for lead in match.get("radiant_gold_adv") or []
    ]
    largest_gold_loss = None
    if len(gold_lead) >= 6:
        start = min(
            range(len(gold_lead) - 5), key=lambda i: gold_lead[i + 5] - gold_lead[i]
        )
        end = start + 5
        change = gold_lead[end] - gold_lead[start]
        if change < 0:
            largest_gold_loss = {
                "start_minute": start,
                "end_minute": end,
                "lead_start": gold_lead[start],
                "lead_end": gold_lead[end],
                "change": change,
                "buildings_destroyed": [
                    {
                        "time": f"{event['time'] // 60}:{event['time'] % 60:02d}",
                        "owner": "Radiant" if "goodguys" in event["key"] else "Dire",
                        "building": event["key"]
                        .removeprefix("npc_dota_goodguys_")
                        .removeprefix("npc_dota_badguys_"),
                    }
                    for event in match.get("objectives") or []
                    if event.get("type") == "building_kill"
                    and start * 60 <= event["time"] <= end * 60
                ],
            }

    result = {
        "match_id": match_id,
        "account_id": account_id,
        "hero": hero_names().get(player["hero_id"]),
        "team": "Radiant" if is_radiant else "Dire",
        "won": is_radiant == match["radiant_win"],
        "kills": player.get("kills"),
        "deaths": player.get("deaths"),
        "assists": player.get("assists"),
        "largest_five_minute_team_gold_loss": largest_gold_loss,
        "gold_per_min": player.get("gold_per_min"),
        "xp_per_min": player.get("xp_per_min"),
    }
    if not review_only:
        result["timeline"] = timeline
        result["purchases"] = [
            {"time_seconds": item["time"], "item": item["key"]}
            for item in player.get("purchase_log") or []
        ]
    return result
