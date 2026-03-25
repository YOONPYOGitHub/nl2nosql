"""
답변 유사도 계산기
=================
LLM 기반 의미적 답변 평가 도구입니다.

주요 기능:
- LLM을 활용한 의미적 유사도 평가
- 내용 완성도, 정보 정밀도, 전반적 품질 평가
"""

import json
import re
from typing import Dict

from openai import AsyncAzureOpenAI
from openai.types.chat import ChatCompletionUserMessageParam, ChatCompletion


class AnswerSimilarityCalculator:
    """LLM 기반 의미적 답변 평가기"""

    @staticmethod
    def _extract_response_text(result: ChatCompletion) -> str:
        """결과에서 응답 텍스트 추출"""
        return result.choices[0].message.content or ""

    @staticmethod
    def _extract_metrics_from_json(json_data: dict) -> dict:
        """지표 값들을 JSON에서 추출하고 가중 평균 계산"""
        semantic_accuracy = float(json_data.get("semantic_accuracy", 0.0))
        content_completeness = float(json_data.get("content_completeness", 0.0))
        information_precision = float(json_data.get("information_precision", 0.0))

        # 가중 평균 계산
        overall_quality = (
            semantic_accuracy * 0.4
            + content_completeness * 0.3
            + information_precision * 0.3
        )

        return {"similarity": overall_quality}

    @staticmethod
    def _try_json_object_extraction(response_text: str) -> dict | None:
        """정규식으로 JSON 객체 추출 시도"""
        try:
            json_match = re.search(
                r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", response_text, re.DOTALL
            )
            if json_match:
                json_str = json_match.group()
                return json.loads(json_str)
        except (json.JSONDecodeError, AttributeError):
            pass
        return None

    @staticmethod
    def _try_full_json_parsing(response_text: str) -> dict | None:
        """전체 응답을 JSON으로 파싱 시도"""
        try:
            return json.loads(response_text.strip())
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _try_regex_extraction(response_text: str) -> dict | None:
        """정규식으로 직접 숫자 패턴 추출"""
        accuracy_match = re.search(
            r'semantic_accuracy["\s]*:[\s]*([0-9.]+)', response_text
        )
        completeness_match = re.search(
            r'content_completeness["\s]*:[\s]*([0-9.]+)', response_text
        )
        precision_match = re.search(
            r'information_precision["\s]*:[\s]*([0-9.]+)', response_text
        )

        if accuracy_match and completeness_match and precision_match:
            return {
                "semantic_accuracy": float(accuracy_match.group(1)),
                "content_completeness": float(completeness_match.group(1)),
                "information_precision": float(precision_match.group(1)),
            }
        return None

    @staticmethod
    def _parse_llm_response(response_text: str) -> dict:
        """다양한 방법으로 LLM 응답을 파싱하여 지표 추출"""
        if not response_text:
            return {"similarity": 0.5}

        # 1차: JSON 객체 추출 시도
        json_data = AnswerSimilarityCalculator._try_json_object_extraction(
            response_text
        )
        if json_data:
            return AnswerSimilarityCalculator._extract_metrics_from_json(json_data)

        # 2차: 전체 JSON 파싱 시도
        json_data = AnswerSimilarityCalculator._try_full_json_parsing(response_text)
        if json_data:
            return AnswerSimilarityCalculator._extract_metrics_from_json(json_data)

        # 3차: 정규식 패턴 추출
        json_data = AnswerSimilarityCalculator._try_regex_extraction(response_text)
        if json_data:
            return AnswerSimilarityCalculator._extract_metrics_from_json(json_data)

        # 모든 방법 실패 시 기본값 반환
        return {"similarity": 0.5}

    @staticmethod
    def _create_evaluation_prompt(expected: str, actual: str) -> str:
        """평가를 위한 프롬프트 생성"""
        return f"""다음 두 답변을 비교하여 평가해주세요.

예상 답변: "{expected}"
실제 답변: "{actual}"

3가지 기준으로 0.0~1.0 점수를 매기세요:
- semantic_accuracy: 의미가 얼마나 일치하는가?
- content_completeness: 필요한 정보가 모두 포함되었는가? 
- information_precision: 정확하고 불필요한 정보가 없는가?

반드시 아래 JSON 형식으로만 답변하세요:
{{
"semantic_accuracy": [0.0에서 1.0 사이의 실제 점수],
"content_completeness": [0.0에서 1.0 사이의 실제 점수],
"information_precision": [0.0에서 1.0 사이의 실제 점수]
}}"""

    @staticmethod
    async def semantic_similarity_evaluation(
        client: AsyncAzureOpenAI,
        deployment: str,
        enable_llm_evaluation: bool,
        expected: str,
        actual: str,
    ) -> Dict[str, float]:
        """LLM을 활용한 의미적 유사도 평가 - 리팩토링된 버전"""
        # 🆕 LLM 평가 비활성화 시 기본값 반환
        if not enable_llm_evaluation:
            return {"similarity": 0.5}  # LLM 평가 비활성화 시 기본값

        # 기본 유효성 검사
        if not expected or not actual:
            return {"similarity": 0.0}

        try:
            # LLM 평가 요청
            evaluation_prompt = AnswerSimilarityCalculator._create_evaluation_prompt(
                expected, actual
            )
            messages = ChatCompletionUserMessageParam(
                role="user", content=evaluation_prompt
            )
            result = await client.chat.completions.create(
                model=deployment,
                messages=[messages],
                max_completion_tokens=4000,
            )

            # 응답 텍스트 추출
            response_text = AnswerSimilarityCalculator._extract_response_text(result)

            # 응답 파싱 및 지표 계산
            return AnswerSimilarityCalculator._parse_llm_response(response_text)

        except Exception:
            # LLM 평가 오류 발생
            return {"similarity": 0.5}
