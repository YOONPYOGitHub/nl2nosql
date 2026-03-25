"""
환경 설정 및 구성 관리 모듈
"""

import os
from typing import Dict, Optional
from dataclasses import dataclass
from .exceptions import ConfigError

@dataclass
class DatabaseConfig:
    """MongoDB 데이터베이스 설정"""
    uri: str
    db_name: str
    products_collection: str
    schema_registry_collection: str

@dataclass  
class AzureOpenAIConfig:
    """Azure OpenAI 설정 (Entra ID 인증)"""
    endpoint: str
    deployment: str
    api_version: str
    reflection_deployment: str

@dataclass
class ReflectionConfig:
    """Reflection 시스템 설정"""
    quality_threshold: float

@dataclass
class AppConfig:
    """전체 애플리케이션 설정"""
    database: DatabaseConfig
    azure_openai: AzureOpenAIConfig
    reflection: ReflectionConfig
    debug: bool = False
    max_retries: int = 3
    timeout: int = 30

class ConfigManager:
    """환경 설정 및 구성 관리자"""
    
    def __init__(self, env_file: Optional[str] = None):
        """
        ConfigManager 초기화
        
        Args:
            env_file: .env 파일 경로 (기본값: None)
        """
        self._config: Optional[AppConfig] = None
        if env_file:
            self._load_env_file(env_file)
        
    def _load_env_file(self, env_file: str) -> None:
        """환경 파일 로드"""
        try:
            from dotenv import load_dotenv
            load_dotenv(env_file)
        except ImportError:
            raise ConfigError("python-dotenv 패키지가 필요합니다: pip install python-dotenv")
        except Exception as e:
            raise ConfigError(f"환경 파일 로드 실패: {e}")
    
    def load_config(self, **overrides) -> AppConfig:
        """
        환경변수에서 설정을 로드합니다.
        
        Args:
            **overrides: 환경변수 오버라이드
            
        Returns:
            AppConfig: 로드된 설정
            
        Raises:
            ConfigError: 필수 환경변수가 없거나 설정 로드에 실패한 경우
        """
        # 필수 환경변수 정의
        required_vars = [
            "MONGODB_URI",
            "AZURE_OPENAI_ENDPOINT", 
            "AZURE_OPENAI_DEPLOYMENT"
        ]
        
        # 환경변수 검증
        missing_vars = []
        for var in required_vars:
            if not os.getenv(var) and var not in overrides:
                missing_vars.append(var)
        
        if missing_vars:
            raise ConfigError(f"필수 환경변수가 없습니다: {', '.join(missing_vars)}")
        
        try:
            # Database 설정
            db_config = DatabaseConfig(
                uri=overrides.get("MONGODB_URI") or os.getenv("MONGODB_URI"),
                db_name=overrides.get("MONGO_DB") or os.getenv("MONGO_DB", "company"),
                products_collection=overrides.get("PRODUCTS_COLL") or os.getenv("PRODUCTS_COLL", "products"),
                schema_registry_collection=overrides.get("SCHEMA_REG_COLL") or os.getenv("SCHEMA_REG_COLL", "schema_registry")
            )
            
            # Azure OpenAI 설정 (Entra ID 인증)
            aoai_config = AzureOpenAIConfig(
                endpoint=overrides.get("AZURE_OPENAI_ENDPOINT") or os.getenv("AZURE_OPENAI_ENDPOINT"),
                deployment=overrides.get("AZURE_OPENAI_DEPLOYMENT") or os.getenv("AZURE_OPENAI_DEPLOYMENT"),
                api_version=overrides.get("AZURE_OPENAI_API_VERSION") or os.getenv("AZURE_OPENAI_API_VERSION"),
                reflection_deployment=overrides.get("AZURE_OPENAI_REFLECTION_DEPLOYMENT") or os.getenv("AZURE_OPENAI_REFLECTION_DEPLOYMENT")
            )
            
            # Reflection 설정 (.env에서 로드, 없으면 기본값)
            reflection_config = ReflectionConfig(
                quality_threshold=float(overrides.get("REFLECTION_QUALITY_THRESHOLD") or os.getenv("REFLECTION_QUALITY_THRESHOLD") or "0.85")
            )
            
            # 전체 설정
            self._config = AppConfig(
                database=db_config,
                azure_openai=aoai_config,
                reflection=reflection_config,
                debug=overrides.get("DEBUG", os.getenv("DEBUG", "false").lower() == "true"),
                max_retries=int(overrides.get("MAX_RETRIES", os.getenv("MAX_RETRIES", "3"))),
                timeout=int(overrides.get("TIMEOUT", os.getenv("TIMEOUT", "30")))
            )
            
            return self._config
            
        except Exception as e:
            raise ConfigError(f"설정 로드 실패: {e}")
    
    @property
    def config(self) -> AppConfig:
        """현재 설정 반환"""
        if not self._config:
            self._config = self.load_config()
        return self._config
    
    def get_env_status(self) -> Dict[str, str]:
        """환경변수 상태 확인"""
        required_vars = [
            "MONGODB_URI", "MONGO_DB", "PRODUCTS_COLL", "SCHEMA_REG_COLL",
            "AZURE_OPENAI_ENDPOINT",
            "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_REFLECTION_DEPLOYMENT", "AZURE_OPENAI_API_VERSION"
        ]
        
        status = {}
        for var in required_vars:
            value = os.getenv(var)
            if value:
                # URI는 마스킹
                if "uri" in var.lower():
                    status[var] = f"{'*' * (len(value) - 4)}{value[-4:]}" if len(value) > 4 else "****"
                else:
                    status[var] = "✅ SET"
            else:
                status[var] = "❌ MISSING"
        
        return status
    
    def validate_config(self, config: Optional[AppConfig] = None) -> bool:
        """
        설정 유효성 검증
        
        Args:
            config: 검증할 설정 (기본값: 현재 설정)
            
        Returns:
            bool: 유효성 검증 결과
        """
        if not config:
            config = self.config
        
        try:
            # 필수 필드 검증
            assert config.database.uri, "MongoDB URI가 필요합니다"
            assert config.database.db_name, "데이터베이스 이름이 필요합니다"
            assert config.azure_openai.endpoint, "Azure OpenAI 엔드포인트가 필요합니다"
            assert config.azure_openai.deployment, "Azure OpenAI 배포 이름이 필요합니다"
            
            # URL 형식 검증
            assert config.database.uri.startswith(('mongodb://', 'mongodb+srv://')), "올바르지 않은 MongoDB URI 형식"
            assert config.azure_openai.endpoint.startswith('https://'), "올바르지 않은 Azure OpenAI 엔드포인트 형식"
            
            return True
            
        except AssertionError as e:
            raise ConfigError(f"설정 검증 실패: {e}")
        except Exception as e:
            raise ConfigError(f"설정 검증 중 오류 발생: {e}")