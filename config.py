"""환경변수 로딩 및 검증."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

REQUIRED_ENV_VARS = (
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "NOTION_API_KEY",
    "NOTION_DATABASE_ID",
)


@dataclass(frozen=True)
class Settings:
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    notion_api_key: str
    notion_database_id: str


def load_settings(*, require_notion: bool = True) -> Settings:
    """`.env` 를 읽어 설정을 만든다. 필수 값이 비어 있으면 명확한 에러를 낸다."""
    load_dotenv(override=False)

    required = REQUIRED_ENV_VARS if require_notion else REQUIRED_ENV_VARS[:3]
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise RuntimeError(
            "다음 환경변수가 비어 있습니다: "
            + ", ".join(missing)
            + "\n.env 파일(로컬) 또는 GitHub Actions Secrets 를 확인하세요."
        )

    return Settings(
        llm_api_key=os.environ["LLM_API_KEY"].strip(),
        llm_base_url=os.environ["LLM_BASE_URL"].strip(),
        llm_model=os.environ["LLM_MODEL"].strip(),
        notion_api_key=os.getenv("NOTION_API_KEY", "").strip(),
        notion_database_id=os.getenv("NOTION_DATABASE_ID", "").strip(),
    )
