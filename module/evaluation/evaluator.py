"""
NL2NoSQL 평가기
==============
메인 평가 실행기 및 통합 평가 로직을 담당합니다.

주요 기능:
- 단일 질문 평가 실행
- 전체 평가 배치 실행
- 결과 수집 및 저장
- 메인 실행 함수
"""

import asyncio
import logging
import sys
import time
import traceback
from pathlib import Path
from typing import List
from dataset_manager import EvaluationQuestion, EvaluationDatasetManager
from answer_similarity import AnswerSimilarityCalculator
from metrics import EvaluationResult, EvaluationMetrics, MetricsCalculator
from openai import AsyncAzureOpenAI
from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
from reporter import ConsoleReporter
from query_similarity import MongoQuerySimilarityCalculator
from goods_id_evaluator import GoodsIdEvaluator
from processor_wrapper import create_timed_processor, NL2NoSQLProcessorWrapper

# 상위 디렉토리의 모듈 import를 위한 경로 추가
sys.path.append(str(Path(__file__).parent.parent))
from nl2nosql_module import ConfigManager, NL2NoSQLProcessor, ConfigError

# 로거 설정
logger = logging.getLogger(__name__)


class NL2NoSQLEvaluator:
    """메인 NL2NoSQL 평가 실행기"""

    # 🆕 LLM 기반 유사도 평가 활성화 여부 (정적 변수)
    ENABLE_LLM_SIMILARITY_EVALUATION = True  # False로 설정하면 LLM 평가 비활성화

    def __init__(self, config_manager: ConfigManager):
        self.config_manager = config_manager
        self.dataset_manager = EvaluationDatasetManager()
        self.metrics_calculator = MetricsCalculator()
        self.reporter = ConsoleReporter()
        self.similarity_calculator = None  # processor 생성 후 설정

        self._credential = DefaultAzureCredential()
        token_provider = get_bearer_token_provider(self._credential, "https://cognitiveservices.azure.com/.default")
        config = config_manager.config
        self._aoai_client = AsyncAzureOpenAI(
            azure_endpoint=config.azure_openai.endpoint,
            azure_ad_token_provider=token_provider,
            api_version=config.azure_openai.api_version,
        )

    def _measure_processing_time(
        self, total_processing_time: float, actual_timing: dict | None = None
    ) -> dict:
        """처리 시간을 실제 측정하거나 단계별로 분배하여 측정"""
        # 기본 구조 정의 (모든 필요한 키 포함)
        default_timing = {
            "schema_load_time": 0.01,  # 임시로 0.01초로 설정
            "llm_initial_time": total_processing_time * 0.3,  # 초기 LLM 처리 30%
            "tool_execution_time": total_processing_time * 0.4,  # 도구 실행 40%
            "llm_final_time": total_processing_time * 0.3,  # 최종 LLM 처리 30%
        }

        if actual_timing and any(actual_timing.values()):
            # 실제 측정된 시간이 있는 경우, 기본값에 업데이트
            result = default_timing.copy()
            result.update(actual_timing)

            # 측정된 시간의 총합 계산
            measured_total = sum(actual_timing.values())

            # 측정된 시간이 전체 시간보다 작으면 차이를 schema_load_time에 추가
            if measured_total < total_processing_time:
                missing_time = total_processing_time - measured_total
                result["schema_load_time"] += missing_time

            return result
        else:
            # 실제 측정이 없는 경우 기본 로직 사용
            return default_timing

    async def _calculate_answer_similarity(
        self, expected_answer: str | None, final_answer: str
    ) -> float:
        """LLM 기반 답변 유사도 계산"""
        if not (expected_answer and final_answer):
            return 0.0

        try:
            evaluation_result = (
                await AnswerSimilarityCalculator.semantic_similarity_evaluation(
                    client=self._aoai_client,
                    expected=expected_answer,
                    actual=final_answer,
                    deployment=self.config_manager.config.azure_openai.deployment,
                    enable_llm_evaluation=self.ENABLE_LLM_SIMILARITY_EVALUATION,
                )
            )
            return evaluation_result.get("similarity", 0.0)
        except Exception as e:
            logger.warning(f"⚠️ LLM 평가 실패: {e}")
            return 0.0

    def _extract_mongo_queries(
        self, question: EvaluationQuestion, result: dict
    ) -> tuple[dict | None, dict | None]:
        """예상 및 실제 MongoDB 쿼리 추출"""
        expected_mongo_query = None
        actual_mongo_query = None

        # 예상 MongoDB 쿼리 생성
        if question.expected_query_filter:
            expected_mongo_query = {"filter": question.expected_query_filter}

        # 실제 MongoDB 쿼리 추출
        if result.get("tool_results"):
            actual_mongo_query = self._extract_actual_mongo_query(
                result["tool_results"]
            )

        return expected_mongo_query, actual_mongo_query

    def _extract_actual_mongo_query(self, tool_results: list) -> dict | None:
        """tool_results에서 실제 MongoDB 쿼리 추출"""
        for tool_result in tool_results:
            arguments = tool_result.get("arguments", {})

            # search_products 형태의 도구 (filter_dict 사용)
            if "filter_dict" in arguments:
                return {
                    "filter": arguments.get("filter_dict", {}),
                    "projection": arguments.get("projection", {}),
                    "sort": arguments.get("sort", []),
                    "limit": arguments.get("limit"),
                }

            # get_product_stats 형태의 도구 (group_by 사용)
            elif "group_by" in arguments:
                return {
                    "filter": {},  # 집계에서는 일반적으로 전체 데이터 대상
                    "projection": {},
                    "sort": [],
                    "limit": None,
                }

        return None

    def _calculate_query_similarity(
        self, expected_mongo_query: dict | None, actual_mongo_query: dict | None
    ) -> float:
        """MongoDB 쿼리 필터 유사도 계산"""
        if not (expected_mongo_query and actual_mongo_query):
            return 0.0

        expected_filter = expected_mongo_query.get("filter", {})
        actual_filter = actual_mongo_query.get("filter", {})

        return MongoQuerySimilarityCalculator.calculate_filter_similarity(
            expected_filter, actual_filter
        )

    def _evaluate_goods_id_accuracy(
        self, question: EvaluationQuestion, result: dict
    ) -> tuple[list | None, list | None, float]:
        """goods_id 정확도 평가"""
        expected_goods_ids = None
        actual_goods_ids = None
        goods_id_accuracy = 0.0

        if not GoodsIdEvaluator.should_evaluate_goods_id(question.category):
            return expected_goods_ids, actual_goods_ids, goods_id_accuracy

        # 예상 goods_id 가져오기
        expected_goods_ids = question.goods_id

        # 실제 goods_id 추출
        if result.get("tool_results"):
            actual_goods_ids = GoodsIdEvaluator.extract_goods_ids_from_tool_results(
                result["tool_results"]
            )

        # goods_id 정확도 계산
        goods_id_accuracy = GoodsIdEvaluator.calculate_goods_id_accuracy(
            expected_goods_ids, actual_goods_ids
        )

        return expected_goods_ids, actual_goods_ids, goods_id_accuracy

    def _create_error_result(
        self,
        question: EvaluationQuestion,
        error_message: str,
        response_time: float,
        timing: dict,
    ) -> EvaluationResult:
        """에러 발생 시 EvaluationResult 생성"""
        return EvaluationResult(
            question_id=question.id,
            question=question.question,
            expected_type=question.expected_type,
            actual_type="error" if "error" in error_message else "exception",
            response_time=response_time,
            success=False,
            error_message=error_message,
            category=question.category,
            difficulty=question.difficulty,
            expected_answer=question.expected_answer,
            answer_similarity=0.0,
            schema_load_time=timing.get("schema_load_time", 0.0),
            llm_initial_time=timing.get("llm_initial_time", 0.0),
            tool_execution_time=timing.get("tool_execution_time", 0.0),
            llm_final_time=timing.get("llm_final_time", 0.0),
            total_llm_time=timing.get("llm_initial_time", 0.0)
            + timing.get("llm_final_time", 0.0),
            total_db_time=timing.get("tool_execution_time", 0.0),
        )

    def _create_success_result(
        self,
        question: EvaluationQuestion,
        result: dict,
        timing: dict,
        response_time: float,
        answer_similarity: float,
        expected_mongo_query: dict | None,
        actual_mongo_query: dict | None,
        query_filter_similarity: float,
        expected_goods_ids: list | None,
        actual_goods_ids: list | None,
        goods_id_accuracy: float,
    ) -> EvaluationResult:
        """성공 시 EvaluationResult 생성"""
        actual_type = result["type"]
        tool_calls_count = len(result.get("tool_results", []))
        final_answer = result.get("final_answer") or result.get("answer", "")

        # 성공 여부 판단
        success = actual_type == question.expected_type

        # goods_id 기반 성공 여부 재정의 (product_search 카테고리인 경우)
        if expected_goods_ids and GoodsIdEvaluator.should_evaluate_goods_id(
            question.category
        ):
            success = goods_id_accuracy >= 0.8  # 80% 이상 일치하면 성공

        return EvaluationResult(
            question_id=question.id,
            question=question.question,
            expected_type=question.expected_type,
            actual_type=actual_type,
            response_time=response_time,
            success=success,
            final_answer=final_answer,
            tool_calls_count=tool_calls_count,
            category=question.category,
            difficulty=question.difficulty,
            expected_answer=question.expected_answer,
            answer_similarity=answer_similarity,
            schema_load_time=timing["schema_load_time"],
            llm_initial_time=timing["llm_initial_time"],
            tool_execution_time=timing["tool_execution_time"],
            llm_final_time=timing["llm_final_time"],
            total_llm_time=timing["llm_initial_time"] + timing["llm_final_time"],
            total_db_time=timing["tool_execution_time"],
            expected_mongo_query=expected_mongo_query,
            actual_mongo_query=actual_mongo_query,
            query_filter_similarity=query_filter_similarity,
            expected_goods_ids=expected_goods_ids,
            actual_goods_ids=actual_goods_ids,
            goods_id_accuracy=goods_id_accuracy,
        )

    async def evaluate_single_question(
        self, processor: NL2NoSQLProcessorWrapper, question: EvaluationQuestion
    ) -> EvaluationResult:
        """단일 질문 평가 - 리팩토링된 버전"""
        try:
            # 시간 측정 리셋 (시간 측정 래퍼가 적용된 경우)
            if hasattr(processor, "timing_collector"):
                processor.timing_collector.reset()

            # NL2NoSQL 처리 실행
            processing_start = time.time()
            result = await processor.process_question(question.question, verbose=False)
            total_processing_time = time.time() - processing_start

            # 실제 측정된 시간 가져오기 (시간 측정 래퍼가 적용된 경우)
            actual_timing = None
            if hasattr(processor, "get_timing_summary"):
                actual_timing = processor.get_timing_summary()

            # 처리 시간 측정
            timing = self._measure_processing_time(total_processing_time, actual_timing)
            # 응답 시간을 실제 처리 시간으로 설정 (세부 시간과 일치시킴)
            response_time = sum(timing.values())

            # 에러 처리
            if "error" in result:
                return self._create_error_result(
                    question, result["error"], response_time, timing
                )

            # 답변 유사도 계산
            final_answer = result.get("final_answer") or result.get("answer", "")
            answer_similarity = await self._calculate_answer_similarity(
                question.expected_answer, final_answer
            )

            # MongoDB 쿼리 분석
            expected_mongo_query, actual_mongo_query = self._extract_mongo_queries(
                question, result
            )
            query_filter_similarity = self._calculate_query_similarity(
                expected_mongo_query, actual_mongo_query
            )

            # goods_id 정확도 평가
            expected_goods_ids, actual_goods_ids, goods_id_accuracy = (
                self._evaluate_goods_id_accuracy(question, result)
            )

            # 최종 결과 생성
            return self._create_success_result(
                question,
                result,
                timing,
                response_time,
                answer_similarity,
                expected_mongo_query,
                actual_mongo_query,
                query_filter_similarity,
                expected_goods_ids,
                actual_goods_ids,
                goods_id_accuracy,
            )

        except Exception as e:
            timing = self._measure_processing_time(0.0)
            response_time = sum(timing.values())  # 에러 시에도 세부 시간과 일치
            return self._create_error_result(question, str(e), response_time, timing)

    async def run_evaluation(
        self,
        questions: List[EvaluationQuestion],
        output_dir: str = "./evaluation_output",
    ) -> EvaluationMetrics:
        """전체 평가 실행"""

        # 출력 디렉토리 생성
        output_path = self.reporter.create_output_directory(output_dir)

        # 평가 시작
        self.reporter.print_header()

        results: List[EvaluationResult] = []

        try:
            config = self.config_manager.load_config()

            async with NL2NoSQLProcessor(config) as base_processor:
                # 시간 측정 래퍼 적용
                async with create_timed_processor(base_processor) as processor:

                    for i, question in enumerate(questions, 1):
                        logger.info(f"[{i}/{len(questions)}] 처리 중...")

                        result = await self.evaluate_single_question(
                            processor, question
                        )
                        results.append(result)

                        # 개별 결과 출력
                        self.reporter.print_question_result(question, result)

        except Exception as e:
            logger.error(f"❌ 평가 중 오류 발생: {e}")
            traceback.print_exc()

        # 메트릭 계산
        metrics = self.metrics_calculator.calculate_metrics(results)

        # 요약 출력
        self.reporter.print_summary(metrics, results)

        # 결과 저장
        detailed_results_path = output_path / self.reporter.get_timestamp_filename(
            "evaluation_results", "csv"
        )
        self.reporter.save_detailed_results(results, str(detailed_results_path))

        # 메트릭 저장
        metrics_path = output_path / self.reporter.get_timestamp_filename(
            "evaluation_metrics", "json"
        )
        self.reporter.save_metrics(metrics, str(metrics_path))

        logger.info("=" * 80)
        logger.info("🏁 평가 완료!")
        logger.info("=" * 80)

        return metrics

    async def cleanup(self):
        """리소스 정리"""
        if self._aoai_client:
            await self._aoai_client.close()
        if self._credential:
            await self._credential.close()


async def main():
    """메인 실행 함수"""

    try:
        # 1. 설정 로드 - .env 파일 경로 지정
        env_file_path = Path(__file__).parent.parent / ".env"
        config_manager = ConfigManager(
            env_file=str(env_file_path) if env_file_path.exists() else None
        )

        logger.info("⚙️ 설정 확인 중...")

        # 환경변수 상태 확인
        env_status = config_manager.get_env_status()
        for var, status in env_status.items():
            logger.info(f"   {var}: {status}")

        logger.info(f"📁 .env 파일 위치: {env_file_path}")
        logger.info(f"📋 .env 파일 존재: {'✅' if env_file_path.exists() else '❌'}")

        # 2. 평가기 초기화 (실제 시간 측정 AOP 패치 적용)
        evaluator = NL2NoSQLEvaluator(config_manager)

        # 3. 평가 데이터셋 로드 (CSV 파일 우선)
        csv_path = Path(__file__).parent / "evaluation_questions.csv"
        try:
            logger.info("\n📋 평가 데이터셋 준비 중...")
            logger.info(f"📁 CSV 파일에서 데이터셋 로드: {csv_path}")
            questions = evaluator.dataset_manager.load_from_csv(str(csv_path))
            if not questions:
                logger.error("❌ 평가할 질문이 없습니다.")
                return None

            logger.info("")

            # 4. 평가 실행
            metrics = await evaluator.run_evaluation(questions)

            return metrics
        except Exception:
            logger.info(f"💾 평가 질문을 작성하세요: {csv_path}")
        finally:
            await evaluator.cleanup()

    except ConfigError as e:
        logger.error(f"❌ 설정 오류: {e}")
        logger.error("\n💡 .env 파일을 확인하거나 환경변수를 설정해주세요:")
        logger.error("   - MONGODB_URI")
        logger.error("   - AZURE_OPENAI_ENDPOINT")
        logger.error("   - AZURE_OPENAI_DEPLOYMENT")
    except Exception as e:
        logger.error(f"❌ 예상치 못한 오류: {e}")
        traceback.print_exc()


def setup_logging():
    """로깅 설정"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",  # 단순한 메시지만 출력
        handlers=[logging.StreamHandler(sys.stdout)],  # 콘솔에 출력
    )

    # HTTP 요청 로그 억제
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("azure").setLevel(logging.WARNING)
    logging.getLogger("azure.core").setLevel(logging.WARNING)
    logging.getLogger("azure.core.pipeline").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)


if __name__ == "__main__":
    # 로깅 설정
    setup_logging()

    logger.info("🧪 NL2NoSQL 평가 프레임워크 시작\n")
    asyncio.run(main())
