/* Mobile bottom nav: mark the active tab and open Mer. */
(function () {
  "use strict";

  function pathName() {
    return (location.pathname || "/").replace(/\/+$/, "") || "/";
  }

  function hashTab() {
    return (location.hash || "").replace(/^#/, "");
  }

  function isHome() {
    var p = pathName();
    return p === "/" || p === "";
  }

  function activeKey() {
    var p = pathName();
    var hash = hashTab();
    if (p.indexOf("/race_picks") === 0 || p.indexOf("/mxon_picks") === 0) return "tippa";
    if (p.indexOf("/leagues") === 0 || p.indexOf("/league") === 0) return "ligor";
    if (isHome()) {
      if (hash === "leaderboard" || hash === "andras-lag") return "topp";
      if (hash === "leagues") return "ligor";
      if (
        hash === "stats" ||
        hash === "games" ||
        hash === "season-team" ||
        hash === "settings"
      ) {
        return "mer";
      }
      var active = document.querySelector(".tab-btn.active[data-tab]");
      var tab = active ? active.getAttribute("data-tab") : "race-info";
      if (tab === "leaderboard") return "topp";
      if (tab === "leagues") return "ligor";
      if (tab === "race-info" || !tab) return "hem";
      return "mer";
    }
    return "mer";
  }

  function syncActive() {
    var key = activeKey();
    document.querySelectorAll(".mx-bottom-nav__item").forEach(function (el) {
      var on = el.getAttribute("data-nav") === key;
      el.classList.toggle("is-active", on);
      if (on) el.setAttribute("aria-current", "page");
      else el.removeAttribute("aria-current");
    });
  }

  function setMoreOpen(open) {
    document.body.classList.toggle("mx-more-open", Boolean(open));
    var btn = document.querySelector('.mx-bottom-nav__item[data-nav="mer"]');
    if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function openHomeTab(tab) {
    var btn = document.querySelector('.tab-btn[data-tab="' + tab + '"]:not([disabled])');
    if (btn) {
      btn.click();
      try {
        history.replaceState(null, "", tab === "race-info" ? "/" : "/#" + tab);
      } catch (_) {}
      syncActive();
      return true;
    }
    return false;
  }

  function onNavClick(ev) {
    var item = ev.currentTarget;
    var key = item.getAttribute("data-nav");
    if (key === "mer") {
      ev.preventDefault();
      var drawerBtn = document.getElementById("home-menu-open");
      if (drawerBtn && typeof window.setHomeMenuOpen === "function") {
        setMoreOpen(false);
        window.setHomeMenuOpen(!document.body.classList.contains("home-menu-open"));
        return;
      }
      if (drawerBtn) {
        drawerBtn.click();
        return;
      }
      setMoreOpen(!document.body.classList.contains("mx-more-open"));
      return;
    }
    setMoreOpen(false);
    if (!isHome()) return;
    if (key === "hem") {
      ev.preventDefault();
      openHomeTab("race-info");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } else if (key === "topp") {
      ev.preventDefault();
      openHomeTab("leaderboard");
    } else if (key === "ligor") {
      var leaguesBtn = document.querySelector('.tab-btn[data-tab="leagues"]:not([disabled])');
      if (leaguesBtn) {
        ev.preventDefault();
        openHomeTab("leagues");
      }
    }
  }

  function boot() {
    var nav = document.getElementById("mx-bottom-nav");
    if (!nav) return;
    document.body.classList.add("mx-has-bottom-nav");
    nav.querySelectorAll(".mx-bottom-nav__item").forEach(function (el) {
      el.addEventListener("click", onNavClick);
    });
    var backdrop = document.getElementById("mx-more-backdrop");
    if (backdrop) backdrop.addEventListener("click", function () { setMoreOpen(false); });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") setMoreOpen(false);
    });
    window.addEventListener("hashchange", syncActive);
    window.mxSyncBottomNav = syncActive;
    if (typeof window.setHomeMenuOpen === "function") {
      var origSetHomeMenuOpen = window.setHomeMenuOpen;
      window.setHomeMenuOpen = function (open) {
        origSetHomeMenuOpen(open);
        var mer = document.querySelector('.mx-bottom-nav__item[data-nav="mer"]');
        if (mer) mer.setAttribute("aria-expanded", open ? "true" : "false");
      };
    }
    syncActive();
    if (window.MxI18n && typeof window.MxI18n.apply === "function") {
      window.MxI18n.apply();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
