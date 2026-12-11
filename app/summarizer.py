import json
import re

import httpx

from app.models import BriefFacts


SYSTEM_PROMPT = """你是台灣棒球早報編輯。請稍微潤飾輸入的早報模板。
只能使用輸入內的事實，不得增加、猜測或自行計算任何數字。
所有英文球隊名與球員名必須逐字保留，不可翻譯、改寫或省略。
所有比分、勝敗、日期與數字必須逐字保留。保留資料來源，全文控制在 350 字內。
只輸出早報正文，不要解釋過程。"""

QUESTION_PROMPT = """你是教士隊資料助理。只能根據輸入 JSON 回答問題。
如果 JSON 沒有答案，請直接說目前資料不足，不得使用記憶猜測球員、比數或戰績。
所有數字與英文人名必須和 JSON 完全一致。使用自然的繁體中文，控制在 500 字內，
只回答問題，不要重複資料日期。"""


class OllamaSummarizer:
    def __init__(self, base_url: str, model: str, timeout: float = 45.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def summarize(self, facts: BriefFacts, original_template: str) -> str | None:
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "facts": facts.model_dump(mode="json"),
                            "original_template": original_template,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            "options": {"temperature": 0},
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                content = response.json().get("message", {}).get("content", "").strip()
                if content and validate_summary(facts, original_template, content):
                    return content
                return None
        except (httpx.HTTPError, ValueError):
            return None

    async def answer_question(self, facts: BriefFacts, question: str) -> str | None:
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": QUESTION_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "question": question,
                            "facts": facts.model_dump(mode="json"),
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            "options": {"temperature": 0},
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                content = response.json().get("message", {}).get("content", "").strip()
                content = content[:1800]
                if content and validate_answer_numbers(facts, content):
                    return content
                return None
        except (httpx.HTTPError, ValueError):
            return None


def validate_summary(
    facts: BriefFacts,
    original_template: str,
    candidate: str,
) -> bool:
    """Reject summaries that alter required facts or invent new numbers."""
    required_text: list[str] = []
    for game in facts.games:
        required_text.extend([game.away.name, game.home.name])
        if game.away.probable_pitcher:
            required_text.append(game.away.probable_pitcher)
        if game.home.probable_pitcher:
            required_text.append(game.home.probable_pitcher)
    required_text.extend(player.name for player in facts.tracked_players)
    required_text.extend(
        transaction.player_name for transaction in facts.transactions
    )

    if any(value not in candidate for value in required_text):
        return False

    allowed_numbers = set(re.findall(r"\d+(?:\.\d+)?", original_template))
    candidate_numbers = set(re.findall(r"\d+(?:\.\d+)?", candidate))
    if not candidate_numbers.issubset(allowed_numbers):
        return False

    if facts.standing:
        required_numbers = {str(facts.standing.wins), str(facts.standing.losses)}
        if not required_numbers.issubset(candidate_numbers):
            return False

    for game in facts.games:
        for score in (game.away.score, game.home.score):
            if score is not None and str(score) not in candidate_numbers:
                return False

    return True


def validate_answer_numbers(facts: BriefFacts, candidate: str) -> bool:
    """An answer may omit facts, but it may never introduce a new number."""
    facts_json = facts.model_dump_json()
    allowed_numbers = set(re.findall(r"\d+(?:\.\d+)?", facts_json))
    candidate_numbers = set(re.findall(r"\d+(?:\.\d+)?", candidate))
    return candidate_numbers.issubset(allowed_numbers)

