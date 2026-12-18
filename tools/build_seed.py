#!/usr/bin/env python3
"""seed.sql 생성기 — 🏆 한국형 실시간 티어 메이커 씨앗 16개 주제.

- 주제 16개 (한국인 취향 인기 주제) × 항목 8~10개
- 주제별 현실적인 초기 투표(티어 제출·항목 등급 점수)를 결정적 난수로 생성
- 댓글·신고 시드 포함 (숨김 댓글 3개, 신고 대기 댓글 4건)
- 실행: python3 tools/build_seed.py  →  seed.sql
"""
from __future__ import annotations

import json
import pathlib
import random
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "seed.sql"
NOW = datetime(2026, 12, 18, 3, 0, 0, tzinfo=timezone.utc)  # 2026-12-18 12:00 KST

# (slug, title, emoji, category, description, days_ago, pinned, [(name, hint, target_mean)])
TOPICS = [
    (
        "convenience-night-snack", "편의점 야식", "🍢", "food",
        "밤 12시 편의점 불빛에 이끌린 당신의 진짜 최애 야식은?", 9, 1,
        [
            ("삼각김밥", "참치마요·전주비빔", 4.2),
            ("컵라면", "국물이 땡길 때", 4.6),
            ("꼬치 어묵", "따뜻한 국물 한 모금", 4.0),
            ("닭가슴살", "다이어트의 친구", 2.2),
            ("핫바", "한 손에 쏙", 3.4),
            ("컵우동", "가볍게 한 그릇", 3.5),
            ("감자 고로케", "바삭한 튀김", 3.9),
            ("치킨 가라아게", "편의점 치킨의 정석", 4.3),
            ("계란찜", "고소한 한 컵", 3.1),
            ("바나나우유", "야식엔 역시 단거", 3.7),
        ],
    ),
    (
        "chicken-brands", "치킨 브랜드", "🍗", "food",
        "배달 앱을 켜면 늘 고민되는 치킨 프랜차이즈 티어", 10, 1,
        [
            ("교촌치킨", "간장·허니의 원조", 4.3),
            ("bhc치킨", "뿌링클의 본가", 4.4),
            ("BBQ치킨", "치킨대학의 자존심", 4.1),
            ("굽네치킨", "오븐구이의 대명사", 3.6),
            ("푸라닭", "블랙마요로 뜬 신흥강자", 3.9),
            ("노랑통닭", "동네 치킨의 정석", 3.5),
            ("처갓집양념치킨", "양념치킨 원조", 3.8),
            ("멕시카나", "매운 양념의 추억", 3.0),
            ("페리카나", "호남의 자존심", 2.9),
            ("60계치킨", "고메·매운양념", 3.2),
        ],
    ),
    (
        "franchise-burger", "프랜차이즈 버거", "🍔", "food",
        "패스트푸드 버거 체인의 가성비·맛 티어", 8, 0,
        [
            ("맘스터치", "싸이버거 신화", 4.4),
            ("버거킹", "와퍼의 화력", 4.2),
            ("맥도날드", "빅맥과 감튀", 4.0),
            ("롯데리아", "추억의 양념치킨버거", 2.9),
            ("KFC", "징거버거", 3.3),
            ("노브랜드 버거", "가성비 끝판왕", 3.9),
            ("프랭크버거", "동네 수제버거 맛", 3.2),
            ("다운타우너", "아보카도버거", 3.5),
            ("쉑쉑버거", "뉴욕버거의 기준", 3.7),
            ("슈퍼스타버거", "가성비 신흥 강자", 3.4),
        ],
    ),
    (
        "cafe-franchise", "카페 프랜차이즈", "☕", "food",
        "아메리카노 한 잔의 가성비와 맛, 당신의 최애 카페는?", 7, 0,
        [
            ("스타벅스", "커피계의 스탠다드", 4.1),
            ("메가커피", "가성비 커피의 대명사", 4.3),
            ("컴포즈커피", "더 싸게, 더 자주", 3.9),
            ("빽다방", "빽사장님의 큰 컵", 3.8),
            ("투썸플레이스", "케이크와 함께", 3.4),
            ("이디야커피", "동네 카페의 자리", 3.0),
            ("커피빈", "부드러운 클래식", 2.8),
            ("할리스", "분위기 맛집", 2.9),
            ("폴바셋", "우유가 맛있는 라떼", 3.6),
            ("매머드커피", "작지만 강한 가성비", 3.5),
        ],
    ),
    (
        "ramyeon", "라면", "🍜", "food",
        "한국인에게 라면은 국민 음식! 봉지 라면 티어표", 10, 0,
        [
            ("신라면", "국민 라면의 기준", 4.4),
            ("진라면", "순한 맛의 강자", 4.0),
            ("짜파게티", "짜장계의 정점", 4.2),
            ("너구리", "얼큰한 해물맛", 3.8),
            ("안성탕면", "구수한 된장 국물", 3.7),
            ("삼양라면", "원조의 자존심", 3.3),
            ("불닭볶음면", "매운맛의 글로벌 스타", 3.9),
            ("육개장사발면", "컵라면의 클래식", 3.5),
            ("오징어짬뽕", "해물 짬뽕 국물", 3.1),
            ("김치라면", "김치를 넣으면 더 맛있는", 2.9),
        ],
    ),
    (
        "ice-cream", "아이스크림", "🍦", "food",
        "편의점 아이스크림 냉동고 앞에서의 진지한 고민", 6, 0,
        [
            ("월드콘", "바닐라·초코의 고전", 4.2),
            ("투게더", "욕조 한 통의 행복", 4.5),
            ("메로나", "메론맛의 스테디", 4.0),
            ("비비빅", "추억의 단팥 얼음", 3.8),
            ("돼지바", "초코 콘의 원조", 3.9),
            ("죠스바", "수박맛의 클래식", 3.4),
            ("스크류바", "요구르트맛 꼬챙이", 3.5),
            ("엔초", "초코 코팅의 끝판", 3.1),
            ("빵빠레", "멜론바와 메론맛", 3.0),
            ("설레임", "밀크쉐이크 같은 한 모금", 3.2),
        ],
    ),
    (
        "ott-platforms", "OTT 플랫폼", "📺", "culture",
        "2026년 구독료를 낼 가치가 있는 OTT 플랫폼 티어", 9, 1,
        [
            ("넷플릭스", "오리지널의 압도적 물량", 4.5),
            ("티빙", "K-콘텐츠·스포츠", 3.9),
            ("웨이브", "방송사 연합", 3.3),
            ("쿠팡플레이", "와우 멤버십 무료", 4.0),
            ("디즈니+", "마블·스타워즈", 3.2),
            ("왓챠", "영화·작가주의", 2.9),
            ("애플 TV+", "적지만 강력한 오리지널", 3.4),
            ("프라임 비디오", "쇼핑과 함께", 2.6),
            ("라프텔", "애니메이션 전용", 3.5),
        ],
    ),
    (
        "life-appliances", "가성비 생활가전", "🔌", "living",
        "1인 가구라면 특히 궁금한 생활가전 우선순위 티어", 8, 0,
        [
            ("에어프라이어", "냉동식품의 구원투수", 4.5),
            ("전자레인지", "필수 중의 필수", 4.3),
            ("전기밥솥", "밥심의 기본", 4.0),
            ("무선청소기", "바닥 청소가 쉬워진다", 3.9),
            ("공기청정기", "환절기 필수템", 3.5),
            ("제습기", "장마철의 구세주", 3.6),
            ("가습기", "겨울철 목 보호", 3.3),
            ("전기포트", "커피·차 한 잔", 3.8),
            ("블렌더", "쉐이크·스프", 2.9),
            ("인덕션", "자취방 조리 도구", 3.2),
        ],
    ),
    (
        "variety-shows-2026", "2026 예능 프로그램", "🎬", "culture",
        "2026년에도 매주 달리는 예능, 당신의 최애는?", 5, 0,
        [
            ("런닝맨", "16년차 장수 예능", 4.1),
            ("1박 2일", "여행 예능의 클래식", 3.7),
            ("나 혼자 산다", "혼밥·혼술의 정석", 4.2),
            ("아는 형님", "교실 콘셉트 토크", 3.8),
            ("놀면 뭐하니?", "유재석의 실험 예능", 3.6),
            ("전지적 참견 시점", "매니저 참견 토크", 3.5),
            ("삼시세끼", "시골 밥상 힐링", 3.9),
            ("신서유기", "레전드 예능의 귀환", 4.0),
            ("미운 우리 새끼", "어머니들의 관찰일기", 3.1),
            ("유 퀴즈 온 더 블럭", "길거리 토크쇼", 3.4),
        ],
    ),
    (
        "korean-movie-legends", "한국 영화 레전드", "🎥", "culture",
        "몇 번을 봐도 다시 보게 되는 한국 영화 명작 티어", 10, 0,
        [
            ("기생충", "아카데미 4관왕", 4.6),
            ("올드보이", "복수극의 교과서", 4.3),
            ("살인의 추억", "기억은 없는 것이 낫다", 4.2),
            ("극한직업", "웃음 보장 범죄 코미디", 3.9),
            ("범죄도시", "사이다 액션의 시작", 3.8),
            ("태극기 휘날리며", "전쟁의 비극", 3.7),
            ("7번방의 선물", "눈물 보장", 3.5),
            ("내부자들", "정치·경제 블랙 코미디", 3.6),
            ("친절한 금자씨", "미스터리 복수극", 3.3),
            ("왕의 남자", "천만 영화의 서막", 3.2),
        ],
    ),
    (
        "snacks", "과자", "🍪", "food",
        "편의점·마트 과자 코너에서 손이 가는 국민 과자 티어", 6, 0,
        [
            ("포카칩", "감자칩의 정석", 4.2),
            ("새우깡", "국민 스낵", 3.9),
            ("고구마깡", "고소한 고구마", 3.7),
            ("초코파이", "정情의 대명사", 4.0),
            ("오레오", "우유와 함께", 3.6),
            ("칸쵸", "바삭한 초코볼", 3.5),
            ("홈런볼", "초코가 들어간 폭탄", 3.8),
            ("빼빼로", "11월의 스테디", 3.4),
            ("몽쉘", "부드러운 케이크 과자", 3.3),
            ("다이제", "우유 디핑의 원조", 2.9),
        ],
    ),
    (
        "delivery-food", "배달 음식", "🛵", "food",
        "배달 앱을 켰을 때 가장 먼저 손이 가는 메뉴 티어", 7, 0,
        [
            ("치킨", "배달의 절대 강자", 4.6),
            ("피자", "모임의 필수템", 4.0),
            ("족발", "야식엔 역시 족발", 4.1),
            ("보쌈", "가족 단위 메뉴", 3.6),
            ("떡볶이", "매콤한 국민 분식", 3.9),
            ("마라탕", "2020년대 최강자", 4.2),
            ("짜장면", "중식 배달의 기본", 3.4),
            ("초밥", "특별한 날 한 점", 3.8),
            ("샐러드", "죄책감 덜한 선택", 2.5),
            ("국밥", "든든한 한 그릇", 3.3),
        ],
    ),
    (
        "jjigae", "찌개", "🍲", "food",
        "밥 한 공기 뚝딱하게 만드는 찌개 종류 티어", 8, 0,
        [
            ("김치찌개", "한국인의 소울푸드", 4.5),
            ("된장찌개", "구수한 국물", 4.2),
            ("부대찌개", "듬뿍 넣은 햄·치즈", 4.1),
            ("순두부찌개", "보들보들 매콤하게", 3.8),
            ("청국장", "호불호 강한 영양 밥상", 2.6),
            ("동태찌개", "시원한 해물 국물", 3.2),
            ("감자탕", "뼈다귀 듬뿍", 3.7),
            ("알탕", "명란의 고소함", 3.0),
        ],
    ),
    (
        "winter-snacks", "겨울 간식", "🥟", "food",
        "추울 때 길거리에서 손이 절로 가는 겨울 간식 티어", 4, 0,
        [
            ("붕어빵", "겨울 간식의 왕", 4.4),
            ("호떡", "달콤한 꿀맛", 4.2),
            ("군밤", "깐밤의 고소함", 3.8),
            ("군고구마", "따뜻한 달달함", 4.0),
            ("계란빵", "짭조름·달콤", 3.9),
            ("국화빵", "추억의 쫀득함", 3.6),
            ("어묵", "무한 리필 국물", 3.7),
            ("핫초코", "손 녹이는 한 잔", 3.5),
        ],
    ),
    (
        "k-drama-masterpieces", "K-드라마 명작", "🎞", "culture",
        "다시 봐도 명작, 한국 드라마 레전드 티어", 9, 0,
        [
            ("응답하라 1988", "쌍문동의 추억", 4.7),
            ("도깨비", "판타지 로맨스의 정점", 4.2),
            ("미스터 션샤인", "시대극의 품격", 4.1),
            ("사랑의 불시착", "남북 로맨스", 4.0),
            ("오징어 게임", "글로벌 신드롬", 3.9),
            ("SKY 캐슬", "입시 전쟁의 현실", 3.8),
            ("시그널", "시공간 수사극", 3.9),
            ("비밀의 숲", "검경 수사극의 완성", 3.7),
            ("빈센조", "악당의 우아한 복수", 3.6),
            ("내 이름은 김삼순", "2000년대 로코의 전설", 3.2),
        ],
    ),
    (
        "domestic-travel", "국내 여행지", "🧳", "travel",
        "주말에 떠나기 좋은 국내 여행지 티어", 5, 0,
        [
            ("제주도", "섬 전체가 관광지", 4.6),
            ("부산", "바다·야경·어묵", 4.4),
            ("경주", "천년 고도의 유적", 4.2),
            ("강릉", "바다와 커피", 4.1),
            ("여수", "밤바다와 낭만", 3.9),
            ("전주", "한옥마을·비빔밥", 3.8),
            ("속초", "설악산과 청호반", 3.7),
            ("통영", "한려수도 미식 여행", 3.6),
            ("가평", "서울 근교 1시간", 3.3),
            ("서울", "늘 새로움", 3.5),
        ],
    ),
]

# (topic slug, nick, body, hours_ago, hidden, report_reason or None)
COMMENTS = [
    ("convenience-night-snack", "야식러", "컵라면에는 삼각김밥 말아서 먹는 게 진짜 정답이죠 ㅋㅋ", 42, 0, None),
    ("convenience-night-snack", "다이어터", "닭가슴살은 D인데 가라아게가 A인 게 웃프네요. 저도 가라아게 갑니다", 36, 0, None),
    ("convenience-night-snack", "편의점알바", "꼬치 어묵 국물 두 모금까지가 매너입니다", 30, 0, None),
    ("convenience-night-snack", "밤12시", "바나나우유는 야식이라기보다 마무리 디저트로 S", 22, 0, None),
    ("convenience-night-snack", "익명1", "계란찜은 인기가 없는 게 아니라 존재를 모르는 거임", 15, 0, None),
    ("convenience-night-snack", "핫바러버", "핫바는 A는 못 가도 B는 간다고 봅니다", 9, 0, None),
    ("chicken-brands", "치킨한마리", "뿌링클 있는 bhc가 S 아니면 누가 S임? 교촌 헤이온도 강력하지만", 48, 0, None),
    ("chicken-brands", "간장파", "간장 치킨은 교촌이 진리죠. 다만 가격이 A를 깎아먹음", 40, 0, None),
    ("chicken-brands", "오븐구이", "굽네가 B인 건 너무하다. 오븐구이 중에 최고임", 33, 0, None),
    ("chicken-brands", "배달앱요정", "푸라닭 블랙마요 한 번 먹고 빠져나오기 힘듦", 27, 0, None),
    ("chicken-brands", "동네맛집", "노랑통닭은 동네마다 편차가 크니 B 정도가 맞음", 19, 0, None),
    ("chicken-brands", "양념치킨", "처갓집 양념은 옛날 그 맛 그대로라 좋음", 11, 0, None),
    ("franchise-burger", "버거덕", "맘스터치 싸이버거가 1등이라니 가성비까지 쳐주면 납득", 52, 0, None),
    ("franchise-burger", "와퍼파", "버거킹 와퍼 한 잔... 아니 한 개는 진짜 배부릅니다", 44, 0, None),
    ("franchise-burger", "가성비", "노브랜드 버거는 가격 생각하면 A 줘도 아깝지 않음", 37, 0, None),
    ("franchise-burger", "롯니아", "롯데리아 D는 좀 슬프다. 양념치킨버거는 아직 현역인데", 28, 0, None),
    ("franchise-burger", "수제버거", "다운타우너 아보카도버거는 가격이 아쉬워서 B", 20, 0, None),
    ("franchise-burger", "쉑쉑", "쉑쉑은 가격 대비 양이 적어서 B가 한계라고 봐요", 13, 0, None),
    ("cafe-franchise", "커피중독", "메가커피 1500원 아메리카노는 가성비로 압도적", 46, 0, None),
    ("cafe-franchise", "라떼파", "폴바셋 라떼는 우유 맛이 다르긴 하더라구요", 38, 0, None),
    ("cafe-franchise", "스타벅스충", "스타벅스는 가격 빼고 다 좋음. 그래도 A는 간다", 31, 0, None),
    ("cafe-franchise", "동네주민", "이디야는 앉아 있기 편해서 자주 감", 24, 0, None),
    ("cafe-franchise", "빽다방", "빽다방 컵 크기만 보면 가성비 S인데 맛은 B", 17, 0, None),
    ("ramyeon", "라면고수", "신라면이 S인 건 논란의 여지가 없음", 50, 0, None),
    ("ramyeon", "짜장파", "짜파게티는 라면이 아니라 짜장이지만 A는 줘야 함", 43, 0, None),
    ("ramyeon", "매운맛", "불닭은 매운 사람 기준 S, 아닌 사람 기준 C라서 B가 적당", 35, 0, None),
    ("ramyeon", "진라면파", "진라면 순한맛은 아이랑 먹기 딱 좋죠", 26, 0, None),
    ("ramyeon", "삼양팬", "삼양라면은 C가 아니라 B는 돼야 한다고 봅니다", 18, 0, None),
    ("ice-cream", "여름만", "투게더는 한 통 다 먹어도 안 질림", 44, 0, None),
    ("ice-cream", "월드콘파", "월드콘은 끝부분 콘까지 먹는 게 국룰", 36, 0, None),
    ("ice-cream", "비비빅", "비비빅 좋아하는 사람이 이렇게 많다니 반갑네요", 29, 0, None),
    ("ice-cream", "단팥러", "엔초는 초코 코팅이 너무 달아서 B 정도", 21, 0, None),
    ("ice-cream", "메로나", "메로나는 여름에만 생각나서 A", 14, 0, None),
    ("ott-platforms", "정주행러", "넷플릭스 S는 구독료 인상까지 감안해도 맞음", 47, 0, None),
    ("ott-platforms", "와우회원", "쿠팡플레이는 와우 멤버십 있으면 사실상 공짜라 A", 39, 0, None),
    ("ott-platforms", "드라마덕", "티빙은 스포츠 중계만으로도 B는 넘는다", 32, 0, None),
    ("ott-platforms", "왓챠", "왓챠는 영화 좋아하면 좋지만 물량이 아쉬움", 25, 0, None),
    ("ott-platforms", "프라임", "프라임 비디오는 한국 콘텐츠가 너무 적어요", 16, 0, None),
    ("life-appliances", "자취3년", "에어프라이어 없이 자취 못 한다는 말에 공감", 41, 0, None),
    ("life-appliances", "청소왕", "무선청소기는 A 주고 싶은데 배터리 때문에 B", 34, 0, None),
    ("life-appliances", "장마", "제습기는 여름 한 달만 힘내라고 사는 물건", 27, 0, None),
    ("life-appliances", "블렌더", "블렌더는 꺼내 쓰는 게 귀찮아서 C", 19, 0, None),
    ("life-appliances", "인덕션", "인덕션은 자취방이 주는 거라 선택지가 없음", 12, 0, None),
    ("variety-shows-2026", "본방사수", "나 혼자 산다가 A면 런닝맨도 같이 A 가야지요", 33, 0, None),
    ("variety-shows-2026", "주말저녁", "1박 2일은 멤버가 바뀌어도 정서가 그대로라 좋아요", 26, 0, None),
    ("variety-shows-2026", "힐링", "삼시세끼는 밥 먹을 때 틀어두면 최고", 19, 0, None),
    ("variety-shows-2026", "토크쇼", "유 퀴즈는 연출은 좋은데 게스트에 따라 편차가 큼", 11, 0, None),
    ("korean-movie-legends", "시네마", "기생충은 S 확정이죠", 45, 0, None),
    ("korean-movie-legends", "복수극", "올드보이와 친절한 금자씨는 박찬욱의 양대산맥", 37, 0, None),
    ("korean-movie-legends", "웃음", "극한직업은 웃긴 영화 중에서도 최상위권", 30, 0, None),
    ("korean-movie-legends", "액션", "범죄도시는 시리즈가 늘어날수록 힘이 빠져서 B", 22, 0, None),
    ("korean-movie-legends", "눈물", "7번방은 눈물 보장이지만 클리셰가 있어서 B", 13, 0, None),
    ("snacks", "과자부자", "포카칩이 A면 새우깡도 A 가야 하지 않나요", 35, 0, None),
    ("snacks", "초코파이", "초코파이는 파이 중에 최고", 27, 0, None),
    ("snacks", "우유필수", "오레오는 우유 필수, 그냥 먹으면 목이 마름", 20, 0, None),
    ("snacks", "홈런볼", "홈런볼 반갑네요. 초코 양이 예전만 못해서 B", 12, 0, None),
    ("delivery-food", "배달중독", "치킨이 S인 건 이견이 없을 듯", 39, 0, None),
    ("delivery-food", "마라러", "마라탕이 A 공감. 이제 배달 앱의 다크호스", 32, 0, None),
    ("delivery-food", "다이어트", "샐러드가 D라니 다이어터 눈물", 25, 0, None),
    ("delivery-food", "야식", "족발을 야식으로 먹으면 아침에 붓지만 A", 17, 0, None),
    ("delivery-food", "초밥", "초밥은 배달되면 보기가 살짝 아쉬움", 10, 0, None),
    ("jjigae", "밥도둑", "김치찌개 S 공감합니다. 돼지고기 넣어야 진짜임", 37, 0, None),
    ("jjigae", "구수함", "청국장은 호불호지만 잘 끓이면 A급", 29, 0, None),
    ("jjigae", "부대찌개", "부대찌개는 라면 사리까지 넣으면 S", 21, 0, None),
    ("jjigae", "순두부", "순두부찌개 계란 풀면 최고", 13, 0, None),
    ("winter-snacks", "붕어빵", "붕어빵 머리부터 먹는 사람 vs 꼬리부터 먹는 사람", 28, 0, None),
    ("winter-snacks", "호떡", "호떡은 한 입 베면 뜨거워서 조심해야 함", 21, 0, None),
    ("winter-snacks", "겨울밤", "국화빵이 붕어빵보다 쫀득한 게 좋아요", 14, 0, None),
    ("k-drama-masterpieces", "드라마퀸", "응답하라 1988은 S 확정. 보는 사람마다 한 명은 울림", 43, 0, None),
    ("k-drama-masterpieces", "도깨비", "도깨비는 OST까지 포함해서 A", 35, 0, None),
    ("k-drama-masterpieces", "수사극", "비밀의 숲은 조승우·배두나 케미가 미쳤죠", 26, 0, None),
    ("k-drama-masterpieces", "로코", "내 이름은 김삼순은 세대 불문 레전드인데 점수는 짜네요", 15, 0, None),
    ("domestic-travel", "주말여행", "제주도는 늘 S. 비행기 값만 해결되면 매달 가고 싶음", 31, 0, None),
    ("domestic-travel", "부산갈매기", "부산은 바다 보고 먹고 마시고 한 번에 다 됨", 23, 0, None),
    ("domestic-travel", "경주", "경주는 유적지 걸어 다니는 재미가 있죠", 16, 0, None),
    ("domestic-travel", "가평", "가평은 서울에서 가깝지만 할 게 적어서 B", 8, 0, None),
    # 숨김 처리된 스팸성 댓글 3개
    ("chicken-brands", "홍보봇", "여기보다 싼 치킨 가게 소문내요 공지 확인하세요", 20, 1, None),
    ("ott-platforms", "광고", "넷플릭스 계정 저렴하게 판매합니다", 18, 1, "spam"),
    ("life-appliances", "악플러", "이딴 사이트 볼 가치도 없음", 16, 1, "abuse"),
]

# 신고 대기 시드: (comment body 일부, reporter_key, reason, detail)
REPORTS = [
    ("프라임 비디오는 한국 콘텐츠가 너무 적어요", "seed-reporter-1", "other", "주제와 무관한 구독 장려 같아요"),
    ("인덕션은 자취방이 주는 거라 선택지가 없음", "seed-reporter-2", "other", "정보와 다른 의견"),
    ("1박 2일은 멤버가 바뀌어도 정서가 그대로라 좋아요", "seed-reporter-3", "abuse", ""),
    ("범죄도시는 시리즈가 늘어날수록 힘이 빠져서 B", "seed-reporter-4", "spam", "반복 댓글"),
]


def esc(text: str) -> str:
    return str(text).replace("'", "''")


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def sql_value(v):
    if v is None:
        return "NULL"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return f"{v:.4f}"
    return "'" + esc(v) + "'"


def chunked(rows, size=120):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


def main() -> None:
    rng = random.Random(20261218)
    lines: list[str] = []
    lines.append("-- 🏆 한국형 실시간 티어 메이커 — 씨앗 데이터 (tools/build_seed.py 생성)")
    lines.append("-- 모든 INSERT는 INSERT OR IGNORE + 명시적 id (재실행해도 중복 없음)")
    lines.append("PRAGMA foreign_keys = ON;")
    lines.append("")

    topics_rows = []
    items_rows = []
    sub_rows = []
    vote_rows = []
    comment_rows = []
    report_rows = []

    topic_id = 0
    item_id = 0
    sub_id = 0
    vote_id = 0
    comment_id = 0
    report_id = 0
    comment_index = {}  # body -> comment_id

    stats = {"topics": 0, "items": 0, "submissions": 0, "votes": 0, "comments": 0, "reports": 0}
    per_topic = []

    for slug, title, emoji, category, desc, days_ago, pinned, items in TOPICS:
        topic_id += 1
        created = NOW - timedelta(days=days_ago, hours=rng.randint(1, 8))
        topics_rows.append(
            f"({topic_id}, '{esc(slug)}', '{esc(title)}', '{esc(desc)}', '{category}', '{emoji}', 'active', {pinned}, 1, '{iso(created)}', '{iso(created)}')"
        )
        stats["topics"] += 1

        topic_items = []
        for order, (name, hint, _target) in enumerate(items):
            item_id += 1
            topic_items.append((item_id, name, hint, _target, order))
            items_rows.append(
                f"({item_id}, {topic_id}, '{esc(name)}', '{esc(hint)}', '', {order}, '{iso(created)}')"
            )
            stats["items"] += 1

        # 참여자 수: 주제 인기도에 따라 48~128명
        n_voters = rng.randint(48, 128)
        # 주제 전체에 살짝 얹는 개인 편향
        for v in range(n_voters):
            sub_id += 1
            voter = f"seed-t{topic_id:02d}-v{v + 1:03d}"
            # 가입 시각: 주제 등록 이후 ~ NOW 사이
            frac = rng.betavariate(1.4, 1.8)
            span = (NOW - created).total_seconds()
            at = created + timedelta(seconds=span * frac)
            sub_rows.append(f"({sub_id}, {topic_id}, '{voter}', '{iso(at)}', '{iso(at)}')")
            stats["submissions"] += 1

            # 이 참여자의 항목별 등급 생성
            for it_id, _name, _hint, target, _order in topic_items:
                vote_id += 1
                mu = max(1.15, min(4.85, target + rng.gauss(0, 0.22)))
                weights = []
                for g in range(1, 6):
                    d = (g - mu) / 0.78
                    w = 2.718281828 ** (-0.5 * d * d)
                    # 꼬리 보정: 최빈 등급이 비면 희박하게라도
                    weights.append(max(w, 0.004))
                grade = rng.choices([1, 2, 3, 4, 5], weights=weights, k=1)[0]
                vote_rows.append(
                    f"({vote_id}, {topic_id}, {it_id}, '{voter}', {grade}, '{iso(at)}', '{iso(at)}')"
                )
                stats["votes"] += 1

        per_topic.append((title, n_voters, len(topic_items)))

    # 댓글 시드
    for slug, nick, body, hours_ago, hidden, _reason in COMMENTS:
        tid = next(i + 1 for i, t in enumerate(TOPICS) if t[0] == slug)
        comment_id += 1
        at = NOW - timedelta(hours=hours_ago)
        comment_rows.append(
            f"({comment_id}, {tid}, '{esc(body)}', '{esc(nick)}', 'seed-account-disabled', 'seed', {hidden}, '{iso(at)}', '{iso(at)}')"
        )
        comment_index[body] = comment_id
        stats["comments"] += 1

    # 신고 시드 (숨김 댓글 1개에도 신고 1건)
    for body, reporter, reason, detail in REPORTS:
        cid = comment_index.get(body)
        if not cid:
            # 본문 일부 일치로 찾기
            cid = next((v for k, v in comment_index.items() if body in k), None)
        if not cid:
            continue
        report_id += 1
        at = NOW - timedelta(hours=4 + report_id * 3)
        report_rows.append(
            f"({report_id}, {cid}, '{reporter}', '{reason}', '{esc(detail)}', 'open', '{iso(at)}')"
        )
        stats["reports"] += 1
    # 숨김 스팸 댓글 1개에도 신고 기록
    for body, nick, *_ in [
        ("넷플릭스 계정 저렴하게 판매합니다", "", 0, 1, "spam"),
    ]:
        cid = comment_index.get(body)
        if cid:
            report_id += 1
            report_rows.append(
                f"({report_id}, {cid}, 'seed-reporter-9', 'spam', '광고성 댓글', 'open', '{iso(NOW - timedelta(hours=12))}')"
            )
            stats["reports"] += 1

    # ── SQL 출력 ──
    for rows in chunked(topics_rows, 30):
        lines.append(
            "INSERT OR IGNORE INTO topics (id, slug, title, description, category, emoji, status, is_pinned, is_seed, created_at, updated_at) VALUES\n  "
            + ",\n  ".join(rows) + ";"
        )
    lines.append("")
    for rows in chunked(items_rows, 60):
        lines.append(
            "INSERT OR IGNORE INTO items (id, topic_id, name, hint, image_url, sort_order, created_at) VALUES\n  "
            + ",\n  ".join(rows) + ";"
        )
    lines.append("")
    for rows in chunked(sub_rows, 100):
        lines.append(
            "INSERT OR IGNORE INTO tier_submissions (id, topic_id, voter_key, created_at, updated_at) VALUES\n  "
            + ",\n  ".join(rows) + ";"
        )
    lines.append("")
    for rows in chunked(vote_rows, 200):
        lines.append(
            "INSERT OR IGNORE INTO tier_votes (id, topic_id, item_id, voter_key, grade, created_at, updated_at) VALUES\n  "
            + ",\n  ".join(rows) + ";"
        )
    lines.append("")
    for rows in chunked(comment_rows, 60):
        lines.append(
            "INSERT OR IGNORE INTO comments (id, topic_id, body, author_nick, password_hash, password_salt, is_hidden, created_at, updated_at) VALUES\n  "
            + ",\n  ".join(rows) + ";"
        )
    lines.append("")
    for rows in chunked(report_rows, 60):
        lines.append(
            "INSERT OR IGNORE INTO reports (id, comment_id, reporter_key, reason, detail, status, created_at) VALUES\n  "
            + ",\n  ".join(rows) + ";"
        )
    lines.append("")

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT.name}: {OUT.stat().st_size / 1024:.1f} KB")
    print(json.dumps(stats, ensure_ascii=False))
    for title, n, items in per_topic:
        print(f"  - {title}: 참여 {n}명 · 항목 {items}개")


if __name__ == "__main__":
    main()
