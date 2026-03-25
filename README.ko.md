[![English](https://img.shields.io/badge/Language-English-red)](README.md) [![한국어](https://img.shields.io/badge/Language-한국어-blue)](README.ko.md)

# NL2NoSQL — 자연어 → MongoDB 쿼리 변환

Azure OpenAI Tool Calling을 활용하여 자연어 질문을 MongoDB 쿼리로 변환하는 프로젝트입니다.  
Samsung 제품 카탈로그(Cosmos DB for MongoDB) 를 대상으로 동작하며, **Reflection 기반 자동 품질 검증** 시스템을 포함합니다.

<p align="center">
  <img src="docs/architecture.svg" alt="System Architecture" width="800"/>
</p>

---

## 왜 NoSQL인가?

16개 제품군(스마트폰, 냉장고, TV, 청소기 등)은 각각 고유한 스펙 구조를 가집니다.
RDB에서는 모든 스펙을 하나의 테이블에 넣으면 NULL이 대량 발생하고, 제품군별 테이블 분리 시 JOIN이 복잡해집니다.

| 항목 | NL2SQL (RDB) | NL2NoSQL (MongoDB) |
|------|-------------|-------------------|
| **스키마 구조** | 고정된 테이블 스키마 | 유연한 문서 스키마 |
| **제품 스펙 저장** | 테이블 JOIN 필요 | 단일 문서에 중첩 저장 |
| **스펙 필드 다양성** | ALTER TABLE 필요 | 필드 자유 추가 |
| **쿼리 복잡도** | 다중 JOIN | 단일 컬렉션 조회 |
| **LLM 토큰 효율** | 다중 테이블 스키마 전달 | 한 문서 구조만 전달 |
| **품질 검증** | 없음 또는 단순 | 4가지 관점 자동 평가 |
| **오류 복구** | 에러 반환 | Self-Refine + 대안 제시 |
| **스키마 변경 대응** | 코드 수정 필요 | TTL 캐시 자동 반영 |

```json
// NoSQL: 제품군별 중첩 스펙 구조
{
  "product_category": ["생활가전", "냉장고", "비스포크"],
  "spec": {
    "기본 사양": {"에너지 소비효율 등급": "1등급", "도어 개수": "4"},
    "스마트 기능": {"WiFi": "지원", "SmartThings": "지원"}
  }
}
```

---

## 프로젝트 구조

```
nl2nosql/
├── NL2NoSQL.ipynb          # 노트북 데모 (동기식, 단일 파일)
├── module/                 # 프로덕션 모듈 (비동기, 클래스 기반)
│   ├── nl2nosql_module/    # 핵심 패키지
│   ├── evaluation/         # 평가 시스템
│   └── test_nl2nosql.py    # 통합 테스트
├── scripts/                # DB 셋업 & 스키마 관리
│   ├── setup_mongodb.py    # 전체 DB 초기 셋업
│   └── update_mongodb_schema.py  # 스키마 업데이트
└── docs/                   # 프로젝트 문서 & 다이어그램
```

| 구성 요소 | 설명 | 상세 문서 |
|-----------|------|-----------|
| **NL2NoSQL.ipynb** | 동기식 노트북 데모. 개념 검증 및 인터랙티브 테스트용 | [노트북 가이드](#notebook) |
| **module/** | 비동기 프로덕션 모듈. Reflection 시스템 포함 | [모듈 README](module/README.ko.md) |
| **scripts/** | MongoDB/Cosmos DB 셋업 및 스키마 관리 스크립트 | [스크립트 가이드](#scripts) |

---

## 기술 스택

| 영역 | 기술 |
|------|------|
| **LLM** | Azure OpenAI — gpt-5.3-chat (메인), gpt-5-mini (Reflection) |
| **인증** | Microsoft Entra ID (DefaultAzureCredential) |
| **데이터베이스** | Azure Cosmos DB for MongoDB |
| **비동기 드라이버** | motor (모듈) / pymongo (노트북) |
| **패키지 관리** | uv |
| **언어** | Python 3.10+ |

---

## 빠른 시작

### 1. 환경 설정

```bash
# 저장소 클론
git clone <repo-url> && cd nl2nosql

# .env 파일 생성 (루트 또는 module/)
cp module/.env.example module/.env
# 필수 값 입력: AZURE_OPENAI_ENDPOINT, MONGODB_URI 등
```

### 2. 노트북 실행

```bash
# 노트북 의존성 설치
uv sync

# Jupyter에서 NL2NoSQL.ipynb 열기
```

### 3. 모듈 실행

```bash
cd module
uv sync

# 테스트 실행 (7개 시나리오)
python test_nl2nosql.py
```

### 4. DB 초기 셋업 (선택)

```bash
# 샘플 데이터 + 스키마 생성
python scripts/setup_mongodb.py

# 스키마만 업데이트
python scripts/update_mongodb_schema.py
```

---

## 처리 파이프라인

<p align="center">
  <img src="docs/pipeline.svg" alt="Processing Pipeline" width="640"/>
</p>

| 단계 | 역할 | 모델 |
|------|------|------|
| **Stage 1** | 스키마 로딩 · 시스템 프롬프트 생성 (TTL 캐시 300s) | — |
| **Stage 2** | 의도 분석 · Tool Calling · MongoDB 쿼리 생성 | gpt-5.3-chat |
| **Stage 3** | 별칭 해석 · 프로젝션 화이트리스트 · 쿼리 실행 | — |
| **Stage 4** | Multi-Perspective 품질 평가 (4가지 관점) | gpt-5-mini |
| **Stage 5** | 품질 미달 시 Refine / Alternative / Fallback | gpt-5-mini |

---

<a id="notebook"></a>
## NL2NoSQL.ipynb — 노트북 데모

**목적**: 개념 검증(PoC) 및 인터랙티브 실험용 단일 노트북

| 섹션 | 내용 |
|------|------|
| §1 환경 설정 | `.env` 로드, 환경변수 검증 |
| §2 클라이언트 초기화 | AzureOpenAI + MongoClient (Entra ID 인증) |
| §3 스키마 로드 | `schema_registry`에서 메타데이터 캐시 |
| §4 유틸리티 | 별칭 해석, 프로젝션 화이트리스트, 정렬 변환 |
| §5 도구 정의 | `search_products`, `get_product_stats` + JSON 스키마 |
| §6 메인 처리 | `build_system_prompt()`, `process_question()` |
| §7 테스트 | 일반 질문 + 제품 검색 질문 |

**특징**: 동기식, `pymongo`, Reflection 없음. 모듈과 동일한 스키마/DB를 공유합니다.

---

<a id="scripts"></a>
## Scripts

| 스크립트 | 용도 | 사용법 |
|---------|------|--------|
| `setup_mongodb.py` | DB 전체 셋업 (제품 데이터 + 스키마 + 인덱스) | `python scripts/setup_mongodb.py [--reset] [--skip-data]` |
| `update_mongodb_schema.py` | 스키마만 업데이트 (`schema.py` 기준) | `python scripts/update_mongodb_schema.py` |

---

## 환경 변수

`.env` 파일에 Azure OpenAI, MongoDB 접속 정보를 설정합니다.
전체 변수 목록은 [module/README.ko.md](module/README.ko.md#환경-변수) 참고.

> API Key는 사용하지 않습니다. `DefaultAzureCredential` (Entra ID) 으로 인증합니다.

---

## 라이선스

MIT
