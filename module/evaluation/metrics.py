"""
평가 메트릭 및 계산기
===================
평가 결과 데이터 모델과 메트릭 계산 로직을 담당합니다.

주요 기능:
- 평가 결과 데이터 클래스 정의
- 평가 메트릭 데이터 클래스 정의
- 메트릭 계산 로직
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Any
from dataset_manager import CategoryEnum


@dataclass
class EvaluationResult:
    """개별 질문의 평가 결과"""

    question_id: str
    question: str
    expected_type: str
    actual_type: str
    response_time: float
    success: bool
    error_message: Optional[str] = None
    final_answer: Optional[str] = None
    tool_calls_count: int = 0
    category: Optional[CategoryEnum] = None  # 🆕 CategoryEnum 타입으로 제한
    difficulty: Optional[str] = None
    # 🆕 LLM 기반 의미적 평가 필드 (단일 similarity로 통합)
    expected_answer: Optional[str] = None
    answer_similarity: float = (
        0.0  # LLM이 평가한 전체 답변 유사도 (semantic_accuracy, content_completeness, information_precision의 가중평균)
    )
    # 🆕 세분화된 시간 측정 필드
    schema_load_time: float = 0.0  # 스키마 로드 시간
    llm_initial_time: float = 0.0  # 초기 LLM 응답 시간 (tool call 결정)
    tool_execution_time: float = 0.0  # 도구 실행 시간 (DB 쿼리 포함)
    llm_final_time: float = 0.0  # 최종 LLM 응답 생성 시간
    total_llm_time: float = 0.0  # 총 LLM 처리 시간
    total_db_time: float = 0.0  # 총 DB 처리 시간
    # 🆕 MongoDB 쿼리 비교 관련 필드 (필터 조건 중심)
    expected_mongo_query: Optional[Dict[str, Any]] = None
    actual_mongo_query: Optional[Dict[str, Any]] = None
    query_filter_similarity: float = 0.0  # 필터 조건 유사도
    # 🆕 goods_id 기반 평가 필드
    expected_goods_ids: Optional[List[str]] = None  # 예상 goods_id 목록
    actual_goods_ids: Optional[List[str]] = None  # 실제 응답에서 추출된 goods_id 목록
    goods_id_accuracy: float = 0.0  # goods_id 정확도 (0.0 ~ 1.0)


@dataclass
class EvaluationMetrics:
    """전체 평가 메트릭"""

    total_questions: int
    successful_answers: int
    failed_answers: int
    success_rate: float  # 전체 성공률 (%)
    avg_response_time: float
    type_success_rates: Dict[str, float]  # 타입별 성공률
    category_success_rates: Dict[str, float]  # 카테고리별 성공률
    # 🆕 LLM 기반 의미적 평가 메트릭 (단일 similarity로 통합)
    avg_answer_similarity: float = 0.0  # 평균 답변 유사도 (기존 4개 지표의 가중평균)
    similarity_by_category: Optional[Dict[str, float]] = None
    # 🆕 세분화된 시간 통계
    avg_schema_load_time: float = 0.0
    avg_llm_initial_time: float = 0.0
    avg_tool_execution_time: float = 0.0
    avg_llm_final_time: float = 0.0
    avg_total_llm_time: float = 0.0
    avg_total_db_time: float = 0.0
    # 🆕 MongoDB 쿼리 유사도 메트릭 추가 (필터 조건만)
    avg_query_filter_similarity: float = 0.0
    query_similarity_by_category: Optional[Dict[str, float]] = None
    # 🆕 goods_id 기반 평가 메트릭
    avg_goods_id_accuracy: float = 0.0  # 평균 goods_id 정확도
    goods_id_evaluated_questions: int = (
        0  # goods_id 평가 대상 질문 수 (PRODUCT_SEARCH 카테고리)
    )
    goods_id_accuracy_by_category: Optional[Dict[str, float]] = None

    def __post_init__(self):
        """기본값 초기화"""
        if self.similarity_by_category is None:
            self.similarity_by_category = {}
        if self.query_similarity_by_category is None:
            self.query_similarity_by_category = {}
        if self.goods_id_accuracy_by_category is None:
            self.goods_id_accuracy_by_category = {}


class MetricsCalculator:
    """평가 메트릭 계산기"""

    @staticmethod
    def calculate_metrics(results: List[EvaluationResult]) -> EvaluationMetrics:
        """평가 결과로부터 메트릭 계산"""
        if not results:
            return EvaluationMetrics(
                total_questions=0,
                successful_answers=0,
                failed_answers=0,
                success_rate=0.0,
                avg_response_time=0.0,
                type_success_rates={},
                category_success_rates={},
            )

        total = len(results)
        successful = sum(1 for r in results if r.success)
        failed = total - successful

        # 기본 메트릭
        success_rate = successful / total * 100  # 성공률 (%)
        avg_response_time = sum(r.response_time for r in results) / total

        # 🆕 LLM 기반 의미적 평가 메트릭 (단일 similarity로 통합)
        similarity_results = [r for r in results if r.answer_similarity > 0]

        avg_answer_similarity = (
            sum(r.answer_similarity for r in similarity_results)
            / len(similarity_results)
            if similarity_results
            else 0.0
        )

        # 🆕 세분화된 시간 메트릭 계산
        avg_schema_load_time = sum(r.schema_load_time for r in results) / total
        avg_llm_initial_time = sum(r.llm_initial_time for r in results) / total
        avg_tool_execution_time = sum(r.tool_execution_time for r in results) / total
        avg_llm_final_time = sum(r.llm_final_time for r in results) / total
        avg_total_llm_time = sum(r.total_llm_time for r in results) / total
        avg_total_db_time = sum(r.total_db_time for r in results) / total

        # 🆕 MongoDB 쿼리 유사도 메트릭 계산 (필터 조건만)
        query_results = [
            r for r in results if r.expected_mongo_query and r.actual_mongo_query
        ]

        avg_query_filter_similarity = (
            sum(r.query_filter_similarity for r in query_results) / len(query_results)
            if query_results
            else 0.0
        )

        # 🆕 goods_id 정확도 메트릭 계산 (PRODUCT_SEARCH 카테고리만 대상)
        product_search_results = [
            r for r in results if r.category == CategoryEnum.PRODUCT_SEARCH
        ]

        # PRODUCT_SEARCH 카테고리에서 goods_id 평가가 수행된 결과들
        goods_id_evaluated_results = [
            r for r in product_search_results if r.expected_goods_ids is not None
        ]

        avg_goods_id_accuracy = (
            sum(r.goods_id_accuracy for r in goods_id_evaluated_results)
            / len(goods_id_evaluated_results)
            if goods_id_evaluated_results
            else 0.0
        )

        # 타입별 성공률 (expected_type과 actual_type이 일치하는 비율)
        type_success_rates = {}
        for result_type in set(r.expected_type for r in results):
            type_results = [r for r in results if r.expected_type == result_type]
            type_successful = sum(
                1 for r in type_results if r.actual_type == r.expected_type
            )
            type_success_rates[result_type] = type_successful / len(type_results) * 100

        # 카테고리별 성공률 및 유사도
        category_success_rates = {}
        similarity_by_category = {}
        for category in set(r.category for r in results if r.category):
            cat_results = [r for r in results if r.category == category]
            cat_successful = sum(1 for r in cat_results if r.success)
            category_success_rates[category.value] = (
                cat_successful / len(cat_results) * 100
            )

            # 카테고리별 답변 유사도
            cat_similarity_results = [r for r in cat_results if r.answer_similarity > 0]
            similarity_by_category[category.value] = (
                sum(r.answer_similarity for r in cat_similarity_results)
                / len(cat_similarity_results)
                if cat_similarity_results
                else 0.0
            )

        # 🆕 카테고리별 쿼리 유사도 (필터 조건만)
        query_similarity_by_category = {}
        for category in set(r.category for r in results if r.category):
            cat_query_results = [
                r
                for r in results
                if r.category == category
                and r.expected_mongo_query
                and r.actual_mongo_query
            ]
            if cat_query_results:
                query_similarity_by_category[category.value] = sum(
                    r.query_filter_similarity for r in cat_query_results
                ) / len(cat_query_results)

        # 🆕 카테고리별 goods_id 정확도
        goods_id_accuracy_by_category = {}
        for category in set(r.category for r in results if r.category):
            cat_goods_id_results = [
                r for r in results if r.category == category and r.goods_id_accuracy > 0
            ]
            if cat_goods_id_results:
                goods_id_accuracy_by_category[category.value] = sum(
                    r.goods_id_accuracy for r in cat_goods_id_results
                ) / len(cat_goods_id_results)

        return EvaluationMetrics(
            total_questions=total,
            successful_answers=successful,
            failed_answers=failed,
            success_rate=success_rate,
            avg_response_time=avg_response_time,
            type_success_rates=type_success_rates,
            category_success_rates=category_success_rates,
            avg_answer_similarity=avg_answer_similarity,
            similarity_by_category=similarity_by_category,
            # 🆕 세분화된 시간 메트릭 추가
            avg_schema_load_time=avg_schema_load_time,
            avg_llm_initial_time=avg_llm_initial_time,
            avg_tool_execution_time=avg_tool_execution_time,
            avg_llm_final_time=avg_llm_final_time,
            avg_total_llm_time=avg_total_llm_time,
            avg_total_db_time=avg_total_db_time,
            # 🆕 MongoDB 쿼리 유사도 메트릭 추가 (필터 조건만)
            avg_query_filter_similarity=avg_query_filter_similarity,
            query_similarity_by_category=query_similarity_by_category,
            # 🆕 goods_id 기반 평가 메트릭 추가
            avg_goods_id_accuracy=avg_goods_id_accuracy,
            goods_id_evaluated_questions=len(goods_id_evaluated_results),
            goods_id_accuracy_by_category=goods_id_accuracy_by_category,
        )
