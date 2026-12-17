from functools import cache
from pydantic import Field, PositiveInt, PositiveFloat, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class _Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='allow')
    MAPBOX_PUBLIC_TOKEN: SecretStr = Field(..., description='Mapbox public access token (pk.*)')

@cache
def get_settings() -> _Settings:
    return _Settings()


Config = get_settings()
