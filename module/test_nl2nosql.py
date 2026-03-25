"""
NL2NoSQL 테스트
"""

import asyncio
from nl2nosql_module import ConfigManager, NL2NoSQLProcessor
from dotenv import load_dotenv

load_dotenv()


async def test_nl2nosql():
    """NL2NoSQL 전체 테스트"""
    
    config = ConfigManager().load_config()
    
    print("\n" + "=" * 70)
    print("🧪 NL2NoSQL Comprehensive Test")
    print("=" * 70)
    print(f"✅ Main model: {config.azure_openai.deployment}")
    print(f"✅ Reflection model: {config.azure_openai.reflection_deployment}")
    print(f"✅ Quality threshold: {config.reflection.quality_threshold}")
    print(f"✅ Database: {config.database.db_name}.{config.database.products_collection}")
    
    # 테스트 질문 리스트
    test_questions = [
        "평점 높은 세탁기 보여줘",
        "화이트 색상 냉장고",
        "에어컨 중에서 소비효율등급 1등급이고 평점 4.0 이상",
        "가성비 좋고 평점도 괜찮은 냉장고",
        "저렴한 TV인데 프리미엄 기능 있는거",
        "배터리 수명이 길고 무선 충전 되는 냉장고",
        "청소기인데 냉장 기능 있는거",
    ]
    
    async with NL2NoSQLProcessor(config) as processor:
        for i, question in enumerate(test_questions, 1):
            print(f"\n{'=' * 70}")
            print(f"Test {i}/{len(test_questions)}: {question}")
            print('=' * 70)
            
            result = await processor.process_question(question, verbose=True)
            
            # Reflection 상태 확인
            for stage in result.get('stages', []):
                if stage.get('stage') == 'reflection':
                    triggered = stage.get('reflection_triggered', False)
                    action = stage.get('action', 'none')
                    score = stage.get('quality_score', 1.0)
                    
                    if triggered:
                        print(f"\n🔥 REFLECTION TRIGGERED")
                        print(f"   Action: {action}")
                        print(f"   Quality Score: {score:.3f} (threshold: {config.reflection.quality_threshold})")
                        
                        # Perspective 점수
                        perspectives = stage.get('perspectives', {})
                        if perspectives:
                            print("   Perspectives:")
                            for p, s in perspectives.items():
                                emoji = "✅" if s >= config.reflection.quality_threshold else "⚠️"
                                print(f"     {emoji} {p}: {s:.3f}")
                        
                        # Alternative suggestion 상세
                        if action == 'alternative_suggestion':
                            user_message = stage.get('user_message', '')
                            if user_message:
                                print(f"\n   💡 {user_message}")
                    
                    break
            
            # 최종 답변 미리보기
            final_answer = result.get('final_answer', '')
            if final_answer:
                preview = final_answer[:1000]
                print(f"\n📝 Answer preview: {preview}...")
            
            # 데이터 개수
            final_data = result.get('final_data', {})
            if isinstance(final_data, dict):
                count = final_data.get('count', 0)
                print(f"📦 Results: {count} items")
    
    print("\n" + "=" * 70)
    print("✅ All tests completed!")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(test_nl2nosql())
