(() => {
  const toggle = document.getElementById("theme-toggle");
  const root = document.documentElement;
  const darkPreference = window.matchMedia("(prefers-color-scheme: dark)");
  if (toggle) {
    const isDark = () => root.dataset.theme === "dark" ||
      (root.dataset.theme === "auto" && darkPreference.matches);
    const reflectTheme = () => toggle.setAttribute("aria-pressed", String(isDark()));
    reflectTheme();
    darkPreference.addEventListener("change", reflectTheme);
    toggle.addEventListener("click", () => {
      root.dataset.theme = isDark() ? "light" : "dark";
      try {
        localStorage.setItem("pref-theme", root.dataset.theme);
      } catch {
        // The current page can still switch themes when storage is disabled.
      }
      reflectTheme();
    });
  }

  // Raw HTML in editorial content bypasses Hugo's Markdown link hook.
  const siteHosts = document.currentScript?.dataset.siteHosts;
  if (siteHosts) {
    const internalHosts = new Set(JSON.parse(siteHosts));
    document.querySelectorAll(".post-content a[href]").forEach((link) => {
      if (link.protocol !== "http:" && link.protocol !== "https:") return;
      if (internalHosts.has(link.hostname)) {
        link.removeAttribute("target");
        return;
      }
      link.target = "_blank";
      link.relList.add("noopener", "noreferrer");
    });
  }

  const header = document.querySelector(".header");
  if (header && "ResizeObserver" in window) {
    const resize = new ResizeObserver(() => {
      root.style.setProperty("--bgz-scroll-offset", (header.offsetHeight + 10) + "px");
    });
    resize.observe(header);
  }

  const link = document.getElementById("top-link");
  if (!link) return;
  const footer = document.querySelector("body > .footer");
  const player = document.querySelector(".bgz-video-player");
  const verticalOverlap = (element, top, bottom) => {
    const rect = element?.getBoundingClientRect();
    return rect && rect.top < bottom && rect.bottom > top;
  };
  const updateTopLink = () => {
    if (document.activeElement === link) return;
    if (window.scrollY < 520) {
      link.hidden = true;
      return;
    }
    const inset = parseFloat(getComputedStyle(link).bottom) || 12;
    const bottom = window.innerHeight - inset;
    const top = bottom - 45;
    link.hidden = Boolean(verticalOverlap(footer, top, bottom) || verticalOverlap(player, top, bottom));
  };
  window.addEventListener("scroll", updateTopLink, { passive: true });
  window.addEventListener("resize", updateTopLink);
  link.addEventListener("blur", updateTopLink);
  link.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    document.querySelector(".logo > a")?.focus({ preventScroll: true });
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    window.scrollTo({ top: 0, behavior });
  });
  updateTopLink();
})();
