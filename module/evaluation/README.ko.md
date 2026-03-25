[![English](https://img.shields.io/badge/Language-English-red)](README.md) [![한국어](https://img.shields.io/badge/Language-한국어-blue)](README.ko.md)

# NL2NoSQL 평가 프레임워크

NL2NoSQL 모듈의 성능을 평가하는 프레임워크입니다.

## 🚀 실행 방법

### 1. 환경 설정

상위 디렉토리에 `.env` 파일을 생성하고 다음을 설정하세요:

```bash
# Azure OpenAI Configuration (Entra ID 인증 - DefaultAzureCredential)
AZURE_OPENAI_ENDPOINT=https://your-endpoint.openai.azure.com/
AZURE_OPENAI_DEPLOYMENT=gpt-4o
AZURE_OPENAI_REFLECTION_DEPLOYMENT=gpt-4o-mini
AZURE_OPENAI_API_VERSION=2024-12-01-preview
REFLECTION_QUALITY_THRESHOLD=0.85

# MongoDB Configuration
MONGODB_URI=mongodb+srv://username:password@cluster.cosmos.azure.com/
MONGO_DB=company
PRODUCTS_COLL=products
SCHEMA_REG_COLL=schema_registry
```

### 2. 평가 실행

```bash
cd module/evaluation
python evaluator.py
```

### 3. LLM 평가 제어

`evaluator.py` 파일 상단에서 LLM 기반 유사도 평가를 제어할 수 있습니다:

```python
class NL2NoSQLEvaluator:
    ENABLE_LLM_SIMILARITY_EVALUATION = True   # 기본값: 활성화
    # ENABLE_LLM_SIMILARITY_EVALUATION = False  # 빠른 테스트 시 False로 변경
```

## 📝 CSV 파일 작성법

`evaluation_questions.csv` 파일을 다음 형식으로 작성하세요:

### 필수 컬럼

```csv
id,question,goods_id,expected_type,expected_answer,category,expected_query_filter
Q001,블랙 컬러 냉장고를 보여줘,['RR1088-021'],tool_call,"조건에 맞는 제품 1개를 찾았습니다: 비스포크 냉장고 RR1088 (블랙)",product_search,"{""product_category"": ""냉장고"", ""color"": ""블랙""}"
Q002,평점이 4.5점 이상인 냉장고는 몇 개나 있어?,[],tool_call,총 4개입니다.,statistics,"{""product_category"": ""냉장고"", ""estm_score"": {""$gte"": 4.5}}"
```

### 컬럼 설명

#### 필수 컬럼:
- **`id`**: 질문 고유 ID (Q001, Q002, ...)
- **`question`**: 평가할 질문
- **`goods_id`**: 예상되는 상품 ID 목록 (리스트 형태, 없으면 `[]`)
- **`expected_type`**: 예상 응답 타입 (`tool_call` 또는 `direct_answer`)
- **`expected_answer`**: 예상 답변 내용 (LLM 평가에 사용)
- **`category`**: 질문 카테고리 (`product_search` 또는 `statistics`)
- **`expected_query_filter`**: 예상 MongoDB 필터 조건 (JSON 문자열)

#### 카테고리별 예시:

**상품 검색 (product_search):**
```csv
Q001,100만원 이하 TV를 찾아줘,['QN6734-051'],tool_call,"조건에 맞는 제품 1개를 찾았습니다",product_search,"{""product_category"": ""TV"", ""sale_prc"": {""$lte"": 1000000}}"
```

**통계 분석 (statistics):**
```csv
Q002,냉장고 제품의 평균 가격은 얼마야?,[],tool_call,"평균 가격은 1,093,556원입니다.",statistics,"{""product_category"": ""냉장고""}"
```

## 📊 평가 결과 해석

### 개별 질문 결과 항목

각 질문에 대해 다음과 같은 정보가 출력됩니다:

#### 기본 정보
- **질문 ID**: Q001, Q002 등 고유 식별자
- **카테고리**: `product_search` (상품 검색) 또는 `statistics` (통계 분석)
- **상태**: ✅ (성공) 또는 ❌ (실패)
  - **기본 성공 기준**: 예상 타입과 실제 타입이 일치하는 경우
  - **상품 검색 성공 기준**: `product_search` 카테고리에서는 goods_id 정확도가 80% 이상인 경우
  - **실패 경우**: 오류 발생, 타입 불일치, 또는 상품 검색 정확도 80% 미만
- **예상/실제 타입**: `tool_call` 또는 `direct_answer`

#### 성능 지표
- **응답 시간**: 전체 처리에 걸린 총 시간 (초)
- **세부 시간**: 단계별 처리 시간
  - `스키마`: 스키마 로드 시간
  - `초기LLM`: 질문 분석 및 도구 선택 시간  
  - `도구`: MongoDB 쿼리 실행 시간
  - `최종LLM`: 결과 생성 및 답변 작성 시간
- **도구 호출**: MongoDB 쿼리 실행 횟수

#### 품질 평가
- **답변 유사도**: LLM이 평가한 예상 답변과 실제 답변 간의 의미적 유사도 (0.0~1.0)
- **쿼리 필터 유사도**: 예상 MongoDB 필터와 실제 생성된 필터의 구조적 유사도 (0.0~1.0)
- **goods_id 정확도**: 검색된 상품 ID의 정확도 (`product_search` 카테고리만 해당)

#### 디버깅 정보
- **예상 쿼리 필터**: CSV에서 정의한 MongoDB 필터 조건
- **실제 쿼리 필터**: NL2NoSQL이 생성한 실제 MongoDB 필터 조건  
- **예상/실제 goods_id**: 상품 검색 시 예상되는 상품 ID vs 실제 검색된 상품 ID

### 전체 요약 통계

#### 전체 통계
- **총 질문 수**: 평가한 전체 질문 개수
- **성공/실패**: 성공한 질문 수와 실패한 질문 수
- **성공률**: 성공한 질문의 비율 (%)
- **평균 응답 시간**: 모든 질문의 평균 처리 시간 (초)
- **평균 답변 유사도**: LLM 평가 기반 평균 의미적 유사도

#### MongoDB 쿼리 유사도 분석
- **비교된 쿼리 수**: 실제 쿼리 비교가 수행된 질문 수
- **필터 유사도**: MongoDB 필터 조건의 평균 구조적 일치도

#### goods_id 정확도 분석
- **평가된 질문 수**: `product_search` 카테고리 중 goods_id 평가 대상 질문 수
- **평균 정확도**: 상품 ID 매칭의 평균 정확도

#### 타입별/카테고리별 통계
- **타입별 성공률**: `tool_call`, `direct_answer` 각각의 성공률
- **카테고리별 통계**: 
  - `product_search`: 답변유사도, 쿼리유사도
  - `statistics`: 성공률, 답변유사도

#### 세부 시간 분석
- **스키마 로드**: 평균 스키마 로딩 시간
- **초기 LLM 처리**: 평균 질문 분석 및 도구 선택 시간
- **도구 실행(DB)**: 평균 MongoDB 쿼리 실행 시간
- **최종 LLM 처리**: 평균 결과 생성 및 답변 작성 시간  
- **응답 시간**: 위 구간을 합산한 시간

### 품질 지표 해석 가이드

#### 답변 유사도 (LLM 평가)
- **0.9~1.0**: 매우 우수한 답변 품질
- **0.7~0.9**: 양호한 답변 품질  
- **0.5~0.7**: 보통 수준의 답변 품질
- **0.5 미만**: 개선이 필요한 답변 품질

#### 쿼리 필터 유사도
- **1.0**: 완벽한 필터 조건 일치
- **0.7~1.0**: 대부분의 조건이 올바름
- **0.3~0.7**: 일부 조건이 올바름
- **0.3 미만**: 필터 조건 생성에 문제

#### goods_id 정확도
- **1.0**: 모든 상품 ID가 정확히 일치
- **0.8~1.0**: 대부분의 상품이 올바르게 검색됨  
- **0.5~0.8**: 일부 상품이 올바르게 검색됨
- **0.5 미만**: 상품 검색 결과에 문제

### 결과 파일

평가 완료 후 `evaluation_output/` 디렉토리에 다음 파일들이 생성됩니다:
- `evaluation_output/evaluation_results_YYYYMMDD_HHMMSS.csv`: 상세 결과 (모든 질문의 세부 정보)
- `evaluation_output/evaluation_metrics_YYYYMMDD_HHMMSS.json`: 메트릭 요약 (통계 및 집계 결과)