import sys
import json
import html
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent
SITE_DIR = BASE_DIR / "site" if (BASE_DIR / "site").exists() else BASE_DIR
DATA_JSON_PATH = SITE_DIR / "data" / "deals.json"
SITE_BASE_URL = "https://games.mytinyworks.com"


def render_cards_html(items: list) -> str:
    cards = []
    for idx, item in enumerate(items, 1):
        title = html.escape(item.get("title", ""))
        store = html.escape(item.get("store", "PC Store"))
        cat = html.escape(item.get("category", "Deals"))
        is_free = bool(item.get("is_free"))
        normal_p = float(item.get("normal_price", 0))
        sale_p = float(item.get("sale_price", 0))
        savings = int(item.get("savings_pct", 0))
        rating = int(item.get("steam_rating", 0))
        metacritic = int(item.get("metacritic", 0))
        img_url = item.get("image_url", "")
        fb_thumb = item.get("fallback_thumb", "")
        deal_url = item.get("deal_url", "#")

        badge_left = (
            '<span class="badge-free">🎁 100% FREE</span>'
            if is_free
            else f'<span class="badge-off">🔥 -{savings}% OFF</span>'
        )
        rating_badge = (
            f'<span class="badge-rating">⭐ {rating}% Steam</span>'
            if rating >= 75
            else (f'<span class="badge-rating">🏆 {metacritic} Meta</span>' if metacritic >= 75 else "")
        )

        price_html = (
            f'<span class="price-free">FREE</span>'
            + (f'<span class="price-old">${normal_p:.2f}</span>' if normal_p > 0 else "")
            if is_free
            else f'<span class="price-sale">${sale_p:.2f}</span><span class="price-old">${normal_p:.2f}</span>'
        )

        cta_label = "Claim Free Game →" if is_free else f"Get Deal on {store} →"
        onerror_js = f"this.onerror=null;this.src='{fb_thumb}';" if fb_thumb else ""

        cards.append(
            f"""                <article class="deal-card" data-category="{cat}">
                    <div class="thumb-wrap">
                        <img src="{img_url}" alt="{title}" class="thumb" loading="lazy" onerror="{onerror_js}">
                        <div class="badges-top">
                            {badge_left}
                            {rating_badge}
                        </div>
                        <span class="store-pill">{store}</span>
                    </div>
                    <div class="card-body">
                        <h2 class="game-title">{title}</h2>
                        <div class="price-row">
                            {price_html}
                        </div>
                        <div class="card-footer">
                            <a href="{deal_url}" target="_blank" rel="noopener sponsored" class="cta-btn {'cta-free' if is_free else ''}" data-id="{item.get('id','')}" data-pos="{idx}">
                                {cta_label}
                            </a>
                        </div>
                    </div>
                </article>"""
        )
    return "\n".join(cards)


def build_json_ld(items: list) -> str:
    elements = []
    for idx, item in enumerate(items, 1):
        elements.append({
            "@type": "ListItem",
            "position": idx,
            "item": {
                "@type": "VideoGame",
                "name": item.get("title", ""),
                "image": item.get("image_url", ""),
                "offers": {
                    "@type": "Offer",
                    "url": item.get("deal_url", SITE_BASE_URL),
                    "priceCurrency": "USD",
                    "price": f"{float(item.get('sale_price', 0)):.2f}",
                    "availability": "https://schema.org/InStock",
                },
            },
        })
    return json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": "LootRadar — Daily Free PC Games & Top Steam Key Deals",
            "url": f"{SITE_BASE_URL}/",
            "numberOfItems": len(items),
            "itemListElement": elements,
        },
        ensure_ascii=False,
        indent=2,
    )


def build_all_site_files() -> list[str]:
    data = json.loads(DATA_JSON_PATH.read_text(encoding="utf-8"))
    items = data.get("items", [])
    updated_at = data.get("updated_at", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    updated_display = data.get("updated_at_display", updated_at)
    free_cnt = sum(1 for i in items if i.get("is_free"))
    paid_cnt = len(items) - free_cnt
    max_off = max([int(i.get("savings_pct", 0)) for i in items if not i.get("is_free")], default=90)

    cards_html = render_cards_html(items)
    json_ld = build_json_ld(items)

    index_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>LootRadar — Daily Free PC Games &amp; Verified Steam Key Deals</title>
    <meta name="description" content="Updated daily: 100% free PC games (Epic Games, Steam) and verified 60-95% OFF Steam key deals from official stores (Fanatical, Humble, GMG).">
    <meta name="robots" content="index, follow">
    <meta name="verification" content="4657fbb3b1a7d854c55cd34aba07fcc3" />
    <link rel="canonical" href="{SITE_BASE_URL}/">
    <meta property="og:type" content="website">
    <meta property="og:title" content="LootRadar — Daily Free PC Games &amp; Verified Steam Key Deals">
    <meta property="og:description" content="100% Free PC Games + Verified Top Steam Key Discounts up to {max_off}% OFF. Updated daily.">
    <meta property="og:url" content="{SITE_BASE_URL}/">
    <script type="application/ld+json">
{json_ld}
    </script>
    <link rel="stylesheet" href="style.css?v=20261215">
</head>
<body>
    <div class="disclosure-bar" role="region" aria-label="Affiliate Disclosure">
        <div class="container disclosure-inner">
            <span class="disc-badge">DISCLOSURE</span>
            <p>Some links on LootRadar are affiliate links to official game stores. We may earn a small commission at no extra cost to you.</p>
        </div>
    </div>

    <header class="site-header">
        <div class="container header-inner">
            <a href="./index.html" class="brand">
                <span class="brand-icon">🎯</span>
                <div>
                    <span class="brand-name">LOOTRADAR</span>
                    <span class="brand-sub">Global PC Game Deals</span>
                </div>
            </a>
            <div class="header-right">
                <span id="update-pill" class="update-pill">Updated: {updated_display}</span>
            </div>
        </div>
    </header>

    <section class="hero">
        <div class="container">
            <div class="hero-box">
                <div class="hero-left">
                    <span class="hero-tag">🎮 Daily Verified PC Game Deals</span>
                    <h1>Free PC Games &amp;<br><span class="accent">Up to {max_off}% OFF</span> Steam Keys</h1>
                    <p class="hero-desc">Real historical prices, verified Steam ratings, and 100% official stores only (Epic, Steam, Fanatical, Humble, GMG). Zero gray-market keys.</p>
                    <div class="hero-actions">
                        <a href="https://t.me/lootradar_pc_deals" target="_blank" rel="noopener" class="tg-btn">✈️ Join Daily Free Game Alerts on Telegram</a>
                    </div>
                </div>
                <div class="hero-stats">
                    <div class="stat">
                        <span class="stat-label">Free Games</span>
                        <strong class="stat-val free" id="stat-free">{free_cnt}</strong>
                    </div>
                    <div class="stat">
                        <span class="stat-label">Steam Deals</span>
                        <strong class="stat-val" id="stat-paid">{paid_cnt}</strong>
                    </div>
                    <div class="stat">
                        <span class="stat-label">Top Discount</span>
                        <strong class="stat-val accent" id="stat-max">-{max_off}%</strong>
                    </div>
                </div>
            </div>
        </div>
    </section>

    <section class="controls">
        <div class="container controls-inner">
            <div class="tabs" id="category-tabs" role="tablist">
                <button class="tab active" data-cat="all">All Deals</button>
                <button class="tab" data-cat="Free PC Games">🎁 Free PC Games</button>
                <button class="tab" data-cat="Top Steam Deals">🔥 Top Steam Deals</button>
            </div>
            <div class="tools">
                <input type="text" id="search-input" placeholder="Search game or store..." aria-label="Search deals">
                <select id="sort-select" aria-label="Sort deals">
                    <option value="featured">✨ Featured</option>
                    <option value="savings">🔥 Highest % Off</option>
                    <option value="price-asc">💰 Lowest Price</option>
                    <option value="rating">⭐ Top Steam Rating</option>
                </select>
            </div>
        </div>
    </section>

    <main class="main-section">
        <div class="container">
            <div id="deals-grid" class="deals-grid">
{cards_html}
            </div>
            <div id="empty-state" class="empty-state hidden">
                <p>No matching game deals found. Try clearing your filter.</p>
            </div>
        </div>
    </main>

    <footer class="site-footer">
        <div class="container">
            <p class="footer-disc"><strong>Affiliate Disclosure:</strong> LootRadar curates PC game discounts from official digital storefronts only. Clicking store links may earn us a referral commission at no additional cost to you. Prices and availability are subject to change by the retailer.</p>
            <p class="footer-copy">© 2026 LootRadar · Data powered by GamerPower &amp; CheapShark · <a href="./sitemap.xml">Sitemap</a></p>
        </div>
    </footer>

    <script src="data/deals.js"></script>
    <script src="app.js"></script>
</body>
</html>
"""

    (SITE_DIR / "index.html").write_text(index_html, encoding="utf-8")

    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url><loc>{SITE_BASE_URL}/</loc><lastmod>{updated_at}</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>\n'
        '</urlset>\n'
    )
    (SITE_DIR / "sitemap.xml").write_text(sitemap, encoding="utf-8")

    robots = f"User-agent: *\nAllow: /\n\nSitemap: {SITE_BASE_URL}/sitemap.xml\n"
    (SITE_DIR / "robots.txt").write_text(robots, encoding="utf-8")

    print("✅ [LootRadar Build] Generated index.html, sitemap.xml, robots.txt")
    return ["index.html", "sitemap.xml", "robots.txt"]


if __name__ == "__main__":
    build_all_site_files()
