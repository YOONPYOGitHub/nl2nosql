"""
데이터셋 관리자
==============
평가용 질문 데이터 관리 및 CSV 파일 입출력을 담당합니다.

주요 기능:
- 평가용 질문 데이터 클래스 정의
- CSV 파일 로드/저장
- MongoDB 쿼리 정보 파싱
- 평가 관련 enum 정의
"""

import json
import logging
import pandas as pd
from dataclasses import dataclass, asdict
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Any

# 로거 설정
logger = logging.getLogger(__name__)


class CategoryEnum(Enum):
    """평가 카테고리 열거형"""

    PRODUCT_SEARCH = "product_search"  # 특정 모델, 또는 모델 여러 개를 찾는 경우
    STATISTICS = "statistics"  # group by 등 집계를 요청한 경우


@dataclass
class EvaluationQuestion:
    """평가용 질문 데이터 클래스"""

    id: str
    question: str
    expected_type: str  # "direct_answer", "tool_call"
    expected_answer: Optional[str] = None
    category: Optional[CategoryEnum] = None  # 🆕 CategoryEnum 타입으로 제한
    difficulty: Optional[str] = None  # "easy", "medium", "hard"
    # 🆕 goods_id 필드 추가 (평가 기준용)
    goods_id: Optional[List[str]] = None
    # 🆕 MongoDB 쿼리 관련 필드 추가
    expected_query_filter: Optional[Dict[str, Any]] = None


class EvaluationDatasetManager:
    """평가 데이터셋 관리 클래스"""

    def __init__(self, dataset_path: Optional[str] = None):
        self.dataset_path = Path(dataset_path) if dataset_path else None
        self.questions: List[EvaluationQuestion] = []

    def load_from_csv(self, csv_path: str) -> List[EvaluationQuestion]:
        """CSV 파일에서 평가 데이터셋 로드"""
        questions = []
        try:
            df = pd.read_csv(csv_path)
            required_columns = ["id", "question", "expected_type"]

            if not all(col in df.columns for col in required_columns):
                raise ValueError(f"CSV must contain columns: {required_columns}")

            for _, row in df.iterrows():
                # 🆕 goods_id 파싱
                goods_id = None
                try:
                    if pd.notna(row.get("goods_id")):
                        goods_id_str = str(row["goods_id"]).strip()
                        # 배열 형태 파싱: ['a', 'b'] 또는 ['a'|'b'] 형태
                        if goods_id_str.startswith("[") and goods_id_str.endswith("]"):
                            # 대괄호 제거
                            content = goods_id_str[1:-1].strip()
                            if "|" in content:
                                # ['a'|'b'] 형태
                                goods_id = [
                                    item.strip().strip("'\"")
                                    for item in content.split("|")
                                ]
                            else:
                                # ['a', 'b'] 형태 또는 ['a'] 형태
                                goods_id = [
                                    item.strip().strip("'\" ,")
                                    for item in content.split(",")
                                    if item.strip()
                                ]
                        else:
                            # 단순 문자열인 경우 리스트로 변환
                            goods_id = [goods_id_str]
                except (ValueError, AttributeError):
                    pass

                # 🆕 카테고리 파싱 (CategoryEnum으로 변환)
                category = None
                try:
                    if pd.notna(row.get("category")):
                        category_str = str(row["category"]).strip().lower()
                        # CategoryEnum에서 일치하는 값 찾기
                        for cat_enum in CategoryEnum:
                            if cat_enum.value == category_str:
                                category = cat_enum
                                break
                        if category is None:
                            logger.warning(
                                f"⚠️ 알 수 없는 카테고리: {row['category']} (질문 ID: {row['id']})"
                            )
                except (ValueError, AttributeError):
                    logger.error(
                        f"❌ 카테고리 파싱 실패: {row.get('category')} (질문 ID: {row['id']})"
                    )

                # 🆕 MongoDB 쿼리 관련 필드 파싱
                expected_query_filter = None

                # JSON 문자열로 저장된 경우 파싱
                try:
                    if pd.notna(row.get("expected_query_filter")):
                        expected_query_filter = json.loads(
                            str(row["expected_query_filter"])
                        )
                except (json.JSONDecodeError, ValueError):
                    logger.error(
                        f"❌ MongoDB 쿼리 필드 파싱 실패: {row.get('expected_query_filter')} (질문 ID: {row['id']})"
                    )

                question = EvaluationQuestion(
                    id=str(row["id"]),
                    question=str(row["question"]),
                    expected_type=str(row["expected_type"]),
                    expected_answer=row.get("expected_answer"),
                    category=category,  # 🆕 CategoryEnum 타입 사용
                    difficulty=row.get("difficulty", "medium"),
                    # 🆕 goods_id 필드 추가
                    goods_id=goods_id,
                    # 🆕 MongoDB 쿼리 관련 필드 추가
                    expected_query_filter=expected_query_filter,
                )
                questions.append(question)

            self.questions = questions
            logger.info(f"✅ 평가 데이터셋 로드 완료: {len(questions)}개 질문")
            return questions

        except Exception as e:
            logger.error(f"❌ 데이터셋 로드 실패: {e}")
            return []

    def save_to_csv(self, output_path: str):
        """평가 데이터셋을 CSV 파일로 저장"""
        try:
            df = pd.DataFrame([asdict(q) for q in self.questions])
            df.to_csv(output_path, index=False, encoding="utf-8")
            logger.info(f"✅ 데이터셋 저장 완료: {output_path}")
        except Exception as e:
            logger.error(f"❌ 데이터셋 저장 실패: {e}")
