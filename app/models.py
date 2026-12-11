from datetime import date, datetime

from pydantic import BaseModel, Field


class TeamSide(BaseModel):
    team_id: int
    name: str
    score: int | None = None
    probable_pitcher: str | None = None


class GameSummary(BaseModel):
    game_pk: int
    game_date: datetime
    status: str
    away: TeamSide
    home: TeamSide


class StandingSummary(BaseModel):
    wins: int
    losses: int
    division_rank: str | None = None
    games_back: str | None = None
    streak: str | None = None


class PlayerPerformance(BaseModel):
    person_id: int
    name: str
    role: str
    appeared: bool = True
    at_bats: int | None = None
    hits: int | None = None
    home_runs: int | None = None
    rbi: int | None = None
    stolen_bases: int | None = None
    innings_pitched: str | None = None
    runs: int | None = None
    strikeouts: int | None = None
    pitches: int | None = None


class TransactionSummary(BaseModel):
    transaction_id: int
    date: date
    player_name: str
    type_code: str
    type_description: str
    from_team: str | None = None
    to_team: str | None = None


class RosterPlayer(BaseModel):
    person_id: int
    name: str
    jersey_number: str | None = None
    position: str
    position_name: str
    status: str


class RosterResponse(BaseModel):
    team_id: int
    season: int
    roster_type: str
    count: int
    players: list[RosterPlayer]


class CountdownGame(BaseModel):
    game_pk: int
    game_date: datetime
    opponent: str
    venue: str
    home_away: str
    game_type: str
    game_type_label: str
    days_remaining: int


class CountdownResponse(BaseModel):
    team_id: int
    as_of: date
    next_game: CountdownGame | None = None


class NewsItem(BaseModel):
    title: str
    link: str
    published_at: datetime
    author: str | None = None


class NewsResponse(BaseModel):
    source: str
    items: list[NewsItem]


class TransactionsResponse(BaseModel):
    team_id: int
    start_date: date
    end_date: date
    transactions: list[TransactionSummary]


class OffseasonDigestResponse(BaseModel):
    generated_at: datetime
    message: str
    transactions: list[TransactionSummary]
    roster_count: int
    next_game: CountdownGame | None = None
    news: list[NewsItem]


class OffseasonDeliveryResponse(BaseModel):
    status: str
    delivered: bool
    delivery_channel: str
    digest: OffseasonDigestResponse


class BriefFacts(BaseModel):
    report_date: date
    team_id: int
    team_name: str
    yesterday_games: list[GameSummary] = Field(default_factory=list)
    today_games: list[GameSummary] = Field(default_factory=list)
    standing: StandingSummary | None = None
    tracked_players: list[PlayerPerformance] = Field(default_factory=list)
    transactions: list[TransactionSummary] = Field(default_factory=list)

    @property
    def games(self) -> list[GameSummary]:
        """All games, kept as a convenience for validation code."""
        return self.yesterday_games + self.today_games


class BriefResponse(BaseModel):
    generated_at: datetime
    source: str
    used_llm: bool
    message: str
    facts: BriefFacts


class DeliveryResponse(BaseModel):
    status: str
    delivered: bool
    delivery_channel: str
    brief: BriefResponse


class WorkflowErrorReport(BaseModel):
    workflow: str
    execution_id: str = ""
    message: str


class QuestionRequest(BaseModel):
    question: str = Field(min_length=2, max_length=300)


class QuestionResponse(BaseModel):
    answer: str
    report_date: date
    source: str = "MLB Stats API"

