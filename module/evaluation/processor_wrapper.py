"""
NL2NoSQL Processor Wrapper with AOP-based Timing
===============================================
AOP(Aspect-Oriented Programming) 방식으로 NL2NoSQL 프로세서의 핵심 메서드들에
시간 측정 기능을 추가하는 래퍼 클래스
"""

import functools
import time
from pathlib import Path
from typing import Dict, Any
import sys




class TimingCollector:
    """시간 측정 수집기"""

    def __init__(self):
        """TimingCollector 초기화"""
        self.reset()

    def reset(self):
        """측정 데이터 초기화"""
        self.timings = {}

    def record_time(self, operation: str, duration: float):
        """시간 기록"""
        if operation not in self.timings:
            self.timings[operation] = []
        self.timings[operation].append(duration)

    def get_total_time(self, operation: str) -> float:
        """특정 작업의 총 시간 반환"""
        return sum(self.timings.get(operation, []))

    def get_timing_summary(self) -> Dict[str, float]:
        """시간 측정 요약 반환"""
        return {operation: sum(times) for operation, times in self.timings.items()}


class NL2NoSQLProcessorWrapper:
    """AOP 방식으로 시간 측정이 추가된 NL2NoSQL 프로세서 래퍼"""

    def __init__(self, processor: Any):
        """
        원본 프로세서를 래핑하여 AOP 시간 측정 기능 추가

        Args:
            processor: 원본 NL2NoSQLProcessor 인스턴스
        """
        self._processor = processor
        self.timing_collector = TimingCollector()

        # AOP 후킹 적용
        self._apply_aop_hooks()

        # process_question 메서드를 초기화 시점에 생성
        self.process_question = self._create_timed_process_question()

    def _apply_aop_hooks(self):
        """핵심 메서드들에 AOP 시간 측정 후킹 적용"""

        # 1. Schema Manager의 get_schema 메서드 후킹
        original_get_schema = self._processor.schema_manager.get_schema

        @functools.wraps(original_get_schema)
        async def timed_get_schema(*args, **kwargs):
            start_time = time.time()
            try:
                result = await original_get_schema(*args, **kwargs)
                duration = time.time() - start_time
                self.timing_collector.record_time("schema_load_time", duration)
                return result
            except Exception:
                duration = time.time() - start_time
                self.timing_collector.record_time("schema_load_time", duration)
                raise

        # 후킹된 메서드로 교체
        self._processor.schema_manager.get_schema = timed_get_schema

        # 2. Azure OpenAI Client의 chat.completions.create 메서드 후킹
        original_chat_create = self._processor._aoai_client.chat.completions.create

        @functools.wraps(original_chat_create)
        async def timed_chat_create(*args, **kwargs):
            # LLM 호출 유형 구분 (user ID 기반)
            user_id = kwargs.get("user", "")
            if user_id.endswith("_final"):
                operation_name = "llm_final_time"
            else:
                operation_name = "llm_initial_time"

            start_time = time.time()
            try:
                result = await original_chat_create(*args, **kwargs)
                duration = time.time() - start_time
                self.timing_collector.record_time(operation_name, duration)
                return result
            except Exception:
                duration = time.time() - start_time
                self.timing_collector.record_time(operation_name, duration)
                raise

        # 후킹된 메서드로 교체
        self._processor._aoai_client.chat.completions.create = timed_chat_create

        # 3. Tool Registry의 execute_tool 메서드 후킹
        original_execute_tool = self._processor.tool_registry.execute_tool

        @functools.wraps(original_execute_tool)
        async def timed_execute_tool(*args, **kwargs):
            start_time = time.time()
            try:
                result = await original_execute_tool(*args, **kwargs)
                duration = time.time() - start_time
                self.timing_collector.record_time("tool_execution_time", duration)
                return result
            except Exception:
                duration = time.time() - start_time
                self.timing_collector.record_time("tool_execution_time", duration)
                raise

        # 후킹된 메서드로 교체
        self._processor.tool_registry.execute_tool = timed_execute_tool

    def _create_timed_process_question(self):
        """process_question 메서드를 전체 시간 측정으로 래핑"""
        original_process_question = getattr(self._processor, "process_question")

        @functools.wraps(original_process_question)
        async def timed_process_question(*args, **kwargs):
            # 전체 처리 시간 측정 시작
            start_time = time.time()
            # 타이밍 수집기 초기화
            self.timing_collector.reset()

            try:
                # 원본 메서드 호출 (이미 후킹된 하위 메서드들이 개별 시간 측정)
                result = await original_process_question(*args, **kwargs)

                # 전체 처리 시간 계산
                total_time = time.time() - start_time

                # 타이밍 데이터 추가
                timing_summary = self.timing_collector.get_timing_summary()
                timing_summary["total_process_time"] = total_time

                if isinstance(result, dict):
                    result["timing"] = timing_summary

                return result

            except Exception as e:
                # 에러 발생 시에도 타이밍 정보 포함
                total_time = time.time() - start_time
                timing_summary = self.timing_collector.get_timing_summary()
                timing_summary["total_process_time"] = total_time

                session_id = kwargs.get("session_id", "unknown")

                return {
                    "error": str(e),
                    "session_id": session_id,
                    "timing": timing_summary,
                }

        return timed_process_question

    def __getattr__(self, name: str) -> Any:
        """나머지 모든 속성/메서드를 투명하게 위임"""
        return getattr(self._processor, name)

    async def __aenter__(self):
        """비동기 컨텍스트 매니저 진입"""
        # initialize 메서드를 명시적으로 호출 (후킹된 버전이 실행됨)
        await self._processor.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """비동기 컨텍스트 매니저 종료"""
        # cleanup 메서드를 명시적으로 호출
        await self._processor.cleanup()


def create_timed_processor(original_processor: Any) -> NL2NoSQLProcessorWrapper:
    """AOP 시간 측정 기능이 추가된 프로세서 래퍼 생성"""
    return NL2NoSQLProcessorWrapper(original_processor)
