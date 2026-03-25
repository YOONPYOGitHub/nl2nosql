"""
goods_id 정확도 평가기
=====================
쿼리 결과에서 추출된 goods_id와 예상 goods_id를 비교하여 정확도를 계산합니다.

주요 기능:
- 쿼리 결과에서 goods_id 추출
- goods_id 집합 간 정확도 계산 (완전일치, 부분일치, 불일치)
- 다양한 평가 지표 제공
"""

from typing import List, Optional, Dict, Any
from dataset_manager import CategoryEnum


class GoodsIdEvaluator:
    """goods_id 기반 평가를 위한 유틸리티 클래스"""

    @staticmethod
    def extract_goods_ids_from_tool_results(
        tool_results: List[Dict[str, Any]],
    ) -> List[str]:
        """
        tool_results에서 goods_id를 추출합니다.

        Args:
            tool_results: 도구 실행 결과 목록

        Returns:
            추출된 goods_id 목록
        """
        goods_ids = []

        for tool_result in tool_results:
            # 도구 실행 결과에서 result 직접 확인
            if "result" in tool_result:
                result_data = tool_result["result"]

                if isinstance(result_data, dict):
                    # items 필드에서 실제 MongoDB 결과 확인
                    if "items" in result_data:
                        items = result_data["items"]

                        if isinstance(items, list) and items:
                            # 각 아이템에서 goods_id 추출
                            for item in items:
                                if isinstance(item, dict) and "goods_id" in item:
                                    goods_ids.append(str(item["goods_id"]))

        # 중복 제거 및 대소문자 정규화
        unique_goods_ids = list(set([goods_id.upper() for goods_id in goods_ids]))

        return unique_goods_ids

    @staticmethod
    def should_evaluate_goods_id(category: Optional[CategoryEnum]) -> bool:
        """
        goods_id 기반 평가를 수행해야 하는지 확인합니다.

        Args:
            category: 질문 카테고리 (CategoryEnum)

        Returns:
            goods_id 평가 수행 여부
        """
        return category == CategoryEnum.PRODUCT_SEARCH

    @staticmethod
    def calculate_goods_id_accuracy(
        expected_goods_ids: Optional[List[str]], actual_goods_ids: Optional[List[str]]
    ) -> float:
        """
        goods_id 정확도를 계산합니다.

        평가 기준:
        - 완전 일치 (정렬된 리스트가 정확히 일치): 1.0
        - 부분 일치 (일부만 일치): 일치하는 개수 / max(예상 개수, 실제 개수)
        - 불일치 (전혀 일치하지 않음): 0.0

        Args:
            expected_goods_ids: 예상 goods_id 목록
            actual_goods_ids: 실제 추출된 goods_id 목록

        Returns:
            정확도 (0.0 ~ 1.0)
        """
        # None 또는 빈 리스트 처리
        if not expected_goods_ids:
            expected_goods_ids = []
        if not actual_goods_ids:
            actual_goods_ids = []

        # 대소문자 정규화하고 오름차순 정렬
        expected_sorted = sorted([goods_id.upper() for goods_id in expected_goods_ids])
        actual_sorted = sorted([goods_id.upper() for goods_id in actual_goods_ids])

        # 둘 다 비어있는 경우
        if len(expected_sorted) == 0 and len(actual_sorted) == 0:
            return 1.0

        # 하나만 비어있는 경우
        if len(expected_sorted) == 0 or len(actual_sorted) == 0:
            return 0.0

        # 완전 일치인 경우 (정렬된 리스트 비교)
        if expected_sorted == actual_sorted:
            return 1.0

        # 부분 일치인 경우 - 교집합을 이용한 유사도 계산
        expected_set = set(expected_sorted)
        actual_set = set(actual_sorted)
        intersection = expected_set & actual_set
        union = expected_set | actual_set

        if len(union) == 0:
            return 0.0

        return len(intersection) / len(union)
