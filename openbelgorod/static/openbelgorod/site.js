/* ==========================================================================
   «Открытый Белгород» Editorial UI Controls
   (ГОСТ Р 52872 ob_a11y Cookie, Rubric Drawer, ⌘K Hybrid Search, Scroll Top)
   SPDX-License-Identifier: BSD-3-Clause
   ========================================================================== */
(function () {
  "use strict";

  var root = document.documentElement;
  var COOKIE_NAME = "ob_a11y";
  var COOKIE_MAX_AGE = 315360000;
  var VALID_SCALES = { "85": 1, "100": 1, "125": 1, "150": 1 };
  var VALID_THEMES = { "default": 1, "bw": 1, "wb": 1, "blue": 1 };

  function normalizePrefs(raw) {
    var p = raw || {};
    var scale = String(p.scale || "100");
    var theme = String(p.theme || "default");
    return {
      scale: VALID_SCALES[scale] ? scale : "100",
      theme: VALID_THEMES[theme] ? theme : "default",
      calm: Boolean(p.calm),
      open: Boolean(p.open)
    };
  }

  function isAllDefault(p) {
    return p.scale === "100" && p.theme === "default" && !p.calm && !p.open;
  }

  function serializeCookie(p) {
    return (
      "s:" + p.scale +
      ".t:" + p.theme +
      ".c:" + (p.calm ? "1" : "0") +
      ".o:" + (p.open ? "1" : "0")
    );
  }

  function parseCookie(str) {
    var map = {};
    decodeURIComponent(str || "").replace(/^"|"$/g, "").split(/[.&\s]+/).forEach(function (kv) {
      var parts = kv.split(/[:=]/);
      if (parts.length === 2) map[parts[0]] = parts[1];
    });
    return normalizePrefs({
      scale: map.s,
      theme: map.t,
      calm: map.c === "1",
      open: map.o === "1"
    });
  }

  function writeCookie(p) {
    var norm = normalizePrefs(p);
    if (isAllDefault(norm)) {
      clearCookie();
      return;
    }
    var exp = new Date(Date.now() + COOKIE_MAX_AGE * 1000).toUTCString();
    var secure = window.location && window.location.protocol === "https:" ? "; Secure" : "";
    document.cookie =
      COOKIE_NAME + "=" + serializeCookie(norm) +
      "; Max-Age=" + COOKIE_MAX_AGE +
      "; Expires=" + exp +
      "; Path=/; SameSite=Lax" + secure;
  }

  function clearCookie() {
    var secure = window.location && window.location.protocol === "https:" ? "; Secure" : "";
    document.cookie = COOKIE_NAME + "=; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Path=/; SameSite=Lax" + secure;
    document.cookie = COOKIE_NAME + "=; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Path=/";
  }

  function loadPrefs() {
    var m = document.cookie.match(/(?:^|;\s*)ob_a11y=([^;]+)/);
    if (m && m[1]) {
      return parseCookie(m[1]);
    }
    return normalizePrefs({});
  }

  var state = loadPrefs();

  function applyPrefs(p) {
    state = normalizePrefs(p);
    if (state.scale !== "100") root.setAttribute("data-ob-scale", state.scale);
    else root.removeAttribute("data-ob-scale");

    if (state.theme !== "default") root.setAttribute("data-ob-theme", state.theme);
    else root.removeAttribute("data-ob-theme");

    if (state.calm) root.setAttribute("data-ob-calm", "1");
    else root.removeAttribute("data-ob-calm");

    if (state.open) root.setAttribute("data-ob-a11y-open", "1");
    else root.removeAttribute("data-ob-a11y-open");

    var panel = document.getElementById("ob-a11y-panel");
    if (panel) {
      if (state.open) panel.removeAttribute("hidden");
      else panel.setAttribute("hidden", "");
    }

    document.querySelectorAll("[data-toggle-a11y]").forEach(function (btn) {
      btn.classList.toggle("is-active", state.open);
      btn.setAttribute("aria-expanded", state.open ? "true" : "false");
      btn.setAttribute("aria-pressed", state.open ? "true" : "false");
    });
    document.querySelectorAll("[data-a11y-scale]").forEach(function (btn) {
      var active = btn.getAttribute("data-a11y-scale") === state.scale;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    document.querySelectorAll("[data-a11y-theme]").forEach(function (btn) {
      var active = btn.getAttribute("data-a11y-theme") === state.theme;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    document.querySelectorAll("[data-a11y-calm]").forEach(function (btn) {
      btn.classList.toggle("is-active", state.calm);
      btn.setAttribute("aria-pressed", state.calm ? "true" : "false");
    });
  }

  applyPrefs(state);

  document.addEventListener("click", function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;

    var toggleA11y = t.closest("[data-toggle-a11y]");
    if (toggleA11y) {
      ev.preventDefault();
      state.open = !state.open;
      applyPrefs(state);
      writeCookie(state);
      return;
    }

    var closeA11y = t.closest("[data-close-a11y]");
    if (closeA11y) {
      ev.preventDefault();
      state.open = false;
      applyPrefs(state);
      writeCookie(state);
      return;
    }

    var scaleBtn = t.closest("[data-a11y-scale]");
    if (scaleBtn) {
      ev.preventDefault();
      state.scale = scaleBtn.getAttribute("data-a11y-scale") || "100";
      applyPrefs(state);
      writeCookie(state);
      return;
    }

    var themeBtn = t.closest("[data-a11y-theme]");
    if (themeBtn) {
      ev.preventDefault();
      state.theme = themeBtn.getAttribute("data-a11y-theme") || "default";
      applyPrefs(state);
      writeCookie(state);
      return;
    }

    var calmBtn = t.closest("[data-a11y-calm]");
    if (calmBtn) {
      ev.preventDefault();
      state.calm = !state.calm;
      applyPrefs(state);
      writeCookie(state);
      return;
    }

    var resetBtn = t.closest("[data-a11y-reset]");
    if (resetBtn) {
      ev.preventDefault();
      clearCookie();
      applyPrefs({ scale: "100", theme: "default", calm: false, open: false });
      return;
    }

    // Rubric drawer toggle
    var drawerBtn = t.closest("[data-toggle-rubrics]");
    if (drawerBtn) {
      ev.preventDefault();
      var drawer = document.getElementById("ob-rubric-drawer");
      if (!drawer) return;
      var willOpen = drawer.hasAttribute("hidden");
      if (willOpen) drawer.removeAttribute("hidden");
      else drawer.setAttribute("hidden", "");
      drawerBtn.classList.toggle("is-active", willOpen);
      drawerBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
      return;
    }

    // Search modal open/close
    var openKb = t.closest("[data-open-knowledge-search]");
    if (openKb) {
      ev.preventDefault();
      openSearchModal();
      return;
    }

    var closeKb = t.closest("[data-kb-close]");
    if (closeKb) {
      ev.preventDefault();
      closeSearchModal();
      return;
    }

    var exChip = t.closest("[data-kb-example]");
    if (exChip) {
      ev.preventDefault();
      var q = exChip.getAttribute("data-kb-example") || "";
      var inp = document.querySelector("#ob-kb-modal [data-kb-input]");
      if (inp) {
        inp.value = q;
        inp.dispatchEvent(new Event("input", { bubbles: true }));
        inp.focus();
      }
      return;
    }
  });

  // Wrap legacy rich_text tables in .table-responsive automatically for mobile safety
  document.querySelectorAll(".blk-text table, .blk-rich-text table, .rich-text table").forEach(function (tbl) {
    if (tbl.parentElement && !tbl.parentElement.classList.contains("table-responsive")) {
      var wrap = document.createElement("div");
      wrap.className = "table-responsive";
      tbl.parentNode.insertBefore(wrap, tbl);
      wrap.appendChild(tbl);
      tbl.classList.add("table");
    }
  });

  // Mount interactive django-edw React DataMart bundle (covers, rubricator, v0.2 temporal slider, list/tile toggle)
  if (document.querySelector(".ex-data-mart")) {
    var RU = {
      "Reset all filters": "Сбросить все фильтры",
      "Active filters": "Активные фильтры",
      "Rubricator": "Рубрикатор",
      "Search rubrics...": "Поиск по рубрикам…",
      "Exclude (Alt + click)": "Исключить (Alt + клик)",
      "Filters": "Фильтры",
      "All": "Все",
      "Sort": "Сортировать",
      "Sort by": "Сортировать",
      "Quantity": "Кол-во",
      "View as": "Вид",
      "List view": "Список",
      "Tile view": "Плитка",
      "Table view": "Таблица",
      "Map view": "На карте",
      "list": "Список",
      "tile": "Плитка",
      "of": "из",
      "from": "из",
      "Loading...": "Загрузка…",
      "No results": "Ничего не найдено",
      "No data": "Нет данных",
      "Selected": "Выбрано",
      "Reset": "Сбросить",
      "Clear search": "Очистить поиск",
      "Close": "Закрыть",
      "Collapse branch": "Свернуть ветку",
      "Expand branch": "Раскрыть ветку",
      "Period": "Период",
      "7 d.": "7 дн.",
      "30 d.": "30 дн.",
      "Year": "Год",
      "today": "сегодня",
      "From": "С",
      "To": "По",
      "Period start": "Начало периода",
      "Period end": "Конец периода",
      "10 y.": "10 л.",
      "5 y.": "5 л.",
      "3 y.": "3 г.",
      "1 y.": "1 г.",
      "3 mo.": "3 мес."
    };
    var prevGettext = typeof window.gettext === "function" ? window.gettext : null;
    window.gettext = function (t) {
      if (prevGettext) {
        var res = prevGettext(t);
        if (res && res !== t) return res;
      }
      return Object.prototype.hasOwnProperty.call(RU, t) ? RU[t] : t;
    };
    window.ngettext = window.ngettext || function (s, p, n) { return n === 1 ? s : p; };
    window.Urls = window.Urls || {
      "edw:data-mart-entity-list": function (martId, fmt) {
        return "/edw/api/data-marts/" + martId + "/entities." + (fmt || "json");
      },
      "edw:data-mart-entity-by-subject-list": function (martId, subjIds, fmt) {
        return "/edw/api/data-marts/" + martId + "/entities/" + subjIds + "/subj." + (fmt || "json");
      },
      "edw:data-mart-term-tree": function (martId, fmt) {
        return "/edw/api/data-marts/" + martId + "/terms/tree." + (fmt || "json");
      },
      "edw:entity-detail": function (entityId, fmt) {
        return "/edw/api/entities/" + entityId + "." + (fmt || "json");
      }
    };
    var loadScript = function (src, onload) {
      var s = document.createElement("script");
      s.src = src;
      s.defer = true;
      if (onload) s.onload = onload;
      document.body.appendChild(s);
    };
    loadScript("/static/edw/lib/spin/spin.min.js", function () {
      loadScript("/static/edw/js/bundle.js?v=24");
    });
  }

  // Search modal (⌘K / Ctrl+K) + live fetch
  var modal = document.getElementById("ob-kb-modal");
  var kbInput = modal ? modal.querySelector("[data-kb-input]") : null;
  var kbResults = modal ? modal.querySelector("[data-kb-results]") : null;
  var kbSuggest = modal ? modal.querySelector("[data-kb-suggestions]") : null;
  var kbAllLink = modal ? modal.querySelector("[data-kb-all-link]") : null;
  var kbTimer = null;

  function openSearchModal() {
    if (!modal) {
      window.location.href = "/search/";
      return;
    }
    modal.classList.add("is-open");
    if (kbInput) setTimeout(function () { kbInput.focus(); }, 30);
  }

  function closeSearchModal() {
    if (modal) modal.classList.remove("is-open");
  }

  if (modal) {
    modal.addEventListener("click", function (ev) {
      if (ev.target === modal) closeSearchModal();
    });
  }

  document.addEventListener("keydown", function (ev) {
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      openSearchModal();
    } else if (ev.key === "Escape") {
      closeSearchModal();
      var drawer = document.getElementById("ob-rubric-drawer");
      if (drawer && !drawer.hasAttribute("hidden")) {
        drawer.setAttribute("hidden", "");
        document.querySelectorAll("[data-toggle-rubrics]").forEach(function (b) {
          b.classList.remove("is-active");
          b.setAttribute("aria-expanded", "false");
        });
      }
    }
  });

  function escapeHtml(s) {
    var d = document.createElement("div");
    d.textContent = s || "";
    return d.innerHTML;
  }

  if (kbInput && kbResults) {
    kbInput.addEventListener("input", function () {
      var q = kbInput.value.trim();
      if (kbAllLink) kbAllLink.href = q ? "/search/?q=" + encodeURIComponent(q) : "/search/";
      clearTimeout(kbTimer);
      if (q.length < 2) {
        kbResults.setAttribute("hidden", "");
        if (kbSuggest) kbSuggest.removeAttribute("hidden");
        return;
      }
      kbTimer = setTimeout(function () {
        fetch("/api/publisher/knowledge/search/?q=" + encodeURIComponent(q) + "&limit=6", {
          headers: { "Accept": "application/json" }
        })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            if (!data) return;
            var items = data.documents || data.results || [];
            if (kbSuggest) kbSuggest.setAttribute("hidden", "");
            kbResults.removeAttribute("hidden");
            if (!items.length) {
              kbResults.innerHTML = '<p class="text-muted mb-0">Ничего не найдено. Нажмите Enter для расширенного поиска.</p>';
              return;
            }
            kbResults.innerHTML = items.slice(0, 6).map(function (it) {
              var url = escapeHtml(it.url || "/search/");
              var title = escapeHtml(it.title || "Материал");
              var snippet = it.snippet_html || escapeHtml(it.snippet || "");
              return (
                '<div class="py-2 border-bottom">' +
                  '<a class="fw-semibold d-block" href="' + url + '">' + title + '</a>' +
                  (snippet ? '<div class="small text-muted mt-1">' + snippet + '</div>' : '') +
                '</div>'
              );
            }).join("");
          })
          .catch(function () {});
      }, 220);
    });
  }

  // Back-to-top button with circular scroll progress
  var toTopBtn = document.querySelector("[data-ob-to-top]");
  var toTopRing = document.querySelector("[data-ob-to-top-ring]");
  var CIRC = 135.09;
  if (toTopBtn) {
    function updateScrollTop() {
      var y = window.scrollY || window.pageYOffset || 0;
      var max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      if (y > 420) {
        toTopBtn.removeAttribute("hidden");
        toTopBtn.removeAttribute("aria-hidden");
        toTopBtn.setAttribute("tabindex", "0");
      } else {
        toTopBtn.setAttribute("hidden", "");
        toTopBtn.setAttribute("aria-hidden", "true");
        toTopBtn.setAttribute("tabindex", "-1");
      }
      if (toTopRing) {
        var ratio = Math.min(1, Math.max(0, y / max));
        toTopRing.style.strokeDashoffset = String(CIRC * (1 - ratio));
      }
    }
    window.addEventListener("scroll", updateScrollTop, { passive: true });
    updateScrollTop();
    toTopBtn.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  // =========================================================================
  // Signature «Белый город» Skyline & «об» Mascot Eyes Ambient Micro-Animation
  // (Auto-paused off-screen, in hidden tabs, in Calm Mode, and Reduced Motion)
  // =========================================================================
  var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");

  function canAnimate() {
    if (document.hidden) return false;
    if (reducedMotion && reducedMotion.matches) return false;
    if (root.hasAttribute("data-ob-calm")) return false;
    return true;
  }

  // 1. Seamless 360° Looped Belgorod Panorama Ribbon (8 landmarks, 3280x208 per tile):
  //    0: Vladimir, 1: Shchepkin Theatre, 2: Prokhorovka Bell Tower, 3: Ferris Wheel,
  //    4: Art Museum, 5: Rotonda & Balloons, 6: Vezyolka & BelSU, 7: Diorama & Chalk Hills.
  var skyRibbons = Array.prototype.slice.call(document.querySelectorAll("[data-ob-sky-ribbon]"));
  var SCENE_COUNT = 8;

  function pickNonRepeatingScene() {
    var prev = -1;
    try {
      var raw = window.sessionStorage ? window.sessionStorage.getItem("ob_sky_scene") : null;
      if (raw !== null && !isNaN(parseInt(raw, 10))) prev = parseInt(raw, 10);
    } catch (e) {}
    var idx = Math.floor(Math.random() * SCENE_COUNT);
    if (idx === prev) {
      idx = (idx + 1 + Math.floor(Math.random() * (SCENE_COUNT - 1))) % SCENE_COUNT;
    }
    try {
      if (window.sessionStorage) window.sessionStorage.setItem("ob_sky_scene", String(idx));
    } catch (e) {}
    return idx;
  }

  skyRibbons.forEach(function (ribbon) {
    var track = ribbon.querySelector("[data-ob-sky-track]");
    var firstTile = track ? track.querySelector(".ob-skyline-tile") : null;
    if (!track || !firstTile) return;

    var mode = ribbon.getAttribute("data-ob-sky-mode") || "random-static";
    var chosenScene = pickNonRepeatingScene();
    var balloons = Array.prototype.slice.call(track.querySelectorAll("[data-sky-balloon]"));

    function measureTileWidth() {
      var w = firstTile.getBoundingClientRect().width;
      if (!w) {
        var h = ribbon.getBoundingClientRect().height || 140;
        w = h * (3280 / 208);
      }
      return w;
    }

    if (mode === "random-static") {
      function applyStaticSceneOffset() {
        var tileW = measureTileWidth();
        var vpW = ribbon.getBoundingClientRect().width || window.innerWidth;
        var header = ribbon.closest(".ob-page-header");
        var hasSplitMedia = Boolean(header && header.querySelector(".ob-split-hero--with-media"));
        // Place chosen landmark center in the unobstructed right zone (or between headline and split cover card)
        var focalX = hasSplitMedia && window.innerWidth >= 992
          ? Math.max(vpW * 0.44, vpW - 520)
          : vpW - Math.min(275, vpW * 0.26);
        var sceneRatio = (chosenScene + 0.5) / SCENE_COUNT;
        var rawOffset = (tileW + sceneRatio * tileW) - focalX;
        var wrapped = ((rawOffset % tileW) + tileW) % tileW;
        track.style.transform = "translate3d(" + (-wrapped).toFixed(1) + "px, 0, 0)";
      }

      applyStaticSceneOffset();
      window.addEventListener("resize", applyStaticSceneOffset, { passive: true });
      return;
    }

    // Continuous circular glide on the homepage («Белый город»)
    var tileWidth = measureTileWidth();
    var phasePx = Math.random() * tileWidth;
    var visible = true;
    var rafId = 0;
    var lastTs = 0;
    var targetMX = 0, curMX = 0;
    var hostScene = ribbon.closest("[data-ob-sky-scene]") || ribbon;

    hostScene.addEventListener("pointermove", function (ev) {
      if (!canAnimate()) return;
      var rect = hostScene.getBoundingClientRect();
      if (!rect.width) return;
      targetMX = ((ev.clientX - rect.left) / rect.width - 0.5) * 2;
    }, { passive: true });

    hostScene.addEventListener("pointerleave", function () {
      targetMX = 0;
    }, { passive: true });

    window.addEventListener("resize", function () {
      tileWidth = measureTileWidth();
    }, { passive: true });

    // Position immediately at random phase even before animation starts
    track.style.transform = "translate3d(" + (-phasePx).toFixed(1) + "px, 0, 0)";

    function tickDrift(ts) {
      rafId = 0;
      if (!visible || !canAnimate()) {
        lastTs = 0;
        return;
      }
      var dt = lastTs ? Math.min(0.1, (ts - lastTs) * 0.001) : 0.016;
      lastTs = ts;
      if (!tileWidth) tileWidth = measureTileWidth();

      curMX += (targetMX - curMX) * 0.05;
      phasePx = (phasePx + dt * (4.6 + curMX * 1.8) + tileWidth) % tileWidth;
      track.style.transform = "translate3d(" + (-phasePx).toFixed(2) + "px, 0, 0)";

      var t = ts * 0.001;
      for (var i = 0; i < balloons.length; i++) {
        var b = balloons[i];
        var kind = (i % 2) + 1;
        var dy = Math.cos(t * (0.45 / kind) + kind) * 4.2;
        var dx = Math.sin(t * (0.3 / kind) + kind) * 5.5;
        b.style.transform = "translate3d(" + dx.toFixed(2) + "px, " + dy.toFixed(2) + "px, 0)";
      }

      rafId = window.requestAnimationFrame(tickDrift);
    }

    function startDrift() {
      if (!rafId && visible && canAnimate()) {
        rafId = window.requestAnimationFrame(tickDrift);
      }
    }

    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        visible = Boolean(entries[0] && entries[0].isIntersecting);
        if (visible) startDrift();
      }, { threshold: 0.05 }).observe(ribbon);
    }

    document.addEventListener("visibilitychange", startDrift);
    startDrift();
  });

  // 2. Delicate cursor-glance & rare soft blink for «об» mascot pupils (header brand & article medallion)
  var activeMascots = Array.prototype.slice.call(
    document.querySelectorAll(".ob-brand__svg, .ob-emo-medallion .ob-emo-svg")
  );
  if (activeMascots.length) {
    var ptrX = window.innerWidth * 0.5;
    var ptrY = window.innerHeight * 0.25;
    var eyePending = false;

    function updatePupils() {
      eyePending = false;
      if (!canAnimate()) return;
      for (var i = 0; i < activeMascots.length; i++) {
        var svg = activeMascots[i];
        var pupils = svg.querySelectorAll(".ob-pupil");
        if (!pupils.length) continue;
        var r = svg.getBoundingClientRect();
        if (r.bottom < 0 || r.top > window.innerHeight || !r.width) continue;
        var cx = r.left + r.width * 0.32;
        var cy = r.top + r.height * 0.52;
        var dx = ptrX - cx;
        var dy = ptrY - cy;
        var dist = Math.sqrt(dx * dx + dy * dy) || 1;
        var factor = Math.min(3.1, dist / 95);
        var ox = (dx / dist) * factor;
        var oy = (dy / dist) * factor;
        for (var k = 0; k < pupils.length; k++) {
          pupils[k].style.transform = "translate(" + ox.toFixed(2) + "px, " + oy.toFixed(2) + "px)";
        }
      }
    }

    window.addEventListener("pointermove", function (ev) {
      ptrX = ev.clientX;
      ptrY = ev.clientY;
      if (!eyePending && canAnimate()) {
        eyePending = true;
        window.requestAnimationFrame(updatePupils);
      }
    }, { passive: true });

    // Subtle soft blink every ~14 seconds
    window.setInterval(function () {
      if (!canAnimate()) return;
      for (var i = 0; i < activeMascots.length; i++) {
        activeMascots[i].classList.add("is-blinking");
      }
      window.setTimeout(function () {
        for (var i = 0; i < activeMascots.length; i++) {
          activeMascots[i].classList.remove("is-blinking");
        }
      }, 145);
    }, 14200);
  }

  // 3. Horizontal Scroll-Snap Poster Reel («Выбор редакции» dark showcase on homepage)
  var reels = Array.prototype.slice.call(document.querySelectorAll("[data-ob-reel]"));
  reels.forEach(function (reel) {
    var track = reel.querySelector("[data-ob-reel-track]");
    var btnPrev = reel.querySelector("[data-ob-reel-prev]");
    var btnNext = reel.querySelector("[data-ob-reel-next]");
    if (!track || (!btnPrev && !btnNext)) return;

    function syncReelButtons() {
      var maxScroll = Math.max(0, track.scrollWidth - track.clientWidth - 4);
      if (btnPrev) btnPrev.disabled = track.scrollLeft <= 4;
      if (btnNext) btnNext.disabled = track.scrollLeft >= maxScroll;
    }

    function stepWidth() {
      var card = track.querySelector(".ob-poster-card");
      return card ? card.getBoundingClientRect().width + 18 : Math.max(280, track.clientWidth * 0.78);
    }

    if (btnPrev) {
      btnPrev.addEventListener("click", function () {
        track.scrollBy({ left: -stepWidth() * 2, behavior: canAnimate() ? "smooth" : "auto" });
      });
    }
    if (btnNext) {
      btnNext.addEventListener("click", function () {
        track.scrollBy({ left: stepWidth() * 2, behavior: canAnimate() ? "smooth" : "auto" });
      });
    }

    track.addEventListener("scroll", syncReelButtons, { passive: true });
    window.addEventListener("resize", syncReelButtons, { passive: true });
    syncReelButtons();
  });

  // 4. Resilient one-shot recovery for /media/ thumbnails if a transient 502 occurs during container reload
  window.addEventListener(
    "error",
    function (e) {
      var img = e && e.target;
      if (!img || img.tagName !== "IMG") return;
      var rawSrc = img.getAttribute("src") || "";
      if (!rawSrc || rawSrc.indexOf("/media/") === -1) return;
      var tries = parseInt(img.getAttribute("data-ob-retry") || "0", 10) || 0;
      if (tries >= 2) return;
      img.setAttribute("data-ob-retry", String(tries + 1));
      var baseSrc = rawSrc.replace(/([?&])_obr=\d+(&|$)/, "$1").replace(/[?&]$/, "");
      var sep = baseSrc.indexOf("?") === -1 ? "?" : "&";
      window.setTimeout(function () {
        img.setAttribute("src", baseSrc + sep + "_obr=" + (tries + 1));
      }, tries === 0 ? 1200 : 2800);
    },
    true
  );

  // 5. Interactive 3D-Tilt & Cursor Sheen on Article Split-Hero Vignette (by analogy with infolabs.ru)
  var supportsHover = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  var heroVignettes = Array.prototype.slice.call(document.querySelectorAll(".ob-hero-vignette"));
  if (supportsHover && heroVignettes.length) {
    var MAX_VIGNETTE_TILT = 5.4;
    heroVignettes.forEach(function (vignette) {
      var frame = vignette.querySelector(".ob-hero-vignette__frame");
      if (!frame) return;
      var tiltRaf = 0;

      vignette.addEventListener("pointermove", function (ev) {
        if (!canAnimate() || ev.pointerType === "touch") return;
        var rect = frame.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        var x = ev.clientX - rect.left;
        var y = ev.clientY - rect.top;
        if (y > rect.height + 16) return;
        var nx = Math.max(-1, Math.min(1, (x / rect.width) * 2 - 1));
        var ny = Math.max(-1, Math.min(1, (y / rect.height) * 2 - 1));
        if (tiltRaf) window.cancelAnimationFrame(tiltRaf);
        tiltRaf = window.requestAnimationFrame(function () {
          vignette.classList.add("is-tilting");
          vignette.style.setProperty("--mx", x.toFixed(1) + "px");
          vignette.style.setProperty("--my", y.toFixed(1) + "px");
          vignette.style.setProperty("--rx", (-ny * MAX_VIGNETTE_TILT).toFixed(2) + "deg");
          vignette.style.setProperty("--ry", (nx * MAX_VIGNETTE_TILT).toFixed(2) + "deg");
          vignette.style.setProperty("--sx", (-nx * 7).toFixed(1) + "px");
          vignette.style.setProperty("--sy", (-ny * 6).toFixed(1) + "px");
          vignette.style.setProperty("--emo-x", (nx * 4.5).toFixed(1) + "px");
          vignette.style.setProperty("--emo-y", (ny * 4.0).toFixed(1) + "px");
        });
      }, { passive: true });

      vignette.addEventListener("pointerleave", function () {
        if (tiltRaf) window.cancelAnimationFrame(tiltRaf);
        vignette.classList.remove("is-tilting");
        vignette.style.setProperty("--rx", "0deg");
        vignette.style.setProperty("--ry", "0deg");
        vignette.style.setProperty("--sx", "0px");
        vignette.style.setProperty("--sy", "0px");
        vignette.style.setProperty("--emo-x", "0px");
        vignette.style.setProperty("--emo-y", "0px");
      }, { passive: true });
    });
  }

  // 6. «Живое окно» Cursor Pan & Two-Layer Parallax on Homepage Lead Story (.ob-lead-card__media)
  var leadMediaNodes = Array.prototype.slice.call(document.querySelectorAll(".ob-lead-card__media"));
  if (supportsHover && leadMediaNodes.length) {
    var BASE_OX = 50;
    var BASE_OY = 22;
    leadMediaNodes.forEach(function (mediaEl) {
      var panRaf = 0;
      var activePan = false;
      var curOx = BASE_OX, targetOx = BASE_OX;
      var curOy = BASE_OY, targetOy = BASE_OY;
      var curNx = 0, targetNx = 0;
      var curNy = 0, targetNy = 0;
      var curScale = 1, targetScale = 1;

      function tickLeadPan() {
        panRaf = 0;
        if (!canAnimate()) {
          mediaEl.classList.remove("is-panning");
          return;
        }
        var lerp = activePan ? 0.14 : 0.11;
        curOx += (targetOx - curOx) * lerp;
        curOy += (targetOy - curOy) * lerp;
        curNx += (targetNx - curNx) * lerp;
        curNy += (targetNy - curNy) * lerp;
        curScale += (targetScale - curScale) * lerp;

        mediaEl.style.setProperty("--lead-ox", curOx.toFixed(2) + "%");
        mediaEl.style.setProperty("--lead-oy", curOy.toFixed(2) + "%");
        mediaEl.style.setProperty("--lead-tx", (-curNx * 6.5).toFixed(2) + "px");
        mediaEl.style.setProperty("--lead-ty", (-curNy * 5.5).toFixed(2) + "px");
        mediaEl.style.setProperty("--lead-scale", curScale.toFixed(4));
        mediaEl.style.setProperty("--lead-emo-x", (curNx * 4.2).toFixed(2) + "px");
        mediaEl.style.setProperty("--lead-emo-y", (curNy * 3.4).toFixed(2) + "px");

        var settled =
          !activePan &&
          Math.abs(targetOx - curOx) < 0.08 &&
          Math.abs(targetOy - curOy) < 0.08 &&
          Math.abs(targetScale - curScale) < 0.002;

        if (settled) {
          mediaEl.classList.remove("is-panning");
          mediaEl.style.setProperty("--lead-ox", BASE_OX + "%");
          mediaEl.style.setProperty("--lead-oy", BASE_OY + "%");
          mediaEl.style.setProperty("--lead-tx", "0px");
          mediaEl.style.setProperty("--lead-ty", "0px");
          mediaEl.style.setProperty("--lead-emo-x", "0px");
          mediaEl.style.setProperty("--lead-emo-y", "0px");
          return;
        }
        panRaf = window.requestAnimationFrame(tickLeadPan);
      }

      function ensureLeadRaf() {
        if (!panRaf && canAnimate()) {
          mediaEl.classList.add("is-panning");
          panRaf = window.requestAnimationFrame(tickLeadPan);
        }
      }

      mediaEl.addEventListener("pointerenter", function (ev) {
        if (!canAnimate() || ev.pointerType === "touch") return;
        var card = mediaEl.closest(".ob-lead-card");
        if (!activePan && card && card.matches(":hover")) {
          curScale = Math.max(curScale, 1.025);
        }
        activePan = true;
        targetScale = 1.05;
        ensureLeadRaf();
      }, { passive: true });

      mediaEl.addEventListener("pointermove", function (ev) {
        if (!canAnimate() || ev.pointerType === "touch") return;
        var rect = mediaEl.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        var nx = Math.max(-1, Math.min(1, ((ev.clientX - rect.left) / rect.width) * 2 - 1));
        var ny = Math.max(-1, Math.min(1, ((ev.clientY - rect.top) / rect.height) * 2 - 1));
        activePan = true;
        targetNx = nx;
        targetNy = ny;
        targetOx = 50 + nx * 42;
        targetOy = Math.max(2, Math.min(72, 28 + ny * 26));
        targetScale = 1.05;
        ensureLeadRaf();
      }, { passive: true });

      mediaEl.addEventListener("pointerleave", function () {
        activePan = false;
        targetNx = 0;
        targetNy = 0;
        targetOx = BASE_OX;
        targetOy = BASE_OY;
        var card = mediaEl.closest(".ob-lead-card");
        targetScale = card && card.matches(":hover") ? 1.025 : 1;
        ensureLeadRaf();
      }, { passive: true });
    });
  }
})();
