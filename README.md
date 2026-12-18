# daily-it-trend-notion

매일 최신 IT 트렌드 뉴스를 RSS 피드에서 수집해 LLM으로 한국어 아티클을 요약하고, Notion 데이터베이스에 새 페이지로 저장하는 Python 자동화 프로젝트입니다.

## 동작 흐름

1. **수집** — GeekNews, TechCrunch, Hacker News RSS에서 최근 24시간 내 항목을 소스별로 고르게 섞어 최대 5개 수집 (`collector.py`, `feedparser`)
2. **요약** — OpenAI 호환 API(`openai` SDK)로 각 뉴스를 아티클 JSON으로 변환 (`summarizer.py`)
3. **저장** — `notion-client`로 지정된 데이터베이스에 페이지 생성 + 본문 블록 추가 (`notion_writer.py`)

아티클 JSON 필드:

```json
{
  "제목": "한국어 아티클 제목",
  "태그 목록": ["AI/LLM", "백엔드"],
  "한 줄 핵심 요약": "핵심 한 문장",
  "3줄 상세 요약": ["첫째 줄", "둘째 줄", "셋째 줄"],
  "원문 링크": "https://..."
}
```

태그는 `AI/LLM`, `백엔드`, `프론트엔드`, `인프라/DevOps`, `기타` 중 1~2개만 허용합니다.

## 프로젝트 구조

```
daily-it-trend-notion/
├─ .github/workflows/daily_news.yml   # 매일 08:00 KST + 수동 실행
├─ .env.example                       # 환경변수 예시
├─ .gitignore                         # .env, .venv 제외
├─ pyproject.toml / uv.lock           # uv 의존성 정의
├─ config.py                          # .env 로딩·검증
├─ collector.py                       # RSS 수집
├─ summarizer.py                      # LLM 요약 + JSON 검증
├─ notion_writer.py                   # Notion 페이지 생성
├─ main.py                            # 진입점 (CLI)
└─ README.md
```

## 사전 준비

### 1. Notion 데이터베이스

- 데이터베이스 속성 이름이 아래와 정확히 같아야 합니다.

  | 속성 이름 | 속성 타입 | 비고 |
  |---|---|---|
  | `제목` | Title | 페이지 제목 |
  | `날짜` | Date | 원문 발행일(KST 기준 날짜) |
  | `카테고리` | Multi-select | 옵션: `AI/LLM`, `백엔드`, `프론트엔드`, `인프라/DevOps`, `기타` |

- [Notion Integrations](https://www.notion.so/profile/integrations)에서 Internal Integration을 만들고 Secret(`NOTION_API_KEY`)을 발급합니다.
- 데이터베이스 페이지에서 `···` → **Connections / 연결** 에 해당 Integration을 추가합니다.
- `NOTION_DATABASE_ID`는 데이터베이스 URL의 32자리 ID입니다: `https://www.notion.so/<workspace>/<DATABASE_ID>?v=...`

### 2. LLM API

`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`은 OpenAI 호환 엔드포인트면 무엇이든 됩니다.

| 용도 | `LLM_BASE_URL` | `LLM_MODEL` 예시 |
|---|---|---|
| DeepSeek 공식 API | `https://api.deepseek.com/v1` | `deepseek-chat` |
| 기타 OpenAI 호환 게이트웨이 | 게이트웨이 주소 (예: `https://api.deploy.com/api/v1`) | 게이트웨이가 제공하는 모델 ID |

## 로컬 실행

```bash
# 1) 의존성 설치 (uv 필요: https://docs.astral.sh/uv/)
uv sync

# 2) 환경변수 채우기 (.env 는 .gitignore에 포함되어 커밋되지 않음)
#    .env.example 을 참고해 .env 에 5개 값을 입력
cp .env.example .env   # 이미 .env 파일이 있다면 값만 채우면 됩니다

# 3) LLM 요약까지만 확인 (Notion 저장 생략)
uv run python main.py --dry-run

# 4) 전체 실행 (Notion 페이지 생성)
uv run python main.py

# 그 외 옵션
uv run python main.py --limit 3 --verbose
```

종료 코드: 모든 단계가 성공하면 0, 일부라도 실패(수집 0건, 요약 0건, Notion 저장 실패)하면 1.

## GitHub Actions

`.github/workflows/daily_news.yml`

- **자동 실행**: 매일 UTC 23:00 = **KST 오전 8:00** (`cron: '0 23 * * *'`)
- **수동 실행**: Actions 탭 → `Daily IT Trend News` → **Run workflow** (`workflow_dispatch`)
- 의존성은 `uv sync --frozen`으로 설치하고 `uv run python main.py`로 실행합니다.

### Actions secrets 등록 키 (5개)

GitHub 저장소 → **Settings → Secrets and variables → Actions → New repository secret** 에 아래 5개를 등록하세요.

| Secret 이름 | 설명 | 예시 |
|---|---|---|
| `LLM_API_KEY` | LLM API 키 | `sk-...` |
| `LLM_BASE_URL` | OpenAI 호환 엔드포인트 주소 | `https://api.deepseek.com/v1` |
| `LLM_MODEL` | 사용할 모델 ID | `deepseek-chat` |
| `NOTION_API_KEY` | Notion Integration Secret | `ntn_...` |
| `NOTION_DATABASE_ID` | 대상 Notion 데이터베이스 ID | 32자리 ID |

## GitHub 원격 저장소

```bash
git remote set-url origin https://github.com/<USERNAME>/<REPO>.git   # placeholder를 실제 주소로 교체
git push -u origin main
```
