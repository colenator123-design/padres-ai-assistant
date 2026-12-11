from datetime import date, timedelta
from zoneinfo import ZoneInfo

import httpx

import asyncio

from app.models import (
    BriefFacts,
    GameSummary,
    PlayerPerformance,
    CountdownGame,
    NewsItem,
    RosterPlayer,
    StandingSummary,
    TeamSide,
    TransactionSummary,
)


class MlbApiError(RuntimeError):
    pass


class MlbClient:
    BASE_URL = "https://statsapi.mlb.com/api/v1"

    def __init__(self, timeout: float = 15.0) -> None:
        self._timeout = timeout

    async def _get(self, path: str, params: dict[str, str | int]) -> dict:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.get(
                        f"{self.BASE_URL}{path}", params=params
                    )
                    response.raise_for_status()
                    return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt < 2:
                    await asyncio.sleep(0.5 * (2**attempt))
        raise MlbApiError(f"MLB API request failed: {last_error}") from last_error

    async def get_brief_facts(
        self,
        report_date: date,
        team_id: int,
        team_name: str,
        tracked_player_ids: list[int] | None = None,
    ) -> BriefFacts:
        from datetime import timedelta

        yesterday = report_date - timedelta(days=1)
        yesterday_payload = await self._get(
            "/schedule", _schedule_params(yesterday, team_id)
        )
        today_payload = await self._get(
            "/schedule", _schedule_params(report_date, team_id)
        )
        yesterday_games = parse_schedule(yesterday_payload)
        today_games = parse_schedule(today_payload)

        tracked_players: list[PlayerPerformance] = []
        if tracked_player_ids:
            boxscores = []
            for game in yesterday_games:
                try:
                    boxscores.append(
                        await self._get(f"/game/{game.game_pk}/boxscore", {})
                    )
                except MlbApiError:
                    continue
            tracked_players = parse_tracked_players(
                boxscores, tracked_player_ids
            )

        transactions: list[TransactionSummary] = []
        if not yesterday_games and not today_games:
            try:
                transaction_payload = await self._get(
                    "/transactions",
                    {
                        "teamId": team_id,
                        "startDate": (report_date - timedelta(days=7)).isoformat(),
                        "endDate": report_date.isoformat(),
                    },
                )
                transactions = parse_transactions(transaction_payload)
            except MlbApiError:
                transactions = []

        standing = None
        try:
            standings = await self._get(
                "/standings",
                {
                    "leagueId": "103,104",
                    "standingsTypes": "regularSeason",
                    "season": report_date.year,
                },
            )
            standing = parse_standing(standings, team_id)
        except MlbApiError:
            # A brief is still useful when standings are temporarily unavailable.
            standing = None

        discovered_name = (
            find_team_name(yesterday_games + today_games, team_id) or team_name
        )
        return BriefFacts(
            report_date=report_date,
            team_id=team_id,
            team_name=discovered_name,
            yesterday_games=yesterday_games,
            today_games=today_games,
            standing=standing,
            tracked_players=tracked_players,
            transactions=transactions,
        )

    async def get_transactions(
        self, team_id: int, start_date: date, end_date: date, limit: int = 20
    ) -> list[TransactionSummary]:
        payload = await self._get(
            "/transactions",
            {
                "teamId": team_id,
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
            },
        )
        return parse_transactions(payload, limit=limit)

    async def get_roster(
        self, team_id: int, season: int, roster_type: str = "40Man"
    ) -> list[RosterPlayer]:
        payload = await self._get(
            f"/teams/{team_id}/roster",
            {"rosterType": roster_type, "season": season},
        )
        return parse_roster(payload)

    async def get_next_game(
        self, team_id: int, as_of: date
    ) -> CountdownGame | None:
        payload = await self._get(
            "/schedule",
            {
                "sportId": 1,
                "teamId": team_id,
                "startDate": as_of.isoformat(),
                "endDate": (as_of + timedelta(days=400)).isoformat(),
                "hydrate": "venue",
            },
        )
        return parse_next_game(payload, team_id, as_of)


class PadresNewsClient:
    RSS_URL = "https://www.mlb.com/padres/feeds/news/rss.xml"

    def __init__(self, timeout: float = 15.0) -> None:
        self._timeout = timeout

    async def get_news(self, limit: int = 5) -> list[NewsItem]:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.get(self.RSS_URL)
                    response.raise_for_status()
                return parse_news_rss(response.text, limit)
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt < 2:
                    await asyncio.sleep(0.5 * (2**attempt))
        raise MlbApiError(f"Padres RSS request failed: {last_error}") from last_error


def _schedule_params(game_date: date, team_id: int) -> dict[str, str | int]:
    return {
        "sportId": 1,
        "teamId": team_id,
        "date": game_date.isoformat(),
        "hydrate": "probablePitcher,linescore",
    }


def parse_schedule(payload: dict) -> list[GameSummary]:
    parsed: list[GameSummary] = []
    for date_block in payload.get("dates", []):
        for game in date_block.get("games", []):
            teams = game.get("teams", {})
            parsed.append(
                GameSummary(
                    game_pk=game["gamePk"],
                    game_date=game["gameDate"],
                    status=game.get("status", {}).get("detailedState", "狀態未知"),
                    away=_parse_side(teams.get("away", {})),
                    home=_parse_side(teams.get("home", {})),
                )
            )
    return parsed


def _parse_side(raw: dict) -> TeamSide:
    team = raw.get("team", {})
    pitcher = raw.get("probablePitcher") or {}
    return TeamSide(
        team_id=team.get("id", 0),
        name=team.get("name", "未知球隊"),
        score=raw.get("score"),
        probable_pitcher=pitcher.get("fullName"),
    )


def parse_standing(payload: dict, team_id: int) -> StandingSummary | None:
    for record in payload.get("records", []):
        for team_record in record.get("teamRecords", []):
            if team_record.get("team", {}).get("id") != team_id:
                continue
            streak = team_record.get("streak") or {}
            return StandingSummary(
                wins=team_record.get("wins", 0),
                losses=team_record.get("losses", 0),
                division_rank=team_record.get("divisionRank"),
                games_back=team_record.get("gamesBack"),
                streak=streak.get("streakCode"),
            )
    return None


def find_team_name(games: list[GameSummary], team_id: int) -> str | None:
    for game in games:
        if game.away.team_id == team_id:
            return game.away.name
        if game.home.team_id == team_id:
            return game.home.name
    return None


def parse_tracked_players(
    boxscores: list[dict], tracked_player_ids: list[int]
) -> list[PlayerPerformance]:
    found: dict[int, PlayerPerformance] = {}
    wanted = set(tracked_player_ids)
    for boxscore in boxscores:
        teams = boxscore.get("teams", {})
        for side in ("away", "home"):
            for raw in teams.get(side, {}).get("players", {}).values():
                person = raw.get("person", {})
                person_id = person.get("id")
                if person_id not in wanted:
                    continue
                stats = raw.get("stats", {})
                batting = stats.get("batting") or {}
                pitching = stats.get("pitching") or {}
                if pitching:
                    found[person_id] = PlayerPerformance(
                        person_id=person_id,
                        name=person.get("fullName", str(person_id)),
                        role="pitcher",
                        innings_pitched=pitching.get("inningsPitched"),
                        runs=pitching.get("runs"),
                        strikeouts=pitching.get("strikeOuts"),
                        pitches=pitching.get("pitchesThrown"),
                    )
                else:
                    found[person_id] = PlayerPerformance(
                        person_id=person_id,
                        name=person.get("fullName", str(person_id)),
                        role="hitter",
                        at_bats=batting.get("atBats"),
                        hits=batting.get("hits"),
                        home_runs=batting.get("homeRuns"),
                        rbi=batting.get("rbi"),
                        stolen_bases=batting.get("stolenBases"),
                    )
    return [found[player_id] for player_id in tracked_player_ids if player_id in found]


def parse_transactions(payload: dict, limit: int = 5) -> list[TransactionSummary]:
    parsed: list[TransactionSummary] = []
    seen: set[tuple[int, str]] = set()
    for raw in reversed(payload.get("transactions", [])):
        transaction_id = raw.get("id")
        person = raw.get("person") or {}
        player_name = person.get("fullName")
        if not transaction_id or not player_name or not raw.get("date"):
            continue
        key = (transaction_id, player_name)
        if key in seen:
            continue
        seen.add(key)
        parsed.append(
            TransactionSummary(
                transaction_id=transaction_id,
                date=raw["date"],
                player_name=player_name,
                type_code=raw.get("typeCode", ""),
                type_description=raw.get("typeDesc", "Roster move"),
                from_team=(raw.get("fromTeam") or {}).get("name"),
                to_team=(raw.get("toTeam") or {}).get("name"),
            )
        )
        if len(parsed) >= limit:
            break
    return parsed


def parse_roster(payload: dict) -> list[RosterPlayer]:
    players: list[RosterPlayer] = []
    for raw in payload.get("roster", []):
        person = raw.get("person") or {}
        position = raw.get("position") or {}
        status = raw.get("status") or {}
        if not person.get("id") or not person.get("fullName"):
            continue
        players.append(
            RosterPlayer(
                person_id=person["id"],
                name=person["fullName"],
                jersey_number=raw.get("jerseyNumber"),
                position=position.get("abbreviation", "?"),
                position_name=position.get("name", "Unknown"),
                status=status.get("description", "Unknown"),
            )
        )
    return sorted(players, key=lambda player: (player.position, player.name))


GAME_TYPE_LABELS = {
    "S": "春訓",
    "R": "例行賽",
    "F": "外卡賽",
    "D": "分區系列賽",
    "L": "聯盟冠軍賽",
    "W": "世界大賽",
}


def parse_next_game(
    payload: dict, team_id: int, as_of: date
) -> CountdownGame | None:
    games = parse_schedule(payload)
    if not games:
        return None
    game = min(games, key=lambda candidate: candidate.game_date)
    is_home = game.home.team_id == team_id
    opponent = game.away.name if is_home else game.home.name
    raw_game = next(
        (
            raw
            for block in payload.get("dates", [])
            for raw in block.get("games", [])
            if raw.get("gamePk") == game.game_pk
        ),
        {},
    )
    game_type = raw_game.get("gameType", "")
    venue = (raw_game.get("venue") or {}).get("name", "尚未公布")
    game_day = game.game_date.astimezone(ZoneInfo("Asia/Taipei")).date()
    return CountdownGame(
        game_pk=game.game_pk,
        game_date=game.game_date,
        opponent=opponent,
        venue=venue,
        home_away="主場" if is_home else "客場",
        game_type=game_type,
        game_type_label=GAME_TYPE_LABELS.get(game_type, "賽事"),
        days_remaining=max((game_day - as_of).days, 0),
    )


def parse_news_rss(xml_text: str, limit: int = 5) -> list[NewsItem]:
    from email.utils import parsedate_to_datetime
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError("Invalid Padres RSS XML") from exc
    items: list[NewsItem] = []
    for raw in root.findall("./channel/item"):
        title = (raw.findtext("title") or "").strip()
        link = (raw.findtext("link") or "").strip()
        published = (raw.findtext("pubDate") or "").strip()
        if not title or not link or not published:
            continue
        try:
            published_at = parsedate_to_datetime(published)
        except (TypeError, ValueError):
            continue
        author = (raw.findtext("{http://purl.org/dc/elements/1.1/}creator") or "").strip()
        items.append(
            NewsItem(
                title=title,
                link=link,
                published_at=published_at,
                author=author or None,
            )
        )
    items.sort(key=lambda item: item.published_at, reverse=True)
    return items[:limit]

