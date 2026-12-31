import asyncio
import xml.etree.ElementTree as ET
import re
from datetime import datetime
import math
import os
from urllib.parse import unquote
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

app = FastAPI(title="상권레이더 Pro 무료 전국 상권분석 서버")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _http_client(timeout: float = 15.0) -> httpx.AsyncClient:
    """Cloud Run 등에서 apis.data.go.kr IPv6 라우팅 지연/타임아웃을 방지하기 위해 IPv4를 사용합니다."""
    return httpx.AsyncClient(
        timeout=timeout,
        transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0", retries=1),
    )

BASE_URL = "https://apis.data.go.kr/B553077/api/open/sdsc2"
FTC_BASE_URL = "https://apis.data.go.kr/1130000/FftcAreaIndutyAvrStatsService"
POP_BASE_URL = "https://apis.data.go.kr/1741000/stdgPpltnHhStus"
BIZINFO_BASE_URL = "https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService"
RAW_KEY = os.getenv("DATA_GO_KR_KEY", "").strip()
SERVICE_KEY = unquote(RAW_KEY) if "%" in RAW_KEY else RAW_KEY
ECOS_API_KEY = os.getenv("ECOS_API_KEY", "").strip()
KOSIS_API_KEY = os.getenv("KOSIS_API_KEY", "").strip()
KAKAO_REST_API_KEY = os.getenv("KAKAO_REST_API_KEY", "").strip()
VWORLD_API_KEY = os.getenv("VWORLD_API_KEY", "").strip()

FRANCHISE_KEYWORDS = (
    "스타벅스", "메가엠지씨", "메가MGC", "컴포즈", "빽다방", "이디야",
    "투썸", "할리스", "파스쿠찌", "공차", "매머드", "더벤티", "디저트39",
    "탐앤탐스", "엔제리너스", "커피빈", "폴바셋", "블루보틀", "만랩",
    "바나프레소", "텐퍼센트", "우지커피", "감성커피", "달콤커피", "요거프레소",
    "교촌", "BHC", "BBQ", "푸라닭", "노랑통닭", "굽네", "네네치킨",
    "페리카나", "처갓집", "호식이", "자담치킨", "지코바", "60계",
    "도미노피자", "피자헛", "파파존스", "피자스쿨", "피자마루", "반올림피자",
    "맘스터치", "롯데리아", "버거킹", "맥도날드", "노브랜드버거", "써브웨이",
    "본죽", "김밥천국", "죠스떡볶이", "엽기떡볶이", "신전떡볶이", "명랑핫도그",
    "홍콩반점", "새마을식당", "역전할머니맥주", "한신포차", "배스킨라빈스", "던킨",
    "설빙", "작심", "초심", "어라운드", "GS25", "CU", "세븐일레븐",
    "이마트24", "올리브영", "다이소", "파리바게뜨", "뚜레쥬르"
)

def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))

def extract_items(payload: dict) -> list:
    if not isinstance(payload, dict):
        return []
    if "items" in payload:
        items = payload.get("items", [])
    elif isinstance(payload.get("Response"), dict) and "items" in payload["Response"]:
        items = payload["Response"].get("items", [])
    elif isinstance(payload.get("response"), dict) and "items" in payload["response"]:
        items = payload["response"].get("items", [])
    else:
        body = payload.get("body") or payload.get("response", {}).get("body") or {}
        items = body.get("items", [])
    if isinstance(items, dict):
        items = items.get("item", [])
    if isinstance(items, dict):
        return [items]
    return items or []

def extract_xml_items(xml_text: str) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
        rows = []
        for elem in root.findall(".//item"):
            row = {child.tag: (child.text or "").strip() for child in elem}
            if row:
                rows.append(row)
        return rows
    except Exception:
        return []

def recent_year_months(count: int = 4) -> list[str]:
    now = datetime.now()
    y, m = now.year, now.month
    yms = []
    for i in range(1, count + 1):
        mm = m - i
        yy = y
        while mm <= 0:
            mm += 12
            yy -= 1
        yms.append(f"{yy}{mm:02d}")
    return yms

async def fetch_stores(
    lat: float,
    lng: float,
    radius: int,
    inds_lcls_cd: str | None,
    inds_mcls_cd: str | None,
    inds_scls_cd: str | None,
):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="Vercel 환경변수에 DATA_GO_KR_KEY를 등록해 주세요.")

    params = {
        "serviceKey": SERVICE_KEY,
        "pageNo": 1,
        "numOfRows": 100,
        "radius": min(radius, 2000),
        "cx": lng,
        "cy": lat,
        "type": "json",
    }
    if inds_lcls_cd:
        params["indsLclsCd"] = inds_lcls_cd
    if inds_mcls_cd:
        params["indsMclsCd"] = inds_mcls_cd
    if inds_scls_cd:
        params["indsSclsCd"] = inds_scls_cd

    async with _http_client(timeout=15.0) as client:
        res = await client.get(f"{BASE_URL}/storeListInRadius", params=params)
        res.raise_for_status()
        data = res.json()

    body = data.get("body", {})
    items = extract_items(data)
    stores = []
    area_info = None
    for item in items:
        if not item.get("lat") or not item.get("lon"):
            continue
        if area_info is None and item.get("ldongCd"):
            area_info = {
                "stdgCd": item.get("ldongCd"),
                "ldongNm": item.get("ldongNm") or "",
                "adongNm": item.get("adongNm") or "",
                "ctprvnNm": item.get("ctprvnNm") or "",
                "signguNm": item.get("signguNm") or "",
            }
        s_lat, s_lng = float(item["lat"]), float(item["lon"])
        name = item.get("bizesNm", "")
        stores.append({
            "id": item.get("bizesId"),
            "name": name,
            "lclsCd": item.get("indsLclsCd"),
            "mclsCd": item.get("indsMclsCd"),
            "sclsCd": item.get("indsSclsCd"),
            "category": item.get("indsSclsNm"),
            "address": item.get("rdnmAdr") or item.get("lnoAdr"),
            "lat": s_lat,
            "lng": s_lng,
            "distance": haversine_m(lat, lng, s_lat, s_lng),
            "isFranchise": any(k in name for k in FRANCHISE_KEYWORDS),
        })
    return {
        "source": "public_api",
        "totalCount": body.get("totalCount", len(stores)),
        "areaInfo": area_info,
        "stores": stores,
    }

async def fetch_large_upjong():
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")
    async with _http_client(timeout=15.0) as client:
        res = await client.get(
            f"{BASE_URL}/largeUpjongList",
            params={"serviceKey": SERVICE_KEY, "type": "json"},
        )
        res.raise_for_status()
        items = extract_items(res.json())
    return [{"code": i.get("indsLclsCd"), "name": i.get("indsLclsNm")} for i in items if i.get("indsLclsCd")]


async def fetch_middle_upjong(inds_lcls_cd: str):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")
    async with _http_client(timeout=15.0) as client:
        res = await client.get(
            f"{BASE_URL}/middleUpjongList",
            params={"serviceKey": SERVICE_KEY, "indsLclsCd": inds_lcls_cd, "type": "json"},
        )
        res.raise_for_status()
        items = extract_items(res.json())
    return [{"code": i.get("indsMclsCd"), "name": i.get("indsMclsNm")} for i in items if i.get("indsMclsCd")]

async def fetch_small_upjong(inds_lcls_cd: str, inds_mcls_cd: str):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")
    async with _http_client(timeout=15.0) as client:
        res = await client.get(
            f"{BASE_URL}/smallUpjongList",
            params={"serviceKey": SERVICE_KEY, "indsLclsCd": inds_lcls_cd, "indsMclsCd": inds_mcls_cd, "type": "json"},
        )
        res.raise_for_status()
        items = extract_items(res.json())
    return [{"code": i.get("indsSclsCd"), "name": i.get("indsSclsNm")} for i in items if i.get("indsSclsCd")]

async def fetch_ftc_sales(lcls_cd: str | None, region: str | None):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")

    endpoint = "getAreaIndutyAvrOutStats"
    if lcls_cd == "G2":
        endpoint = "getAreaIndutyAvrWhrtStats"
    elif lcls_cd in ("S2", "P1", "Q1", "R1", "I1", "L1"):
        endpoint = "getAreaIndutyAvrSrvcStats"

    last_msg = None
    async with _http_client(timeout=15.0) as client:
        for yr in ("2024", "2023", "2022", "2021", "2020"):
            res = await client.get(
                f"{FTC_BASE_URL}/{endpoint}",
                params={
                    "serviceKey": SERVICE_KEY,
                    "pageNo": 1,
                    "numOfRows": 200,
                    "resultType": "json",
                    "yr": yr,
                },
            )
            if res.status_code != 200:
                last_msg = f"HTTP {res.status_code}"
                continue
            try:
                data = res.json()
            except Exception:
                m = re.search(r"<returnAuthMsg>([^<]+)</returnAuthMsg>|<errMsg>([^<]+)</errMsg>", res.text)
                if m:
                    last_msg = m.group(1) or m.group(2)
                continue
            if isinstance(data, dict) and data.get("resultMsg"):
                last_msg = f"{data.get('resultCode', '')} {data.get('resultMsg', '')}".strip()
            items = extract_items(data)
            if items:
                rows = []
                all_rows = []
                for it in items:
                    area_nm = it.get("areaNm") or it.get("ctpvNm") or ""
                    row_obj = {
                        "yr": yr,
                        "area": area_nm,
                        "industry": it.get("indutyMlsfcNm") or it.get("indutyLclasNm") or it.get("indutyNm") or "-",
                        "avgSales": (
                            it.get("avrgSlsAmt")
                            or it.get("slsAvrgAmt")
                            or it.get("avrgSlsAm")
                            or it.get("avrgSls")
                            or it.get("slsAmt")
                            or next(
                                (
                                    str(v).replace(",", "")
                                    for k, v in it.items()
                                    if k not in ("arUnitAvrgSlsAmt", "arUnitAvrgSls", "yr", "year", "pageNo", "numOfRows")
                                    and ("sls" in k.lower() or "amt" in k.lower() or "sale" in k.lower() or "rvn" in k.lower())
                                    and str(v).replace(",", "").replace(".", "", 1).isdigit()
                                ),
                                None,
                            )
                        ),
                        "areaUnitAvgSales": it.get("arUnitAvrgSlsAmt") or it.get("arUnitAvrgSls"),
                    }
                    all_rows.append(row_obj)
                    if not region or region == "전국" or region in area_nm:
                        rows.append(row_obj)
                final_rows = rows if rows else all_rows
                return {"yr": yr, "endpoint": endpoint, "items": final_rows[:50], "sampleItem": items[0]}

    return {"yr": None, "endpoint": endpoint, "items": [], "message": last_msg or "공정거래위원회 API 활용신청 여부 또는 연도 데이터를 확인해 주세요."}

async def fetch_population(stdg_cd: str | None, lat: float | None, lng: float | None):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")

    async with _http_client(timeout=15.0) as client:
        if not stdg_cd and lat is not None and lng is not None:
            try:
                s_res = await client.get(
                    f"{BASE_URL}/storeListInRadius",
                    params={
                        "serviceKey": SERVICE_KEY,
                        "pageNo": 1,
                        "numOfRows": 5,
                        "radius": 1000,
                        "cx": lng,
                        "cy": lat,
                        "type": "json",
                    },
                )
                if s_res.status_code == 200:
                    for it in extract_items(s_res.json()):
                        if it.get("ldongCd"):
                            stdg_cd = it["ldongCd"]
                            break
            except Exception:
                pass

        if not stdg_cd:
            return {"totalPop": 0, "households": 0, "message": "법정동 코드를 찾을 수 없습니다."}

        for ym in recent_year_months(4):
            for extra in ({"lv": "3", "regSeCd": "1"}, {"lv": "3"}):
                params = {
                    "serviceKey": SERVICE_KEY,
                    "stdgCd": stdg_cd,
                    "srchFrYm": ym,
                    "srchToYm": ym,
                    "type": "json",
                    "resultType": "json",
                    "pageNo": 1,
                    "numOfRows": 1000,
                    **extra,
                }
                try:
                    res = await client.get(f"{POP_BASE_URL}/selectStdgPpltnHhStus", params=params)
                    if res.status_code != 200:
                        continue
                    try:
                        items = extract_items(res.json())
                    except Exception:
                        items = extract_xml_items(res.text)
                except Exception:
                    continue
                if not items:
                    continue

                matched_items = [
                    it for it in items
                    if str(it.get("stdgCd") or "").strip() == str(stdg_cd).strip()
                ]
                target_items = matched_items if matched_items else items

                tot_pop = 0
                hh_cnt = 0
                male_pop = 0
                female_pop = 0
                area_parts = []
                for it in target_items:
                    tp = int(float(it.get("totNmprCnt") or 0))
                    hh = int(float(it.get("hhCnt") or 0))
                    mp = int(float(it.get("maleNmprCnt") or it.get("mNmprCnt") or 0))
                    fp = int(float(it.get("femlNmprCnt") or it.get("fNmprCnt") or 0))
                    tot_pop += tp
                    hh_cnt += hh
                    male_pop += mp
                    female_pop += fp
                    if not area_parts:
                        sgg = it.get("sggNm") or it.get("signguNm") or ""
                        dong = it.get("stdgNm") or it.get("dongNm") or it.get("admmNm") or ""
                        if sgg or dong:
                            area_parts = [sgg, dong]

                if (tot_pop > 0 or hh_cnt > 0) and tot_pop < 5_000_000:
                    return {
                        "stdgCd": stdg_cd,
                        "ym": ym,
                        "areaName": " ".join(p for p in area_parts if p).strip(),
                        "totalPop": tot_pop,
                        "households": hh_cnt,
                        "malePop": male_pop,
                        "femalePop": female_pop,
                        "perHousehold": round(tot_pop / hh_cnt, 2) if hh_cnt else 0,
                    }

    return {"stdgCd": stdg_cd, "totalPop": 0, "households": 0, "message": "행안부 인구 데이터를 불러올 수 없습니다."}


async def fetch_facilities(lat: float, lng: float, radius: int):
    r = min(max(radius, 100), 2000)
    fac_query = (
        f'[out:json][timeout:8];('
        f'nwr["railway"="station"](around:{r},{lat},{lng});'
        f'nwr["station"="subway"](around:{r},{lat},{lng});'
        f'nwr["amenity"~"^(school|university|hospital)$"](around:{r},{lat},{lng});'
        f'nwr["shop"~"^(mall|department_store|supermarket)$"](around:{r},{lat},{lng});'
        f');out center 100;'
    )
    res_query = (
        f'[out:json][timeout:6];'
        f'way["building"~"^(apartments|residential|house|detached)$"](around:{r},{lat},{lng});'
        f'out count;'
    )
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ]

    async def query_overpass(query_str: str):
        async with _http_client(timeout=8.0) as client:
            for ep in endpoints:
                try:
                    res = await client.post(ep, data={"data": query_str})
                    if res.status_code == 200:
                        return res.json()
                except Exception:
                    continue
        return None

    async def fallback_public_facilities():
        if not SERVICE_KEY:
            return []
        targets = [
            ("Q1", "병원"),
            ("P1", "학교"),
            ("G2", "대형쇼핑"),
        ]
        found = []
        seen_names = set()
        async with _http_client(timeout=6.0) as client:
            responses = await asyncio.gather(
                *[
                    client.get(
                        f"{BASE_URL}/storeListInRadius",
                        params={
                            "serviceKey": SERVICE_KEY,
                            "pageNo": 1,
                            "numOfRows": 30,
                            "radius": r,
                            "cx": lng,
                            "cy": lat,
                            "indsLclsCd": lcls,
                            "type": "json",
                        },
                    )
                    for lcls, _ in targets
                ],
                return_exceptions=True,
            )
        for (_, kind), resp in zip(targets, responses):
            if isinstance(resp, Exception) or resp.status_code != 200:
                continue
            try:
                items = extract_items(resp.json())
            except Exception:
                continue
            for it in items:
                name = (it.get("bizesNm") or "").strip()
                scls_nm = it.get("indsSclsNm") or ""
                if not name or not it.get("lat") or not it.get("lon"):
                    continue
                if kind == "학교" and not any(k in (scls_nm + name) for k in ("초등", "중학", "고등", "대학", "학교")):
                    continue
                if kind == "대형쇼핑" and not any(k in (scls_nm + name) for k in ("백화점", "마트", "쇼핑", "아울렛", "몰", "슈퍼")):
                    continue
                if kind == "병원" and not any(k in (scls_nm + name) for k in ("병원", "의원", "치과", "한의원", "메디컬")):
                    continue
                key = f"{kind}:{name}"
                if key in seen_names:
                    continue
                seen_names.add(key)
                found.append({
                    "name": name,
                    "kind": kind,
                    "lat": float(it["lat"]),
                    "lng": float(it["lon"]),
                })
        return found

    fac_data, res_data = await asyncio.gather(
        query_overpass(fac_query),
        query_overpass(res_query),
    )

    facilities = []
    seen = set()
    for el in (fac_data or {}).get("elements", []):
        tags = el.get("tags") or {}
        f_lat = el.get("lat") or (el.get("center") or {}).get("lat")
        f_lng = el.get("lon") or (el.get("center") or {}).get("lon")
        name = (tags.get("name") or "").strip()
        if not f_lat or not f_lng or not name:
            continue
        kind = "집객시설"
        if tags.get("railway") == "station" or tags.get("station") == "subway":
            kind = "지하철역"
        elif tags.get("amenity") in ("school", "university"):
            kind = "학교"
        elif tags.get("amenity") == "hospital":
            kind = "병원"
        elif tags.get("shop"):
            kind = "대형쇼핑"
        key = f"{kind}:{name}"
        if key in seen:
            continue
        seen.add(key)
        facilities.append({"name": name, "kind": kind, "lat": float(f_lat), "lng": float(f_lng)})

    if not facilities:
        facilities = await fallback_public_facilities()

    residential_count = None
    res_elements = (res_data or {}).get("elements") or []
    if res_elements:
        count_tags = res_elements[0].get("tags") or {}
        raw_cnt = count_tags.get("ways") or count_tags.get("total")
        if raw_cnt is not None:
            try:
                residential_count = int(raw_cnt)
            except ValueError:
                residential_count = None

    return {
        "facilities": facilities,
        "residentialCount": residential_count,
    }


ECOS_INDUSTRY_MAP = {
    "NTS:제조": {"bsi": "C0000", "fin": "2000", "label": "제조업", "bizKeyword": "제조"},
    "NTS:건설": {"bsi": "F4100", "fin": "5000", "label": "건설업", "bizKeyword": "건설"},
    "NTS:운수": {"bsi": "H4900", "fin": "8000", "label": "운수·창고업", "bizKeyword": "물류"},
    "NTS:도매": {"bsi": "G4500", "fin": "7000", "label": "도·소매업", "bizKeyword": "유통"},
    "NTS:농림어업": {"bsi": "A0300", "fin": "1000", "label": "농·임·어업(전산업)", "bizKeyword": "농업"},
    "NTS:기타": {"bsi": "Y9900", "fin": "6000", "label": "비제조·서비스업", "bizKeyword": "소상공인"},
    "I2": {"bsi": "Y9950", "fin": "9000", "label": "숙박 및 음식점업", "bizKeyword": "소상공인"},
    "G2": {"bsi": "G4500", "fin": "7000", "label": "도소매업", "bizKeyword": "소상공인"},
    "S2": {"bsi": "Y9950", "fin": "6000", "label": "서비스업", "bizKeyword": "소상공인"},
    "P1": {"bsi": "Y9950", "fin": "6000", "label": "교육·서비스업", "bizKeyword": "소상공인"},
    "Q1": {"bsi": "Y9950", "fin": "6000", "label": "보건·서비스업", "bizKeyword": "소상공인"},
    "R1": {"bsi": "R9000", "fin": "12000", "label": "예술·스포츠·여가", "bizKeyword": "문화"},
    "I1": {"bsi": "I5500", "fin": "9000", "label": "숙박 및 음식점업", "bizKeyword": "관광"},
    "L1": {"bsi": "L6800", "fin": "3000", "label": "부동산업(비제조)", "bizKeyword": "소상공인"},
    "M1": {"bsi": "M7100", "fin": "11000", "label": "전문·과학·기술", "bizKeyword": "기술"},
    "N1": {"bsi": "N7400", "fin": "11000", "label": "사업시설·지원", "bizKeyword": "소상공인"},
}


async def _fetch_ecos_series(client: httpx.AsyncClient, stat_code: str, cycle: str, start_t: str, end_t: str, item1: str, item2: str, item3: str = ""):
    if not ECOS_API_KEY:
        return []
    parts = [stat_code, cycle, start_t, end_t, item1, item2]
    if item3:
        parts.append(item3)
    url = f"https://ecos.bok.or.kr/api/StatisticSearch/{ECOS_API_KEY}/json/kr/1/30/" + "/".join(parts)
    try:
        res = await client.get(url)
        if res.status_code != 200:
            return []
        rows = (res.json().get("StatisticSearch") or {}).get("row") or []
        out = []
        for r in rows:
            v = r.get("DATA_VALUE")
            if v not in (None, "", "-"):
                try:
                    out.append({"time": r.get("TIME"), "value": float(v)})
                except Exception:
                    pass
        return out
    except Exception:
        return []


async def _fetch_ecos_latest(client: httpx.AsyncClient, stat_code: str, cycle: str, start_t: str, end_t: str, item1: str, item2: str, item3: str = ""):
    rows = await _fetch_ecos_series(client, stat_code, cycle, start_t, end_t, item1, item2, item3)
    if not rows:
        return None
    last = rows[-1]
    return {"TIME": last["time"], "DATA_VALUE": str(last["value"])}


async def _fetch_ecos_fin(client: httpx.AsyncClient, stat_code: str, q_start: str, q_end: str, fin_code: str, item3: str):
    row = await _fetch_ecos_latest(client, stat_code, "Q", q_start, q_end, fin_code, "M", item3)
    if row is not None:
        return row
    return await _fetch_ecos_latest(client, stat_code, "Q", q_start, q_end, fin_code, "A", item3)


async def _fetch_bizinfo_notices(client: httpx.AsyncClient, keyword: str):
    if not SERVICE_KEY:
        return {"items": [], "note": "DATA_GO_KR_KEY 미설정"}
    try:
        res = await client.get(
            BIZINFO_BASE_URL,
            params={
                "serviceKey": SERVICE_KEY,
                "pageNo": 1,
                "numOfRows": 15,
                "resultType": "json",
                "dataType": "json",
                "hashtags": keyword,
            },
        )
        if res.status_code != 200:
            return {"items": [], "note": f"HTTP {res.status_code} (15157820 활용신청 필요 가능)"}
        items = []
        try:
            data = res.json()
            items = extract_items(data)
            if not items and isinstance(data, dict) and data.get("jsonArray"):
                items = data.get("jsonArray") or []
        except Exception:
            items = extract_xml_items(res.text)
            if not items:
                m = re.search(r"<returnAuthMsg>([^<]+)</returnAuthMsg>|<errMsg>([^<]+)</errMsg>", res.text)
                if m:
                    return {"items": [], "note": f"공공데이터포털 응답: {m.group(1) or m.group(2)}"}
        notices = []
        for it in items[:6]:
            notices.append({
                "title": it.get("pblancNm") or it.get("title") or "",
                "org": it.get("jrsdInsttNm") or it.get("excInsttNm") or "",
                "period": it.get("reqstBeginEndDe") or it.get("reqstDt") or "",
                "field": it.get("pldirSportRealmLclasCodeNm") or "",
                "url": it.get("pblancUrl") or it.get("rceptEngnHmpgUrl") or "",
            })
        return {"items": [n for n in notices if n["title"]], "note": "ok"}
    except Exception as e:
        return {"items": [], "note": str(e)}


_INSIGHT_CACHE: dict[str, tuple[float, dict]] = {}
_INSIGHT_TTL_SEC = 21600  # 6시간 캐시


async def fetch_industry_insight(lcls_cd: str | None, keyword: str | None):
    cache_key = f"{lcls_cd or ''}|{keyword or ''}"
    now_ts = datetime.now().timestamp()
    cached = _INSIGHT_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) < _INSIGHT_TTL_SEC:
        return cached[1]

    cfg = ECOS_INDUSTRY_MAP.get(lcls_cd or "", ECOS_INDUSTRY_MAP["NTS:기타"])
    now = datetime.now()
    y = now.year
    m_start = f"{y - 1}01"
    m_end = f"{y}12"
    q_start = f"{y - 2}Q1"
    q_end = f"{y}Q4"

    bsi_code = cfg["bsi"]
    fin_code = cfg["fin"]
    biz_kw = (keyword or cfg["bizKeyword"]).strip()

    async with _http_client(timeout=12.0) as client:
        (
            bsi_act_series,
            bsi_out_series,
            sales_act,
            sales_out,
            profit_act,
            profit_out,
            fund_act,
            fund_out,
            labor_act,
            labor_out,
            growth,
            op_margin,
            debt_ratio,
            borrow_dep,
            icr,
            bizinfo,
        ) = await asyncio.gather(
            _fetch_ecos_series(client, "512Y007", "M", m_start, m_end, "AA", bsi_code),
            _fetch_ecos_series(client, "512Y008", "M", m_start, m_end, "BA", bsi_code),
            _fetch_ecos_latest(client, "512Y007", "M", m_start, m_end, "AB", bsi_code),
            _fetch_ecos_latest(client, "512Y008", "M", m_start, m_end, "BB", bsi_code),
            _fetch_ecos_latest(client, "512Y007", "M", m_start, m_end, "AE", bsi_code),
            _fetch_ecos_latest(client, "512Y008", "M", m_start, m_end, "BE", bsi_code),
            _fetch_ecos_latest(client, "512Y007", "M", m_start, m_end, "AO", bsi_code),
            _fetch_ecos_latest(client, "512Y008", "M", m_start, m_end, "BO", bsi_code),
            _fetch_ecos_latest(client, "512Y007", "M", m_start, m_end, "AJ", bsi_code),
            _fetch_ecos_latest(client, "512Y008", "M", m_start, m_end, "BJ", bsi_code),
            _fetch_ecos_fin(client, "502Y001", q_start, q_end, fin_code, "2000"),
            _fetch_ecos_fin(client, "502Y002", q_start, q_end, fin_code, "3000"),
            _fetch_ecos_fin(client, "502Y003", q_start, q_end, fin_code, "2000"),
            _fetch_ecos_fin(client, "502Y003", q_start, q_end, fin_code, "3000"),
            _fetch_ecos_fin(client, "502Y002", q_start, q_end, fin_code, "6000"),
            _fetch_bizinfo_notices(client, biz_kw),
        )

    def val_obj(row):
        if not row:
            return None
        try:
            return {"time": row.get("TIME"), "value": float(row.get("DATA_VALUE"))}
        except Exception:
            return None

    bsi_actual = bsi_act_series[-1] if bsi_act_series else None
    bsi_outlook = bsi_out_series[-1] if bsi_out_series else None

    result = {
        "industryLabel": cfg["label"],
        "hasEcosKey": bool(ECOS_API_KEY),
        "hasKosisKey": bool(KOSIS_API_KEY),
        "bsi": {
            "actual": bsi_actual,
            "outlook": bsi_outlook,
            "actualSeries": bsi_act_series[-12:],
            "outlookSeries": bsi_out_series[-12:],
            "sub": {
                "sales": {"actual": val_obj(sales_act), "outlook": val_obj(sales_out)},
                "profitability": {"actual": val_obj(profit_act), "outlook": val_obj(profit_out)},
                "funding": {"actual": val_obj(fund_act), "outlook": val_obj(fund_out)},
                "labor": {"actual": val_obj(labor_act), "outlook": val_obj(labor_out)},
            },
        },
        "financials": {
            "salesGrowth": val_obj(growth),
            "opMargin": val_obj(op_margin),
            "debtRatio": val_obj(debt_ratio),
            "borrowDep": val_obj(borrow_dep),
            "interestCoverage": val_obj(icr),
        },
        "policies": bizinfo,
    }
    _INSIGHT_CACHE[cache_key] = (now_ts, result)
    return result


def _norm_addr(addr: str | None) -> str:
    return re.sub(r"[\s()]+", "", addr or "")


def _strip_detail_addr(raw: str | None) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    s = s.split(",", 1)[0].strip()
    s = re.sub(r"\([^)]*\)", " ", s).strip()
    s = re.sub(r"\s+(?:지하?\d*층|\d+층|\d+호|B\d+층?|[A-Za-z가-힣]*동\s*\d+호).*$", "", s, flags=re.IGNORECASE).strip()
    return re.sub(r"\s+", " ", s)


async def geocode_place(q: str):
    query = _strip_detail_addr(q) or q.strip()
    if not query:
        raise HTTPException(status_code=400, detail="검색어를 입력해 주세요.")

    async with _http_client(timeout=8.0) as client:
        # 1순위: 카카오 로컬 API (키 설정 시)
        if KAKAO_REST_API_KEY:
            headers = {"Authorization": f"KakaoAK {KAKAO_REST_API_KEY}"}
            for ep in ("address.json", "keyword.json"):
                try:
                    r = await client.get(f"https://dapi.kakao.com/v2/local/search/{ep}", params={"query": query}, headers=headers)
                    if r.status_code == 200:
                        docs = r.json().get("documents") or []
                        if docs:
                            return {
                                "lat": round(float(docs[0]["y"]), 6),
                                "lng": round(float(docs[0]["x"]), 6),
                                "source": f"kakao_{ep.split('.')[0]}",
                                "snapped": True,
                            }
                except Exception:
                    pass

        # 2순위: 국토부 브이월드 API (키 설정 시)
        if VWORLD_API_KEY:
            for addr_type in ("ROAD", "PARCEL"):
                try:
                    r = await client.get(
                        "https://api.vworld.kr/req/address",
                        params={"service": "address", "request": "getcoord", "version": "2.0", "crs": "epsg:4326", "address": query, "refine": "true", "simple": "false", "format": "json", "type": addr_type, "key": VWORLD_API_KEY},
                    )
                    if r.status_code == 200:
                        pt = (((r.json().get("response") or {}).get("result") or {}).get("point")) or {}
                        if pt.get("x") and pt.get("y"):
                            return {
                                "lat": round(float(pt["y"]), 6),
                                "lng": round(float(pt["x"]), 6),
                                "source": f"vworld_{addr_type.lower()}",
                                "snapped": True,
                            }
                except Exception:
                    pass

        # 3순위: OpenStreetMap Nominatim + 업종 무관 소진공 점포 좌표 정밀 보정
        try:
            r = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"format": "json", "countrycodes": "kr", "limit": 1, "q": query},
                headers={"User-Agent": "sbiz-radar-pro/1.0"},
            )
            r.raise_for_status()
            items = r.json()
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"위치 검색 요청 실패: {exc}")

    if not items:
        raise HTTPException(status_code=404, detail=f'"{query}"에 해당하는 위치를 찾을 수 없습니다.')

    lat = round(float(items[0]["lat"]), 6)
    lng = round(float(items[0]["lon"]), 6)
    source = "nominatim"
    snapped = False

    target_norm = _norm_addr(query)
    if SERVICE_KEY and re.search(r"\d", target_norm):
        try:
            nearby = await fetch_stores(lat, lng, 500, None, None, None)
            for s in nearby.get("stores") or []:
                s_addr = _norm_addr(s.get("address"))
                if s_addr and (s_addr == target_norm or s_addr.endswith(target_norm)):
                    lat = round(float(s["lat"]), 6)
                    lng = round(float(s["lng"]), 6)
                    source = "nominatim+sbiz_snap"
                    snapped = True
                    break
        except Exception:
            pass

    return {"lat": lat, "lng": lng, "source": source, "snapped": snapped}


@app.get("/{full_path:path}")
async def vercel_dispatch(
    full_path: str,
    action: str | None = Query(None),
    q: str | None = Query(None),
    lat: float | None = Query(None),
    lng: float | None = Query(None),
    radius: int = Query(500, le=2000),
    inds_lcls_cd: str | None = Query(None),
    inds_mcls_cd: str | None = Query(None),
    inds_scls_cd: str | None = Query(None),
    region: str | None = Query(None),
    stdg_cd: str | None = Query(None),
    keyword: str | None = Query(None),
):
    if action == "geocode" and q:
        return await geocode_place(q)
    if action == "industry_insight":
        return await fetch_industry_insight(inds_lcls_cd, keyword)
    if action == "large":
        return await fetch_large_upjong()
    if action == "middle" and inds_lcls_cd:
        return await fetch_middle_upjong(inds_lcls_cd)
    if action == "small" and inds_lcls_cd and inds_mcls_cd:
        return await fetch_small_upjong(inds_lcls_cd, inds_mcls_cd)
    if action == "ftc_sales":
        return await fetch_ftc_sales(inds_lcls_cd, region)
    if action == "population":
        return await fetch_population(stdg_cd, lat, lng)
    if action == "facilities" and lat is not None and lng is not None:
        return await fetch_facilities(lat, lng, radius)
    if lat is not None and lng is not None:
        return await fetch_stores(lat, lng, radius, inds_lcls_cd, inds_mcls_cd, inds_scls_cd)
    return {"ok": True, "hasDataGoKrKey": bool(SERVICE_KEY)}