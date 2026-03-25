"""
커스텀 예외 클래스들
"""

class NL2NoSQLError(Exception):
    """NL2NoSQL 모듈의 기본 예외 클래스"""
    pass

class ConfigError(NL2NoSQLError):
    """설정 관련 오류"""
    pass

class SchemaError(NL2NoSQLError):
    """스키마 관리 관련 오류"""
    pass

class QueryError(NL2NoSQLError):
    """쿼리 처리 관련 오류"""
    pass

class ToolError(NL2NoSQLError):
    """도구 실행 관련 오류"""
    pass

class ReflectionError(NL2NoSQLError):
    """Reflection 및 Self-Refine 관련 오류"""
    pass

class ConnectionError(NL2NoSQLError):
    """데이터베이스 연결 관련 오류"""
    pass