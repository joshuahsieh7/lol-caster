from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    riot_api_key: str = ""
    openrouter_api_key: str = ""

    # Riot API
    riot_base_url: str = "https://{region}.api.riotgames.com"
    riot_rate_limit: int = 95  # requests per 2 min (buffer under 100)

    # OpenRouter LLM
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Rendering
    output_width: int = 1280
    output_height: int = 720
    minimap_size: int = 512
    fps: int = 30

    # Map coordinate bounds (Summoner's Rift)
    map_x_max: int = 14820
    map_y_max: int = 14980

    # Paths
    assets_dir: Path = Path(__file__).parent / "assets"
    data_dragon_version: str = "14.10.1"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
