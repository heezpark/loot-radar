(function () {
    let allItems = [];
    let currentCat = "all";
    let query = "";
    let sortBy = "featured";

    const grid = document.getElementById("deals-grid");
    const empty = document.getElementById("empty-state");
    const tabs = document.getElementById("category-tabs");
    const searchInput = document.getElementById("search-input");
    const sortSelect = document.getElementById("sort-select");

    async function load() {
        try {
            const res = await fetch("./data/deals.json?t=" + Date.now());
            if (res.ok) {
                const json = await res.json();
                allItems = json.items || [];
                render();
                return;
            }
        } catch (e) {}
        if (window.GAME_DEALS_DATA) {
            allItems = window.GAME_DEALS_DATA.items || [];
            render();
        }
    }

    function render() {
        let list = allItems.filter((it) => {
            const okCat = currentCat === "all" || it.category === currentCat;
            const q = query.trim().toLowerCase();
            const okQ = !q || (it.title || "").toLowerCase().includes(q) || (it.store || "").toLowerCase().includes(q);
            return okCat && okQ;
        });

        if (sortBy === "savings") {
            list.sort((a, b) => (b.savings_pct || 0) - (a.savings_pct || 0));
        } else if (sortBy === "price-asc") {
            list.sort((a, b) => (a.sale_price || 0) - (b.sale_price || 0));
        } else if (sortBy === "rating") {
            list.sort((a, b) => (b.steam_rating || 0) - (a.steam_rating || 0));
        }

        grid.innerHTML = "";
        if (!list.length) {
            empty.classList.remove("hidden");
            return;
        }
        empty.classList.add("hidden");

        list.forEach((it, idx) => {
            const isFree = !!it.is_free;
            const badgeLeft = isFree
                ? `<span class="badge-free">🎁 100% FREE</span>`
                : `<span class="badge-off">🔥 -${it.savings_pct || 0}% OFF</span>`;
            const ratingBadge = it.steam_rating >= 75
                ? `<span class="badge-rating">⭐ ${it.steam_rating}% Steam</span>`
                : (it.metacritic >= 75 ? `<span class="badge-rating">🏆 ${it.metacritic} Meta</span>` : "");
            const priceHtml = isFree
                ? `<span class="price-free">FREE</span>${it.normal_price > 0 ? `<span class="price-old">$${Number(it.normal_price).toFixed(2)}</span>` : ""}`
                : `<span class="price-sale">$${Number(it.sale_price).toFixed(2)}</span><span class="price-old">$${Number(it.normal_price).toFixed(2)}</span>`;
            const ctaLabel = isFree ? "Claim Free Game →" : `Get Deal on ${it.store} →`;

            const card = document.createElement("article");
            card.className = "deal-card";
            card.innerHTML = `
                <div class="thumb-wrap">
                    <img src="${it.image_url}" alt="${it.title}" class="thumb" loading="lazy" onerror="${it.fallback_thumb ? `this.onerror=null;this.src='${it.fallback_thumb}'` : ''}">
                    <div class="badges-top">${badgeLeft}${ratingBadge}</div>
                    <span class="store-pill">${it.store}</span>
                </div>
                <div class="card-body">
                    <h2 class="game-title">${it.title}</h2>
                    <div class="price-row">${priceHtml}</div>
                    <div class="card-footer">
                        <a href="${it.deal_url}" target="_blank" rel="noopener sponsored" class="cta-btn ${isFree ? 'cta-free' : ''}" data-pos="${idx + 1}">${ctaLabel}</a>
                    </div>
                </div>
            `;
            grid.appendChild(card);
        });
    }

    if (tabs) {
        tabs.addEventListener("click", (e) => {
            const btn = e.target.closest(".tab");
            if (!btn) return;
            tabs.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
            currentCat = btn.getAttribute("data-cat") || "all";
            render();
        });
    }
    if (searchInput) searchInput.addEventListener("input", (e) => { query = e.target.value || ""; render(); });
    if (sortSelect) sortSelect.addEventListener("change", (e) => { sortBy = e.target.value || "featured"; render(); });

    load();
})();
