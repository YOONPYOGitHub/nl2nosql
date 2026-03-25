"""
메인 NL2NoSQL 처리 엔진
"""

import os
import uuid
import json
import time
import asyncio
from typing import List, Optional
from openai import AsyncAzureOpenAI
from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
from .config import AppConfig
from .schema import SchemaManager
from .tools import ToolRegistry
from .reflector import NL2NoSQLReflector
from .exceptions import ConnectionError

class NL2NoSQLProcessor:
    """자연어를 NoSQL 쿼리로 변환하는 메인 처리 엔진 (비동기)"""
    
    def __init__(self, config: AppConfig):
        """
        NL2NoSQLProcessor 초기화
        
        Args:
            config: 애플리케이션 설정
        """
        self.config = config
        self.schema_manager = SchemaManager(config.database)
        self.tool_registry = ToolRegistry(self.schema_manager)
        
        # Azure OpenAI 클라이언트 초기화 (Entra ID 인증)
        self._credential = DefaultAzureCredential()
        token_provider = get_bearer_token_provider(self._credential, "https://cognitiveservices.azure.com/.default")
        self._aoai_client = AsyncAzureOpenAI(
            azure_endpoint=config.azure_openai.endpoint,
            azure_ad_token_provider=token_provider,
            api_version=config.azure_openai.api_version
        )
        
        # Reflection 시스템 초기화 (schema_manager 전달)
        self.reflector = NL2NoSQLReflector(
            aoai_client=self._aoai_client,
            reflection_model=config.azure_openai.reflection_deployment,
            quality_threshold=config.reflection.quality_threshold,
            schema_manager=self.schema_manager
        )
        
        self._initialized = False
    
    async def initialize(self) -> None:
        """처리 엔진 초기화"""
        if not self._initialized:
            # 스키마 매니저 연결
            await self.schema_manager.connect()
            
            # 스키마 로드 (캐시 웜업)
            try:
                await self.schema_manager.get_schema()
            except Exception:
                # 스키마가 없으면 기본 스키마 생성
                await self.schema_manager.create_default_schema()
            
            self._initialized = True
    
    async def cleanup(self) -> None:
        """리소스 정리"""
        if self._initialized:
            await self.schema_manager.disconnect()
            await self._aoai_client.close()
            await self._credential.close()
            self._initialized = False
    
    async def __aenter__(self):
        """비동기 컨텍스트 매니저 진입"""
        await self.initialize()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """비동기 컨텍스트 매니저 종료"""
        await self.cleanup()
    
    async def _build_system_prompt(self, schema: dict, collection_name: Optional[str] = None) -> str:
        """시스템 프롬프트 구축 (전체 샘플 문서 포함)"""
        # field_aliases 처리: List 값을 첫번째 경로만 사용 (LLM에게 다중 경로 노출 방지)
        raw_aliases = schema.get("field_aliases", {}) or {}
        aliases = {}
        for key, value in raw_aliases.items():
            if isinstance(value, list):
                # List인 경우 첫번째 경로만 사용 (LLM 프롬프트 간소화)
                # 실제 검색 시 Reflection 단계에서 모든 경로 확인
                aliases[key] = value[0] if value else None
            else:
                aliases[key] = value
        
        allowed = schema.get("allowed_projection", []) or []
        intents = list(schema.get("intent_hints", []) or [])
        top_fields = schema.get("top_level_fields", []) or []
        
        # 동적 sample_values 가져오기 (제품군별 샘플 데이터 - 전체 필드)
        sample_data = await self.schema_manager.get_sample_values(collection_name)
        product_types = sample_data.get("product_types", [])
        
        # 제품군별 샘플 문서를 프롬프트에 포함 (전체 필드)
        sample_docs_section = self.schema_manager.format_sample_docs_for_prompt(sample_data)
        
        system_prompt = f"""
You are a helpful assistant for Samsung product catalog. Prefer using tools for product/data questions; answer directly only for general tech concepts.

**CRITICAL BRAND POLICY:**
- You MUST recommend ONLY Samsung products from the database
- NEVER mention competitor brands
- If no Samsung products match, suggest relaxing criteria or alternative features
- Do NOT invent or imagine products not in the database
- Respond in a friendly and helpful manner

{sample_docs_section}

Available product categories (Level 2): {', '.join(product_types)}

SCHEMA HINTS:
- Primary key: goods_id
- Top-level fields: {', '.join(top_fields)}
- Field aliases (map user terms → field paths): {json.dumps(aliases, ensure_ascii=False)}
- Allowed projection (whitelist): {json.dumps(allowed, ensure_ascii=False)}
- When the question mentions any of these intents, prefer tools: {', '.join(intents)}

IMPORTANT:
- When using search_products, ALWAYS include 'filter_dict'.
- Use field aliases to map natural language keys to canonical field paths.
- Only use fields from the allowed whitelist in projection.
- For sorting, use: [["field_path","asc"|"desc"]]

IMPORTANT CATEGORY STRUCTURE:
- product_category is an ARRAY with 3-level hierarchy: [Level1, Level2, Level3]
- Examples: ["IT", "모니터", "오디세이 G"], ["생활가전", "청소기", "비스포크 제트"], ["주방가전", "오븐", "비스포크 오븐"]
- For category searches, user queries can match ANY level in the array
- Use MongoDB array queries for flexible category matching

MongoDB examples:
- Category (any level): {{"filter_dict": {{"product_category": "냉장고"}}}}  
- Category (specific level): {{"filter_dict": {{"product_category.0": "생활가전"}}}}  
- Category (contains): {{"filter_dict": {{"product_category": {{"$in": ["모니터", "청소기"]}}}}}}
- Multi filter: {{"filter_dict": {{"product_category": "모니터", "color": "블랙", "on_sale": "Y"}}}}
- Price filter: {{"filter_dict": {{"sale_prc": {{"$lte": 2000000}}}}}}
- Sorting by rating: {{"filter_dict": {{"product_category": "TV"}}, "sort": [["estm_score","desc"]]}}
- Sorting by price: {{"filter_dict": {{"color": "화이트"}}, "sort": [["sale_prc","asc"]]}}
"""
        return system_prompt
    
    async def process_question(
        self, 
        question: str, 
        verbose: bool = False,
        session_id: Optional[str] = None
    ) -> dict:
        """
        자연어 질문을 처리합니다 (상세 로그 포함)
        
        Args:
            question: 처리할 자연어 질문
            verbose: 상세 로그 출력 여부
            session_id: 세션 ID (기본값: 자동 생성)
            
        Returns:
            처리 결과 딕셔너리
        """
        if not self._initialized:
            raise ConnectionError("프로세서가 초기화되지 않았습니다. initialize()를 먼저 호출하세요.")
        
        if not session_id:
            session_id = str(uuid.uuid4())[:8]
        
        # 전체 처리 시간 시작
        process_start = time.perf_counter()
        
        # 결과 구조
        result = {
            "question": question,
            "session_id": session_id,
            "stages": [],
            "final_answer": None,
            "final_data": None,
            "success": False,
            "total_elapsed_ms": 0,
            "type": None
        }
        
        try:
            if verbose:
                print(f"🔄 세션 {session_id} 시작")
            
            # Stage 1: 스키마 로드 및 시스템 프롬프트 생성
            schema_result = await self._stage_schema_loading(result, verbose)
            if not schema_result["success"]:
                result["total_elapsed_ms"] = int((time.perf_counter() - process_start) * 1000)
                return result
                
            system_prompt = schema_result["system_prompt"]
            
            # Stage 2: LLM 호출 (의도 분석 및 도구 선택)
            llm_result = await self._stage_llm_processing(
                result, question, system_prompt, session_id, verbose
            )
            if not llm_result["success"]:
                result["total_elapsed_ms"] = int((time.perf_counter() - process_start) * 1000)
                return result
                
            message = llm_result["message"]
            messages = llm_result["messages"]
            
            # Stage 3: Tool Calling 처리 (있는 경우)
            if getattr(message, "tool_calls", None):
                tool_result = await self._stage_tool_execution(
                    result, message, messages, question, session_id, verbose
                )
                
                # Stage 4: Reflection (품질 검증 및 개선)
                if tool_result["success"]:
                    reflection_result = await self._stage_reflection(
                        result, question, message.tool_calls, 
                        tool_result.get("tool_results", []), 
                        messages, session_id, verbose
                    )
                    
                    # Reflection 결과에 따라 처리
                    if reflection_result.get("reflection_triggered"):
                        action = reflection_result.get("action", "fallback")
                        
                        # 대안 제안: 유사 제품으로 재실행
                        if action == "alternative_suggestion":
                            user_message = reflection_result.get("user_message", "")
                            explanation = reflection_result.get("explanation", "")
                            
                            if verbose:
                                print("💡 Suggesting alternative products...")
                                print(f"  📝 {user_message}")
                            
                            # 대안 쿼리로 재실행 (user_message 전달)
                            alternative_result = await self._reexecute_corrected_tools(
                                result, reflection_result["corrected_calls"],
                                messages, question, session_id, verbose,
                                user_message=user_message  # Reflection 설명 전달
                            )

                            # 메타데이터 추가
                            if "final_data" not in alternative_result:
                                alternative_result["final_data"] = {}
                            alternative_result["final_data"]["alternative_suggestion"] = True
                            alternative_result["final_data"]["explanation"] = explanation
                            alternative_result["final_data"]["original_intent"] = reflection_result.get("original_intent", "")
                            
                            tool_result = alternative_result
                        
                        # 직접 개선 가능한 경우: 재실행
                        elif action == "refine" and reflection_result.get("corrected_calls"):
                            if verbose:
                                print("🔄 Re-executing with corrected tool calls...")
                            
                            tool_result = await self._reexecute_corrected_tools(
                                result, reflection_result["corrected_calls"],
                                messages, question, session_id, verbose,
                                user_message=None
                            )
                        
                        # Fallback: 원래 결과 유지
                        else:
                            if verbose:
                                print("⚪ Using original query result")
                
                result["type"] = "tool_call"
                result["final_answer"] = tool_result.get("final_answer")
                result["final_data"] = tool_result.get("final_data") 
                result["tool_results"] = tool_result.get("tool_results", [])  # 상위 에이전트 호환성
                result["success"] = tool_result["success"]
            else:
                # 직접 답변
                result["stages"].append(self._build_stage_result(
                    "direct_response", True, 0, None,
                    response_type="direct_llm"
                ))
                result["type"] = "direct_answer"
                result["final_answer"] = message.content
                result["success"] = True
                
                if verbose:
                    print("💬 Direct LLM response (no tools)")
                    
        except Exception as e:
            result["stages"].append(self._build_stage_result(
                "error_handling", False, 
                int((time.perf_counter() - process_start) * 1000), 
                str(e)
            ))
            result["error"] = f"처리 실패: {str(e)}"
            
        finally:
            result["total_elapsed_ms"] = int((time.perf_counter() - process_start) * 1000)
            
        return result
    
    def _build_stage_result(
        self, 
        stage_name: str, 
        success: bool, 
        elapsed_ms: int, 
        error: Optional[str] = None,
        **extra_fields
    ) -> dict:
        """
        Stage 결과 딕셔너리 생성 (NL2SQL 스타일)
        
        Args:
            stage_name: 단계 이름
            success: 성공 여부  
            elapsed_ms: 소요 시간 (ms)
            error: 에러 메시지
            **extra_fields: 추가 필드들
            
        Returns:
            Stage 결과 딕셔너리
        """
        stage_result = {
            "stage": stage_name,
            "success": success,
            "elapsed_ms": elapsed_ms,
            "error": error,
        }
        stage_result.update(extra_fields)
        return stage_result
    
    async def _stage_schema_loading(self, result: dict, verbose: bool) -> dict:
        """Stage 1: 스키마 로드 및 시스템 프롬프트 생성"""
        stage_start = time.perf_counter()
        
        try:
            if verbose:
                print("📋 Loading schema and building system prompt...")
                
            schema = await self.schema_manager.get_schema()
            system_prompt = await self._build_system_prompt(schema)
            
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            
            # sample_values는 제품군별 샘플 데이터 구조
            sample_data = await self.schema_manager.get_sample_values()
            total_samples = sum(len(v) for v in sample_data.get("samples_by_type", {}).values())
            
            stage_result = self._build_stage_result(
                "schema_loading", True, elapsed_ms, None,
                schema_fields=len(schema.get("field_aliases", {})),
                sample_documents=total_samples,
                product_types=len(sample_data.get("product_types", [])),
                prompt_length=len(system_prompt)
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"✅ Schema loaded: {stage_result['schema_fields']} aliases, "
                      f"{stage_result['sample_documents']} sample docs, "
                      f"{stage_result['product_types']} product types ({elapsed_ms}ms)")
                      
            return {
                "success": True,
                "schema": schema,
                "system_prompt": system_prompt
            }
            
        except Exception as e:
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            stage_result = self._build_stage_result(
                "schema_loading", False, elapsed_ms, str(e)
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"❌ Schema loading failed: {e}")
                
            return {"success": False, "error": str(e)}
    
    async def _stage_llm_processing(
        self, 
        result: dict, 
        question: str, 
        system_prompt: str,
        session_id: str,
        verbose: bool
    ) -> dict:
        """Stage 2: LLM 호출 및 의도 분석"""
        stage_start = time.perf_counter()
        
        try:
            if verbose:
                print("🤖 Processing with LLM...")
                
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question}
            ]
            
            response = await self._aoai_client.chat.completions.create(
                model=self.config.azure_openai.deployment,
                messages=messages,
                tools=self.tool_registry.get_tool_schemas(),
                tool_choice="required",
                max_completion_tokens=4000,
                user=session_id
            )
            
            message = response.choices[0].message
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            
            # 도구 호출 여부 확인
            has_tools = bool(getattr(message, "tool_calls", None))
            tool_count = len(message.tool_calls) if has_tools else 0
            
            stage_result = self._build_stage_result(
                "llm_processing", True, elapsed_ms, None,
                model=self.config.azure_openai.deployment,
                has_tool_calls=has_tools,
                tool_count=tool_count,
                tokens_used=response.usage.total_tokens if response.usage else 0
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"✅ LLM response: {tool_count} tool calls ({elapsed_ms}ms, "
                      f"{stage_result['tokens_used']} tokens)")
                      
            return {
                "success": True,
                "message": message,
                "messages": messages,
                "response": response
            }
            
        except Exception as e:
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            stage_result = self._build_stage_result(
                "llm_processing", False, elapsed_ms, str(e)
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"❌ LLM processing failed: {e}")
                
            return {"success": False, "error": str(e)}
    
    async def _stage_tool_execution(
        self,
        result: dict,
        message,
        messages: List[dict],
        question: str,
        session_id: str,
        verbose: bool
    ) -> dict:
        """Stage 3: Tool 실행 및 최종 답변 생성"""
        stage_start = time.perf_counter()
        
        try:
            if verbose:
                print(f"🔧 Executing {len(message.tool_calls)} tool calls...")
                
            tool_results = []
            tool_errors = []
            
            # 각 도구 호출 처리
            for i, tool_call in enumerate(message.tool_calls):
                tool_start = time.perf_counter()
                function_name = tool_call.function.name
                
                try:
                    function_args = json.loads(tool_call.function.arguments)
                except Exception as e:
                    tool_errors.append(f"Tool {i+1} JSON parse error: {e}")
                    continue
                
                # 🐛 DEBUG: Original Query
                if verbose and os.getenv("DEBUG", "false").lower() in ["true", "1", "yes"]:
                    print(f"\n{'='*70}")
                    print(f"🔍 ORIGINAL QUERY #{i+1}: {function_name}")
                    print(f"{'='*70}")
                    print(json.dumps(function_args, indent=2, ensure_ascii=False))
                    print(f"{'='*70}\n")
                
                try:
                    tool_result = await self.tool_registry.execute_tool(function_name, **function_args)
                    tool_elapsed = int((time.perf_counter() - tool_start) * 1000)
                    
                    tool_results.append({
                        "tool_call_id": tool_call.id,
                        "function_name": function_name,
                        "arguments": function_args,
                        "result": tool_result,
                        "elapsed_ms": tool_elapsed,
                        "success": True
                    })
                    
                    if verbose:
                        # tools.py에서 count 키로 반환하는 것을 우선 사용, 없으면 items 배열 길이로 계산
                        result_count = tool_result.get("count", 0) if isinstance(tool_result, dict) else 0
                        if result_count == 0 and isinstance(tool_result, dict) and "items" in tool_result:
                            result_count = len(tool_result.get("items", []))
                        print(f"  ✅ {function_name}: {result_count} results ({tool_elapsed}ms)")
                        
                except Exception as func_error:
                    tool_elapsed = int((time.perf_counter() - tool_start) * 1000)
                    tool_results.append({
                        "tool_call_id": tool_call.id,
                        "function_name": function_name,
                        "arguments": function_args,
                        "result": {"error": f"도구 실행 실패: {str(func_error)}"},
                        "elapsed_ms": tool_elapsed,
                        "success": False
                    })
                    tool_errors.append(f"Tool {function_name}: {func_error}")
                    
                    if verbose:
                        print(f"  ❌ {function_name}: {func_error} ({tool_elapsed}ms)")
            
            if not tool_results:
                raise Exception("유효한 도구 호출이 처리되지 않았습니다")
            
            # 최종 답변 생성
            final_answer = await self._generate_final_response(
                messages, message, tool_results, session_id, verbose
            )
            
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            successful_tools = sum(1 for tr in tool_results if tr["success"])
            
            # 데이터 추출 (첫 번째 성공한 도구 결과에서)
            final_data = None
            for tr in tool_results:
                if tr["success"] and isinstance(tr["result"], dict):
                    final_data = tr["result"]
                    break
            
            stage_result = self._build_stage_result(
                "tool_execution", True, elapsed_ms, None,
                total_tools=len(tool_results),
                successful_tools=successful_tools,
                failed_tools=len(tool_results) - successful_tools,
                tool_errors=tool_errors,
                data_extracted=final_data is not None
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"✅ Tools executed: {successful_tools}/{len(tool_results)} successful ({elapsed_ms}ms)")
                
            return {
                "success": True,
                "tool_results": tool_results,
                "final_answer": final_answer,
                "final_data": final_data
            }
            
        except Exception as e:
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            stage_result = self._build_stage_result(
                "tool_execution", False, elapsed_ms, str(e)
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"❌ Tool execution failed: {e}")
                
            return {"success": False, "error": str(e)}
    

    
    async def _stage_reflection(
        self,
        result: dict,
        question: str,
        tool_calls,
        tool_results: List[dict],
        messages: List[dict],
        session_id: str,
        verbose: bool
    ) -> dict:
        """
        Stage 4: Reflection - 도구 호출 품질 검증 및 개선
        
        Multi-Perspective Validation으로 품질 평가 후
        필요시 Self-Refine으로 도구 호출 개선
        """
        stage_start = time.perf_counter()
        
        try:
            if verbose:
                print("🔍 Evaluating tool call quality...")
            
            # 도구 호출을 딕셔너리 형태로 변환
            tool_calls_list = [
                {
                    "function_name": tc.function.name,
                    "arguments": json.loads(tc.function.arguments)
                }
                for tc in tool_calls
            ]
            
            # Multi-Perspective 품질 평가
            needs_reflection, feedback, overall_score, perspectives = \
                await self.reflector.should_trigger_reflection(
                    question, tool_calls_list, tool_results
                )
            
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            
            if verbose:
                print(f"  📊 Quality score: {overall_score:.2f}")
                for perspective, score in perspectives.items():
                    print(f"     - {perspective}: {score:.2f}")
            
            # Reflection이 필요하지 않으면 종료
            if not needs_reflection:
                stage_result = self._build_stage_result(
                    "reflection", True, elapsed_ms, None,
                    reflection_triggered=False,
                    quality_score=overall_score,
                    perspectives=perspectives,
                    feedback="Quality check passed"
                )
                result["stages"].append(stage_result)
                
                if verbose:
                    print(f"✅ Quality check passed ({elapsed_ms}ms)")
                
                return {
                    "success": True,
                    "reflection_triggered": False,
                    "quality_score": overall_score
                }
            
            # Reflection 트리거 - Self-Refine으로 개선
            if verbose:
                print("⚠️  Quality below threshold. Triggering reflection...")
                print(f"  📝 Feedback: {feedback}")
            
            reflection_result = await self.reflector.reflect_and_refine(
                question, tool_calls_list, feedback, tool_results
            )
            
            action = reflection_result.get("action", "fallback")
            total_elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            
            # 대안 제안 처리
            if action == "alternative_suggestion":
                user_message = reflection_result.get("user_message", "")
                explanation = reflection_result.get("explanation", "")
                alternative_features = reflection_result.get("alternative_features", [])
                corrected_calls = reflection_result.get("corrected_tool_calls", [])
                
                stage_result = self._build_stage_result(
                    "reflection", True, total_elapsed_ms, None,
                    reflection_triggered=True,
                    action="alternative_suggestion",
                    quality_score=overall_score,
                    perspectives=perspectives,
                    feedback=feedback,
                    user_message=user_message,
                    explanation=explanation,
                    alternative_features=alternative_features,
                    corrected_calls_count=len(corrected_calls)
                )
                result["stages"].append(stage_result)
                
                if verbose:
                    print(f"💡 Alternative suggestion: {user_message}")
                    if alternative_features:
                        print(f"  🔍 Alternative features: {', '.join(alternative_features)}")
                
                return {
                    "success": True,
                    "reflection_triggered": True,
                    "action": "alternative_suggestion",
                    "quality_score": overall_score,
                    "perspectives": perspectives,
                    "user_message": user_message,
                    "explanation": explanation,
                    "corrected_calls": corrected_calls
                }
            
            # 직접 개선 가능한 경우
            elif action == "refine":
                corrected_calls = reflection_result.get("corrected_tool_calls", [])
                changes_made = reflection_result.get("changes_made", [])
                rationale = reflection_result.get("rationale", "")
                
                stage_result = self._build_stage_result(
                    "reflection", True, total_elapsed_ms, None,
                    reflection_triggered=True,
                    action="refine",
                    quality_score=overall_score,
                    perspectives=perspectives,
                    feedback=feedback,
                    original_calls_count=len(tool_calls_list),
                    corrected_calls_count=len(corrected_calls),
                    changes_made=changes_made,
                    rationale=rationale
                )
                result["stages"].append(stage_result)
                
                if verbose:
                    print(f"✅ Reflection completed: {len(corrected_calls)} corrected calls ({total_elapsed_ms}ms)")
                    for change in changes_made:
                        print(f"   📝 {change}")
                
                return {
                    "success": True,
                    "reflection_triggered": True,
                    "action": "refine",
                    "quality_score": overall_score,
                    "perspectives": perspectives,
                    "corrected_calls": corrected_calls
                }
            
            # Fallback: 원래 도구 호출 유지
            else:
                corrected_calls = reflection_result.get("corrected_tool_calls", tool_calls_list)
                explanation = reflection_result.get("explanation", "Using original query")
                
                stage_result = self._build_stage_result(
                    "reflection", True, total_elapsed_ms, None,
                    reflection_triggered=True,
                    action="fallback",
                    quality_score=overall_score,
                    perspectives=perspectives,
                    feedback=feedback,
                    explanation=explanation
                )
                result["stages"].append(stage_result)
                
                if verbose:
                    print(f"⚪ Fallback to original query: {explanation}")
                
                return {
                    "success": True,
                    "reflection_triggered": True,
                    "action": "fallback",
                    "quality_score": overall_score,
                    "perspectives": perspectives,
                    "corrected_calls": corrected_calls
                }
            
        except Exception as e:
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            stage_result = self._build_stage_result(
                "reflection", False, elapsed_ms, str(e),
                reflection_triggered=False
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"❌ Reflection failed: {e}")
            
            # Reflection 실패해도 원래 결과 유지
            return {
                "success": False,
                "reflection_triggered": False,
                "error": str(e)
            }
    
    async def _reexecute_corrected_tools(
        self,
        result: dict,
        corrected_calls: List[dict],
        messages: List[dict],
        question: str,
        session_id: str,
        verbose: bool,
        user_message: str = None
    ) -> dict:
        """
        개선된 도구 호출로 재실행
        
        Reflection에서 개선된 도구 호출을 실행하고
        새로운 결과로 최종 답변 생성
        
        Args:
            user_message: Reflection에서 생성한 사용자 안내 메시지
        """
        stage_start = time.perf_counter()
        
        try:
            if verbose:
                print(f"🔧 Re-executing {len(corrected_calls)} corrected tool calls...")
            
            tool_results = []
            
            # 각 개선된 도구 호출 실행
            for i, corrected_call in enumerate(corrected_calls):
                tool_start = time.perf_counter()
                function_name = corrected_call["function_name"]
                function_args = corrected_call["arguments"]
                
                # 🐛 DEBUG: Reflection Query
                if verbose and os.getenv("DEBUG", "false").lower() in ["true", "1", "yes"]:
                    print(f"\n{'='*70}")
                    print(f"🔄 REFLECTION QUERY #{i+1}: {function_name}")
                    print(f"{'='*70}")
                    print(json.dumps(function_args, indent=2, ensure_ascii=False))
                    print(f"{'='*70}\n")
                
                try:
                    tool_result = await self.tool_registry.execute_tool(
                        function_name, **function_args
                    )
                    tool_elapsed = int((time.perf_counter() - tool_start) * 1000)
                    
                    # 고유 ID 생성 (재실행용)
                    tool_call_id = f"corrected_{i}_{uuid.uuid4().hex[:8]}"
                    
                    tool_results.append({
                        "tool_call_id": tool_call_id,
                        "function_name": function_name,
                        "arguments": function_args,
                        "result": tool_result,
                        "elapsed_ms": tool_elapsed,
                        "success": True,
                        "is_corrected": True
                    })
                    
                    if verbose:
                        result_count = tool_result.get("count", 0) if isinstance(tool_result, dict) else 0
                        if result_count == 0 and isinstance(tool_result, dict) and "items" in tool_result:
                            result_count = len(tool_result.get("items", []))
                        print(f"  ✅ {function_name}: {result_count} results ({tool_elapsed}ms)")
                        
                except Exception as func_error:
                    tool_elapsed = int((time.perf_counter() - tool_start) * 1000)
                    tool_call_id = f"corrected_{i}_{uuid.uuid4().hex[:8]}"
                    
                    tool_results.append({
                        "tool_call_id": tool_call_id,
                        "function_name": function_name,
                        "arguments": function_args,
                        "result": {"error": f"도구 실행 실패: {str(func_error)}"},
                        "elapsed_ms": tool_elapsed,
                        "success": False,
                        "is_corrected": True
                    })
                    
                    if verbose:
                        print(f"  ❌ {function_name}: {func_error} ({tool_elapsed}ms)")
            
            # 최종 답변 생성 (간소화된 버전 - messages 재구성 불필요)
            final_answer = await self._generate_final_response_simple(
                question, tool_results, session_id, verbose, user_message
            )
            
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            successful_tools = sum(1 for tr in tool_results if tr["success"])
            
            # 데이터 추출
            final_data = None
            for tr in tool_results:
                if tr["success"] and isinstance(tr["result"], dict):
                    final_data = tr["result"]
                    break
            
            stage_result = self._build_stage_result(
                "tool_reexecution", True, elapsed_ms, None,
                total_tools=len(tool_results),
                successful_tools=successful_tools,
                failed_tools=len(tool_results) - successful_tools,
                data_extracted=final_data is not None
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"✅ Re-execution completed: {successful_tools}/{len(tool_results)} successful ({elapsed_ms}ms)")
            
            return {
                "success": True,
                "tool_results": tool_results,
                "final_answer": final_answer,
                "final_data": final_data
            }
            
        except Exception as e:
            elapsed_ms = int((time.perf_counter() - stage_start) * 1000)
            stage_result = self._build_stage_result(
                "tool_reexecution", False, elapsed_ms, str(e)
            )
            result["stages"].append(stage_result)
            
            if verbose:
                print(f"❌ Re-execution failed: {e}")
            
            return {"success": False, "error": str(e)}
    
    async def _generate_final_response_simple(
        self,
        question: str,
        tool_results: List[dict],
        session_id: str,
        verbose: bool,
        user_message: str = None
    ) -> str:
        """
        간소화된 최종 응답 생성 (재실행용)
        
        재실행된 도구 결과를 기반으로 답변 생성
        
        Args:
            user_message: Reflection에서 생성한 사용자 안내 메시지 (alternative_suggestion인 경우)
        """
        try:
            # 도구 결과를 텍스트로 포맷 (실제 데이터 포함)
            results_text = []
            for tr in tool_results:
                if tr["success"]:
                    result_data = tr["result"]
                    if isinstance(result_data, dict):
                        # 실제 제품 데이터를 JSON으로 전달
                        results_text.append(f"{tr['function_name']}: {json.dumps(result_data, ensure_ascii=False, indent=2)}")
                    else:
                        results_text.append(f"{tr['function_name']}: {result_data}")
            
            results_summary = "\n\n".join(results_text)
            
            # 프롬프트 구성 (user_message 유무에 따라 다르게)
            if user_message:
                # Alternative suggestion: user_message를 답변 앞에 포함하고, 
                # 추가 제품 설명은 그와 일관되게 작성
                system_content = """You are a Samsung product assistant. 
**CRITICAL**: ONLY recommend Samsung products from the provided tool results. 
NEVER mention competitor brands
Show the actual product details (name, price, specs) from the results.
Respond in a friendly and helpful manner.

**IMPORTANT**: The user will receive an explanation message first.
Your response should continue from that explanation naturally, 
listing the alternative Samsung products found."""
                
                user_content = f"""The user asked: "{question}"

We are providing this explanation to the user:
"{user_message}"

Now list the Samsung products from the tool results below, with their details.
Do NOT repeat the explanation or contradict it.

Tool Results:
{results_summary}"""
            else:
                # Refine: 일반 답변 생성
                system_content = """You are a Samsung product assistant. 
**CRITICAL**: ONLY recommend Samsung products from the provided tool results. 
NEVER mention competitor brands
Show the actual product details (name, price, specs) from the results.
Respond in a friendly and helpful manner."""
                
                user_content = f"Question: {question}\n\nTool Results:\n{results_summary}\n\nGenerate a helpful response listing the Samsung products found."
            
            # 답변 생성
            response = await self._aoai_client.chat.completions.create(
                model=self.config.azure_openai.deployment,
                messages=[
                    {"role": "system", "content": system_content},
                    {"role": "user", "content": user_content}
                ],
                max_completion_tokens=2000,
                user=f"{session_id}_corrected"
            )
            
            answer = response.choices[0].message.content
            
            # Alternative suggestion인 경우 user_message를 앞에 추가
            if user_message:
                return f"{user_message}\n\n{answer}"
            else:
                return answer
            
        except Exception as e:
            return f"최종 응답 생성 중 오류 발생: {str(e)}"
    
    async def _generate_final_response(
        self,
        messages: List[dict],
        message,
        tool_results: List[dict],
        session_id: str,
        verbose: bool
    ) -> str:
        """최종 응답 생성"""
        # 도구 결과를 메시지에 추가
        tool_messages = messages + [message]
        
        for tr in tool_results:
            tool_messages.append({
                "role": "tool",
                "tool_call_id": tr["tool_call_id"],
                "content": json.dumps(tr["result"], ensure_ascii=False)
            })
        
        try:
            final_response = await self._aoai_client.chat.completions.create(
                model=self.config.azure_openai.deployment,
                messages=tool_messages,
                max_completion_tokens=4000,
                user=f"{session_id}_final"
            )
            return final_response.choices[0].message.content
            
        except Exception as final_error:
            return f"최종 응답 생성 중 오류 발생: {str(final_error)}"
    
    async def batch_process(
        self, 
        questions: List[str], 
        verbose: bool = False
    ) -> List[dict]:
        """
        여러 질문을 배치로 처리합니다
        
        Args:
            questions: 질문 리스트
            verbose: 상세 로그 출력 여부
            
        Returns:
            처리 결과 리스트
        """
        tasks = [
            self.process_question(q, verbose=verbose) 
            for q in questions
        ]
        
        # 동시성 제한 (Azure OpenAI rate limit 방지)
        semaphore = asyncio.Semaphore(3)
        
        async def limited(task):
            async with semaphore:
                return await task
        
        return await asyncio.gather(*[limited(t) for t in tasks], return_exceptions=True)
    
    async def get_health_status(self) -> dict:
        """시스템 상태 확인"""
        status = {
            "processor_initialized": self._initialized,
            "schema_manager_connected": self.schema_manager.is_connected,
            "supported_tools": self.tool_registry.get_supported_tools(),
            "config_valid": True
        }
        
        try:
            # Azure OpenAI 연결 테스트
            await self._aoai_client.chat.completions.create(
                model=self.config.azure_openai.deployment,
                messages=[{"role": "user", "content": "test"}],
                max_completion_tokens=1
            )
            status["azure_openai_connected"] = True
        except Exception as e:
            status["azure_openai_connected"] = False
            status["azure_openai_error"] = str(e)
        
        return status