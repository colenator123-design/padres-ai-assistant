from datetime import date

from app.brief import render_template
from app.discord_delivery import build_discord_payload
from app.mlb_client import (
    parse_news_rss,
    parse_next_game,
    parse_roster,
    parse_schedule,
    parse_standing,
    parse_tracked_players,
    parse_transactions,
)
from app.models import BriefFacts
from app.summarizer import validate_answer_numbers, validate_summary


SCHEDULE = {
    "dates": [
        {
            "games": [
                {
                    "gamePk": 123,
                    "gameDate": "2025-09-28T20:10:00Z",
                    "status": {"detailedState": "Final"},
                    "teams": {
                        "away": {
                            "team": {"id": 137, "name": "San Francisco Giants"},
                            "score": 3,
                            "probablePitcher": {"fullName": "Away Pitcher"},
                        },
                        "home": {
                            "team": {"id": 119, "name": "Los Angeles Dodgers"},
                            "score": 5,
                            "probablePitcher": {"fullName": "Home Pitcher"},
                        },
                    },
                }
            ]
        }
    ]
}


STANDINGS = {
    "records": [
        {
            "teamRecords": [
                {
                    "team": {"id": 119},
                    "wins": 93,
                    "losses": 69,
                    "divisionRank": "1",
                    "gamesBack": "-",
                    "streak": {"streakCode": "W3"},
                }
            ]
        }
    ]
}


def test_parse_schedule_and_render_brief():
    games = parse_schedule(SCHEDULE)
    standing = parse_standing(STANDINGS, 119)
    facts = BriefFacts(
        report_date="2025-09-29",
        team_id=119,
        team_name="Los Angeles Dodgers",
        yesterday_games=games,
        standing=standing,
    )

    message = render_template(facts)

    assert "San Francisco Giants 3：5 Los Angeles Dodgers" in message
    assert "93 勝 69 敗" in message
    assert "Home Pitcher" in message


def test_empty_schedule_is_handled():
    facts = BriefFacts(
        report_date="2025-12-10",
        team_id=119,
        team_name="Los Angeles Dodgers",
    )

    message = render_template(facts)
    assert "昨日沒有比賽" in message
    assert "今日沒有比賽" in message


def test_llm_validation_rejects_changed_team_name():
    games = parse_schedule(SCHEDULE)
    standing = parse_standing(STANDINGS, 119)
    facts = BriefFacts(
        report_date="2025-09-29",
        team_id=119,
        team_name="Los Angeles Dodgers",
        yesterday_games=games,
        standing=standing,
    )
    template = render_template(facts)
    incorrect = template.replace("San Francisco Giants", "Miami Marlins")

    assert validate_summary(facts, template, incorrect) is False


def test_llm_validation_accepts_unchanged_template():
    games = parse_schedule(SCHEDULE)
    standing = parse_standing(STANDINGS, 119)
    facts = BriefFacts(
        report_date="2025-09-29",
        team_id=119,
        team_name="Los Angeles Dodgers",
        yesterday_games=games,
        standing=standing,
    )
    template = render_template(facts)

    assert validate_summary(facts, template, template) is True


def test_parse_tracked_player_boxscore():
    boxscore = {
        "teams": {
            "home": {
                "players": {
                    "ID592518": {
                        "person": {"id": 592518, "fullName": "Manny Machado"},
                        "stats": {
                            "batting": {
                                "atBats": 4,
                                "hits": 2,
                                "homeRuns": 1,
                                "rbi": 3,
                                "stolenBases": 0,
                            }
                        },
                    }
                }
            },
            "away": {"players": {}},
        }
    }

    players = parse_tracked_players([boxscore], [592518])

    assert players[0].name == "Manny Machado"
    assert players[0].home_runs == 1
    assert players[0].rbi == 3


def test_parse_transactions():
    payload = {
        "transactions": [
            {
                "id": 99,
                "date": "2026-12-10",
                "typeCode": "SFA",
                "typeDesc": "Signed as Free Agent",
                "person": {"id": 1, "fullName": "Example Player"},
                "toTeam": {"id": 135, "name": "San Diego Padres"},
            }
        ]
    }

    transactions = parse_transactions(payload)

    assert transactions[0].player_name == "Example Player"
    assert transactions[0].to_team == "San Diego Padres"


def test_discord_payload_disables_mentions_and_limits_length():
    payload = build_discord_payload("@everyone " + ("a" * 2500))

    assert len(payload["content"]) == 2000
    assert payload["allowed_mentions"] == {"parse": []}


def test_question_validation_rejects_changed_number():
    facts = BriefFacts(
        report_date="2026-12-11",
        team_id=135,
        team_name="San Diego Padres",
        standing={
            "wins": 91,
            "losses": 71,
            "division_rank": "2",
            "games_back": "9.0",
            "streak": "W2",
        },
    )

    assert validate_answer_numbers(facts, "教士目前 91 勝 71 敗") is True
    assert validate_answer_numbers(facts, "教士目前 9 勝 71 敗") is False


def test_parse_roster_sorts_and_keeps_display_fields():
    payload = {
        "roster": [
            {
                "person": {"id": 2, "fullName": "Zed Pitcher"},
                "jerseyNumber": "52",
                "position": {"abbreviation": "P", "name": "Pitcher"},
                "status": {"description": "Active"},
            },
            {
                "person": {"id": 1, "fullName": "Ace Catcher"},
                "jerseyNumber": "7",
                "position": {"abbreviation": "C", "name": "Catcher"},
                "status": {"description": "Active"},
            },
        ]
    }

    players = parse_roster(payload)

    assert [player.name for player in players] == ["Ace Catcher", "Zed Pitcher"]
    assert players[0].jersey_number == "7"


def test_parse_next_game_builds_countdown():
    payload = {
        "dates": [
            {
                "games": [
                    {
                        "gamePk": 88,
                        "gameDate": "2027-02-19T20:10:00Z",
                        "gameType": "S",
                        "status": {"detailedState": "Scheduled"},
                        "venue": {"name": "Peoria Stadium"},
                        "teams": {
                            "away": {"team": {"id": 135, "name": "Padres"}},
                            "home": {"team": {"id": 136, "name": "Mariners"}},
                        },
                    }
                ]
            }
        ]
    }

    game = parse_next_game(payload, 135, date(2027, 2, 10))

    assert game is not None
    assert game.opponent == "Mariners"
    assert game.home_away == "客場"
    assert game.game_type_label == "春訓"
    assert game.days_remaining == 10


def test_parse_news_rss_sorts_newest_first():
    xml = """<?xml version="1.0"?>
    <rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
      <item><title>Older</title><link>https://example.com/old</link>
        <pubDate>Mon, 07 Dec 2026 02:45:40 GMT</pubDate><dc:creator>A</dc:creator></item>
      <item><title>Newest</title><link>https://example.com/new</link>
        <pubDate>Thu, 10 Dec 2026 15:15:00 GMT</pubDate><dc:creator>B</dc:creator></item>
    </channel></rss>"""

    items = parse_news_rss(xml, limit=1)

    assert len(items) == 1
    assert items[0].title == "Newest"
    assert items[0].author == "B"

