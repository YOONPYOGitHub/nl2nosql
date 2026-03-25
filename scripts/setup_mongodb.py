#!/usr/bin/env python3
"""
MongoDB 초기 셋업 스크립트 (Cosmos DB for MongoDB 호환)

1단계: company 데이터베이스 생성 확인
2단계: products 컬렉션 생성 & 샘플 데이터 insert
3단계: schema_registry 컬렉션 생성 & 스키마 insert (schema.py 기반)
4단계: 권장 인덱스 생성

Usage:
    python3 scripts/setup_mongodb.py              # 전체 셋업
    python3 scripts/setup_mongodb.py --reset       # 기존 데이터 삭제 후 재셋업
    python3 scripts/setup_mongodb.py --skip-data   # 스키마만 업데이트

Requires: pip install pymongo motor python-dotenv
"""

import sys
import os
import json
import asyncio
import argparse
from pathlib import Path

# 모듈 경로 추가
ROOT_DIR = Path(__file__).parent.parent
MODULE_DIR = ROOT_DIR / "module"
sys.path.insert(0, str(MODULE_DIR))

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient


# ── 경로 상수 ──
SCRIPTS_DIR = Path(__file__).parent
ENV_PATH = MODULE_DIR / ".env"
SAMPLE_DATA_PATH = SCRIPTS_DIR / "data" / "samsung_mock_products_sample_data.json"


def load_env():
    """환경변수 로드 및 검증"""
    load_dotenv(ENV_PATH)

    required = ["MONGODB_URI", "MONGO_DB", "PRODUCTS_COLL", "SCHEMA_REG_COLL"]
    missing = [v for v in required if not os.getenv(v)]
    if missing:
        print(f"❌ .env에 누락된 변수: {missing}")
        print(f"   경로: {ENV_PATH}")
        sys.exit(1)

    return {
        "uri": os.getenv("MONGODB_URI"),
        "db": os.getenv("MONGO_DB", "company"),
        "products": os.getenv("PRODUCTS_COLL", "products"),
        "schema_reg": os.getenv("SCHEMA_REG_COLL", "schema_registry"),
    }


async def step1_check_connection(client, env):
    """1단계: 연결 확인 및 데이터베이스 상태"""
    print("\n" + "=" * 60)
    print("1️⃣  MongoDB 연결 & 데이터베이스 확인")
    print("=" * 60)

    await client.admin.command("ping")
    print(f"✅ MongoDB 연결 성공")

    db = client[env["db"]]
    collections = await db.list_collection_names()
    print(f"📦 Database: {env['db']}")
    print(f"📋 현재 컬렉션: {collections if collections else '(비어있음)'}")

    return db, collections


async def step2_setup_products(db, env, existing_colls, reset=False, skip_data=False):
    """2단계: products 컬렉션 생성 & 데이터 insert"""
    print("\n" + "=" * 60)
    print("2️⃣  products 컬렉션 셋업")
    print("=" * 60)

    coll_name = env["products"]
    coll = db[coll_name]

    if skip_data:
        count = await coll.count_documents({})
        print(f"⏭️  데이터 insert 스킵 (현재 {count}개 문서)")
        return

    if coll_name in existing_colls:
        count = await coll.count_documents({})
        if reset:
            await coll.drop()
            print(f"🗑️  기존 '{coll_name}' 삭제 ({count}개 문서)")
        elif count > 0:
            print(f"✅ '{coll_name}' 이미 존재 ({count}개 문서) — 스킵")
            return

    # 샘플 데이터 로드
    if not SAMPLE_DATA_PATH.exists():
        print(f"❌ 샘플 데이터 파일 없음: {SAMPLE_DATA_PATH}")
        sys.exit(1)

    with open(SAMPLE_DATA_PATH, "r", encoding="utf-8") as f:
        docs = json.load(f)

    print(f"📂 샘플 데이터 로드: {len(docs)}개 문서")

    # insert
    result = await coll.insert_many(docs)
    print(f"✅ '{coll_name}'에 {len(result.inserted_ids)}개 문서 삽입 완료")

    # 샘플 확인
    sample = await coll.find_one({})
    if sample:
        print(f"   📌 샘플: goods_id={sample.get('goods_id')}, "
              f"model={sample.get('model_name')}, "
              f"category={sample.get('product_category')}")


async def step3_setup_schema(db, env, existing_colls, reset=False):
    """3단계: schema_registry 컬렉션 생성 & 스키마 insert (schema.py 사용)"""
    print("\n" + "=" * 60)
    print("3️⃣  schema_registry 컬렉션 셋업")
    print("=" * 60)

    from nl2nosql_module.config import ConfigManager
    from nl2nosql_module.schema import SchemaManager

    coll_name = env["schema_reg"]
    coll = db[coll_name]
    schema_id = f"{env['db']}.{env['products']}"

    if coll_name in existing_colls and not reset:
        existing = await coll.find_one({"_id": schema_id})
        if existing:
            print(f"✅ 스키마 '{schema_id}' 이미 존재")
            print(f"   version: {existing.get('version', 'N/A')}")
            print(f"   field_aliases: {len(existing.get('field_aliases', {}))}개")
            print(f"   intent_hints: {len(existing.get('intent_hints', []))}개")
            print(f"   allowed_projection: {len(existing.get('allowed_projection', []))}개")
            print(f"   recommended_indexes: {len(existing.get('recommended_indexes', []))}개")

            # 업데이트 여부 확인
            print("\n🔄 schema.py 기반으로 최신 스키마로 업데이트합니다...")

    if reset and coll_name in existing_colls:
        await coll.drop()
        print(f"🗑️  기존 '{coll_name}' 삭제")

    # schema.py의 SchemaManager로 스키마 생성
    config_manager = ConfigManager(env_file=str(ENV_PATH))
    config = config_manager.load_config()
    schema_manager = SchemaManager(config.database)

    try:
        await schema_manager.connect()
        new_schema = await schema_manager.create_default_schema()

        print(f"✅ 스키마 '{schema_id}' 생성/업데이트 완료")
        print(f"   version: {new_schema.get('version', 'N/A')}")
        print(f"   field_aliases: {len(new_schema.get('field_aliases', {}))}개")
        print(f"   intent_hints: {len(new_schema.get('intent_hints', []))}개")
        print(f"   allowed_projection: {len(new_schema.get('allowed_projection', []))}개")
        print(f"   recommended_indexes: {len(new_schema.get('recommended_indexes', []))}개")
    finally:
        await schema_manager.disconnect()


async def step4_create_indexes(db, env):
    """4단계: 권장 인덱스 생성"""
    print("\n" + "=" * 60)
    print("4️⃣  권장 인덱스 생성")
    print("=" * 60)

    from nl2nosql_module.config import ConfigManager
    from nl2nosql_module.schema import SchemaManager

    config_manager = ConfigManager(env_file=str(ENV_PATH))
    config = config_manager.load_config()
    schema_manager = SchemaManager(config.database)

    try:
        await schema_manager.connect()
        created = await schema_manager.create_recommended_indexes()
        if created:
            print(f"✅ 인덱스 {len(created)}개 생성: {created}")
        else:
            print("ℹ️  인덱스가 이미 존재하거나 생성할 항목 없음")
    except Exception as e:
        print(f"⚠️  인덱스 생성 중 오류 (계속 진행): {e}")
    finally:
        await schema_manager.disconnect()


async def main():
    parser = argparse.ArgumentParser(description="MongoDB 초기 셋업 (Cosmos DB for MongoDB 호환)")
    parser.add_argument("--reset", action="store_true", help="기존 데이터 삭제 후 재셋업")
    parser.add_argument("--skip-data", action="store_true", help="products 데이터 insert 스킵 (스키마만 업데이트)")
    args = parser.parse_args()

    print("🚀 MongoDB 초기 셋업 시작")
    print(f"   .env: {ENV_PATH}")
    print(f"   샘플 데이터: {SAMPLE_DATA_PATH}")
    if args.reset:
        print("   ⚠️  --reset: 기존 데이터 삭제 후 재생성")
    if args.skip_data:
        print("   ⏭️  --skip-data: products 데이터 스킵")

    env = load_env()
    client = AsyncIOMotorClient(env["uri"])

    try:
        # 1단계: 연결 확인
        db, existing_colls = await step1_check_connection(client, env)

        # 2단계: products 셋업
        await step2_setup_products(db, env, existing_colls, reset=args.reset, skip_data=args.skip_data)

        # 3단계: schema_registry 셋업
        await step3_setup_schema(db, env, existing_colls, reset=args.reset)

        # 4단계: 인덱스 생성
        await step4_create_indexes(db, env)

        # 최종 확인
        print("\n" + "=" * 60)
        print("🎉 셋업 완료! 최종 상태:")
        print("=" * 60)

        final_colls = await db.list_collection_names()
        print(f"📦 Database: {env['db']}")
        print(f"📋 컬렉션: {final_colls}")

        for coll_name in [env["products"], env["schema_reg"]]:
            count = await db[coll_name].count_documents({})
            print(f"   {coll_name}: {count}개 문서")

        print(f"\n💡 이제 노트북(NL2NoSQL.ipynb)과 모듈(nl2nosql_module) 모두")
        print(f"   동일한 DB({env['db']})를 사용합니다.")

    except Exception as e:
        print(f"\n❌ 오류 발생: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        client.close()


if __name__ == "__main__":
    asyncio.run(main())
