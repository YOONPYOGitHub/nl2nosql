[![English](https://img.shields.io/badge/Language-English-red)](README.md) [![한국어](https://img.shields.io/badge/Language-한국어-blue)](README.ko.md)

# NL2NoSQL Module

**자연어를 MongoDB 쿼리로 변환하는 비동기 클래스 기반 모듈**  
Azure OpenAI Tool Calling + Multi-Perspective Reflection 시스템

---

## 주요 특징

- **비동기 처리** — `asyncio` + `motor` 기반 고성능 비동기 파이프라인
- **Entra ID 인증** — `DefaultAzureCredential`로 Azure OpenAI 접근 (API Key 없음)
- **5단계 파이프라인** — 스키마 로딩 → LLM → 도구 실행 → Reflection → 재실행
- **Multi-Perspective Reflection** — 4가지 관점에서 자동 품질 평가 및 Self-Refine
- **Graceful Degradation** — 불가능한 요청에 대안 제품 자동 제시
- **보안** — 프로젝션 화이트리스트, 필드 별칭 해석, limit 클램프

---

## 아키텍처

<p align="center">
  <img src="../docs/architecture.svg" alt="Architecture" width="780"/>
</p>

### 모듈 구성

```
module/
├── nl2nosql_module/        # 핵심 패키지
│   ├── config.py           # 환경 설정 (AppConfig, ConfigManager)
│   ├── processor.py        # 메인 처리 엔진 (NL2NoSQLProcessor)
│   ├── reflector.py        # Reflection 시스템 (NL2NoSQLReflector)
│   ├── schema.py           # 스키마 메타데이터 관리 (SchemaManager)
│   ├── tools.py            # 도구 레지스트리 (ToolRegistry)
│   ├── utils.py            # 쿼리 유틸리티 (QueryUtils)
│   └── exceptions.py       # 커스텀 예외
├── evaluation/             # 평가 시스템 (answer similarity, query similarity 등)
└── test_nl2nosql.py        # 통합 테스트 (7개 시나리오)
```

### 클래스 역할

| 클래스 | 파일 | 역할 |
|--------|------|------|
| `ConfigManager` | config.py | `.env` 로드, `AppConfig` 생성, 환경변수 검증 |
| `SchemaManager` | schema.py | 필드 별칭, 샘플 문서, TTL 캐시 (300s), 스키마 CRUD |
| `ToolRegistry` | tools.py | `search_products`, `get_product_stats` 도구 등록/실행 |
| `NL2NoSQLProcessor` | processor.py | 5단계 파이프라인 오케스트레이션, 최종 답변 생성 |
| `NL2NoSQLReflector` | reflector.py | Multi-Perspective 평가, Self-Refine, 대안 제시 |
| `QueryUtils` | utils.py | 별칭 해석, 프로젝션 화이트리스트, 정렬 변환, 집계 파이프라인 |

---

## 처리 파이프라인

<p align="center">
  <img src="../docs/pipeline.svg" alt="Pipeline" width="620"/>
</p>

### Stage 1 — 스키마 로딩

`SchemaManager`가 `schema_registry` 컬렉션에서 메타데이터를 로드합니다.

- **필드 별칭**: "배터리" → `spec.기본 사양.배터리 용량` (316개 매핑)
- **샘플 문서**: 제품군별 3개씩 실제 문서 (TTL 캐시 300초)
- **시스템 프롬프트**: 스키마 + 샘플 문서를 기반으로 동적 생성

### Stage 2 — LLM 처리 (gpt-5.3-chat)

사용자 질문을 분석하고 Tool Calling으로 MongoDB 쿼리를 생성합니다.

- `tool_choice="required"` — 항상 도구 호출 (제품 챗봇 특화)
- 시스템 프롬프트에 제품군별 실제 데이터 구조 포함
- Samsung 제품만 추천하도록 브랜드 정책 명시

### Stage 3 — 도구 실행

생성된 쿼리를 안전하게 실행합니다.

- **별칭 해석**: LLM이 생성한 필드명을 실제 MongoDB 경로로 변환
- **프로젝션 화이트리스트**: 허용된 필드만 반환 (`allowed_projection`)
- **정렬 변환**: `[["field", "desc"]]` → PyMongo 정렬 튜플
- **limit 클램프**: 최대 100개로 제한

### Stage 4 — Reflection (gpt-5-mini)

4가지 관점에서 도구 호출 품질을 평가합니다.

| 관점 | 평가 내용 |
|------|----------|
| **Intent Alignment** | 사용자 의도와 쿼리가 일치하는가? |
| **Parameter Correctness** | 필드명, 값, 연산자가 정확한가? |
| **Logic Consistency** | 논리적 모순이 없는가? 불가능한 조합은 아닌가? |
| **Result Validity** | 반환된 결과가 실제로 의도에 부합하는가? |

**평균 점수 ≥ 0.85** → Pass → 최종 답변 생성  
**평균 점수 < 0.85** → Self-Refine 트리거

> 평가 시 제품군별 실제 데이터 구조(sample_docs)와 반환된 아이템 샘플을 함께 제공하여  
> "냉장고에 배터리" 같은 의미적 오류도 감지합니다.

### Stage 5 — 재실행 (선택적)

Self-Refine 결과에 따라 3가지 전략 중 하나를 실행합니다:

| 전략 | 조건 | 동작 |
|------|------|------|
| **Refine** | 쿼리에 사소한 오류 | 수정된 쿼리로 재실행 |
| **Alternative** | 불가능한 요청 | 대안 제품 검색 + 설명 메시지 |
| **Fallback** | 개선 불가 | 원래 결과 유지 |

---

## 설치

```bash
cd module

# uv (권장)
uv sync

# pip
pip install -e .

# 개발 의존성 포함
pip install -e ".[dev]"
```

---

## 사용법

### 기본 사용

```python
import asyncio
from dotenv import load_dotenv
from nl2nosql_module import ConfigManager, NL2NoSQLProcessor

load_dotenv()

async def main():
    config = ConfigManager().load_config()
    
    async with NL2NoSQLProcessor(config) as processor:
        result = await processor.process_question(
            "평점이 높은 냉장고 추천해줘",
            verbose=True
        )
        print(result["final_answer"])

asyncio.run(main())
```

### Reflection 확인

```python
result = await processor.process_question("배터리 수명이 긴 냉장고", verbose=True)

for stage in result.get("stages", []):
    if stage.get("stage") == "reflection" and stage.get("reflection_triggered"):
        print(f"Quality Score: {stage['quality_score']:.3f}")
        print(f"Action: {stage['action']}")
        print(f"Message: {stage.get('user_message', '')}")
```

### 테스트 실행

```bash
# 7개 시나리오 통합 테스트
python test_nl2nosql.py
```

테스트 시나리오:

| # | 질문 | 기대 동작 |
|---|------|-----------|
| 1 | 평점 높은 세탁기 보여줘 | 정상 검색 |
| 2 | 화이트 색상 냉장고 | 정상 검색 |
| 3 | 에어컨 중 소비효율 1등급 + 평점 4.0 이상 | 복합 필터 |
| 4 | 가성비 좋고 평점도 괜찮은 냉장고 | 모호한 질문 → 해석 |
| 5 | 저렴한 TV인데 프리미엄 기능 있는거 | 상충 조건 → 해석 |
| 6 | 배터리 수명이 길고 무선 충전 되는 냉장고 | 불가능 → Reflection → 대안 |
| 7 | 청소기인데 냉장 기능 있는거 | 불가능 → Reflection → 대안 |

---

## 환경 변수

```env
# Azure OpenAI (Entra ID 인증 — API Key 불필요)
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_API_VERSION=2024-12-01-preview
AZURE_OPENAI_DEPLOYMENT=gpt-5.3-chat
AZURE_OPENAI_REFLECTION_DEPLOYMENT=gpt-5-mini

# Reflection
REFLECTION_QUALITY_THRESHOLD=0.85

# MongoDB / Cosmos DB for MongoDB
MONGODB_URI=mongodb+srv://...
MONGO_DB=company
PRODUCTS_COLL=products
SCHEMA_REG_COLL=schema_registry

# Optional
DEBUG=false
MAX_RETRIES=3
TIMEOUT=30
SAMPLE_VALUES_TTL=300
```

---

## 의존성

**Core:**
- `openai` ≥ 1.0.0
- `motor` ≥ 3.0.0
- `pymongo` ≥ 4.0.0
- `python-dotenv` ≥ 1.0.0
- `azure-identity` (Entra ID 인증)

**Optional:**
- `[dev]` — pytest, black, flake8, mypy
- `[test]` — pytest-asyncio, pytest-mock, pytest-cov
- `[eval]` — pandas (평가 시스템)

---

## 스키마 메타데이터

`schema_registry` 컬렉션에 저장되는 메타데이터 구조:

| 필드 | 용도 |
|------|------|
| `field_aliases` | 자연어 → MongoDB 필드 경로 매핑 (316개) |
| `allowed_projection` | 응답에 노출 가능한 필드 화이트리스트 |
| `intent_hints` | 도구 호출 트리거 키워드 |
| `top_level_fields` | 최상위 필드 목록 |
| `recommended_indexes` | 권장 인덱스 정의 |

> `sample_values`는 DB에 저장하지 않고, `SchemaManager`가 제품군별로 동적 생성 후 TTL 캐시합니다.

---

## 평가 시스템

`evaluation/` 디렉토리에 별도의 평가 프레임워크가 있습니다:

| 파일 | 역할 |
|------|------|
| `evaluator.py` | 평가 실행 오케스트레이터 |
| `answer_similarity.py` | LLM 기반 답변 유사도 평가 |
| `query_similarity.py` | 생성된 쿼리 유사도 평가 |
| `goods_id_evaluator.py` | 검색된 제품 ID 정확도 평가 |
| `metrics.py` | 평가 메트릭 계산 |
| `reporter.py` | 평가 결과 리포트 생성 |
| `evaluation_questions.csv` | 평가용 질문 데이터셋 |
