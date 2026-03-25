"""
NL2NoSQL Reflection Module

도구 호출의 품질을 평가하고 개선하는 Reflection 시스템.
Multi-Perspective Validation과 Self-Refine 패턴을 사용합니다.
"""

import json
from typing import List, Dict, Tuple, Any, TYPE_CHECKING
from openai import AsyncAzureOpenAI

if TYPE_CHECKING:
    from .schema import SchemaManager


class NL2NoSQLReflector:
    """
    도구 호출 품질 검증 및 개선
    
    기능:
    1. Multi-Perspective Validation: 4가지 관점에서 품질 평가
       - Intent Alignment: 사용자 의도와 일치하는가?
       - Parameter Correctness: 파라미터가 올바른가?
       - Logic Consistency: 논리적으로 일관된가?
       - Result Validity: 결과가 타당한가?
    
    2. Self-Refine: 품질 피드백을 기반으로 도구 호출 개선
    """
    
    def __init__(
        self, 
        aoai_client: AsyncAzureOpenAI,
        reflection_model: str,
        quality_threshold: float,
        schema_manager: "SchemaManager"
    ):
        """
        NL2NoSQLReflector 초기화
        
        Args:
            aoai_client: Azure OpenAI 클라이언트
            reflection_model: Reflection용 모델 이름
            quality_threshold: Reflection 트리거 임계값 (0.0 ~ 1.0)
            schema_manager: 스키마 매니저 (sample_docs 조회용)
        """
        self.aoai_client = aoai_client
        self.reflection_model = reflection_model
        self.quality_threshold = quality_threshold
        self.schema_manager = schema_manager
    
    async def should_trigger_reflection(
        self,
        question: str,
        tool_calls: List[dict],
        tool_results: List[dict]
    ) -> Tuple[bool, str, float, Dict[str, float]]:
        """
        도구 호출의 품질을 평가하여 Reflection 필요 여부 판단
        
        Multi-Perspective Validation:
        - 4가지 관점에서 개별 평가 (각 0.0 ~ 1.0)
        - 평균 점수가 threshold 이하면 reflection 트리거
        
        Args:
            question: 사용자 질문
            tool_calls: 도구 호출 목록
            tool_results: 도구 실행 결과 목록
            
        Returns:
            (needs_reflection, feedback_reason, overall_score, perspective_scores)
        """
        try:
            # Multi-Perspective 평가
            perspectives = await self._evaluate_multi_perspectives(
                question, tool_calls, tool_results
            )
            
            # 전체 점수 계산 (평균)
            overall_score = sum(perspectives.values()) / len(perspectives)
            
            # Reflection 필요 여부 판단 (threshold 이하면 트리거)
            needs_reflection = overall_score <= self.quality_threshold
            
            # 피드백 생성
            feedback = self._generate_feedback(perspectives, overall_score)
            
            return (needs_reflection, feedback, overall_score, perspectives)
            
        except Exception as e:
            # 평가 실패 시 안전하게 reflection 스킵
            return (False, f"품질 평가 실패: {str(e)}", 1.0, {})
    
    async def reflect_and_refine(
        self,
        question: str,
        original_tool_calls: List[dict],
        quality_feedback: str,
        tool_results: List[dict]
    ) -> Dict[str, Any]:
        """
        품질 피드백을 기반으로 도구 호출 개선 (Self-Refine)
        
        **Graceful Degradation (항상 대안 제공)**
        - 불가능한 요청도 유사한 대안으로 재작성
        - "처리 불가" 대신 "요청하신 조건은 없지만 이런 대안이 있습니다" 스타일
        - 사용자 친화적인 fallback 전략 (제품, 기능, 조건 등 처리)
        
        Args:
            question: 사용자 질문
            original_tool_calls: 원래 도구 호출 목록
            quality_feedback: 품질 평가 피드백
            tool_results: 원래 도구 실행 결과
            
        Returns:
            {
                "action": "refine" | "alternative_suggestion" | "fallback",
                "corrected_tool_calls": [...],  # 개선된 쿼리
                "explanation": "설명",  # action="alternative_suggestion"일 때
                "user_message": "사용자에게 보여줄 메시지"  # action="alternative_suggestion"일 때
            }
        """
        try:
            prompt = await self._build_refine_prompt(
                question, original_tool_calls, quality_feedback, tool_results
            )
            
            response = await self.aoai_client.chat.completions.create(
                model=self.reflection_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert in MongoDB query refinement. "
                                 "Decide if the request is impossible or can be fixed."
                    },
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                max_completion_tokens=2000
            )
            
            result = json.loads(response.choices[0].message.content)
            action = result.get("action", "fallback")
            
            # 대안 제안 (불가능한 요청을 유사 제품으로 변환)
            if action == "alternative_suggestion":
                alternative_calls = result.get("alternative_tool_calls", [])
                
                if not alternative_calls or len(alternative_calls) == 0:
                    # 대안도 없으면 원본 유지
                    return {
                        "action": "fallback",
                        "corrected_tool_calls": original_tool_calls,
                        "explanation": "No alternative available"
                    }
                
                return {
                    "action": "alternative_suggestion",
                    "corrected_tool_calls": alternative_calls,
                    "explanation": result.get("explanation", "Suggested alternative products"),
                    "user_message": result.get("user_message", "요청하신 기능은 없지만 유사한 제품을 추천드립니다"),
                    "original_intent": result.get("original_intent", ""),
                    "alternative_features": result.get("alternative_features", [])
                }
            
            # 직접 개선 가능한 경우
            elif action == "refine":
                corrected_calls = result.get("corrected_tool_calls", [])
                
                if not corrected_calls or len(corrected_calls) == 0:
                    return {
                        "action": "fallback",
                        "corrected_tool_calls": original_tool_calls,
                        "explanation": "No improvements possible"
                    }
                
                return {
                    "action": "refine",
                    "corrected_tool_calls": corrected_calls,
                    "changes_made": result.get("changes_made", []),
                    "rationale": result.get("rationale", "")
                }
            
            # 기본값: fallback
            else:
                return {
                    "action": "fallback",
                    "corrected_tool_calls": original_tool_calls,
                    "explanation": "Using original query"
                }
            
        except Exception as e:
            # 개선 실패 시 원래 도구 호출 유지
            return {
                "action": "fallback",
                "corrected_tool_calls": original_tool_calls,
                "explanation": f"Reflection failed: {str(e)}"
            }
    
    # ========================================================================
    # Internal Methods: Multi-Perspective Evaluation
    # ========================================================================
    
    async def _evaluate_multi_perspectives(
        self,
        question: str,
        tool_calls: List[dict],
        tool_results: List[dict]
    ) -> Dict[str, float]:
        """
        4가지 관점에서 품질 평가
        
        Returns:
            {
                "intent_alignment": 0.0 ~ 1.0,
                "parameter_correctness": 0.0 ~ 1.0,
                "logic_consistency": 0.0 ~ 1.0,
                "result_validity": 0.0 ~ 1.0
            }
        """
        prompt = await self._build_evaluation_prompt(question, tool_calls, tool_results)
        
        response = await self.aoai_client.chat.completions.create(
            model=self.reflection_model,
            messages=[
                {
                    "role": "system",
                    "content": "You are a STRICT quality evaluator for MongoDB tool calls on a Samsung product database. "
                             "Evaluate from multiple perspectives and provide scores. "
                             "You must be especially strict about SEMANTIC FEASIBILITY: "
                             "if the user asks for attributes that don't exist for a product category "
                             "(e.g., battery life for refrigerators, wireless charging for appliances), "
                             "the scores must be LOW even if the query returned results. "
                             "Returning irrelevant results is worse than returning nothing."
                },
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"},
            max_completion_tokens=1000
        )
        
        result = json.loads(response.choices[0].message.content)
        
        # 기본값 설정 (평가 실패 시)
        perspectives = {
            "intent_alignment": result.get("intent_alignment", 0.8),
            "parameter_correctness": result.get("parameter_correctness", 0.8),
            "logic_consistency": result.get("logic_consistency", 0.8),
            "result_validity": result.get("result_validity", 0.8)
        }
        
        # 점수 범위 검증 (0.0 ~ 1.0)
        for key in perspectives:
            perspectives[key] = max(0.0, min(1.0, float(perspectives[key])))
        
        return perspectives
    
    async def _build_evaluation_prompt(
        self,
        question: str,
        tool_calls: List[dict],
        tool_results: List[dict]
    ) -> str:
        """Multi-Perspective 평가용 프롬프트 생성 (제품 데이터 구조 포함)"""
        
        # 도구 호출 정보 포맷
        tool_calls_str = json.dumps(tool_calls, indent=2, ensure_ascii=False)
        
        # 결과 정보 포맷 (실제 반환된 아이템 일부 포함)
        results_summary = []
        for tr in tool_results:
            result_data = tr.get("result", {})
            if isinstance(result_data, dict):
                items = result_data.get("items", [])
                count = result_data.get("count", len(items))
                entry = {
                    "function": tr.get("function_name"),
                    "success": tr.get("success", False),
                    "count": count
                }
                # 실제 반환된 아이템 샘플 포함 (최대 2개)
                if items:
                    sample_items = []
                    for item in items[:2]:
                        trimmed = {k: v for k, v in item.items() if k != "_id"}
                        sample_items.append(trimmed)
                    entry["sample_items"] = sample_items
                results_summary.append(entry)
            else:
                results_summary.append({
                    "function": tr.get("function_name"),
                    "success": tr.get("success", False),
                    "result": str(result_data)[:500]
                })
        
        results_str = json.dumps(results_summary, indent=2, ensure_ascii=False)
        
        # 제품군별 실제 데이터 구조를 가져와서 평가에 활용
        sample_docs = await self.schema_manager.get_sample_values()
        sample_docs_section = self.schema_manager.format_sample_docs_for_prompt(sample_docs)
        
        prompt = f"""
Evaluate the quality of MongoDB tool calls from FOUR perspectives.

**User Question:**
{question}

**Tool Calls:**
{tool_calls_str}

**Tool Results (with sample items):**
{results_str}

{sample_docs_section}

**Evaluation Criteria:**

1. **Intent Alignment (의도 일치성):**
   - Does the tool call match the user's ACTUAL intent?
   - Are the right tools being called?
   - Score: 0.0 (completely misaligned) to 1.0 (perfectly aligned)

2. **Parameter Correctness (파라미터 정확성):**
   - Are filter_dict, sort, projection parameters correct?
   - Are field names and values accurate for the TARGET product type?
   - Check the sample documents above: does the queried field ACTUALLY EXIST in that product type?
   - Score: 0.0 (all wrong) to 1.0 (all correct)

3. **Logic Consistency (논리적 일관성):**
   - Is the query logic sound?
   - Are there any contradictions or impossible combinations?
   - **CRITICAL: Does the user ask for features/attributes that DON'T EXIST for the product category?**
     Examples of IMPOSSIBLE requests (score should be LOW):
     - "배터리 수명이 긴 냉장고" → 냉장고에는 배터리가 없음
     - "무선 충전 되는 냉장고" → 냉장고에는 무선 충전이 없음
     - "냉장 기능 있는 청소기" → 청소기에는 냉장 기능이 없음
     - "화면 큰 세탁기" → 세탁기에는 디스플레이 화면이 없음
   - If the user asks for attributes that don't exist for that product type, this is a MAJOR logic error
   - Score: 0.0 (illogical) to 1.0 (perfectly logical)

4. **Result Validity (결과 타당성):**
   - Do the returned items actually satisfy the user's intent?
   - Look at sample_items: do they contain the features the user asked for?
   - If results were returned but they DON'T actually have the requested attributes, score LOW
   - If the query ignored impossible criteria and just returned generic results, score LOW
   - Score: 0.0 (invalid) to 1.0 (valid)

**IMPORTANT - Semantic Feasibility Check:**
Before scoring, verify that the user's request is SEMANTICALLY POSSIBLE:
- Check if the requested features/attributes actually exist for the product category
- Refer to the sample documents above to see which fields each product type actually has
- If the request combines incompatible product types or asks for impossible features,
  ALL scores should be LOW (especially logic_consistency and result_validity)
- Returning results that don't match the user's actual criteria is WORSE than returning 0 results

**Output Format (JSON):**
{{
  "intent_alignment": 0.0-1.0,
  "parameter_correctness": 0.0-1.0,
  "logic_consistency": 0.0-1.0,
  "result_validity": 0.0-1.0,
  "issues": ["issue1", "issue2", ...],
  "summary": "brief evaluation summary"
}}

**Important:**
- Be STRICT about semantic feasibility - impossible requests must get low scores
- Don't be fooled by high result counts - check if results actually satisfy the user's intent
- Consider MongoDB query best practices
- Focus on actual problems, not minor style issues
"""
        
        return prompt
    
    async def _build_refine_prompt(
        self,
        question: str,
        original_calls: List[dict],
        feedback: str,
        tool_results: List[dict]
    ) -> str:
        """Self-Refine용 프롬프트 생성 (제품군별 실제 데이터 구조 포함)"""
        
        original_str = json.dumps(original_calls, indent=2, ensure_ascii=False)
        results_str = json.dumps(
            [{"function": tr.get("function_name"), "result": tr.get("result", {})} 
             for tr in tool_results],
            indent=2, 
            ensure_ascii=False
        )
        
        # TTL 캐시된 sample_docs 가져오기 (5분마다 자동 갱신)
        sample_docs = await self.schema_manager.get_sample_values()
        
        # 제품군별 샘플 문서를 프롬프트에 포함 (schema_manager의 공통 메서드 사용)
        sample_docs_section = self.schema_manager.format_sample_docs_for_prompt(sample_docs)
        
        prompt = f"""
You are a MongoDB query refinement expert. **First, decide if the request is POSSIBLE or IMPOSSIBLE.**

**User Question:**
{question}

**Original Tool Calls (with issues):**
{original_str}

**Quality Issues Identified:**
{feedback}

**Original Results:**
{results_str}

{sample_docs_section}

**Decision Process:**

1. **Check if RESULT is ZERO (0 items found):**
   - If the query returned 0 results, try RELAXING constraints
   - Remove the most restrictive filter (e.g., price range, specific feature)
   - Keep the main category/intent
   - Return action="alternative_suggestion" with relaxed query
   
   **Strategy for 0 results:**
   - "저렴한 + 프리미엄 기능" → Remove "저렴한", keep "프리미엄 기능"
   - "가격 100만원 이하 + 특정 스펙" → Remove price constraint, keep spec
   - Always explain which constraint was relaxed

2. **Check if ALTERNATIVE SUGGESTION is needed:**
   - Does the user ask for a field that doesn't exist? (e.g., "battery life" for refrigerators)
   - Does the user mix incompatible categories? (e.g., "vacuum with refrigeration")
   
   If YES → Find SIMILAR features and return action="alternative_suggestion"
   
   **Strategy:**
   - Don't just say "impossible" - always suggest alternatives!
   - Example: "battery refrigerator" → "energy efficient refrigerator"
   - Example: "vacuum with refrigeration" → Show vacuums OR refrigerators with explanation
   
3. **Check if request is DIRECTLY FIXABLE:**
   - Are there only minor errors? (wrong field name, wrong operator)
   - Can we fix without changing user intent?
   
   If YES → Return action="refine"
   
4. **Otherwise:**
   → Return action="fallback" (use original query)

**Output Format (JSON):**

**Example 1: 0 results (relax constraints):**
{{
  "action": "alternative_suggestion",
  "alternative_tool_calls": [
    {{
      "function_name": "search_products",
      "arguments": {{
        "filter_dict": {{"product_category": "세탁기", "spec.스마트 기능.WiFi": "지원"}},
        "sort": [["estm_score", "desc"]],
        "limit": 10
      }}
    }}
  ],
  "explanation": "저렴한 가격대에서는 프리미엄 기능이 있는 제품이 없어 가격 제약을 제거했습니다.",
  "user_message": "가격대를 제한하지 않고 프리미엄 기능(WiFi, Bixby 등)이 있는 삼성 세탁기를 추천드립니다.",
  "original_intent": "affordable + premium features",
  "alternative_features": ["WiFi", "Bixby", "AI 비전 인사이드"]
}}

**Example 2: Impossible field (suggest similar):**
{{
  "action": "alternative_suggestion",
  "alternative_tool_calls": [
    {{
      "function_name": "search_products",
      "arguments": {{
        "filter_dict": {{"product_category": "냉장고", "spec.성능.소비효율등급": {{"$regex": "^1"}}}},
        "sort": [["estm_score", "desc"]],
        "limit": 10
      }}
    }}
  ],
  "explanation": "냉장고에는 배터리가 없습니다. 대신 에너지 효율이 좋은 제품을 찾았습니다.",
  "user_message": "냉장고에는 배터리가 없고 무선 충전 기능도 지원하지 않지만, 에너지 효율이 우수한 삼성 냉장고를 추천드립니다. 전기료 절감과 친환경적인 사용이 가능합니다.",
  "original_intent": "battery life, wireless charging",
  "alternative_features": ["소비효율등급1등급"]
}}

**CRITICAL RULES - Real Database Schema:**

**MOST IMPORTANT - product_category Structure:**
- product_category is an ARRAY: ["Level1", "Level2", "Level3"]
- Examples: ["생활가전", "냉장고", "비스포크"], ["IT", "TV", "QLED"]
- CORRECT: {{"product_category": "냉장고"}} (matches any level in array)
- CORRECT: {{"product_category": "TV"}} (matches any level)
- **ALWAYS use simple string match for product_category!**

**Actual Field Paths (from MongoDB):**
- Smart Features: "spec.스마트 기능.WiFi", "spec.스마트 기능.SmartThings", "spec.스마트 기능.Bixby 지원"
- Energy: "spec.성능.소비효율등급" OR "spec.기본 사양.에너지 소비효율 등급" OR "spec.기본 사양.에너지 효율등급"
  - Use $or: {{"$or": [{{"spec.성능.소비효율등급": {{"$regex": "^1"}}}}, {{"spec.기본 사양.에너지 소비효율 등급": {{"$regex": "^1"}}}}, {{"spec.기본 사양.에너지 효율등급": {{"$regex": "^1"}}}}]}}
- Display Size: "spec.기본 사양.화면 크기" OR "spec.디스플레이.화면 크기"
  - Use $or: {{"$or": [{{"spec.기본 사양.화면 크기": {{"$regex": "인치"}}}}, {{"spec.디스플레이.화면 크기": {{"$regex": "인치"}}}}]}}
- Resolution: "spec.디스플레이.해상도" OR "spec.기본 사양.해상도"
  - Use $or: {{"$or": [{{"spec.디스플레이.해상도": "4K"}}, {{"spec.기본 사양.해상도": "4K"}}]}}
- Capacity: "spec.기본 사양.용량" OR "spec.용량.총 용량"
  - Use $or: {{"$or": [{{"spec.기본 사양.용량": {{"$regex": "L"}}}}, {{"spec.용량.총 용량": {{"$regex": "L"}}}}]}}
- Battery: "spec.배터리.용량" OR "spec.기본 사양.배터리"
  - Use $or: {{"$or": [{{"spec.배터리.용량": {{"$regex": "mAh"}}}}, {{"spec.기본 사양.배터리": {{"$regex": "mAh"}}}}]}}
- Color: "color" (values: "블랙", "화이트", "베이지", etc.)
- Price: "sale_prc" (numeric)
- Rating: "estm_score" (numeric, 0-5)

**Value Format Rules:**
- WiFi: "지원" (not "Y" or "yes")
- SmartThings: "지원" or "SmartThings"
- On Sale: "Y" or "N"
- Efficiency: "1등급", "2등급", "1~2등급" (use $regex: "^1" for grade 1)

**Impossible Fields (DON'T USE):**
- Battery for appliances (냉장고, 세탁기, TV, 에어컨)
- Wireless charging for appliances
- Refrigeration for vacuums
- "spec.스마트.WiFi" ❌ (wrong path, use "spec.스마트 기능.WiFi" ✅)

**If action="refine":**
{{
  "action": "refine",
  "corrected_tool_calls": [
    {{
      "function_name": "search_products",
      "arguments": {{
        "filter_dict": {{}},
        "sort": [["field", "asc|desc"]],
        "projection": [],
        "limit": 10
      }}
    }}
  ],
  "changes_made": ["change1", "change2", ...],
  "rationale": "why these changes fix the issues"
}}

**If action="fallback":**
{{
  "action": "fallback",
  "explanation": "using original query as no better alternative"
}}

**CRITICAL CONSTRAINTS:**
- This is a SAMSUNG product chatbot - alternatives must be Samsung products from the database
- NEVER suggest competitor brands (LG, 위니아, 대우, etc.)
- If 0 results, relax constraints but stay within Samsung catalog
- Always suggest alternatives - don't just say "impossible"
- Don't force-fit unrelated fields (e.g., WiFi for battery)
- user_message should be friendly and helpful in Korean
- Output ONLY valid JSON
"""
        
        return prompt
    
    def _generate_feedback(
        self, 
        perspectives: Dict[str, float],
        overall_score: float
    ) -> str:
        """품질 점수를 기반으로 피드백 메시지 생성"""
        
        if overall_score >= self.quality_threshold:
            return "Quality check passed. No reflection needed."
        
        issues = []
        for perspective, score in perspectives.items():
            if score < 0.7:
                issues.append(f"{perspective}: {score:.2f} (below threshold)")
        
        feedback = f"Quality score: {overall_score:.2f}. Issues found: {', '.join(issues)}"
        return feedback
