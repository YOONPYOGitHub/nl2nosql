"""
MongoDB 스키마 메타데이터 관리 모듈
"""

import os
import json
import asyncio
from datetime import datetime, timezone
from typing import Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection
from .config import DatabaseConfig
from .exceptions import SchemaError, ConnectionError

class SchemaManager:
    """MongoDB 스키마 메타데이터 관리자 (비동기)"""
    
    def __init__(self, db_config: DatabaseConfig):
        """
        SchemaManager 초기화
        
        Args:
            db_config: 데이터베이스 설정
        """
        self.db_config = db_config
        self._client: Optional[AsyncIOMotorClient] = None
        self._schema_cache: Dict[str, dict] = {}
        self._sample_values_cache: Dict[str, dict] = {}  # TTL 기반 sample_values 캐시
        self._sample_values_ttl = int(os.getenv("SAMPLE_VALUES_TTL", "300"))  # 환경변수로 설정 가능
        self._connected = False
    
    async def connect(self) -> None:
        """데이터베이스에 연결"""
        try:
            self._client = AsyncIOMotorClient(self.db_config.uri)
            # 연결 테스트
            await self._client.admin.command("ping")
            self._connected = True
        except Exception as e:
            raise ConnectionError(f"MongoDB 연결 실패: {e}")
    
    async def disconnect(self) -> None:
        """데이터베이스 연결 해제"""
        if self._client:
            self._client.close()
            self._connected = False
            self._schema_cache.clear()
    
    @property
    def is_connected(self) -> bool:
        """연결 상태 확인"""
        return self._connected
    
    async def _ensure_connected(self) -> None:
        """연결 상태 확인 및 자동 연결"""
        if not self._connected:
            await self.connect()
    
    @property
    def schema_collection(self) -> AsyncIOMotorCollection:
        """스키마 레지스트리 컬렉션 반환"""
        if not self._client:
            raise ConnectionError("데이터베이스가 연결되지 않았습니다")
        return self._client[self.db_config.db_name][self.db_config.schema_registry_collection]
    
    @property
    def products_collection(self) -> AsyncIOMotorCollection:
        """제품 컬렉션 반환"""
        if not self._client:
            raise ConnectionError("데이터베이스가 연결되지 않았습니다")
        return self._client[self.db_config.db_name][self.db_config.products_collection]
    
    async def get_schema(self, collection_name: Optional[str] = None) -> dict:
        """
        스키마 메타데이터를 가져옵니다 (캐싱 지원)
        
        Args:
            collection_name: 컬렉션 이름 (기본값: products)
            
        Returns:
            스키마 딕셔너리
        """
        await self._ensure_connected()
        
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        schema_id = f"{self.db_config.db_name}.{collection_name}"
        
        # 캐시에서 확인
        if schema_id in self._schema_cache:
            return self._schema_cache[schema_id]
        
        try:
            schema = await self.schema_collection.find_one({"_id": schema_id})
            if not schema:
                raise SchemaError(f"스키마를 찾을 수 없습니다: {schema_id}")
            
            # 캐시에 저장
            self._schema_cache[schema_id] = schema
            return schema
            
        except Exception as e:
            if isinstance(e, SchemaError):
                raise
            raise SchemaError(f"스키마 로드 실패: {e}")
    
    async def save_schema(self, schema_doc: dict) -> None:
        """
        스키마 메타데이터를 저장합니다
        
        Args:
            schema_doc: 저장할 스키마 문서
        """
        await self._ensure_connected()
        
        try:
            schema_doc["updated_at"] = datetime.now(timezone.utc)
            
            await self.schema_collection.replace_one(
                {"_id": schema_doc["_id"]},
                schema_doc,
                upsert=True
            )
            
            # 캐시 업데이트
            self._schema_cache[schema_doc["_id"]] = schema_doc
            
        except Exception as e:
            raise SchemaError(f"스키마 저장 실패: {e}")
    
    async def create_default_schema(self, collection_name: Optional[str] = None) -> dict:
        """
        Samsung 제품 스키마를 생성합니다
        
        Args:
            collection_name: 컬렉션 이름
            
        Returns:
            생성된 스키마 딕셔너리
        """
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        schema_doc = {
            "_id": f"{self.db_config.db_name}.{collection_name}",
            "collection": collection_name,
            "db": self.db_config.db_name,
            "version": 1,
            "updated_at": datetime.now(timezone.utc),
            "description": "Samsung products catalog with Korean specifications and nested specs structure",
            "primary_key": "goods_id",
            "top_level_fields": [
                "goods_id", "goods_nm", "model_name", "mdl_code", "color", "product_category", 
                "disp", "disp_clsf_nm_list", "estm_score", "sale_prc", "sale_prc1", "sale_prc2", 
                "sale_prc3", "review_num", "review_content", "release_date", "created_at", 
                "imported_at", "imported_from", "source_file", "record_index", "show_yn", 
                "site_cd", "on_sale", "div_pay_apl_yn", "aisc_yn", "pd_url", "dlgt_img_url",
                "ctg_rank_quantity", "ctg_rank_rating", "ctg_rank_recommend", "cstrt_mdl_codes",
                "stock_qty", "usp_desc", "web_cd_dc_amt", "spec"
            ],
            "field_aliases": {
                # ==================================================================================
                # 최상위 필드 - 16개 제품 타입 공통 필드
                # ==================================================================================
                "카테고리": "product_category",
                "제품 카테고리": "product_category",
                "분류": "product_category",
                "category": "product_category",
                
                "색상": "color",
                "컬러": "color",
                "색": "color",
                "color": "color",
                
                "모델": "model_name",
                "모델명": "model_name",
                "model": "model_name",
                "모델 이름": "model_name",
                
                "모델코드": "mdl_code",
                "모델 코드": "mdl_code",
                "제품코드": "mdl_code",
                
                "가격": "sale_prc",
                "판매가": "sale_prc",
                "판매 가격": "sale_prc",
                "price": "sale_prc",
                "얼마": "sale_prc",
                
                "제품명": "goods_nm",
                "상품명": "goods_nm",
                "product name": "goods_nm",
                "이름": "goods_nm",
                
                "평점": "estm_score",
                "별점": "estm_score",
                "rating": "estm_score",
                "점수": "estm_score",
                
                "출시일": "release_date",
                "출시날짜": "release_date",
                "release date": "release_date",
                "언제 나왔어": "release_date",
                
                "리뷰": "review_num",
                "리뷰수": "review_num",
                "리뷰 개수": "review_num",
                "reviews": "review_num",
                
                "판매중": "on_sale",
                "판매여부": "on_sale",
                "구매 가능": "on_sale",
                "on sale": "on_sale",
                "살 수 있어": "on_sale",

                # ==================================================================================
                # Spec 필드 - 사용자 자연어 질문 패턴 기반
                # ==================================================================================
                
                # === IT 제품 공통 (스마트폰/태블릿/웨어러블/PC) ===
                "램": ["spec.기본 사양.RAM", "spec.성능.RAM"],
                "RAM": ["spec.기본 사양.RAM", "spec.성능.RAM"],
                "메모리": ["spec.기본 사양.RAM", "spec.성능.RAM"],
                "memory": ["spec.기본 사양.RAM", "spec.성능.RAM"],
                
                "저장공간": ["spec.기본 사양.저장 용량", "spec.성능.저장 용량", "spec.성능.저장용량"],
                "저장용량": ["spec.기본 사양.저장 용량", "spec.성능.저장 용량", "spec.성능.저장용량"],
                "용량": ["spec.기본 사양.저장 용량", "spec.성능.저장 용량"],
                "storage": ["spec.기본 사양.저장 용량", "spec.성능.저장 용량"],
                "몇기가": ["spec.기본 사양.저장 용량", "spec.성능.저장 용량"],
                
                "CPU": "spec.성능.CPU",
                "프로세서": ["spec.기본 사양.프로세서", "spec.성능.프로세서"],
                "칩": ["spec.기본 사양.프로세서", "spec.성능.프로세서"],
                "processor": ["spec.기본 사양.프로세서", "spec.성능.프로세서"],
                
                "배터리": ["spec.기본 사양.배터리 용량", "spec.배터리.용량"],
                "배터리 용량": ["spec.기본 사양.배터리 용량", "spec.배터리.용량"],
                "battery": ["spec.기본 사양.배터리 용량", "spec.배터리.용량"],
                "mAh": ["spec.기본 사양.배터리 용량", "spec.배터리.용량"],
                
                "급속충전": ["spec.배터리.고속충전", "spec.배터리/충전.고속 충전"],
                "고속충전": ["spec.배터리.고속충전", "spec.배터리/충전.고속 충전"],
                "빠른 충전": ["spec.배터리.고속충전", "spec.배터리/충전.고속 충전"],
                "fast charging": ["spec.배터리.고속충전", "spec.배터리/충전.고속 충전"],
                
                "무선충전": "spec.배터리.무선충전",
                "무선 충전": "spec.배터리.무선충전",
                "wireless charging": "spec.배터리.무선충전",
                
                "배터리 지속시간": ["spec.배터리/충전.사용 시간", "spec.성능.배터리 사용 시간"],
                "사용시간": ["spec.배터리/충전.사용 시간", "spec.성능.배터리 사용 시간"],
                "몇시간": ["spec.배터리/충전.사용 시간", "spec.성능.배터리 사용 시간"],
                
                "충전방식": "spec.배터리/충전.충전 방식",
                "충전 방법": "spec.배터리/충전.충전 방식",
                "어떻게 충전": "spec.배터리/충전.충전 방식",
                
                # === 디스플레이 (TV/모니터/스마트폰/태블릿/사운드바) ===
                "화면 크기": ["spec.기본 사양.화면 크기", "spec.디스플레이.화면 크기", "spec.디자인.화면 크기"],
                "화면": ["spec.기본 사양.화면 크기", "spec.디스플레이.화면 크기"],
                "인치": ["spec.기본 사양.화면 크기", "spec.디스플레이.화면 크기"],
                "screen size": ["spec.기본 사양.화면 크기", "spec.디스플레이.화면 크기"],
                "몇인치": ["spec.기본 사양.화면 크기", "spec.디스플레이.화면 크기"],
                
                "해상도": ["spec.기본 사양.해상도", "spec.디스플레이.해상도", "spec.디자인.해상도"],
                "화질": ["spec.기본 사양.해상도", "spec.디스플레이.해상도"],
                "resolution": ["spec.기본 사양.해상도", "spec.디스플레이.해상도"],
                "4K": ["spec.기본 사양.해상도", "spec.디스플레이.해상도"],
                "UHD": ["spec.기본 사양.해상도", "spec.디스플레이.해상도"],
                
                "주사율": ["spec.디스플레이.주사율", "spec.성능.주사율"],
                "hz": ["spec.디스플레이.주사율", "spec.성능.주사율"],
                "헤르츠": ["spec.디스플레이.주사율", "spec.성능.주사율"],
                "refresh rate": ["spec.디스플레이.주사율", "spec.성능.주사율"],
                "몇hz": ["spec.디스플레이.주사율", "spec.성능.주사율"],
                
                "밝기": ["spec.디스플레이.밝기", "spec.성능.밝기"],
                "니트": ["spec.디스플레이.밝기", "spec.성능.밝기"],
                "brightness": ["spec.디스플레이.밝기", "spec.성능.밝기"],
                "nit": ["spec.디스플레이.밝기", "spec.성능.밝기"],
                
                "HDR": "spec.디스플레이.HDR",
                "HDR 지원": "spec.디스플레이.HDR",
                
                "디스플레이 종류": "spec.디스플레이.종류",
                "화면 종류": "spec.디스플레이.종류",
                "OLED": "spec.디스플레이.종류",
                "AMOLED": "spec.디스플레이.종류",
                
                "디스플레이 유형": "spec.디스플레이.디스플레이 유형",
                "패널": "spec.디자인.패널 타입",
                "패널 종류": "spec.디자인.패널 타입",
                
                "베젤": "spec.디자인.베젤",
                "테두리": "spec.디자인.베젤",
                "베젤 디자인": "spec.디자인.베젤 디자인",
                
                "명암비": "spec.성능.명암비",
                "contrast": "spec.성능.명암비",
                
                "응답속도": "spec.성능.응답속도",
                "반응속도": "spec.성능.응답속도",
                "response time": "spec.성능.응답속도",
                "ms": "spec.성능.응답속도",
                
                # === 연결성 (스마트폰/태블릿/모니터/PC) ===
                "와이파이": ["spec.스마트 기능.WiFi", "spec.연결성.WiFi", "spec.스마트.Wi-Fi"],
                "WiFi": ["spec.스마트 기능.WiFi", "spec.연결성.WiFi", "spec.스마트.Wi-Fi"],
                "Wi-Fi": ["spec.스마트 기능.WiFi", "spec.연결성.WiFi", "spec.스마트.Wi-Fi"],
                "무선인터넷": ["spec.스마트 기능.WiFi", "spec.연결성.WiFi"],
                
                "5G": "spec.연결성.5G",
                "5세대": "spec.연결성.5G",
                
                "블루투스": "spec.연결성.블루투스",
                "Bluetooth": "spec.연결성.Bluetooth",
                
                "HDMI": "spec.연결성.HDMI 포트",
                "HDMI 포트": "spec.연결성.HDMI 포트",
                "HDMI 단자": "spec.연결성.HDMI 포트",
                "HDMI 개수": "spec.입출력.HDMI 포트 수",
                
                "DP": "spec.연결성.DP 포트",
                "디스플레이포트": "spec.연결성.DP 포트",
                "DisplayPort": "spec.연결성.DP 포트",
                
                "USB": "spec.연결성.USB 허브",
                "USB 포트": "spec.연결성.USB 허브",
                "USB 개수": "spec.입출력.USB 포트 수",
                
                "이더넷": "spec.입출력.이더넷",
                "유선랜": "spec.입출력.이더넷",
                "랜포트": "spec.입출력.이더넷",
                
                # === 카메라 (스마트폰/태블릿) ===
                "카메라": ["spec.카메라.후면 카메라", "spec.카메라.전면 카메라"],
                "후면카메라": "spec.카메라.후면 카메라",
                "뒷카메라": "spec.카메라.후면 카메라",
                "rear camera": "spec.카메라.후면 카메라",
                "메인 카메라": "spec.카메라.후면 카메라",
                
                "전면카메라": "spec.카메라.전면 카메라",
                "셀카": "spec.카메라.전면 카메라",
                "전면": "spec.카메라.전면 카메라",
                
                # === 스마트 기능 (전체 제품) ===
                "스마트싱스": "spec.스마트 기능.SmartThings",
                "SmartThings": "spec.스마트 기능.SmartThings",
                "스마트씽즈": "spec.스마트 기능.SmartThings",
                
                "빅스비": "spec.스마트 기능.Bixby 지원",
                "Bixby": "spec.스마트 기능.Bixby 지원",
                "음성인식": ["spec.스마트 기능.음성 인식", "spec.스마트 기능.음성인식"],
                "음성비서": "spec.스마트 기능.음성 비서",
                "음성 명령": ["spec.스마트 기능.음성 인식", "spec.스마트 기능.음성인식"],
                
                "IoT": "spec.스마트 기능.IoT 연동",
                "IoT 연동": "spec.스마트 기능.IoT 연동",
                "스마트홈": "spec.스마트 기능.IoT 연동",
                
                "앱": ["spec.스마트 기능.앱 지원", "spec.스마트 기능.전용 앱", "spec.스마트.앱 알림"],
                "전용앱": "spec.스마트 기능.전용 앱",
                "모바일 앱": ["spec.스마트 기능.앱 지원", "spec.스마트 기능.전용 앱"],
                
                "운영체제": ["spec.기타.운영체제", "spec.스마트 기능.운영체제"],
                "OS": ["spec.기타.운영체제", "spec.스마트 기능.운영체제"],
                "호환OS": "spec.기본 사양.호환 OS",
                
                "미러링": "spec.스마트 기능.모바일 미러링",
                "화면공유": "spec.스마트 기능.모바일 미러링",
                
                # === 웨어러블 전용 ===
                "방수": ["spec.기본 사양.방수 등급", "spec.디자인.방수/방진"],
                "방수등급": "spec.기본 사양.방수 등급",
                "방진": "spec.디자인.방수/방진",
                "IP등급": "spec.기본 사양.방수 등급",
                
                "건강": "spec.스마트 기능.헬스 모니터링",
                "헬스": "spec.스마트 기능.헬스 모니터링",
                "운동": "spec.스마트 기능.운동 모드",
                "운동모드": "spec.스마트 기능.운동 모드",
                "긴급호출": "spec.스마트 기능.긴급 구조 요청",
                "SOS": "spec.스마트 기능.긴급 구조 요청",
                "음악재생": "spec.스마트 기능.음악 재생",
                
                "스트랩": "spec.디자인.스트랩",
                "밴드": "spec.디자인.스트랩",
                
                # === 가전제품 공통 ===
                "에너지효율": ["spec.기본 사양.에너지 소비효율 등급", "spec.기본 사양.에너지 효율등급"],
                "효율등급": ["spec.기본 사양.에너지 소비효율 등급", "spec.기본 사양.에너지 효율등급"],
                "몇등급": ["spec.기본 사양.에너지 소비효율 등급", "spec.기본 사양.에너지 효율등급"],
                
                "소음": ["spec.기본 사양.소음", "spec.성능.소음"],
                "소리": ["spec.기본 사양.소음", "spec.성능.소음"],
                "조용": ["spec.기본 사양.소음", "spec.성능.소음"],
                "dB": ["spec.기본 사양.소음", "spec.성능.소음"],
                
                "크기": ["spec.설치.크기", "spec.크기/무게.크기", "spec.디자인.크기", "spec.디스플레이.크기"],
                "사이즈": ["spec.설치.크기", "spec.크기/무게.크기", "spec.디자인.크기"],
                "size": ["spec.설치.크기", "spec.크기/무게.크기"],
                "가로세로": "spec.설치.크기(폭x높이x깊이)",
                
                "무게": ["spec.설치.무게", "spec.크기/무게.무게", "spec.디자인.무게"],
                "몇kg무게": ["spec.설치.무게", "spec.크기/무게.무게"],
                "weight": ["spec.설치.무게", "spec.크기/무게.무게"],
                
                "제품색상": "spec.디자인.색상",
                "제품컬러": "spec.디자인.색상",
                
                # === 냉장고 ===
                "도어": "spec.기본 사양.도어 개수",
                "도어개수": "spec.기본 사양.도어 개수",
                "몇도어": "spec.기본 사양.도어 개수",
                "문": "spec.기본 사양.도어 개수",
                
                "양문형": "spec.기본 사양.도어 형식",
                "도어형식": "spec.기본 사양.도어 형식",
                "도어방식": "spec.기본 사양.도어 방식",
                
                "냉각방식": "spec.기본 사양.냉각 방식",
                "냉각": "spec.기본 사양.냉각 방식",
                
                "컴프레서": "spec.기본 사양.컴프레서",
                "냉매": "spec.기본 사양.냉매",
                
                "내부조명": "spec.디자인.내부 조명",
                "LED조명": "spec.디자인.내부 조명",
                
                "빌트인": "spec.설치.빌트인 가능",
                "붙박이": "spec.설치.빌트인 가능",
                
                "도어재질": "spec.디자인.도어 재질",
                "핸들": "spec.디자인.핸들 타입",
                "핸들형태": "spec.디자인.핸들 타입",
                
                # === 세탁기/건조기 ===
                "세탁용량": "spec.기본 사양.세탁 용량",
                "세탁kg": "spec.기본 사양.세탁 용량",
                "세탁": "spec.기본 사양.세탁 용량",
                
                "건조용량": "spec.기본 사양.건조 용량",
                "건조": "spec.기본 사양.건조 용량",
                
                "세탁방식": "spec.기본 사양.세탁 방식",
                "드럼": "spec.기본 사양.세탁 방식",
                "통돌이": "spec.기본 사양.세탁 방식",
                
                "건조방식": "spec.기본 사양.건조 방식",
                
                "모터": "spec.기본 사양.모터",
                "인버터": "spec.성능.인버터 모터",
                "인버터모터": "spec.성능.인버터 모터",
                
                "회전속도": "spec.기본 사양.최대 회전속도",
                "RPM": "spec.기본 사양.최대 회전속도",
                
                "AI세탁": "spec.주요 기능.AI 세탁",
                "AI건조": "spec.주요 기능.AI 건조",
                "버블": "spec.주요 기능.버블 세탁",
                "버블세탁": "spec.주요 기능.버블 세탁",
                "스팀": "spec.주요 기능.스팀 살균",
                "스팀살균": "spec.주요 기능.스팀 살균",
                "구김방지": "spec.주요 기능.구김 방지",
                
                # === 에어컨 ===
                "냉방능력": "spec.기본 사양.냉방 능력",
                "냉방": "spec.기본 사양.냉방 능력",
                "몇평": "spec.기본 사양.냉방 면적",
                "평수": "spec.기본 사양.냉방 면적",
                "면적": ["spec.기본 사양.냉방 면적", "spec.성능.적용 면적"],
                
                "냉매종류": "spec.냉매 정보.냉매 종류",
                "냉매충전량": "spec.냉매 정보.냉매 충전량",
                
                "실내기소음": "spec.소음.실내기 소음",
                "실외기소음": "spec.소음.실외기 소음",
                
                "에어컨설치": "spec.디자인.설치 형태",
                "벽걸이": "spec.디자인.설치 형태",
                "스탠드에어컨": "spec.디자인.설치 형태",
                
                # === 청소기 ===
                "흡입력": "spec.성능.흡입력",
                "W": "spec.성능.흡입력",
                
                "먼지통": "spec.편의 기능.먼지통 용량",
                "먼지통용량": "spec.편의 기능.먼지통 용량",
                
                "충전시간": "spec.성능.충전 시간",
                "몇시간충전": "spec.성능.충전 시간",
                
                "청소기타입": "spec.디자인.타입",
                "무선청소기": "spec.디자인.타입",
                "로봇청소기": "spec.디자인.타입",
                
                "LED라이트": "spec.편의 기능.LED 라이트",
                "라이트": "spec.편의 기능.LED 라이트",
                "셀프스탠딩": "spec.편의 기능.셀프 스탠딩",
                
                # === 공기청정기 ===
                "정화방식": "spec.성능.정화방식",
                "필터": "spec.성능.정화방식",
                
                "적용면적": "spec.성능.적용 면적",
                "공기질표시": "spec.편의 기능.공기질 표시",
                "필터교체": "spec.편의 기능.필터 교체 알림",
                
                # === 식기세척기 ===
                "세척방식": "spec.기본 사양.세척 방식",
                "세척": "spec.기본 사양.세척 방식",
                
                "세척프로그램": "spec.성능.세척 프로그램",
                "프로그램": "spec.성능.세척 프로그램",
                
                "물소비량": "spec.성능.물 소비량",
                "전력소비량": "spec.성능.전력 소비량",
                
                "자가진단": "spec.스마트.자가 진단",
                
                # === TV ===
                "모델연도": "spec.기본 사양.모델 연도",
                "출시년도": ["spec.기본 사양.출시년도", "spec.기본 사양.모델 연도"],
                "몇년도": ["spec.기본 사양.출시년도", "spec.기본 사양.모델 연도"],
                
                "디스플레이": ["spec.기본 사양.디스플레이", "spec.디자인.디스플레이"],
                "화면형태": "spec.기본 사양.화면 형태",
                "곡면": "spec.기본 사양.화면 형태",
                
                "스피커": "spec.사운드.스피커 출력",
                "스피커출력": "spec.사운드.스피커 출력",
                "음향": "spec.사운드.음향 기술",
                "음향기술": "spec.사운드.음향 기술",
                "채널": ["spec.기본 사양.채널", "spec.사운드.채널 구성"],
                "사운드": ["spec.사운드.스피커 출력", "spec.오디오.사운드 출력"],
                "Q심포니": "spec.사운드.Q-심포니",
                
                "VESA": "spec.디자인.VESA 마운트 지원",
                "벽걸이지원": "spec.디자인.VESA 마운트 지원",
                
                # === 오디오/사운드바 ===
                "오디오출력": "spec.연결성.오디오 출력",
                "사운드기술": ["spec.오디오.사운드 기술", "spec.사운드.음향 기술"],
                "EQ": "spec.스마트 기능.EQ 설정",
                "이퀄라이저": "spec.스마트 기능.EQ 설정",
                "사운드바스탠드": "spec.디자인.스탠드 타입",
                
                # === 오븐/전자레인지 ===
                "조리모드": "spec.성능.조리 모드",
                "요리모드": "spec.성능.조리 모드",
                
                "최대온도": "spec.성능.최대 온도",
                "온도": "spec.성능.최대 온도",
                
                "예열시간": "spec.성능.예열 시간",
                "예열": "spec.성능.예열 시간",
                
                "자동요리": "spec.기능.자동 요리 메뉴",
                "자동메뉴": "spec.기능.자동 요리 메뉴",
                
                "해동": "spec.기능.해동 기능",
                "이유식": "spec.기능.아기 이유식 모드",
                "아기이유식": "spec.기능.아기 이유식 모드",
                
                "전자레인지용량": "spec.기본 사양.용량",
                "식기세척기용량": "spec.기본 사양.용량",
                "오븐용량": "spec.디자인.용량",
                
                "출력": "spec.기본 사양.출력",
                "W출력": "spec.기본 사양.출력",
                
                "전자레인지도어": "spec.기본 사양.도어 방식",
                "조작방식": "spec.기본 사양.조작 방식",
                "전원": "spec.기본 사양.전원",
                
                "타이머": ["spec.기능.타이머", "spec.편의 기능.타이머"],
                "타이머기능": ["spec.기능.타이머", "spec.편의 기능.타이머"],
                
                "도어락": "spec.편의 기능.도어락",
                "자동세척": "spec.편의 기능.자동세척",
                
                "재질": "spec.디자인.재질",
                "설치타입": ["spec.디자인.설치 타입", "spec.디자인.설치 형태"],
                
                # === 태블릿 전용 ===
                "펜": "spec.기타.펜 지원",
                "S펜": "spec.기타.펜 지원",
                "스타일러스": "spec.기타.펜 지원",
                
                # === 모니터 전용 ===
                "디스플레이타입": "spec.디자인.디스플레이 타입",
                "내구성": "spec.디자인.내구성",
                "마감": "spec.디자인.마감",
                "소재": "spec.디자인.소재",
                
                # === 기타 공통 ===
                "설치방식": "spec.설치.설치 방식",
                "전원요구사항": "spec.설치.전원 요구사항",
                "문열림방향": "spec.설치.문 열림 방향",
                "콘덴서": "spec.기본 사양.콘덴서",
            },
            "intent_hints": [
                # 구매 관련
                "buy", "price", "cost", "cheapest", "budget", "expensive", "가격", "구매", "저렴", "비싼",
                "recommend", "best", "top", "추천", "좋은", "베스트",
                
                # 16개 제품 타입 (한글 + 영문)
                "TV", "television", "티비",
                "건조기", "dryer",
                "공기청정기", "air purifier", "air cleaner",
                "냉장고", "refrigerator", "fridge",
                "모니터", "monitor", "display",
                "사운드바", "soundbar", "sound bar",
                "세탁기", "washing machine", "washer",
                "스마트폰", "smartphone", "phone", "휴대폰",
                "식기세척기", "dishwasher",
                "에어컨", "air conditioner", "AC",
                "오디오", "audio", "speaker", "스피커",
                "오븐", "oven",
                "웨어러블", "wearable", "watch", "워치", "smartwatch",
                "전자레인지", "microwave",
                "청소기", "vacuum", "vacuum cleaner", "cleaner",
                "태블릿", "tablet",
                
                # 공통 속성
                "색상", "color", "블랙", "화이트", "실버", "골드", "블루", "black", "white", "silver", "gold", "blue",
                "용량", "capacity", "리터", "liter", "인치", "inch", "크기", "size",
                "WiFi", "와이파이", "스마트", "smart", "AI", "빅스비", "bixby",
                "efficiency", "효율", "등급", "grade", "소비전력", "power",
                "availability", "재고", "stock", "판매중", "on sale",
                "rating", "평점", "리뷰", "reviews", "점수", "score"
            ],
            "allowed_projection": [
                # === 기본 정보 (19개) - 사용자에게 필수적인 정보 ===
                "goods_id", "goods_nm", "model_name", "mdl_code", "color", "product_category", 
                "disp", "estm_score", "sale_prc", "sale_prc1", "sale_prc2", "sale_prc3", 
                "review_num", "review_content", "release_date", "on_sale", "show_yn",
                "pd_url", "dlgt_img_url",
                
                # === 주요 Spec (약 30개) - 구매 결정에 중요한 핵심 스펙만 ===
                
                # 공통: 디자인 & 크기/무게
                "spec.디자인.색상",
                "spec.디자인.크기",
                "spec.디자인.무게",
                "spec.크기/무게.크기",
                "spec.크기/무게.무게",
                
                # 공통: 에너지 효율
                "spec.기본 사양.에너지 소비효율 등급",
                
                # IT 제품: 디스플레이 (TV/모니터/스마트폰/태블릿)
                "spec.디스플레이.화면 크기",
                "spec.디스플레이.해상도",
                "spec.디스플레이.주사율",
                "spec.기본 사양.화면 크기",
                "spec.기본 사양.해상도",
                
                # IT 제품: 성능 (스마트폰/태블릿/PC)
                "spec.성능.프로세서",
                "spec.성능.RAM",
                "spec.기본 사양.프로세서",
                "spec.기본 사양.RAM",
                "spec.기본 사양.저장 용량",
                
                # IT 제품: 연결성 & 스마트 기능
                "spec.연결성.WiFi",
                "spec.연결성.5G",
                "spec.연결성.Bluetooth",
                "spec.스마트 기능.WiFi",
                "spec.스마트 기능.SmartThings",
                "spec.스마트 기능.Bixby 지원",
                
                # IT 제품: 배터리 (모바일/웨어러블)
                "spec.배터리/충전.사용 시간",
                "spec.배터리/충전.고속 충전",
                "spec.기본 사양.배터리 용량",
                
                # IT 제품: 카메라 (스마트폰/태블릿)
                "spec.카메라.전면 카메라",
                "spec.카메라.후면 카메라",
                
                # 생활가전: 용량 (냉장고/세탁기/건조기)
                "spec.기본 사양.용량",
                "spec.기본 사양.세탁 용량",
                "spec.기본 사양.건조 용량",
                
                # 생활가전: 에어컨
                "spec.기본 사양.냉방 능력",
                "spec.기본 사양.냉방 면적",
                
                # 생활가전: 주요 기능
                "spec.주요 기능.AI 세탁",
                "spec.주요 기능.AI 건조",
                "spec.주요 기능.스팀 살균",
                
                # 청소기: 성능
                "spec.성능.흡입력",
                "spec.편의 기능.먼지통 용량",
                
                # 주방가전: 조리 기능
                "spec.성능.조리 모드",
                "spec.기능.자동 요리 메뉴",
                "spec.성능.최대 온도",
            ],
            "recommended_indexes": [
                {"keys": [("product_category", 1), ("color", 1)], "options": {"name": "ix_category_color"}},
                {"keys": [("sale_prc", 1)], "options": {"name": "ix_price"}},
                {"keys": [("estm_score", -1)], "options": {"name": "ix_rating_desc"}},
                {"keys": [("model_name", 1)], "options": {"name": "ix_model"}},
                {"keys": [("on_sale", 1)], "options": {"name": "ix_on_sale"}},
                {"keys": [("release_date", -1)], "options": {"name": "ix_release_date_desc"}},
                {"keys": [("review_num", -1)], "options": {"name": "ix_review_num_desc"}}
            ]
            # sample_values는 동적으로 생성됨 (_generate_dynamic_sample_values 메서드 사용)
        }
        
        await self.save_schema(schema_doc)
        return schema_doc
    
    async def create_recommended_indexes(self, collection_name: Optional[str] = None) -> List[str]:
        """
        권장 인덱스를 생성합니다
        
        Args:
            collection_name: 컬렉션 이름
            
        Returns:
            생성된 인덱스 이름 리스트
        """
        await self._ensure_connected()
        
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        schema = await self.get_schema(collection_name)
        recommended_indexes = schema.get("recommended_indexes", [])
        
        if not recommended_indexes:
            return []
        
        created_indexes = []
        collection = self.products_collection
        
        for index_info in recommended_indexes:
            try:
                keys = index_info.get("keys", [])
                options = index_info.get("options", {})
                
                index_name = await collection.create_index(keys, **options)
                created_indexes.append(index_name)
                
            except Exception as e:
                # 인덱스 생성 실패는 경고만 출력하고 계속 진행
                print(f"⚠️ 인덱스 생성 실패 {options.get('name', str(keys))}: {e}")
        
        return created_indexes
    
    def get_field_aliases(self, collection_name: Optional[str] = None) -> dict:
        """
        캐시된 스키마에서 필드 별칭을 동기적으로 반환
        
        Args:
            collection_name: 컬렉션 이름
            
        Returns:
            필드 별칭 딕셔너리
        """
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        schema_id = f"{self.db_config.db_name}.{collection_name}"
        schema = self._schema_cache.get(schema_id, {})
        return schema.get("field_aliases", {})
    
    def get_allowed_projection(self, collection_name: Optional[str] = None) -> List[str]:
        """
        캐시된 스키마에서 허용된 프로젝션 필드를 동기적으로 반환
        
        Args:
            collection_name: 컬렉션 이름
            
        Returns:
            허용된 필드 리스트
        """
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        schema_id = f"{self.db_config.db_name}.{collection_name}"
        schema = self._schema_cache.get(schema_id, {})
        return schema.get("allowed_projection", [])
    
    async def get_sample_values(self, collection_name: Optional[str] = None) -> dict:
        """
        TTL 기반 동적 샘플 값 반환
        
        Args:
            collection_name: 컬렉션 이름
            
        Returns:
            샘플 값 딕셔너리
        """
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        schema_id = f"{self.db_config.db_name}.{collection_name}"
        
        # TTL 체크
        if self._is_sample_values_expired(schema_id):
            # 만료됨 → 동적 생성
            fresh_values = await self._generate_dynamic_sample_values(collection_name)
            
            # TTL 캐시 갱신
            self._sample_values_cache[schema_id] = {
                "data": fresh_values,
                "cached_at": datetime.now(timezone.utc),
                "ttl": self._sample_values_ttl
            }
            
            return fresh_values
        
        # 캐시 유효 → 반환
        return self._sample_values_cache[schema_id]["data"]
    
    def _is_sample_values_expired(self, schema_id: str) -> bool:
        """sample_values 캐시 만료 여부 확인"""
        if schema_id not in self._sample_values_cache:
            return True
            
        cache_entry = self._sample_values_cache[schema_id]
        cached_at = cache_entry["cached_at"]
        ttl_seconds = cache_entry["ttl"]
        
        return (datetime.now(timezone.utc) - cached_at).total_seconds() > ttl_seconds
    
    async def _generate_dynamic_sample_values(self, collection_name: Optional[str] = None, retry_count: int = 0) -> dict:
        """
        MongoDB에서 동적으로 sample_values 생성 (재시도 로직 포함)
        product_category별로 제품군을 구분하여 각 3개씩 샘플링
        
        Args:
            collection_name: 컬렉션 이름
            retry_count: 현재 재시도 횟수
            
        Returns:
            제품군별 샘플 데이터가 포함된 딕셔너리
            구조: {
                "product_types": ["TV", "냉장고", "세탁기", ...],
                "samples_by_type": {
                    "TV": [
                        {"goods_id": "...", "color": "...", "spec": {...}, ...},
                        {...}, {...}
                    ],
                    "냉장고": [...],
                    ...
                }
            }
        """
        max_retries = 3
        retry_delay_seconds = [1, 2, 5]  # 각 재시도별 대기시간
        
        await self._ensure_connected()
        
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        collection = self.products_collection
        
        try:
            # 1. product_category.1 레벨에서 중복 제거된 제품군 추출
            product_types = await collection.distinct("product_category.1")
            product_types = [pt for pt in product_types if pt and str(pt).strip()]
            
            if not product_types:
                raise SchemaError("제품군(product_category.1) 데이터가 없습니다")
            
            # 2. 각 제품군별로 3개씩 샘플 문서 추출
            samples_by_type = {}
            
            for product_type in product_types:
                try:
                    # 해당 제품군의 문서 3개 샘플링
                    pipeline = [
                        {"$match": {"product_category.1": product_type}},
                        {"$sample": {"size": 3}}
                    ]
                    
                    type_samples = []
                    async for doc in collection.aggregate(pipeline):
                        # _id는 ObjectId이므로 문자열로 변환
                        doc["_id"] = str(doc["_id"])
                        type_samples.append(doc)
                    
                    if type_samples:
                        samples_by_type[product_type] = type_samples
                        
                except Exception as e:
                    # 개별 제품군 실패는 건너뛰기
                    print(f"⚠️ 제품군 '{product_type}' 샘플 추출 실패: {e}")
                    continue
            
            if not samples_by_type:
                raise SchemaError("제품군별 샘플 추출에 모두 실패했습니다")
            
            # 3. 결과 구조 생성
            result = {
                "product_types": sorted(samples_by_type.keys()),
                "samples_by_type": samples_by_type
            }
            
            return result
            
        except Exception as e:
            if retry_count < max_retries:
                # 재시도 로직
                delay = retry_delay_seconds[min(retry_count, len(retry_delay_seconds) - 1)]
                print(f"⚠️ Sample values 생성 실패 (시도 {retry_count + 1}/{max_retries + 1}): {e}")
                print(f"🔄 {delay}초 후 재시도...")
                
                await asyncio.sleep(delay)
                return await self._generate_dynamic_sample_values(collection_name, retry_count + 1)
            else:
                # 최대 재시도 횟수 초과 시 에러 발생
                error_msg = f"Sample values 동적 생성 최종 실패 ({max_retries + 1}회 시도 후): {e}"
                print(f"❌ {error_msg}")
                raise SchemaError(error_msg)
    
    async def refresh_cache(self, collection_name: Optional[str] = None) -> None:
        """
        스키마 캐시를 새로고침합니다 (sample_values 캐시 포함)
        
        Args:
            collection_name: 컬렉션 이름
        """
        if not collection_name:
            collection_name = self.db_config.products_collection
        
        schema_id = f"{self.db_config.db_name}.{collection_name}"
        
        # 캐시에서 제거
        self._schema_cache.pop(schema_id, None)
        self._sample_values_cache.pop(schema_id, None)  # sample_values 캐시 초기화
        
        # 다시 로드
        await self.get_schema(collection_name)
    
    def format_sample_docs_for_prompt(self, sample_docs: dict, max_samples_per_type: int = 3) -> str:
        """
        제품군별 샘플 문서를 프롬프트용 텍스트로 포맷팅
        
        Args:
            sample_docs: get_sample_values()가 반환한 딕셔너리
            max_samples_per_type: 제품군당 최대 샘플 수 (기본 3개)
            
        Returns:
            프롬프트에 포함할 텍스트
        """
        if not sample_docs or "samples_by_type" not in sample_docs:
            return ""
        
        sections = ["**REAL DATABASE STRUCTURE - Sample Documents by Product Type:**", ""]
        sections.append("**IMPORTANT:** Each product type has its own unique spec structure.")
        sections.append("Always use the ACTUAL field paths from these samples, not assumptions!")
        sections.append("")
        
        samples_by_type = sample_docs.get("samples_by_type", {})
        
        # 모든 제품군 포함
        for product_type in sorted(samples_by_type.keys()):
            samples = samples_by_type[product_type][:max_samples_per_type]
            
            sections.append(f"**{product_type} ({len(samples)} Sample Documents):**")
            sections.append("```json")
            sections.append("[")
            
            for i, doc in enumerate(samples):
                # 전체 문서 포함 (_id 제외)
                full_doc = {k: v for k, v in doc.items() if k != "_id"}
                
                sections.append(json.dumps(full_doc, indent=2, ensure_ascii=False))
                if i < len(samples) - 1:
                    sections.append(",")
            
            sections.append("]")
            sections.append("```")
            sections.append("")
        
        sections.append("**KEY INSIGHTS FROM SAMPLES:**")
        sections.append("- Each product type has DIFFERENT spec structures (see above)")
        sections.append("- ALWAYS check actual field paths in the samples for the specific product type")
        sections.append("- WiFi/SmartThings/Bixby field locations VARY by product type")
        sections.append("- Some fields exist ONLY in specific product types (e.g., '배터리' only in mobile devices)")
        sections.append("- If a field doesn't exist in samples, DON'T use it in the query!")
        sections.append("")
        
        return "\n".join(sections)