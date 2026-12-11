import asyncio
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import discord
import httpx
from discord import app_commands


API_BASE_URL = os.getenv("API_INTERNAL_URL", "http://127.0.0.1:8001").rstrip("/")
BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "").strip()
GUILD_ID_RAW = os.getenv("DISCORD_GUILD_ID", "").strip()
GUILD_ID = int(GUILD_ID_RAW) if GUILD_ID_RAW.isdigit() else None


class PadresClient(discord.Client):
    def __init__(self) -> None:
        super().__init__(intents=discord.Intents.none())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        if GUILD_ID:
            guild = discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()


client = PadresClient()


async def _get_brief() -> dict:
    async with httpx.AsyncClient(timeout=90.0) as http:
        response = await http.get(
            f"{API_BASE_URL}/api/brief",
            params={"use_llm": "true"},
        )
        response.raise_for_status()
        return response.json()


async def _get_api(path: str, params: dict | None = None) -> dict:
    async with httpx.AsyncClient(timeout=90.0) as http:
        response = await http.get(f"{API_BASE_URL}{path}", params=params)
        response.raise_for_status()
        return response.json()


async def _send_error(interaction: discord.Interaction, exc: Exception) -> None:
    message = f"目前無法取得資料：{str(exc)[:300]}"
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


@client.tree.command(name="padres", description="查看教士昨日戰況、今日賽程與追蹤球員")
async def padres(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        brief = await _get_brief()
        await interaction.followup.send(brief["message"][:2000])
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="standings", description="查看教士戰績、分區排名與勝差")
async def standings(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        brief = await _get_brief()
        standing = brief["facts"].get("standing")
        if not standing:
            message = "目前沒有戰績資料。"
        else:
            message = (
                f"**San Diego Padres**\n"
                f"{standing['wins']} 勝 {standing['losses']} 敗｜"
                f"分區第 {standing.get('division_rank') or '?'}｜"
                f"勝差 {standing.get('games_back') or '-'}｜"
                f"近況 {standing.get('streak') or '-'}"
            )
        await interaction.followup.send(message)
    except Exception as exc:
        await _send_error(interaction, exc)


PLAYER_CHOICES = [
    app_commands.Choice(name="Manny Machado", value="Manny Machado"),
    app_commands.Choice(name="Fernando Tatis Jr.", value="Fernando Tatis Jr."),
    app_commands.Choice(name="Jackson Merrill", value="Jackson Merrill"),
]


@client.tree.command(name="player", description="查看追蹤球員昨日表現")
@app_commands.choices(player=PLAYER_CHOICES)
async def player(
    interaction: discord.Interaction,
    player: app_commands.Choice[str],
) -> None:
    await interaction.response.defer(thinking=True)
    try:
        brief = await _get_brief()
        players = brief["facts"].get("tracked_players", [])
        selected = next((p for p in players if p["name"] == player.value), None)
        if not selected:
            message = f"{player.value} 昨日沒有出賽資料。"
        elif selected["role"] == "pitcher":
            message = (
                f"**{selected['name']}**\n"
                f"{selected.get('innings_pitched') or '0'} 局、"
                f"{selected.get('runs') or 0} 失分、"
                f"{selected.get('strikeouts') or 0} 次三振、"
                f"{selected.get('pitches') or 0} 球"
            )
        else:
            message = (
                f"**{selected['name']}**\n"
                f"{selected.get('at_bats') or 0} 打數、"
                f"{selected.get('hits') or 0} 安打、"
                f"{selected.get('home_runs') or 0} 轟、"
                f"{selected.get('rbi') or 0} 打點、"
                f"{selected.get('stolen_bases') or 0} 盜壘"
            )
        await interaction.followup.send(message)
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="matchup", description="查看教士今天的對手與預定先發")
async def matchup(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        brief = await _get_brief()
        games = brief["facts"].get("today_games", [])
        if not games:
            message = "教士今天沒有比賽。"
        else:
            lines = ["**今日先發對決**"]
            for game in games:
                away = game["away"]
                home = game["home"]
                lines.append(
                    f"{away['name']}（{away.get('probable_pitcher') or '尚未公布'}） vs "
                    f"{home['name']}（{home.get('probable_pitcher') or '尚未公布'}）"
                )
            message = "\n".join(lines)
        await interaction.followup.send(message)
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="ask", description="根據目前 MLB 資料詢問教士相關問題")
@app_commands.describe(question="例如：教士昨天誰有開轟？")
async def ask(interaction: discord.Interaction, question: str) -> None:
    await interaction.response.defer(thinking=True)
    try:
        async with httpx.AsyncClient(timeout=90.0) as http:
            response = await http.post(
                f"{API_BASE_URL}/api/ask",
                json={"question": question},
            )
            response.raise_for_status()
            result = response.json()
        await interaction.followup.send(result["answer"][:2000])
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="transactions", description="查看教士近期球員異動")
@app_commands.describe(days="查詢最近幾天（1 到 180 天）")
async def transactions(
    interaction: discord.Interaction,
    days: app_commands.Range[int, 1, 180] = 30,
) -> None:
    await interaction.response.defer(thinking=True)
    try:
        result = await _get_api("/api/transactions", {"days": days})
        moves = result["transactions"]
        lines = [f"**教士最近 {days} 天球員異動**"]
        if not moves:
            lines.append("這段期間沒有官方異動紀錄。")
        for item in moves:
            movement = item.get("to_team") or item.get("from_team") or item["type_description"]
            lines.append(f"- {item['date']}｜{item['player_name']}｜{movement}")
        await interaction.followup.send("\n".join(lines)[:2000])
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="roster", description="查看教士目前 40 人名單")
async def roster(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        result = await _get_api("/api/roster")
        groups: dict[str, list[str]] = {}
        for player in result["players"]:
            number = f"#{player['jersey_number']} " if player.get("jersey_number") else ""
            groups.setdefault(player["position"], []).append(f"{number}{player['name']}")
        lines = [f"**教士 40 人名單｜共 {result['count']} 人**"]
        for position, names in groups.items():
            lines.append(f"\n**{position}**｜" + "、".join(names))
        await interaction.followup.send("\n".join(lines)[:2000])
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="countdown", description="查看教士下一場比賽與倒數")
async def countdown(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        result = await _get_api("/api/countdown")
        game = result.get("next_game")
        if not game:
            message = "目前官方尚未排出教士下一場賽事。"
        else:
            local_time = datetime.fromisoformat(
                game["game_date"].replace("Z", "+00:00")
            ).astimezone(ZoneInfo("Asia/Taipei"))
            message = (
                f"**教士下一場｜{game['game_type_label']}**\n"
                f"對手：{game['opponent']}（{game['home_away']}）\n"
                f"時間：台灣時間 {local_time:%Y-%m-%d %H:%M}\n"
                f"球場：{game['venue']}\n"
                f"還有 **{game['days_remaining']} 天**"
            )
        await interaction.followup.send(message)
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="news", description="查看教士官網最新消息")
async def news(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        result = await _get_api("/api/news", {"limit": 5})
        lines = ["**教士官網最新消息**"]
        for item in result["items"]:
            lines.append(f"- [{item['title']}]({item['link']})")
        if not result["items"]:
            lines.append("目前沒有可用新聞。")
        await interaction.followup.send("\n".join(lines)[:2000])
    except Exception as exc:
        await _send_error(interaction, exc)


@client.tree.command(name="weekly", description="查看教士休賽季週報")
async def weekly(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        result = await _get_api("/api/offseason-digest")
        await interaction.followup.send(result["message"][:2000])
    except Exception as exc:
        await _send_error(interaction, exc)


@client.event
async def on_ready() -> None:
    print(f"Discord bot connected as {client.user}", flush=True)


async def _wait_for_configuration() -> None:
    print(
        "DISCORD_BOT_TOKEN is empty; bot is waiting for local configuration.",
        flush=True,
    )
    await asyncio.Event().wait()


def main() -> None:
    if not BOT_TOKEN:
        asyncio.run(_wait_for_configuration())
        return
    client.run(BOT_TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
