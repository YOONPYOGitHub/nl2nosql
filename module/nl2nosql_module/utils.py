"""
쿼리 처리 유틸리티 함수들
"""

from typing import Dict, Any, List, Optional, Union, Tuple
from .exceptions import QueryError

class QueryUtils:
    """MongoDB 쿼리 처리를 위한 유틸리티 클래스"""
    
    @staticmethod
    def resolve_aliases_key(key: str, aliases: dict) -> str:
        """
        단일 키를 별칭 딕셔너리를 사용하여 정규 필드 경로로 해석
        
        Args:
            key: 해석할 키
            aliases: 별칭 딕셔너리
            
        Returns:
            해석된 필드 경로
        """
        if not isinstance(key, str):
            return key
        return aliases.get(key, key)
    
    @staticmethod
    def resolve_aliases(filter_dict: Optional[Dict[str, Any]], aliases: dict) -> Dict[str, Any]:
        """
        필터 딕셔너리의 키들을 별칭 딕셔너리를 사용하여 해석
        
        Args:
            filter_dict: 해석할 필터 딕셔너리
            aliases: 별칭 딕셔너리
            
        Returns:
            키가 해석된 필터 딕셔너리
        """
        if not filter_dict:
            return {}
            
        return {
            QueryUtils.resolve_aliases_key(k, aliases): v 
            for k, v in filter_dict.items()
        }
    
    @staticmethod
    def enforce_projection(
        user_projection: Optional[Union[Dict[str, int], List[str]]], 
        allowed_fields: List[str]
    ) -> Dict[str, int]:
        """
        프로젝션을 허용된 필드 화이트리스트에 맞춰 강제 적용
        
        Args:
            user_projection: 사용자 프로젝션 (딕셔너리 또는 리스트)
            allowed_fields: 허용된 필드 리스트
            
        Returns:
            안전한 프로젝션 딕셔너리
        """
        allowed_set = set(allowed_fields or [])
        
        # 허용된 필드가 없으면 _id만 제외
        if not allowed_set:
            return {"_id": 0}
        
        projection = {}
        
        if isinstance(user_projection, list):
            # 리스트 형태의 프로젝션
            projection = {field: 1 for field in user_projection if field in allowed_set}
        elif isinstance(user_projection, dict):
            # 딕셔너리 형태의 프로젝션
            projection = {field: 1 for field in user_projection.keys() if field in allowed_set}
        else:
            # 기본 프로젝션 (Samsung 필드)
            default_fields = [
                "goods_id", "goods_nm", "model_name", "product_category", "color", 
                "sale_prc", "estm_score", "review_num", "on_sale", "release_date"
            ]
            projection = {field: 1 for field in default_fields if field in allowed_set}
        
        # 항상 _id 제외
        projection["_id"] = 0
        return projection
    
    @staticmethod
    def sanitize_sort(
        sort_list: Optional[List], 
        aliases: dict
    ) -> List[Tuple[str, int]]:
        """
        정렬 명세를 PyMongo 형식으로 변환하고 별칭 해석
        
        Args:
            sort_list: [["field", "asc|desc"], ...] 형식의 정렬 리스트
            aliases: 별칭 딕셔너리
            
        Returns:
            PyMongo 형식의 정렬 튜플 리스트
        """
        if not sort_list:
            return []
        
        result = []
        for item in sort_list:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                field = QueryUtils.resolve_aliases_key(item[0], aliases)
                direction = -1 if str(item[1]).lower() == "desc" else 1
                result.append((field, direction))
        
        return result
    
    @staticmethod
    def validate_group_by_field(
        group_by: str, 
        schema: dict
    ) -> str:
        """
        그룹화 필드의 유효성을 검증하고 별칭을 해석
        
        Args:
            group_by: 그룹화할 필드
            schema: 스키마 정보
            
        Returns:
            해석된 그룹화 필드
            
        Raises:
            QueryError: 지원되지 않는 필드인 경우
        """
        # field_aliases 처리: List 값을 flatten하여 모든 경로 포함
        raw_aliases = schema.get("field_aliases", {}) or {}
        aliases = {}
        alias_values_list = []
        
        for key, value in raw_aliases.items():
            if isinstance(value, list):
                # List인 경우: 모든 경로를 alias_values에 추가
                alias_values_list.extend(value)
                # aliases dict에는 첫번째 값만 저장 (resolve_aliases_key 호환)
                aliases[key] = value[0] if value else None
            else:
                aliases[key] = value
                alias_values_list.append(value)
        
        alias_values = set(alias_values_list)
        allowed = set(schema.get("allowed_projection", []) or [])
        # 새 버전: sample_values는 제품군별 구조이므로 sample_keys 사용 안 함
        top_fields = set(schema.get("top_level_fields", []) or [])
        
        # 별칭 해석
        resolved_field = QueryUtils.resolve_aliases_key(group_by, aliases)
        
        # 안전성 검증 (배열 인덱스 접근도 지원)
        is_valid = (
            (resolved_field in allowed) or
            (resolved_field in alias_values) or
            # 배열 필드 인덱스 접근 (예: product_category.0, product_category.1, product_category.2)
            (resolved_field.replace('.0', '').replace('.1', '').replace('.2', '') in top_fields) or
            any(
                resolved_field.startswith(field) or field.startswith(resolved_field) 
                for field in allowed
            ) or
            any(
                resolved_field.startswith(field) or field.startswith(resolved_field) 
                for field in top_fields
            )
        )
        
        if not is_valid:
            raise QueryError(f"지원되지 않는 그룹화 필드: {resolved_field}")
        
        return resolved_field
    
    @staticmethod
    def build_aggregation_pipeline(
        group_by: str,
        match_filter: Optional[Dict[str, Any]] = None,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """
        MongoDB Aggregation Pipeline 구축
        
        Args:
            group_by: 그룹화할 필드
            match_filter: 매칭 필터
            limit: 결과 제한 수
            
        Returns:
            Aggregation Pipeline
        """
        pipeline = []
        
        # $match 스테이지 (필터가 있는 경우)
        if match_filter:
            pipeline.append({"$match": match_filter})
        
        # $group 스테이지
        pipeline.append({
            "$group": {
                "_id": f"${group_by}",
                "count": {"$sum": 1}
            }
        })
        
        # $sort 스테이지 (개수 기준 내림차순)
        pipeline.append({"$sort": {"count": -1}})
        
        # $limit 스테이지
        pipeline.append({"$limit": max(1, min(int(limit or 10), 100))})
        
        return pipeline