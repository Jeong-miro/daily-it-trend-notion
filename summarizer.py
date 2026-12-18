"""LLM(OpenAI 호환 API)으로 뉴스를 한국어 아티클 JSON으로 요약한다."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from openai import BadRequestError, OpenAI

from collector import KST, NewsItem

logger = logging.getLogger(__name__)

ALLOWED_TAGS = ("AI/LLM", "백엔드", "프론트엔드", "인프라/DevOps", "기타")

# 아티클 JSON 필드 (요구사항 고정 키)
KEY_TITLE = "제목"
KEY_TAGS = "태그 목록"
KEY_ONE_LINE = "한 줄 핵심 요약"
KEY_THREE_LINES = "3줄 상세 요약"
KEY_LINK = "원문 링크"

SYSTEM_PROMPT = (
    "너는 한국어 IT 뉴스 편집자다. 주어진 뉴스 원문을 읽고, 오직 유효한 JSON 객체 하나만 출력한다. "
    "설명, 인사말, 마크다운 코드블록을 붙이지 않는다."
)

USER_PROMPT_TEMPLATE = """다음 뉴스를 한국어 아티클로 정리해 JSON으로만 응답하라.

원문 제목: {title}
출처: {source}
원문 링크: {link}
원문 요약: {summary}

출력 JSON 형식(키 이름은 정확히 아래 그대로 사용):
{{
  "제목": "한국어로 다듬은 아티클 제목 (원문 제목을 자연스럽게 번역/의역)",
  "태그 목록": ["AI/LLM" | "백엔드" | "프론트엔드" | "인프라/DevOps" | "기타" 중 1~2개],
  "한 줄 핵심 요약": "핵심을 담은 한국어 한 문장",
  "3줄 상세 요약": ["첫째 줄", "둘째 줄", "셋째 줄"],
  "원문 링크": "{link}"
}}

규칙:
- "태그 목록"은 위 5개 값 중에서만 고르고 1~2개만 넣는다.
- "3줄 상세 요약"은 반드시 문자열 3개의 배열이며, 각 줄은 완결된 문장으로 쓴다.
- 원문에 없는 사실은 지어내지 않는다.
- "원문 링크"는 위에 준 링크를 그대로 쓴다.
"""


@dataclass(frozen=True)
class Article:
    title: str
    tags: list[str]
    one_line_summary: str
    detail_lines: list[str]
    link: str
    source: str
    published: Any  # datetime (tz-aware)

    def to_json_dict(self) -> dict[str, Any]:
        """요구사항의 아티클 JSON 필드 형태로 변환."""
        return {
            KEY_TITLE: self.title,
            KEY_TAGS: self.tags,
            KEY_ONE_LINE: self.one_line_summary,
            KEY_THREE_LINES: self.detail_lines,
            KEY_LINK: self.link,
        }


def build_client(api_key: str, base_url: str) -> OpenAI:
    return OpenAI(api_key=api_key, base_url=base_url, timeout=60.0, max_retries=2)


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


def parse_article_json(raw: str, item: NewsItem) -> Article:
    """LLM 응답 문자열을 검증/정규화해 Article 로 변환한다."""
    text = _strip_code_fence(raw or "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"JSON 객체를 찾지 못했습니다: {text[:200]!r}")
        data = json.loads(text[start : end + 1])

    if not isinstance(data, dict):
        raise ValueError("응답 JSON이 객체가 아닙니다.")

    title = str(data.get(KEY_TITLE) or "").strip() or item.title
    one_line = str(data.get(KEY_ONE_LINE) or "").strip()
    if not one_line:
        raise ValueError("'한 줄 핵심 요약' 이 비어 있습니다.")

    raw_tags = data.get(KEY_TAGS) or []
    if isinstance(raw_tags, str):
        raw_tags = [raw_tags]
    tags: list[str] = []
    for tag in raw_tags:
        cleaned = str(tag).strip()
        if cleaned in ALLOWED_TAGS and cleaned not in tags:
            tags.append(cleaned)
    if not tags:
        tags = ["기타"]
    tags = tags[:2]

    raw_lines = data.get(KEY_THREE_LINES) or []
    if isinstance(raw_lines, str):
        raw_lines = [line.strip(" -•\t") for line in raw_lines.splitlines() if line.strip()]
    lines = [str(line).strip() for line in raw_lines if str(line).strip()]
    if len(lines) < 3:
        raise ValueError(f"'3줄 상세 요약' 이 3줄 미만입니다: {lines!r}")
    lines = lines[:3]

    # 원문 링크는 모델 출력을 신뢰하지 않고 수집한 링크로 고정한다.
    return Article(
        title=title,
        tags=tags,
        one_line_summary=one_line,
        detail_lines=lines,
        link=item.link,
        source=item.source,
        published=item.published,
    )


def summarize_item(client: OpenAI, model: str, item: NewsItem) -> Article:
    prompt = USER_PROMPT_TEMPLATE.format(
        title=item.title,
        source=item.source,
        link=item.link,
        summary=item.summary or "(원문 요약 없음)",
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]

    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.3,
            response_format={"type": "json_object"},
        )
    except BadRequestError:
        # 일부 OpenAI 호환 엔드포인트는 response_format=json_object 를 지원하지 않는다.
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.3,
        )

    content = (response.choices[0].message.content or "").strip()
    return parse_article_json(content, item)


def summarize_news(
    client: OpenAI,
    model: str,
    items: list[NewsItem],
    *,
    max_attempts: int = 2,
) -> list[Article]:
    articles: list[Article] = []
    for item in items:
        for attempt in range(1, max_attempts + 1):
            try:
                article = summarize_item(client, model, item)
                articles.append(article)
                logger.info("요약 완료: %s", article.title)
                break
            except Exception as exc:
                logger.warning("요약 실패(%d/%d) '%s': %s", attempt, max_attempts, item.title, exc)
                if attempt == max_attempts:
                    logger.error("건너뜀: %s", item.link)
    return articles
