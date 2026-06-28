async function refreshDashboard() {
  const button = document.querySelector("[data-refresh-dashboard]");
  const tableBody = document.querySelector("[data-signals-body]");
  if (!button || !tableBody) return;

  button.disabled = true;
  button.textContent = "刷新中...";
  try {
    const response = await fetch("/api/dashboard", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    const rows = (payload.signals || []).map((row) => `
      <tr>
        <td>${escapeHtml(row.symbol || "")}</td>
        <td>${escapeHtml(row.current_price_text || "暂无可靠数据")}</td>
        <td>${escapeHtml(row.signal_label || "")}</td>
        <td>${escapeHtml(row.strength || "")}</td>
        <td>${escapeHtml(row.risk_level || "")}</td>
        <td>${escapeHtml(row.entry_zone || "")}</td>
        <td>${escapeHtml(row.invalidation_level || "")}</td>
      </tr>
    `).join("");
    tableBody.innerHTML = rows || `<tr><td colspan="7">暂无信号数据</td></tr>`;
    button.textContent = "已刷新";
    window.setTimeout(() => {
      button.textContent = "刷新面板";
      button.disabled = false;
    }, 900);
  } catch (error) {
    console.error(error);
    button.textContent = "刷新失败";
    window.setTimeout(() => {
      button.textContent = "刷新面板";
      button.disabled = false;
    }, 1200);
  }
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function applyFilters() {
  const search = document.querySelector("[data-report-search]");
  const state = document.querySelector("[data-filter-state]");
  const activeChip = document.querySelector("[data-signal-filter].active");
  const term = (search?.value || "").trim().toLowerCase();
  const activeLabel = activeChip?.dataset.signalFilter || "all";

  const signalRows = Array.from(document.querySelectorAll("[data-signal-row]"));
  let visibleSignals = 0;
  signalRows.forEach((row) => {
    const symbol = (row.dataset.symbol || "").toLowerCase();
    const label = row.dataset.label || "";
    const matchesTerm = !term || symbol.includes(term) || label.toLowerCase().includes(term);
    const matchesLabel = activeLabel === "all" || label === activeLabel;
    const visible = matchesTerm && matchesLabel;
    row.classList.toggle("is-hidden", !visible);
    if (visible) visibleSignals += 1;
  });

  const holdingCards = Array.from(document.querySelectorAll("[data-holdings-grid] .action-card"));
  holdingCards.forEach((card) => {
    const symbol = (card.dataset.symbol || "").toLowerCase();
    const action = (card.dataset.action || "").toLowerCase();
    const visible = !term || symbol.includes(term) || action.includes(term);
    card.classList.toggle("is-hidden", !visible);
  });

  const reportCards = Array.from(document.querySelectorAll("[data-report-card]"));
  let visibleReports = 0;
  reportCards.forEach((card) => {
    const date = (card.dataset.reportDate || "").toLowerCase();
    const title = (card.dataset.reportTitle || "").toLowerCase();
    const visible = !term || date.includes(term) || title.includes(term);
    card.classList.toggle("is-hidden", !visible);
    if (visible) visibleReports += 1;
  });

  if (state) {
    const labelText = activeLabel === "all" ? "全部信号" : `信号：${activeLabel}`;
    const searchText = term ? `，关键词：${term}` : "";
    state.textContent = `当前显示 ${labelText}${searchText}。可见信号 ${visibleSignals} 条，可见报告 ${visibleReports} 篇。`;
  }
}

function activateSignalChip(target) {
  document.querySelectorAll("[data-signal-filter]").forEach((chip) => {
    chip.classList.toggle("active", chip === target);
  });
  applyFilters();
}

function initFilters() {
  const search = document.querySelector("[data-report-search]");
  if (search) {
    search.addEventListener("input", applyFilters);
  }
  const chips = document.querySelectorAll("[data-signal-filter]");
  chips.forEach((chip) => {
    chip.addEventListener("click", () => activateSignalChip(chip));
  });
  applyFilters();
}

function updateScrollProgress() {
  const progress = document.querySelector("[data-scroll-progress]");
  if (!progress) return;
  const scrollTop = window.scrollY || document.documentElement.scrollTop || 0;
  const height = document.documentElement.scrollHeight - window.innerHeight;
  const percent = height <= 0 ? 0 : Math.min(100, Math.max(0, (scrollTop / height) * 100));
  progress.style.width = `${percent}%`;
}

function initScrollSpy(linkSelector) {
  const navLinks = Array.from(document.querySelectorAll(linkSelector));
  if (!navLinks.length) return;
  const sectionMap = new Map();
  navLinks.forEach((link) => {
    const href = link.getAttribute("href") || "";
    if (!href.startsWith("#")) return;
    const target = document.querySelector(href);
    if (target) {
      sectionMap.set(target, link);
    }
  });
  if (!sectionMap.size) return;

  const setActive = (activeLink) => {
    navLinks.forEach((link) => {
      link.classList.toggle("is-active", link === activeLink);
    });
  };

  const observer = new IntersectionObserver(
    (entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
      if (!visible) return;
      const activeLink = sectionMap.get(visible.target);
      if (activeLink) setActive(activeLink);
    },
    {
      rootMargin: "-20% 0px -55% 0px",
      threshold: [0.2, 0.45, 0.7],
    },
  );

  sectionMap.forEach((_, section) => observer.observe(section));
}

function initCarousel() {
  const carousels = Array.from(document.querySelectorAll("[data-carousel]"));
  carousels.forEach((carousel) => {
    const slides = Array.from(carousel.querySelectorAll("[data-carousel-slide]"));
    const dots = Array.from(carousel.querySelectorAll("[data-carousel-dot]"));
    const prev = carousel.querySelector("[data-carousel-prev]");
    const next = carousel.querySelector("[data-carousel-next]");
    if (!slides.length) return;

    let active = Math.max(0, slides.findIndex((slide) => slide.classList.contains("is-active")));
    if (active < 0) active = 0;
    let timer = null;

    const render = (index) => {
      active = (index + slides.length) % slides.length;
      slides.forEach((slide, slideIndex) => {
        const isActive = slideIndex === active;
        slide.classList.toggle("is-active", isActive);
        slide.setAttribute("aria-hidden", String(!isActive));
      });
      dots.forEach((dot, dotIndex) => {
        dot.classList.toggle("is-active", dotIndex === active);
      });
    };

    const stop = () => {
      if (timer) {
        window.clearInterval(timer);
        timer = null;
      }
    };

    const start = () => {
      stop();
      timer = window.setInterval(() => render(active + 1), 5200);
    };

    prev?.addEventListener("click", () => {
      render(active - 1);
      start();
    });
    next?.addEventListener("click", () => {
      render(active + 1);
      start();
    });
    dots.forEach((dot, dotIndex) => {
      dot.addEventListener("click", () => {
        render(dotIndex);
        start();
      });
    });

    carousel.addEventListener("mouseenter", stop);
    carousel.addEventListener("mouseleave", start);
    carousel.addEventListener("focusin", stop);
    carousel.addEventListener("focusout", start);

    render(active);
    start();
  });
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-refresh-dashboard]");
  if (!button) return;
  refreshDashboard();
});

document.addEventListener("DOMContentLoaded", () => {
  initFilters();
  initScrollSpy("[data-nav-link]");
  initScrollSpy("[data-rail-link]");
  initScrollSpy("[data-detail-nav-link]");
  initCarousel();
  updateScrollProgress();
  window.addEventListener("scroll", updateScrollProgress, { passive: true });
  window.addEventListener("resize", updateScrollProgress);
});
