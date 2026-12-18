"""매일 최신 IT 트렌드 뉴스를 수집 → 요약 → Notion 저장하는 진입점."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from collector import collect_news
from config import Settings, load_settings
from notion_writer import build_client as build_notion_client, save_articles
from summarizer import Article, build_client, summarize_news

logger = logging.getLogger("daily-it-trend-notion")


def run(
    settings: Settings,
    *,
    limit: int = 5,
    dry_run: bool = False,
    llm_client=None,
    notion_client=None,
) -> tuple[list[Article], list[dict]]:
    logger.info("1) 뉴스 수집 시작 (최근 24시간, 최대 %d개)", limit)
    items = collect_news(limit=limit)
    if not items:
        raise RuntimeError("수집된 뉴스가 없습니다. RSS 피드 상태를 확인하세요.")
    for idx, item in enumerate(items, 1):
        logger.info("  %d. [%s] %s (%s)", idx, item.source, item.title, item.published.astimezone().isoformat())

    logger.info("2) LLM 요약 시작 (model=%s, base_url=%s)", settings.llm_model, settings.llm_base_url)
    client = llm_client or build_client(settings.llm_api_key, settings.llm_base_url)
    articles = summarize_news(client, settings.llm_model, items)
    if not articles:
        raise RuntimeError("요약된 아티클이 하나도 없습니다. LLM 설정/키/모델을 확인하세요.")

    for article in articles:
        print(json.dumps(article.to_json_dict(), ensure_ascii=False, indent=2))

    if dry_run:
        logger.info("dry-run 모드: Notion 저장을 건너뜁니다.")
        return articles, []

    logger.info("3) Notion 저장 시작 (database_id=%s)", settings.notion_database_id)
    notion = notion_client or build_notion_client(settings.notion_api_key)
    pages = save_articles(notion, settings.notion_database_id, articles)
    if len(pages) != len(articles):
        logger.warning("Notion 저장 실패 %d/%d 건", len(articles) - len(pages), len(articles))
    logger.info("완료: 뉴스 %d건 수집, 아티클 %d건 생성, Notion 페이지 %d건 저장", len(items), len(articles), len(pages))
    return articles, pages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="데일리 IT 트렌드 뉴스 → Notion 저장")
    parser.add_argument("--limit", type=int, default=5, help="수집할 뉴스 개수 (기본 5)")
    parser.add_argument("--dry-run", action="store_true", help="LLM 요약까지만 하고 Notion 저장은 생략")
    parser.add_argument("--verbose", action="store_true", help="디버그 로그 출력")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    try:
        settings = load_settings(require_notion=not args.dry_run)
        articles, pages = run(settings, limit=args.limit, dry_run=args.dry_run)
    except Exception as exc:
        logger.error("실행 실패: %s", exc)
        return 1

    if not args.dry_run and len(pages) < len(articles):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
