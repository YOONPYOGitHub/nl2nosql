"""
콘솔 리포터
===========
평가 결과를 콘솔에 출력하고 파일로 저장하는 기능을 담당합니다.

주요 기능:
- 개별 질문 결과 출력
- 전체 요약 결과 출력
- 상세 결과 CSV 저장
"""

import json
import logging
import pandas as pd
from datetime import datetime
from pathlib import Path
from dataclasses import asdict
from typing import List, Optional
from dataset_manager import EvaluationQuestion
from metrics import EvaluationResult, EvaluationMetrics

# 로거 설정
logger = logging.getLogger(__name__)


class ConsoleReporter:
    """콘솔 기반 결과 출력 클래스"""

    @staticmethod
    def print_header():
        """평가 헤더 출력"""
        logger.info("=" * 80)
        logger.info("🚀 NL2NoSQL 평가 프레임워크")
        logger.info("=" * 80)
        logger.info(
            f"⏰ 평가 시작 시간: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )
        logger.info("")

    @staticmethod
    def print_question_result(question: EvaluationQuestion, result: EvaluationResult):
        """개별 질문 결과 출력"""
        status = "✅" if result.success else "❌"
        category_display = question.category.value if question.category else "general"
        logger.info(
            f"{status} [{result.question_id}] {category_display} ({question.difficulty or 'medium'})"
        )
        logger.info(f"   질문: {question.question}")
        logger.info(
            f"   예상 타입: {question.expected_type} | 실제 타입: {result.actual_type}"
        )
        logger.info(f"   응답 시간: {result.response_time:.2f}초")

        # 🆕 세부 시간 정보 출력 (0이 아닌 경우만)
        time_details = []
        if result.schema_load_time > 0:
            time_details.append(f"스키마:{result.schema_load_time:.3f}s")
        if result.llm_initial_time > 0:
            time_details.append(f"초기LLM:{result.llm_initial_time:.3f}s")
        if result.tool_execution_time > 0:
            time_details.append(f"도구:{result.tool_execution_time:.3f}s")
        if result.llm_final_time > 0:
            time_details.append(f"최종LLM:{result.llm_final_time:.3f}s")

        if time_details:
            logger.info(f"   세부 시간: {' | '.join(time_details)}")

        # 🆕 성공/실패와 관계없이 항상 출력하는 정보들
        if result.tool_calls_count > 0:
            logger.info(f"   도구 호출: {result.tool_calls_count}개")
        if result.final_answer:
            answer_preview = (
                result.final_answer[:100] + "..."
                if len(result.final_answer) > 100
                else result.final_answer
            )
            logger.info(f"   답변: {answer_preview}")

        # 🆕 LLM 기반 의미적 평가 정보 출력 (단일 유사도)
        if result.answer_similarity > 0:
            logger.info(f"   답변 유사도: {result.answer_similarity:.3f} (LLM 평가)")

        # 🆕 MongoDB 쿼리 유사도 정보 출력 (항상 출력)
        if result.query_filter_similarity >= 0:  # 0 이상이면 출력 (계산된 경우)
            logger.info(f"   쿼리 필터 유사도: {result.query_filter_similarity:.3f}")

        # 예상 vs 실제 쿼리 정보 출력 (디버깅용)
        expected_filter = (
            result.expected_mongo_query.get("filter", {})
            if result.expected_mongo_query
            else {}
        )
        actual_filter = (
            result.actual_mongo_query.get("filter", {})
            if result.actual_mongo_query
            else {}
        )
        if expected_filter or actual_filter:  # 쿼리 정보가 있는 경우에만 출력
            logger.info(
                f"   예상 쿼리 필터: {json.dumps(expected_filter, ensure_ascii=False)}"
            )
            logger.info(
                f"   실제 쿼리 필터: {json.dumps(actual_filter, ensure_ascii=False)}"
            )

        # 🆕 goods_id 정확도 정보 출력 (product_search 카테고리인 경우)
        if result.goods_id_accuracy > 0:
            logger.info(f"   goods_id 정확도: {result.goods_id_accuracy:.3f}")
            if result.expected_goods_ids:
                logger.info(f"   예상 goods_id: {result.expected_goods_ids}")
            if result.actual_goods_ids:
                logger.info(f"   실제 goods_id: {result.actual_goods_ids}")

        # 실패한 경우 오류 메시지 출력
        if not result.success and result.error_message:
            logger.error(f"   오류: {result.error_message}")
        logger.info("")

    @staticmethod
    def print_summary(
        metrics: EvaluationMetrics, results: Optional[List[EvaluationResult]] = None
    ):
        """최종 요약 결과 출력"""
        logger.info("=" * 80)
        logger.info("📊 평가 결과 요약")
        logger.info("=" * 80)
        logger.info("📈 전체 통계:")
        logger.info(f"   총 질문 수: {metrics.total_questions}")
        logger.info(f"   성공: {metrics.successful_answers}")
        logger.info(f"   실패: {metrics.failed_answers}")
        logger.info(f"   성공률: {metrics.success_rate:.1f}%")
        logger.info(f"   평균 응답 시간: {metrics.avg_response_time:.2f}초")

        # 🆕 LLM 기반 의미적 평가 통계 (단일 유사도)
        if metrics.avg_answer_similarity > 0:
            logger.info(
                f"   평균 답변 유사도: {metrics.avg_answer_similarity:.3f} (LLM 평가)"
            )

        # 🆕 MongoDB 쿼리 유사도 통계 추가 (필터 조건만)
        if metrics.avg_query_filter_similarity > 0:
            # 실제 쿼리 비교가 수행된 질문 수 계산
            query_comparison_count = 0
            if results:
                query_comparison_count = sum(
                    1
                    for r in results
                    if hasattr(r, "expected_mongo_query")
                    and hasattr(r, "actual_mongo_query")
                    and r.expected_mongo_query
                    and r.actual_mongo_query
                )
            logger.info("")
            logger.info("🔍 MongoDB 쿼리 유사도 (필터 조건):")
            if results:
                logger.info(
                    f"   비교된 쿼리 수: {query_comparison_count}/{metrics.total_questions}"
                )
            logger.info(f"   필터 유사도: {metrics.avg_query_filter_similarity:.3f}")

        # 🆕 goods_id 정확도 통계 추가
        if metrics.avg_goods_id_accuracy > 0:
            logger.info("")
            logger.info("📊 goods_id 정확도:")
            # PRODUCT_SEARCH 카테고리 중에서 goods_id 평가 대상 질문 수 표시
            product_search_count = (
                sum(
                    1
                    for r in results
                    if r.category and r.category.value == "product_search"
                )
                if results
                else 0
            )
            logger.info(
                f"   평가된 질문 수: {metrics.goods_id_evaluated_questions}/{product_search_count} (PRODUCT_SEARCH 카테고리)"
            )
            logger.info(f"   평균 정확도: {metrics.avg_goods_id_accuracy:.3f}")

        logger.info("")

        logger.info("🎯 타입별 성공률:")
        for type_name, success_rate in metrics.type_success_rates.items():
            logger.info(f"   {type_name}: {success_rate:.1f}%")
        logger.info("")

        if metrics.category_success_rates:
            logger.info("📂 카테고리별 통계:")
            for category, success_rate in metrics.category_success_rates.items():
                similarity_score = (metrics.similarity_by_category or {}).get(
                    category, 0.0
                )
                query_similarity = (metrics.query_similarity_by_category or {}).get(
                    category, 0.0
                )

                # 카테고리에 따라 다른 정보 표시
                if category == "product_search":
                    logger.info(
                        f"   {category}: 성공률 {success_rate:.1f}%, 답변유사도 {similarity_score:.3f}, 쿼리유사도 {query_similarity:.3f}"
                    )
                else:
                    # STATISTICS: 성공률, 답변유사도만 표시 (goods_id는 해당없음)
                    logger.info(
                        f"   {category}: 성공률 {success_rate:.1f}%, 답변유사도 {similarity_score:.3f}"
                    )
            logger.info("")

        # 🆕 세분화된 시간 통계 추가
        logger.info("⏱️ 세부 시간 분석:")
        logger.info(f"   스키마 로드: {metrics.avg_schema_load_time:.3f}초")
        logger.info(f"   초기 LLM 처리: {metrics.avg_llm_initial_time:.3f}초")
        logger.info(f"   도구 실행(DB): {metrics.avg_tool_execution_time:.3f}초")
        logger.info(f"   최종 LLM 처리: {metrics.avg_llm_final_time:.3f}초")
        logger.info(f"   총 LLM 시간: {metrics.avg_total_llm_time:.3f}초")
        logger.info(f"   총 DB 시간: {metrics.avg_total_db_time:.3f}초")
        logger.info("")

    @staticmethod
    def save_detailed_results(results: List[EvaluationResult], output_path: str):
        """상세 결과를 CSV 파일로 저장"""
        try:
            df = pd.DataFrame([asdict(r) for r in results])
            df.to_csv(output_path, index=False, encoding="utf-8")
            logger.info(f"📁 상세 결과 저장: {output_path}")
        except Exception as e:
            logger.error(f"❌ 결과 저장 실패: {e}")

    @staticmethod
    def save_metrics(metrics: EvaluationMetrics, output_path: str):
        """메트릭을 JSON 파일로 저장"""
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(asdict(metrics), f, ensure_ascii=False, indent=2)
            logger.info(f"📁 메트릭 저장: {output_path}")
        except Exception as e:
            logger.error(f"❌ 메트릭 저장 실패: {e}")

    @staticmethod
    def create_output_directory(output_dir: str) -> Path:
        """출력 디렉토리 생성"""
        output_path = Path(output_dir)
        output_path.mkdir(exist_ok=True)
        return output_path

    @staticmethod
    def get_timestamp_filename(prefix: str, extension: str) -> str:
        """타임스탬프가 포함된 파일명 생성"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{prefix}_{timestamp}.{extension}"
