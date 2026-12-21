import os
import re
import sys
import html
import json
import time
import argparse
import requests
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode, quote

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 로컬 실행 시 중앙 금고 master.env 로드
if not os.getenv("GITHUB_ACTIONS"):
    try:
        from dotenv import load_dotenv
        vault_path = Path.home() / ".secrets" / "master.env"
        if vault_path.exists():
            load_dotenv(vault_path)
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent
SITE_DIR = BASE_DIR / "site" if (BASE_DIR / "site").exists() else BASE_DIR
DATA_JSON_PATH = SITE_DIR / "data" / "deals.json"
DATA_JS_PATH = SITE_DIR / "data" / "deals.js"
LAST_SEND_PATH = SITE_DIR / "data" / "last_send.json"

USER_AGENT = "LootRadarBot/1.0 (+https://games.mytinyworks.com/)"
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json"}

# CheapShark 스토어 ID 매핑 (Awin 수익 집중을 위해 Fanatical 단독 우선)
STORE_META = {
    "15": {"name": "Fanatical", "badge": "Fanatical"},
}
FANATICAL_AWIN_MID = "118821"


def resolve_gamerpower_direct_url(gp_url: str) -> str:
    """GamerPower 301 리다이렉트를 풀어 Epic Games / Steam 공식 스토어 직링크를 반환합니다."""
    if not gp_url or "gamerpower.com/open/" not in gp_url:
        return gp_url
    try:
        res = requests.get(gp_url, headers=HEADERS, allow_redirects=False, timeout=8)
        loc = (res.headers.get("Location") or "").strip()
        if loc and loc.startswith("http"):
            return loc
    except Exception:
        pass
    return gp_url


def resolve_fanatical_direct_url(title: str) -> str:
    """CheapShark 403 리다이렉트를 우회해 Fanatical 공식 상품 직링크(HEAD 200 검증)를 생성합니다."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower().replace("'", "")).strip("-")
    direct_url = f"https://www.fanatical.com/en/game/{slug}"
    try:
        res = requests.head(direct_url, headers=HEADERS, allow_redirects=True, timeout=6)
        if res.status_code == 200 and "fanatical.com" in res.url:
            return res.url
    except Exception:
        pass
    return f"https://www.fanatical.com/en/search?search={quote(title)}"


def build_affiliate_url(direct_url: str, store_name: str, clickref: str = "") -> str:
    """
    Awin 승인 완료 후 AWIN_PUBLISHER_ID 시크릿(예: 3189071)이 설정되면
    Fanatical 직링크를 Awin 공식 딥링크(clickref 추적 포함)로 자동 변환합니다.
    """
    if not direct_url:
        return "https://games.mytinyworks.com/"

    if store_name == "Fanatical":
        awin_aff_id = os.getenv("AWIN_PUBLISHER_ID", "").strip()
        if awin_aff_id:
            ref_param = f"&clickref={quote(clickref, safe='')}" if clickref else ""
            return (
                f"https://www.awin1.com/cread.php?awinmid={FANATICAL_AWIN_MID}"
                f"&awinaffid={awin_aff_id}{ref_param}&ued={quote(direct_url, safe='')}"
            )

    return direct_url


def fetch_free_pc_games(limit: int = 6, steam_quota: int = 3, epic_quota: int = 3) -> list[dict]:
    """
    GamerPower API에서 현재 무료 배포 중인 PC 정품 게임을 조회합니다.
    - Steam 최대 3개, Epic 최대 3개 우선 할당 후, 6개 미만이면 GOG -> 남은 Epic -> 남은 Steam 순으로 자동 보충
    - 같은 스토어 내에서는 정가(worth) 높은 순 우선 (동가는 API 인기도 순)
    - Steam은 공식 스토어 직링크(Steam)와 외부 키 배포(Steam Key)를 라벨로 구분
    """
    url = "https://www.gamerpower.com/api/giveaways?platform=pc&type=game&sort-by=popularity"
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    raw = resp.json()
    if not isinstance(raw, list):
        return []

    buckets: dict[str, list[dict]] = {"steam": [], "epic": [], "gog": []}
    seen = set()

    for pop_idx, g in enumerate(raw):
        plat_lower = (g.get("platforms") or "").lower()
        if "steam" in plat_lower:
            group = "steam"
        elif "epic games" in plat_lower:
            group = "epic"
        elif "gog" in plat_lower:
            group = "gog"
        else:
            continue

        title = (g.get("title") or "").strip()
        # 불필요한 Giveaway / Key Giveaway 접미어 정리
        clean_title = re.sub(
            r"\s*\([^)]*Giveaway[^)]*\)|\s*(?:Key\s+)?Giveaway$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()
        if not clean_title or clean_title.lower() in seen:
            continue
        seen.add(clean_title.lower())

        worth_raw = (g.get("worth") or "N/A").strip()
        normal_price = 0.0
        m = re.search(r"(\d+(?:\.\d+)?)", worth_raw)
        if m:
            normal_price = float(m.group(1))

        buckets[group].append({
            "group": group,
            "pop_idx": pop_idx,
            "title": clean_title,
            "normal_price": normal_price,
            "raw": g,
        })

    # 각 스토어 내부: 정가(worth) 높은 순 우선, 동가는 GamerPower 인기도 순
    for grp in buckets:
        buckets[grp].sort(key=lambda x: (-x["normal_price"], x["pop_idx"]))

    # 1차 할당: Steam 최대 steam_quota, Epic 최대 epic_quota
    picked: list[dict] = []
    picked.extend(buckets["steam"][:steam_quota])
    picked.extend(buckets["epic"][:epic_quota])

    # 2차 보충: 6개 미만이면 GOG -> 남은 Epic -> 남은 Steam 순으로 보충
    if len(picked) < limit:
        remainders = (
            buckets["gog"]
            + buckets["epic"][epic_quota:]
            + buckets["steam"][steam_quota:]
        )
        for cand in remainders:
            if len(picked) >= limit:
                break
            picked.append(cand)

    # 최종 노출 순서: Steam -> Epic -> GOG 순, 같은 스토어 내 정가 높은 순
    group_order = {"steam": 0, "epic": 1, "gog": 2}
    picked.sort(key=lambda x: (group_order[x["group"]], -x["normal_price"], x["pop_idx"]))

    results = []
    for entry in picked[:limit]:
        g = entry["raw"]
        grp = entry["group"]
        raw_gp_url = g.get("open_giveaway_url") or g.get("gamerpower_url") or ""
        direct_store_url = resolve_gamerpower_direct_url(raw_gp_url)

        if grp == "steam":
            store_label = "Steam" if "store.steampowered.com" in direct_store_url.lower() else "Steam Key"
        elif grp == "epic":
            store_label = "Epic Games Store"
        else:
            store_label = "GOG"

        results.append({
            "category": "Free PC Games",
            "title": entry["title"],
            "store": store_label,
            "normal_price": entry["normal_price"],
            "sale_price": 0.0,
            "savings_pct": 100,
            "steam_rating": 0,
            "metacritic": 0,
            "image_url": g.get("image") or g.get("thumbnail") or "",
            "deal_url": direct_store_url,
            "end_date": (g.get("end_date") or "").replace("N/A", "").strip(),
            "is_free": True,
        })

    return results


def fetch_steam_key_deals(limit: int = 9) -> list[dict]:
    """CheapShark API에서 Fanatical · Humble · GMG의 초특가 정품 PC 게임 딜을 조회합니다."""
    all_candidates = []
    for store_id, meta in STORE_META.items():
        try:
            params = urlencode({
                "storeID": store_id,
                "onSale": 1,
                "lowerPrice": 0.99,
                "upperPrice": 25,
                "pageSize": 25,
            })
            url = f"https://www.cheapshark.com/api/1.0/deals?{params}"
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list):
                continue

            for d in rows:
                savings = round(float(d.get("savings", 0)))
                steam_rating = int(d.get("steamRatingPercent") or 0)
                rating_count = int(d.get("steamRatingCount") or 0)
                metacritic = int(d.get("metacriticScore") or 0)

                # 품질 필터: 실제 할인율 55% 이상 & (스팀 평점 75%+ 또는 메타크리틱 75+)
                if savings < 55:
                    continue
                if steam_rating < 75 and metacritic < 75:
                    continue
                if steam_rating > 0 and rating_count < 200 and metacritic < 75:
                    continue

                # 가능하면 스팀 앱 고화질 헤더 이미지 사용 (깨짐 방지)
                steam_app_id = d.get("steamAppID")
                img_url = (
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{steam_app_id}/header.jpg"
                    if steam_app_id
                    else (d.get("thumb") or "")
                )

                all_candidates.append({
                    "category": "Top Steam Deals",
                    "title": (d.get("title") or "").strip(),
                    "store": meta["name"],
                    "normal_price": round(float(d.get("normalPrice", 0)), 2),
                    "sale_price": round(float(d.get("salePrice", 0)), 2),
                    "savings_pct": savings,
                    "steam_rating": steam_rating,
                    "steam_rating_count": rating_count,
                    "metacritic": metacritic,
                    "image_url": img_url,
                    "fallback_thumb": d.get("thumb") or "",
                    "deal_url": "",
                    "end_date": "",
                    "is_free": False,
                    "deal_score": float(d.get("dealRating") or 0) + (savings * 0.05) + (steam_rating * 0.03),
                })
        except Exception as e:
            print(f"  ⚠️ Store {meta['name']} ({store_id}) fetch error: {e}")

    # 동일 게임 중복 제거 (가장 저렴한 스토어 1건만 유지)
    by_title = {}
    for item in all_candidates:
        key = re.sub(r"[^a-z0-9]", "", item["title"].lower())
        if not key:
            continue
        if key not in by_title or item["sale_price"] < by_title[key]["sale_price"]:
            by_title[key] = item

    # 딜 점수 + 할인율 기준 정렬 후 상위 limit개 엄선 뒤 공식 스토어 직링크 확정
    ranked = sorted(by_title.values(), key=lambda x: (x["deal_score"], x["savings_pct"]), reverse=True)[:limit]
    for idx, item in enumerate(ranked, 1):
        direct_url = resolve_fanatical_direct_url(item["title"]) if item["store"] == "Fanatical" else ""
        clickref = f"lr-{re.sub(r'[^a-z0-9]+', '-', item['title'].lower()).strip('-')[:24]}"
        item["direct_url"] = direct_url
        item["deal_url"] = build_affiliate_url(direct_url, item["store"], clickref=clickref)
    return ranked


def read_last_send_date() -> str:
    try:
        return json.loads(LAST_SEND_PATH.read_text(encoding="utf-8")).get("date", "")
    except Exception:
        return ""


def write_last_send_record(today_utc: str) -> None:
    now_utc = datetime.now(timezone.utc)
    LAST_SEND_PATH.parent.mkdir(parents=True, exist_ok=True)
    LAST_SEND_PATH.write_text(
        json.dumps({"date": today_utc, "sent_at": now_utc.isoformat(timespec="seconds")}, indent=2) + "\n",
        encoding="utf-8",
    )


def publish_to_telegram_channel(items: list[dict], live_url: str, display_date: str) -> bool:
    """영어권 글로벌 텔레그램 공개 채널(@lootradar_pc_deals)로 일간 다이제스트 1건을 발행합니다."""
    bot_token = (os.getenv("GAME_TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    channel_id = (os.getenv("GAME_TELEGRAM_CHANNEL") or "@lootradar_pc_deals").strip()
    if not bot_token or not channel_id or not items:
        return False

    free_items = [i for i in items if i.get("is_free")]
    paid_items = [i for i in items if not i.get("is_free")]
    max_off = max([int(i.get("savings_pct", 0)) for i in paid_items], default=0)

    header = (
        f"🎮 <b>LootRadar Daily · {display_date}</b>\n"
        f"Free Games {len(free_items)} · Steam Deals {len(paid_items)}  |  Up to {max_off}% OFF\n"
    )
    footer = (
        f"\n\n🌐 <a href=\"{live_url}\">Browse All Deals on LootRadar</a>\n\n"
        f"<i>Disclosure: Links may contain affiliate tags that support this channel at no extra cost.</i>"
    )

    sections = []
    if free_items:
        lines = ["\n▍<b>100% Free PC Games</b>"]
        for it in free_items:
            t = html.escape(it["title"][:40] + ("…" if len(it["title"]) > 40 else ""))
            worth = f" (Was ${it['normal_price']:.2f})" if it.get("normal_price", 0) > 0 else ""
            lines.append(f"• {t}\n   <a href=\"{it['deal_url']}\"><b>FREE</b></a>{worth} · {html.escape(it['store'])}")
        sections.append("\n".join(lines))

    if paid_items:
        lines = ["\n▍<b>Top Steam Key Deals (Verified)</b>"]
        for it in paid_items:
            t = html.escape(it["title"][:40] + ("…" if len(it["title"]) > 40 else ""))
            rating_str = f" · ⭐{it['steam_rating']}%" if it.get("steam_rating", 0) >= 75 else ""
            lines.append(
                f"• {t}\n   <a href=\"{it['deal_url']}\"><b>${it['sale_price']:.2f}</b></a> "
                f"(-{it['savings_pct']}% · {html.escape(it['store'])}{rating_str})"
            )
        sections.append("\n".join(lines))

    msg = header + "\n".join(sections) + footer
    try:
        res = requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={
                "chat_id": channel_id,
                "text": msg,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "link_preview_options": {"is_disabled": True},
            },
            timeout=15,
        )
        if res.status_code == 200 and res.json().get("ok"):
            print(f"  ✅ Telegram global digest published to {channel_id}!")
            return True
        print(f"  ⚠️ Telegram publish failed [HTTP {res.status_code}]: {res.text[:200]}")
        return False
    except Exception as e:
        print(f"  ⚠️ Telegram publish error: {e}")
        return False


def update_game_deals(ci_mode: bool = False, force_publish: bool = False) -> bool:
    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.strftime("%Y-%m-%d")
    display_date = now_utc.strftime("%b %d, %Y")
    display_time = now_utc.strftime("%b %d, %H:%M UTC")

    print("🎮 Fetching Free PC Games (GamerPower)...")
    try:
        free_games = fetch_free_pc_games(limit=6)
    except Exception as e:
        print(f"  ❌ GamerPower error: {e}")
        free_games = []

    print("🔥 Fetching Top Steam Key Deals (CheapShark)...")
    try:
        paid_deals = fetch_steam_key_deals(limit=9)
    except Exception as e:
        print(f"  ❌ CheapShark error: {e}")
        paid_deals = []

    all_items = []
    for idx, it in enumerate(free_games + paid_deals, 1):
        it["id"] = f"game-{idx:03d}"
        it["collected_at"] = now_utc.isoformat(timespec="seconds")
        all_items.append(it)
        tag = "FREE" if it["is_free"] else f"${it['sale_price']:.2f} (-{it['savings_pct']}%)"
        print(f"  👉 [{it['category']}] {it['title'][:34]} | {tag} | {it['store']}")

    if not all_items:
        print("❌ No game deals collected.")
        return False

    payload = {
        "updated_at": today_utc,
        "updated_at_display": display_time,
        "date_label": display_date,
        "items": all_items,
    }

    DATA_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    json_str = json.dumps(payload, ensure_ascii=False, indent=2)
    DATA_JSON_PATH.write_text(json_str + "\n", encoding="utf-8")
    DATA_JS_PATH.write_text(f"window.GAME_DEALS_DATA = {json_str};\n", encoding="utf-8")

    live_url = "https://games.mytinyworks.com/"
    if ci_mode or os.getenv("GITHUB_ACTIONS"):
        from site_builder import build_all_site_files
        build_all_site_files()
    else:
        try:
            from deploy_site import deploy_to_github_pages
            live_url = deploy_to_github_pages()
        except Exception as e:
            print(f"  ⚠️ Deploy error: {e}")

    channel_id = (os.getenv("GAME_TELEGRAM_CHANNEL") or "@lootradar_pc_deals").strip()
    if channel_id:
        if not force_publish and read_last_send_date() == today_utc:
            print(f"⏭️ Already published today ({today_utc}). Skipping duplicate broadcast.")
        else:
            if publish_to_telegram_channel(all_items, live_url, display_date):
                write_last_send_record(today_utc)

    print(f"\n🎉 [Done] Updated {len(all_items)} verified PC game deals!")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ci", action="store_true")
    parser.add_argument("--force-publish", action="store_true")
    args = parser.parse_args()
    ok = update_game_deals(ci_mode=args.ci, force_publish=args.force_publish)
    sys.exit(0 if ok else 1)
