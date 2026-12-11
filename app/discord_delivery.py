import asyncio

import httpx


class DiscordDeliveryError(RuntimeError):
    pass


def build_discord_payload(message: str) -> dict:
    return {
        "username": "教士 MLB 智能早報",
        "content": message[:2000],
        "allowed_mentions": {"parse": []},
    }


async def push_discord_message(
    webhook_url: str,
    message: str,
    timeout: float = 15.0,
) -> None:
    payload = build_discord_payload(message)
    last_error = "unknown error"
    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(3):
            try:
                response = await client.post(webhook_url, json=payload)
            except httpx.HTTPError as exc:
                last_error = str(exc)
                if attempt < 2:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                break

            if response.status_code in (200, 204):
                return
            if response.status_code == 429 and attempt < 2:
                try:
                    retry_after = float(response.json().get("retry_after", 1))
                except (ValueError, TypeError):
                    retry_after = 1
                await asyncio.sleep(min(retry_after, 10))
                continue
            last_error = f"HTTP {response.status_code}: {response.text[:300]}"
            break

    raise DiscordDeliveryError(f"Discord webhook failed: {last_error}")
