"""RSS 피드에서 최근 24시간 내 IT 뉴스를 수집한다."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import feedparser

logger = logging.getLogger(__name__)

KST = timezone(timedelta(hours=9))

FEEDS: list[tuple[str, str]] = [
    ("GeekNews", "https://news.hada.io/rss/news"),
    ("TechCrunch", "https://techcrunch.com/feed/"),
    ("Hacker News", "https://hnrss.org/frontpage"),
]

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class NewsItem:
    source: str
    title: str
    link: str
    summary: str
    published: datetime  # timezone-aware (UTC 기준)


def _clean_text(value: str, limit: int = 1500) -> str:
    text = _TAG_RE.sub(" ", value or "")
    text = _WS_RE.sub(" ", text).strip()
    return text[:limit]


def _entry_datetime(entry: feedparser.FeedParserDict) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return datetime.fromtimestamp(time.mktime(parsed), tz=timezone.utc)
            except (OverflowError, ValueError):
                continue
    return None


def _fetch_feed(source: str, url: str) -> list[NewsItem]:
    try:
        feed = feedparser.parse(url, request_headers={"User-Agent": "daily-it-trend-notion/0.1"})
    except Exception as exc:  # pragma: no cover - 네트워크 예외 방어
        logger.warning("[%s] 피드 파싱 실패: %s", source, exc)
        return []

    if getattr(feed, "bozo", False) and not feed.entries:
        logger.warning("[%s] 피드 응답 오류: %s", source, feed.get("bozo_exception"))
        return []

    items: list[NewsItem] = []
    for entry in feed.entries:
        published = _entry_datetime(entry)
        link = (entry.get("link") or "").strip()
        title = _clean_text(entry.get("title", ""), limit=300)
        if not link or not title or published is None:
            continue
        items.append(
            NewsItem(
                source=source,
                title=title,
                link=link,
                summary=_clean_text(entry.get("summary", "") or entry.get("description", "")),
                published=published,
            )
        )
    logger.info("[%s] 항목 %d개 수집", source, len(items))
    return items


def _norm_title(title: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]+", "", title.lower())


def collect_news(limit: int = 5, hours: int = 24) -> list[NewsItem]:
    """최근 `hours` 시간 내 뉴스를 소스별로 고르게 섞어 최대 `limit`개 반환.

    24시간 내 항목이 부족하면 최신 항목으로 부족분을 채운다(로그 경고).
    """
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)

    per_feed: list[list[NewsItem]] = []
    for source, url in FEEDS:
        items = _fetch_feed(source, url)
        items.sort(key=lambda item: item.published, reverse=True)
        per_feed.append(items)

    def round_robin(candidates: list[list[NewsItem]], picked: list[NewsItem], seen: set[str]) -> None:
        """한 라운드에 피드마다 최신 항목 1개씩 골라 출처가 한쪽에 쏠리지 않게 한다."""
        indices = [0] * len(candidates)
        while len(picked) < limit:
            progressed = False
            for feed_idx, items in enumerate(candidates):
                if len(picked) >= limit:
                    break
                while indices[feed_idx] < len(items):
                    item = items[indices[feed_idx]]
                    indices[feed_idx] += 1
                    key = _norm_title(item.title)
                    if key in seen or item.published > now + timedelta(hours=1):
                        continue
                    seen.add(key)
                    picked.append(item)
                    progressed = True
                    break
            if not progressed:
                break

    picked: list[NewsItem] = []
    seen: set[str] = set()

    fresh = [[item for item in items if item.published >= cutoff] for items in per_feed]
    round_robin(fresh, picked, seen)

    if len(picked) < limit:
        logger.warning("24시간 내 뉴스가 %d개뿐이라 최신 항목으로 부족분을 채웁니다.", len(picked))
        stale = [[item for item in items if item.published < cutoff] for items in per_feed]
        round_robin(stale, picked, seen)

    picked.sort(key=lambda item: item.published, reverse=True)
    return picked[:limit]
