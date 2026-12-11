from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query

from app.brief import render_template, utc_now
from app.config import settings
from app.discord_delivery import DiscordDeliveryError, push_discord_message
from app.mlb_client import MlbApiError, MlbClient, PadresNewsClient
from app.models import (
    BriefResponse,
    CountdownResponse,
    DeliveryResponse,
    NewsResponse,
    OffseasonDeliveryResponse,
    OffseasonDigestResponse,
    QuestionRequest,
    QuestionResponse,
    RosterResponse,
    TransactionsResponse,
    WorkflowErrorReport,
)
from app.offseason import build_offseason_digest
from app.storage import BriefStore
from app.summarizer import OllamaSummarizer


store = BriefStore(settings.database_path)


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.initialize()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}


@app.get("/api/status")
async def status() -> dict[str, str | bool | int]:
    return {
        "status": "ok",
        "team": settings.default_team_name,
        "team_id": settings.default_team_id,
        "ollama_model": settings.ollama_model,
        "discord_webhook_configured": bool(settings.discord_webhook_url),
        "discord_bot_configured": bool(settings.discord_bot_token),
        "discord_guild_configured": bool(settings.discord_guild_id),
    }


@app.post("/api/errors")
async def record_workflow_error(report: WorkflowErrorReport) -> dict[str, str]:
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    detail = (
        f"workflow={report.workflow}; execution={report.execution_id}; "
        f"message={report.message}"
    )
    store.save_delivery(now.isoformat(), "n8n_error", False, detail)
    return {"status": "recorded"}


@app.get("/api/brief", response_model=BriefResponse)
async def create_brief(
    report_date: date | None = Query(default=None),
    team_id: int = Query(default=settings.default_team_id, ge=1),
    team_name: str = Query(default=settings.default_team_name),
    use_llm: bool = Query(default=True),
) -> BriefResponse:
    taipei_today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    target_date = report_date or taipei_today
    return await _build_brief(target_date, team_id, team_name, use_llm)


@app.get("/api/transactions", response_model=TransactionsResponse)
async def get_transactions(
    days: int = Query(default=30, ge=1, le=180),
    team_id: int = Query(default=settings.default_team_id, ge=1),
) -> TransactionsResponse:
    end_date = datetime.now(ZoneInfo("Asia/Taipei")).date()
    start_date = end_date - timedelta(days=days)
    client = MlbClient(timeout=settings.request_timeout_seconds)
    try:
        transactions = await client.get_transactions(
            team_id, start_date, end_date, limit=30
        )
    except MlbApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return TransactionsResponse(
        team_id=team_id,
        start_date=start_date,
        end_date=end_date,
        transactions=transactions,
    )


@app.get("/api/roster", response_model=RosterResponse)
async def get_roster(
    season: int | None = Query(default=None, ge=2000, le=2100),
    team_id: int = Query(default=settings.default_team_id, ge=1),
) -> RosterResponse:
    target_season = season or datetime.now(ZoneInfo("Asia/Taipei")).year
    client = MlbClient(timeout=settings.request_timeout_seconds)
    try:
        players = await client.get_roster(team_id, target_season)
    except MlbApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return RosterResponse(
        team_id=team_id,
        season=target_season,
        roster_type="40Man",
        count=len(players),
        players=players,
    )


@app.get("/api/countdown", response_model=CountdownResponse)
async def get_countdown(
    team_id: int = Query(default=settings.default_team_id, ge=1),
) -> CountdownResponse:
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    client = MlbClient(timeout=settings.request_timeout_seconds)
    try:
        next_game = await client.get_next_game(team_id, today)
    except MlbApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return CountdownResponse(team_id=team_id, as_of=today, next_game=next_game)


@app.get("/api/news", response_model=NewsResponse)
async def get_news(
    limit: int = Query(default=5, ge=1, le=10),
) -> NewsResponse:
    client = PadresNewsClient(timeout=settings.request_timeout_seconds)
    try:
        items = await client.get_news(limit=limit)
    except MlbApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return NewsResponse(source="MLB.com Padres official RSS", items=items)


@app.get("/api/offseason-digest", response_model=OffseasonDigestResponse)
async def get_offseason_digest() -> OffseasonDigestResponse:
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    try:
        return await build_offseason_digest(
            today, settings.default_team_id, settings.request_timeout_seconds
        )
    except MlbApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/ask", response_model=QuestionResponse)
async def ask_padres(request: QuestionRequest) -> QuestionResponse:
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    brief = await _build_brief(
        today,
        settings.default_team_id,
        settings.default_team_name,
        use_llm=False,
    )
    assistant = OllamaSummarizer(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=60.0,
    )
    answer = await assistant.answer_question(brief.facts, request.question)
    if not answer:
        answer = _deterministic_answer(brief, request.question)
    return QuestionResponse(answer=answer, report_date=today)


def _deterministic_answer(brief: BriefResponse, question: str) -> str:
    facts = brief.facts
    if any(keyword in question for keyword in ("戰績", "排名", "幾勝", "勝差")):
        standing = facts.standing
        if not standing:
            return "目前沒有可用的教士戰績資料。"
        return (
            f"教士目前 {standing.wins} 勝 {standing.losses} 敗，"
            f"分區第 {standing.division_rank or '?'}，"
            f"勝差 {standing.games_back or '-'}，"
            f"近期狀態 {standing.streak or '-'}。"
        )

    if any(keyword in question for keyword in ("全壘打", "開轟", "轟")):
        hitters = [
            player
            for player in facts.tracked_players
            if (player.home_runs or 0) > 0
        ]
        if not hitters:
            return "目前資料中沒有追蹤球員昨日開轟的紀錄。"
        return "；".join(
            f"{player.name} 昨日敲出 {player.home_runs} 支全壘打"
            for player in hitters
        ) + "。"

    return "目前取得的 MLB 資料不足以可靠回答這個問題。"


@app.post("/api/deliver", response_model=DeliveryResponse)
async def deliver_brief(
    report_date: date | None = Query(default=None),
    team_id: int = Query(default=settings.default_team_id, ge=1),
    team_name: str = Query(default=settings.default_team_name),
    use_llm: bool = Query(default=True),
) -> DeliveryResponse:
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    brief = await _build_brief(
        report_date or now.date(), team_id, team_name, use_llm
    )
    webhook_url = settings.discord_webhook_url
    has_updates = bool(
        brief.facts.yesterday_games
        or brief.facts.today_games
        or brief.facts.transactions
    )
    is_offseason_monday = (
        brief.facts.report_date.weekday() == 0
        and not brief.facts.yesterday_games
        and not brief.facts.today_games
    )
    if not has_updates or is_offseason_monday:
        return DeliveryResponse(
            status=(
                "skipped_weekly_digest_handles_monday"
                if is_offseason_monday
                else "skipped_no_updates"
            ),
            delivered=False,
            delivery_channel="none",
            brief=brief,
        )

    if not webhook_url:
        return DeliveryResponse(
            status="preview_only_discord_not_configured",
            delivered=False,
            delivery_channel="preview",
            brief=brief,
        )

    try:
        await push_discord_message(webhook_url, brief.message)
    except DiscordDeliveryError as exc:
        store.save_delivery(now.isoformat(), "discord", False, str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    store.save_delivery(now.isoformat(), "discord", True, "ok")
    return DeliveryResponse(
        status="delivered",
        delivered=True,
        delivery_channel="discord",
        brief=brief,
    )


@app.post("/api/deliver-weekly", response_model=OffseasonDeliveryResponse)
async def deliver_offseason_digest() -> OffseasonDeliveryResponse:
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    try:
        digest = await build_offseason_digest(
            now.date(), settings.default_team_id, settings.request_timeout_seconds
        )
    except MlbApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if not settings.discord_webhook_url:
        return OffseasonDeliveryResponse(
            status="preview_only_discord_not_configured",
            delivered=False,
            delivery_channel="preview",
            digest=digest,
        )
    try:
        await push_discord_message(settings.discord_webhook_url, digest.message)
    except DiscordDeliveryError as exc:
        store.save_delivery(now.isoformat(), "discord_weekly", False, str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    store.save_delivery(now.isoformat(), "discord_weekly", True, "ok")
    return OffseasonDeliveryResponse(
        status="delivered",
        delivered=True,
        delivery_channel="discord",
        digest=digest,
    )


async def _build_brief(
    target_date: date,
    team_id: int,
    team_name: str,
    use_llm: bool,
) -> BriefResponse:
    client = MlbClient(timeout=settings.request_timeout_seconds)
    try:
        facts = await client.get_brief_facts(
            target_date,
            team_id,
            team_name,
            tracked_player_ids=settings.parsed_player_ids(),
        )
    except MlbApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    message = render_template(facts)
    used_llm = False
    if use_llm:
        summarizer = OllamaSummarizer(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
        )
        llm_message = await summarizer.summarize(facts, message)
        if llm_message:
            message = llm_message
            used_llm = True

    brief = BriefResponse(
        generated_at=utc_now(),
        source="MLB Stats API",
        used_llm=used_llm,
        message=message,
        facts=facts,
    )
    store.save(brief)
    return brief

