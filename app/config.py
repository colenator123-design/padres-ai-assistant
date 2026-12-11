from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "MLB 智能早報"
    default_team_id: int = 135
    default_team_name: str = "聖地牙哥教士"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:1.7b"
    database_path: Path = Path("data/mlb_brief.db")
    request_timeout_seconds: float = 15.0
    discord_webhook_url: str | None = None
    discord_bot_token: str | None = None
    discord_guild_id: str | None = None
    tracked_player_ids: str = "592518,665487,701538"

    def parsed_player_ids(self) -> list[int]:
        return [
            int(value.strip())
            for value in self.tracked_player_ids.split(",")
            if value.strip().isdigit()
        ]


settings = Settings()

