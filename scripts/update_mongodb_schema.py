#!/usr/bin/env python3
"""
MongoDB schema_registry를 schema.py의 최신 정의로 업데이트하는 스크립트

Usage:
    python update_mongodb_schema.py
"""

import sys
import os
import asyncio
from pathlib import Path

# 모듈 경로 추가
module_path = Path(__file__).parent.parent / "module"
sys.path.insert(0, str(module_path))

from nl2nosql_module.config import ConfigManager
from nl2nosql_module.schema import SchemaManager


async def update_schema():
    """schema.py의 최신 스키마 정의로 MongoDB 업데이트"""
    
    print("=" * 70)
    print("MongoDB Schema Registry 업데이트")
    print("=" * 70)
    
    # 설정 로드 (module/.env 파일 경로 지정)
    env_path = Path(__file__).parent.parent / "module" / ".env"
    config_manager = ConfigManager(env_file=str(env_path))
    config = config_manager.load_config()
    
    # SchemaManager 초기화
    schema_manager = SchemaManager(config.database)
    
    try:
        # MongoDB 연결
        print("\n1️⃣ MongoDB 연결 중...")
        await schema_manager.connect()
        print(f"✅ 연결 성공: {config.database.db_name}.{config.database.schema_registry_collection}")
        
        # 기존 스키마 확인
        print("\n2️⃣ 기존 스키마 확인 중...")
        try:
            existing_schema = await schema_manager.get_schema()
            print(f"📄 기존 스키마 발견:")
            print(f"   - Version: {existing_schema.get('version', 'N/A')}")
            print(f"   - Updated: {existing_schema.get('updated_at', 'N/A')}")
            print(f"   - field_aliases: {len(existing_schema.get('field_aliases', {}))} 개")
            print(f"   - intent_hints: {len(existing_schema.get('intent_hints', []))} 개")
            print(f"   - allowed_projection: {len(existing_schema.get('allowed_projection', []))} 개")
            print(f"   - recommended_indexes: {len(existing_schema.get('recommended_indexes', []))} 개")
        except Exception as e:
            print(f"⚠️  기존 스키마 없음: {e}")
        
        # 최신 스키마 생성 (schema.py 정의 사용)
        print("\n3️⃣ 최신 스키마 생성 중 (schema.py 정의)...")
        new_schema = await schema_manager.create_default_schema()
        
        print(f"✅ 최신 스키마 생성 완료:")
        print(f"   - Version: {new_schema.get('version', 'N/A')}")
        print(f"   - field_aliases: {len(new_schema.get('field_aliases', {}))} 개")
        print(f"   - intent_hints: {len(new_schema.get('intent_hints', []))} 개")
        print(f"   - allowed_projection: {len(new_schema.get('allowed_projection', []))} 개")
        print(f"   - recommended_indexes: {len(new_schema.get('recommended_indexes', []))} 개")
        
        # MongoDB에 저장
        print("\n4️⃣ MongoDB에 스키마 업데이트 중...")
        await schema_manager.save_schema(new_schema)
        print("✅ MongoDB 업데이트 완료")
        
        # 검증
        print("\n5️⃣ 업데이트 검증 중...")
        schema_manager._schema_cache.clear()  # 캐시 초기화
        verified_schema = await schema_manager.get_schema()
        
        print(f"✅ 검증 완료:")
        print(f"   - field_aliases: {len(verified_schema.get('field_aliases', {}))} 개")
        print(f"   - intent_hints: {len(verified_schema.get('intent_hints', []))} 개")
        print(f"   - allowed_projection: {len(verified_schema.get('allowed_projection', []))} 개")
        print(f"   - recommended_indexes: {len(verified_schema.get('recommended_indexes', []))} 개")
        
        # 주요 변경사항 요약
        print("\n" + "=" * 70)
        print("📊 주요 업데이트 내용:")
        print("=" * 70)
        print("\n✅ field_aliases (사용자 용어 → 필드 매핑):")
        print("   - 171개 필드 + 한글/영문/약어 변형 → ~400개")
        
        print("\n✅ intent_hints (사용자 의도 파악용 키워드):")
        print("   - 16개 제품 타입 전체 추가:")
        print("     TV, 건조기, 공기청정기, 냉장고, 모니터, 사운드바,")
        print("     세탁기, 스마트폰, 식기세척기, 에어컨, 오디오, 오븐,")
        print("     웨어러블, 전자레인지, 청소기, 태블릿")
        
        print("\n✅ allowed_projection (보안 화이트리스트):")
        print("   - 기본 정보 19개 + 주요 spec 30개 = 총 49개")
        print("   - 선정 기준: 구매 결정에 필요한 정보 (상식 기반)")
        
        print("\n✅ recommended_indexes (MongoDB 쿼리 최적화):")
        print("   - 기존 5개 → 7개 (release_date, review_num 추가)")
        
        print("\n" + "=" * 70)
        print("🎉 MongoDB Schema Registry 업데이트 완료!")
        print("=" * 70)
        
    except Exception as e:
        print(f"\n❌ 오류 발생: {e}")
        import traceback
        traceback.print_exc()
        return 1
        
    finally:
        # 연결 해제
        await schema_manager.disconnect()
        print("\n🔌 MongoDB 연결 해제 완료")
    
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(update_schema()))
