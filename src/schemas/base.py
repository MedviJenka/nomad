from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class Schema(BaseModel):
    """Base for wire-format models: snake_case in Python, camelCase in JSON (matches the TS types in src/client)."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
        frozen=True,
        extra='forbid',
        allow_inf_nan=False,
    )
