from functools import cache
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from dotenv import load_dotenv


load_dotenv()


class _Settings(BaseSettings):
    model_config                   = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='allow')
    MAPBOX_PUBLIC_TOKEN: SecretStr = Field(...,           description='Mapbox public access token (pk.*)')
    LOGFIRE_TOKEN:       SecretStr = Field(SecretStr(''), description='Logfire write token; empty -> file logging in .logs/')
    ENVIRONMENT:         str       = Field('development', description='Deployment environment name')
    API_VERSION:         str       = Field(...,           description='api version')
    ENV:                 str       = Field(...,           description='environment, dev, prod etc...')

@cache
def get_settings() -> _Settings:
    return _Settings()


Config = get_settings()
