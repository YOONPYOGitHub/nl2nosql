"""
NL2NoSQL 평가 프레임워크
=======================
NL2NoSQL 시스템의 성능을 평가하고 분석하는 통합 프레임워크입니다.

사용법:
    python evaluator.py

주요 모듈:
- evaluator: 메인 평가 실행기 및 통합 로직
- answer_similarity: LLM 기반 답변 유사도 평가
- dataset_manager: 평가 데이터 관리
- metrics: 평가 결과 및 메트릭 계산
- process_wrapper: NL2NoSQL 시간 측정을 위한 프로세서 래퍼
- query_similarity: MongoDB 쿼리 유사도 계산
- reporter: 결과 출력 및 저장
"""

import logging

# 로거 설정
logger = logging.getLogger(__name__)


# HTTP 요청 로그 억제 (패키지 수준에서 설정)
def _setup_http_logging():
    """HTTP 요청 로그를 억제하는 설정"""
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("azure").setLevel(logging.WARNING)
    logging.getLogger("azure.core").setLevel(logging.WARNING)
    logging.getLogger("azure.core.pipeline").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)


# 패키지 로드 시 HTTP 로그 설정 적용
_setup_http_logging()

# 버전 정보
__version__ = "1.0.0"

# 내보낼 함수
__all__ = [
    "print_info",  # 패키지 정보 출력
]


# 패키지 정보 출력
def print_info():
    """패키지 정보 출력"""
    print("=" * 50)
    print("🧪 NL2NoSQL 평가 프레임워크")
    print(f"📦 버전: {__version__}")
    print("=" * 50)
    print("📋 주요 기능:")
    print("  • MongoDB 쿼리 유사도 분석")
    print("  • LLM 기반 의미적 답변 평가")
    print("  • goods_id 정확도 평가")
    print("  • 처리 시간 세부 측정")
    print("  • 성능 메트릭 계산 및 분석")
    print("=" * 50)
    print("🚀 사용법:")
    print("  # 직접 실행 (권장)")
    print("  cd evaluation")
    print("  python evaluator.py")
    print("")
    print("=" * 50)
