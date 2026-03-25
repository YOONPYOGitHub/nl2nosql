"""
MongoDB 쿼리 필터 조건 유사도 계산기
================================
MongoDB 쿼리의 필터 조건(where절) 유사도를 계산하는 간단한 도구입니다.

주요 기능:
- JSON 직렬화 기반 단순 비교
- 완전 일치: 1.0, 부분 일치: 0.5, 전혀 다름: 0.0
"""

import json
from typing import Dict


class MongoQuerySimilarityCalculator:
    """MongoDB 쿼리 필터 조건 유사도 계산기"""

    @staticmethod
    def calculate_filter_similarity(
        expected_filter: Dict, actual_filter: Dict
    ) -> float:
        """
        필터 조건 유사도 계산 (JSON 직렬화 + Jaccard Similarity)

        채점 기준:
        1. 완전 일치: 1.0 (JSON 직렬화 후 동일)
        2. 부분 일치: Jaccard Similarity 계산
        """
        if not expected_filter and not actual_filter:
            return 1.0
        if not expected_filter or not actual_filter:
            return 0.0

        # JSON 직렬화로 정규화 (키 정렬)
        expected_json = json.dumps(expected_filter, sort_keys=True)
        actual_json = json.dumps(actual_filter, sort_keys=True)

        # 완전 일치
        if expected_json == actual_json:
            return 1.0

        # Jaccard Similarity 계산
        return MongoQuerySimilarityCalculator._calculate_jaccard_similarity(
            expected_filter, actual_filter
        )

    @staticmethod
    def _calculate_jaccard_similarity(
        expected_filter: Dict, actual_filter: Dict
    ) -> float:
        """Jaccard Similarity 계산 (키-값 쌍 기준)"""

        def extract_key_value_pairs(obj: Dict, prefix: str = "") -> set:
            """중첩된 딕셔너리에서 모든 키-값 쌍을 평면화하여 추출"""
            pairs = set()

            if isinstance(obj, dict):
                for key, value in obj.items():
                    current_key = f"{prefix}.{key}" if prefix else key

                    if isinstance(value, dict):
                        # 중첩 객체는 재귀적으로 처리
                        pairs.update(extract_key_value_pairs(value, current_key))
                    else:
                        # 기본 값은 (키, 값) 쌍으로 저장
                        pairs.add((current_key, json.dumps(value, sort_keys=True)))

            return pairs

        # 각 필터에서 키-값 쌍 추출
        expected_pairs = extract_key_value_pairs(expected_filter)
        actual_pairs = extract_key_value_pairs(actual_filter)

        # Jaccard Similarity = |교집합| / |합집합|
        intersection = expected_pairs.intersection(actual_pairs)
        union = expected_pairs.union(actual_pairs)

        if not union:
            return 1.0  # 둘 다 빈 집합이면 완전 일치

        return len(intersection) / len(union)
