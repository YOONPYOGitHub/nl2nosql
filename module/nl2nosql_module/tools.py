"""
비동기 도구 함수 레지스트리
"""

from typing import List, Optional
from .schema import SchemaManager
from .utils import QueryUtils
from .exceptions import ToolError, QueryError


class ToolRegistry:
    """비동기 도구 함수 레지스트리"""

    def __init__(self, schema_manager: SchemaManager):
        """
        ToolRegistry 초기화

        Args:
            schema_manager: 스키마 관리자 인스턴스
        """
        self.schema_manager = schema_manager

        # 도구 스키마 정의
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": "search_products",
                    "description": "Search for Samsung products in the database with filters, sorting, and projection",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "filter_dict": {
                                "type": "object",
                                "description": "MongoDB query filter. Note: product_category is an ARRAY [Level1, Level2, Level3]. Examples: {'product_category': {'$in': ['냉장고']}}, {'product_category.0': 'IT'}, {'color': '화이트'}, {'estm_score': {'$gte': 4.0}}, {'sale_prc': {'$lte': 2000000}}. Use exact field paths.",
                                "additionalProperties": True,
                                "default": {},
                            },
                            "projection": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "List of fields to return. Use exact field paths like 'goods_id', 'goods_nm', 'model_name', 'sale_prc', 'estm_score', 'color', 'product_category'.",
                            },
                            "sort": {
                                "type": "array",
                                "items": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "minItems": 2,
                                    "maxItems": 2,
                                },
                                "description": "Sort specification as [['field', 'direction'], ...]. Direction: 'asc' or 'desc'. Example: [['estm_score', 'desc']], [['sale_prc', 'asc']]",
                            },
                            "limit": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 20,
                                "default": 5,
                                "description": "Number of results to return (1-20)",
                            },
                        },
                        "required": [],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_product_stats",
                    "description": "Get aggregated statistics about products grouped by a specific field",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "group_by": {
                                "type": "string",
                                "enum": [
                                    "product_category",
                                    "color",
                                    "model_name",
                                    "on_sale",
                                ],
                                "default": "product_category",
                                "description": "Field to group statistics by. Note: product_category is an array field [Level1, Level2, Level3], so grouping will create separate groups for each complete array combination.",
                            },
                            "match": {
                                "type": "object",
                                "description": "Optional filter to apply before grouping. Uses same format as filter_dict in search_products.",
                                "additionalProperties": True,
                            },
                            "limit": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 50,
                                "default": 10,
                                "description": "Number of groups to return (1-50)",
                            },
                        },
                        "required": [],
                    },
                },
            },
        ]

    async def search_products(
        self,
        filter_dict: Optional[dict] = None,
        projection: Optional[List[str]] = None,
        sort: Optional[List] = None,
        limit: int = 20,
    ) -> dict:
        """
        제품을 검색합니다 (비동기)

        Args:
            filter_dict: MongoDB 쿼리 필터
            projection: 반환할 필드 리스트
            sort: 정렬 명세 [['field', 'direction'], ...]
            limit: 결과 제한 수

        Returns:
            검색 결과 딕셔너리
        """
        try:
            # 스키마 정보 가져오기
            schema = await self.schema_manager.get_schema()

            aliases = schema.get("field_aliases", {}) or {}
            allowed = schema.get("allowed_projection", []) or []

            # 1) 별칭 해석
            filter_resolved = QueryUtils.resolve_aliases(filter_dict or {}, aliases)

            # 2) 프로젝션 화이트리스트 적용
            safe_projection = QueryUtils.enforce_projection(projection, allowed)

            # 3) 정렬 처리
            pymongo_sort = QueryUtils.sanitize_sort(sort, aliases)
            if not pymongo_sort:
                # Samsung 기본 정렬: 최신순 + 평점 높은 순
                pymongo_sort = [("release_date", -1), ("estm_score", -1)]

            # 4) 제한 수 검증
            limit = max(1, min(int(limit or 20), 100))

            # 5) MongoDB 쿼리 실행
            collection = self.schema_manager.products_collection

            cursor = collection.find(filter_resolved, safe_projection)

            if pymongo_sort:
                cursor = cursor.sort(pymongo_sort)

            results = await cursor.limit(limit).to_list(length=limit)

            return {
                "ok": True,
                "query": {
                    "filter_dict": filter_resolved,
                    "projection": safe_projection,
                    "sort": pymongo_sort,
                    "limit": limit,
                },
                "count": len(results),
                "items": results,
            }

        except Exception as e:
            return {
                "error": f"MongoDB 쿼리 실패: {e}",
                "query": {
                    "filter_dict": filter_dict,
                    "projection": projection,
                    "sort": sort,
                    "limit": limit,
                },
            }

    async def get_product_stats(
        self, group_by: str = "category", match: Optional[dict] = None, limit: int = 10
    ) -> dict:
        """
        제품 통계를 집계합니다 (비동기)

        Args:
            group_by: 그룹화할 필드
            match: 집계 전 적용할 필터
            limit: 결과 제한 수

        Returns:
            통계 결과 딕셔너리
        """
        try:
            # 스키마 정보 가져오기
            schema = await self.schema_manager.get_schema()

            aliases = schema.get("field_aliases", {}) or {}

            # 그룹화 필드 유효성 검증 및 별칭 해석
            resolved_group_by = QueryUtils.validate_group_by_field(group_by, schema)

            # 매치 필터 처리
            match_resolved = QueryUtils.resolve_aliases(match or {}, aliases)

            # Aggregation Pipeline 구축
            pipeline = QueryUtils.build_aggregation_pipeline(
                resolved_group_by, match_resolved if match_resolved else None, limit
            )

            # MongoDB Aggregation 실행
            collection = self.schema_manager.products_collection

            cursor = collection.aggregate(pipeline)
            results = await cursor.to_list(length=None)

            return {
                "ok": True,
                "group_by": resolved_group_by,
                "pipeline": pipeline,
                "count": len(results),
                "items": results,
            }

        except QueryError as e:
            return {"error": str(e)}
        except Exception as e:
            return {"error": f"집계 실패: {e}"}

    async def execute_tool(self, tool_name: str, **kwargs) -> dict:
        """
        도구를 실행합니다

        Args:
            tool_name: 실행할 도구 이름
            **kwargs: 도구 인수

        Returns:
            실행 결과

        Raises:
            ToolError: 지원되지 않는 도구인 경우
        """
        if tool_name == "search_products":
            return await self.search_products(**kwargs)
        elif tool_name == "get_product_stats":
            return await self.get_product_stats(**kwargs)
        else:
            raise ToolError(f"지원되지 않는 도구: {tool_name}")

    def get_tool_schemas(self) -> List[dict]:
        """도구 스키마 리스트 반환"""
        return self.tools.copy()

    def get_supported_tools(self) -> List[str]:
        """지원되는 도구 이름 리스트 반환"""
        return [tool["function"]["name"] for tool in self.tools]
