(function () {
  "use strict";

  const form = document.getElementById("partner-filters");
  const results = document.getElementById("results");
  const reset = document.getElementById("filters-reset");
  if (!form || !results) return;

  const searchInput = form.querySelector("input[name='q']");
  const typeSelect = form.querySelector("select[name='type']");

  let controller = null;
  let seq = 0;            // отсекаем устаревшие ответы
  let typing = null;

  function buildUrl() {
    const params = new URLSearchParams(new FormData(form));
    [...params.keys()].forEach((key) => {
      if (!params.get(key).trim()) params.delete(key);
    });
    const qs = params.toString();
    return qs ? form.action + "?" + qs : form.action;
  }

  function syncForm(url) {
    const params = new URL(url, window.location.origin).searchParams;
    searchInput.value = params.get("q") || "";
    typeSelect.value = params.get("type") || "";
  }

  async function load(url, historyMode) {
    if (controller) controller.abort();
    controller = new AbortController();
    const current = ++seq;

    results.classList.add("is-loading");
    results.setAttribute("aria-busy", "true");

    try {
      const response = await fetch(url, {
        credentials: "same-origin",
        signal: controller.signal,
      });

      // Истекла сессия или декоратор перебросил на другую страницу
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      if (!response.ok) throw new Error("HTTP " + response.status);

      const html = await response.text();
      if (current !== seq) return;

      // Берём из полной страницы только блок результатов
      const doc = new DOMParser().parseFromString(html, "text/html");
      const fresh = doc.getElementById("results");
      const freshReset = doc.getElementById("filters-reset");
      if (!fresh) throw new Error("В ответе нет #results");

      results.innerHTML = fresh.innerHTML;
      if (freshReset) reset.hidden = freshReset.hidden;  // сервер знает про фильтры

      const state = { url: url };
      if (historyMode === "push") window.history.pushState(state, "", url);
      else if (historyMode === "replace") window.history.replaceState(state, "", url);
    } catch (error) {
      if (error.name === "AbortError") return;
      window.location.assign(url);   // JS сломался — обычная перезагрузка страницы
    } finally {
      if (current === seq) {
        results.classList.remove("is-loading");
        results.removeAttribute("aria-busy");
      }
    }
  }

  // «Найти» и Enter
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    clearTimeout(typing);
    load(buildUrl(), "push");
  });

  // Смена типа партнёра
  typeSelect.addEventListener("change", function () {
    clearTimeout(typing);
    load(buildUrl(), "push");
  });

  // Живой поиск по мере ввода
  searchInput.addEventListener("input", function () {
    clearTimeout(typing);
    typing = setTimeout(function () {
      load(buildUrl(), "replace");
    }, 350);
  });

  // Сброс фильтров без перезагрузки
  reset.addEventListener("click", function (event) {
    if (event.target.tagName !== "A") return;
    event.preventDefault();
    clearTimeout(typing);
    searchInput.value = "";
    typeSelect.value = "";
    load(form.action, "push");
  });

  // «Назад / вперёд»
  window.addEventListener("popstate", function () {
    const url = window.location.pathname + window.location.search;
    syncForm(url);
    load(url, "none");
  });
})();