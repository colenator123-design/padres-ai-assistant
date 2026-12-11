from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.models import BriefFacts, GameSummary


TAIPEI = ZoneInfo("Asia/Taipei")


def render_template(facts: BriefFacts) -> str:
    title = f"⚾ {facts.report_date:%Y/%m/%d} MLB 智能早報"
    lines = [title, "", f"【{facts.team_name}｜昨日戰況】"]

    if not facts.yesterday_games:
        lines.append("昨日沒有比賽。")
    else:
        for game in facts.yesterday_games:
            lines.extend(_render_game(game, facts.team_id))

    lines.extend(["", "【追蹤球員】"])
    if not facts.tracked_players:
        lines.append("昨日沒有追蹤球員的出賽資料。")
    else:
        for player in facts.tracked_players:
            if player.role == "pitcher":
                lines.append(
                    f"{player.name}：{player.innings_pitched or '0'} 局、"
                    f"{player.runs or 0} 失分、{player.strikeouts or 0} 次三振、"
                    f"{player.pitches or 0} 球。"
                )
            else:
                lines.append(
                    f"{player.name}：{player.at_bats or 0} 打數 "
                    f"{player.hits or 0} 安打、{player.home_runs or 0} 轟、"
                    f"{player.rbi or 0} 打點、{player.stolen_bases or 0} 盜壘。"
                )

    lines.extend(["", "【戰績形勢】"])
    if facts.standing is None:
        lines.append("目前無法取得戰績資料。")
    else:
        standing = facts.standing
        detail = f"{standing.wins} 勝 {standing.losses} 敗"
        if standing.division_rank:
            detail += f"，分區第 {standing.division_rank}"
        if standing.games_back and standing.games_back != "-":
            detail += f"，勝差 {standing.games_back}"
        if standing.streak:
            detail += f"，目前 {standing.streak}"
        lines.append(detail + "。")

    lines.extend(["", "【今日預告】"])
    if not facts.today_games:
        lines.append("今日沒有比賽。")
    else:
        for game in facts.today_games:
            lines.extend(_render_game(game, facts.team_id))

    if not facts.yesterday_games and not facts.today_games:
        lines.extend(["", "【休賽季異動】"])
        if not facts.transactions:
            lines.append("過去 7 天沒有新的球員異動。")
        else:
            for transaction in facts.transactions:
                movement = _transaction_movement(transaction)
                lines.append(
                    f"{transaction.date:%m/%d} {transaction.player_name}："
                    f"{_transaction_label(transaction.type_code, transaction.type_description)}"
                    f"{movement}。"
                )

    lines.extend(["", "資料來源：MLB Stats API"])
    return "\n".join(lines)


def _transaction_label(type_code: str, fallback: str) -> str:
    return {
        "SFA": "自由球員簽約",
        "TR": "交易",
        "DES": "指定讓渡",
        "ASG": "指派名單",
        "SC": "狀態異動",
    }.get(type_code, fallback)


def _transaction_movement(transaction) -> str:
    if transaction.from_team and transaction.to_team:
        return f"（{transaction.from_team} → {transaction.to_team}）"
    if transaction.to_team:
        return f"（加入 {transaction.to_team}）"
    if transaction.from_team:
        return f"（離開 {transaction.from_team}）"
    return ""


def _render_game(game: GameSummary, tracked_team_id: int) -> list[str]:
    start_time = game.game_date.astimezone(TAIPEI).strftime("%m/%d %H:%M")
    has_score = game.away.score is not None and game.home.score is not None
    if has_score:
        matchup = (
            f"{game.away.name} {game.away.score}：{game.home.score} "
            f"{game.home.name}（{game.status}）"
        )
    else:
        matchup = f"{game.away.name} vs {game.home.name}，台灣時間 {start_time}"

    lines = [matchup]
    pitchers = []
    if game.away.probable_pitcher:
        pitchers.append(f"{game.away.name}：{game.away.probable_pitcher}")
    if game.home.probable_pitcher:
        pitchers.append(f"{game.home.name}：{game.home.probable_pitcher}")
    if pitchers:
        lines.append("預定先發｜" + "；".join(pitchers))

    if tracked_team_id not in (game.away.team_id, game.home.team_id):
        lines.append("注意：這場比賽未包含追蹤球隊。")
    return lines


def utc_now() -> datetime:
    return datetime.now(UTC)

