"""Notion 데이터베이스에 아티클 페이지를 생성한다."""

from __future__ import annotations

import logging
from typing import Any

from notion_client import Client

from collector import KST
from summarizer import Article

logger = logging.getLogger(__name__)

# Notion 데이터베이스 속성 이름 (사용자 DB 스키마와 일치해야 함)
PROP_TITLE = "제목"
PROP_DATE = "날짜"
PROP_CATEGORY = "카테고리"

# Notion rich_text content 길이 제한(2000자)을 넘지 않도록 자른다.
_MAX_TEXT = 1900


def _rich_text(content: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": {"content": content[:_MAX_TEXT]}}]


def _heading(text: str) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "heading_2",
        "heading_2": {"rich_text": _rich_text(text)},
    }


def _paragraph(text: str) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {"rich_text": _rich_text(text)},
    }


def _bullet(text: str) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": _rich_text(text)},
    }


def build_client(api_key: str) -> Client:
    # notion-client 3.x 는 Notion-Version 2025-09-03 을 기본으로 사용한다.
    return Client(auth=api_key)


def resolve_parent(client: Client, database_id: str) -> dict[str, Any]:
    """데이터베이스 ID 를 페이지 생성용 parent 객체로 변환한다.

    Notion API 2025-09-03 부터 페이지의 부모는 data_source_id 여야 한다.
    `GET /v1/databases/{database_id}` 응답의 data_sources 첫 항목을 사용하고,
    구버전 응답(또는 data_sources 가 없는 경우)은 database_id 로 폴백한다.
    """
    try:
        database = client.databases.retrieve(database_id=database_id)
    except Exception as exc:
        logger.warning("데이터베이스 조회 실패, database_id 로 폴백: %s", exc)
        return {"database_id": database_id}

    data_sources = database.get("data_sources") or []
    if data_sources:
        if len(data_sources) > 1:
            logger.warning(
                "데이터베이스에 data source 가 %d개 있어 첫 번째를 사용합니다.", len(data_sources)
            )
        return {"type": "data_source_id", "data_source_id": data_sources[0]["id"]}
    return {"database_id": database_id}


def build_page_payload(article: Article, parent: dict[str, Any]) -> dict[str, Any]:
    """notion `pages.create` 에 넘길 parent / properties / children 페이로드."""
    published_kst = article.published.astimezone(KST)

    properties: dict[str, Any] = {
        PROP_TITLE: {"title": _rich_text(article.title)},
        PROP_DATE: {"date": {"start": published_kst.date().isoformat()}},
        PROP_CATEGORY: {"multi_select": [{"name": tag} for tag in article.tags]},
    }

    link_rich_text = [
        {
            "type": "text",
            "text": {
                "content": article.link[:_MAX_TEXT],
                "link": {"url": article.link},
            },
        }
    ]

    children: list[dict[str, Any]] = [
        _heading("한 줄 핵심 요약"),
        _paragraph(article.one_line_summary),
        _heading("상세 요약"),
        *[_bullet(line) for line in article.detail_lines],
        _heading("출처"),
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": _rich_text(f"{article.source} · ") + link_rich_text},
        },
    ]

    return {
        "parent": parent,
        "properties": properties,
        "children": children,
    }


def create_page(client: Client, parent: dict[str, Any], article: Article) -> dict[str, Any]:
    payload = build_page_payload(article, parent)
    page = client.pages.create(**payload)
    logger.info("Notion 페이지 생성: %s (%s)", article.title, page.get("id"))
    return page


def save_articles(client: Client, database_id: str, articles: list[Article]) -> list[dict[str, Any]]:
    parent = resolve_parent(client, database_id)

    pages: list[dict[str, Any]] = []
    for article in articles:
        try:
            pages.append(create_page(client, parent, article))
        except Exception as exc:
            logger.error("Notion 저장 실패 '%s': %s", article.title, exc)
    return pages
