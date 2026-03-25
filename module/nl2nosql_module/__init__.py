"""
NL2NoSQL Module - Natural Language to NoSQL Query Converter

Azure OpenAI Tool Calling을 사용하여 자연어 질문을 MongoDB 쿼리로 변환하는 
비동기 클래스 기반 모듈입니다.

주요 구성요소:
- ConfigManager: 환경 설정 관리
- SchemaManager: MongoDB 스키마 메타데이터 관리
- ToolRegistry: 비동기 도구 함수 레지스트리
- NL2NoSQLProcessor: 메인 처리 엔진
- QueryUtils: 쿼리 유틸리티 함수
"""

from .config import ConfigManager
from .schema import SchemaManager
from .tools import ToolRegistry
from .processor import NL2NoSQLProcessor
from .utils import QueryUtils
from .exceptions import (
    NL2NoSQLError,
    ConfigError,
    SchemaError,
    QueryError,
    ToolError,
    ReflectionError,
    ConnectionError
)

__version__ = "1.0.0"
__author__ = "NL2NoSQL Team"

__all__ = [
    "ConfigManager",
    "SchemaManager", 
    "ToolRegistry",
    "NL2NoSQLProcessor",
    "QueryUtils",
    "NL2NoSQLError",
    "ConfigError",
    "SchemaError", 
    "QueryError",
    "ToolError",
    "ReflectionError",
    "ConnectionError"
]