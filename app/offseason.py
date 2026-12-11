import asyncio
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.mlb_client import MlbApiError, MlbClient, PadresNewsClient
from app.models import OffseasonDigestResponse


async def build_offseason_digest(
    report_date: date, team_id: int, timeout: float
) -> OffseasonDigestResponse:
    mlb = MlbClient(timeout=timeout)
    news_client = PadresNewsClient(timeout=timeout)

    results = await asyncio.gather(
        mlb.get_transactions(
            team_id, report_date - timedelta(days=7), report_date, limit=8
        ),
        mlb.get_roster(team_id, report_date.year),
        mlb.get_next_game(team_id, report_date),
        news_client.get_news(limit=5),
        return_exceptions=True,
    )
    if all(isinstance(result, Exception) for result in results):
        raise MlbApiError("All offseason data sources are currently unavailable")

    transactions = [] if isinstance(results[0], Exception) else results[0]
    roster = [] if isinstance(results[1], Exception) else results[1]
    next_game = None if isinstance(results[2], Exception) else results[2]
    news = [] if isinstance(results[3], Exception) else results[3]

    lines = [f"**教士休賽季週報｜{report_date.isoformat()}**"]
    lines.append("\n**本週球員異動**")
    if transactions:
        for item in transactions:
            movement = item.to_team or item.from_team or item.type_description
            lines.append(f"- {item.date}｜{item.player_name}｜{movement}")
    else:
        lines.append("- 過去 7 天沒有新的官方異動紀錄")

    lines.append(f"\n**40 人名單**\n目前共 {len(roster)} 人，可用 `/roster` 查看完整名單。")
    lines.append("\n**下一場倒數**")
    if next_game:
        local_time = next_game.game_date.astimezone(ZoneInfo("Asia/Taipei"))
        lines.append(
            f"距離{next_game.game_type_label}對 {next_game.opponent} 還有 "
            f"{next_game.days_remaining} 天（台灣時間 {local_time:%Y-%m-%d %H:%M}）"
        )
    else:
        lines.append("目前官方尚未排出下一場賽事。")

    lines.append("\n**教士官方最新消息**")
    if news:
        lines.extend(f"- [{item.title}]({item.link})" for item in news[:3])
    else:
        lines.append("- 目前沒有可用新聞")

    return OffseasonDigestResponse(
        generated_at=datetime.now(ZoneInfo("UTC")),
        message="\n".join(lines),
        transactions=transactions,
        roster_count=len(roster),
        next_game=next_game,
        news=news,
    )
