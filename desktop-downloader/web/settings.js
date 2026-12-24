/* Settings navigation and dialog behavior, separate from library/download logic. */
(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  function refreshSummary() {
    const target = $("#destination-summary");
    if (target) target.textContent = `${$("#output-directory").value || "—"} / ${$("#inbox-folder").value || "_inbox"} · ${$("#audio-format").value.toUpperCase()}`;
  }
  function initialize({ save, savedText, onPageChange }) {
    const dialog = $("#settings-dialog");
    const pageTabs = [...document.querySelectorAll("[data-page-tab]")];
    function selectPage(section, notify = true) {
      pageTabs.forEach((tab) => {
        const active = tab.dataset.pageTab === section;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
        const panel = document.getElementById(`page-${tab.dataset.pageTab}`);
        if (panel) panel.classList.toggle("hidden", !active);
      });
      if (notify && typeof onPageChange === "function") onPageChange(section);
    }
    pageTabs.forEach((tab, index) => {
      tab.addEventListener("click", () => selectPage(tab.dataset.pageTab));
      tab.addEventListener("keydown", (event) => {
        if (!["ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? 0 : event.key === "End" ? pageTabs.length - 1
          : (index + (["ArrowDown", "ArrowRight"].includes(event.key) ? 1 : -1) + pageTabs.length) % pageTabs.length;
        selectPage(pageTabs[next].dataset.pageTab); pageTabs[next].focus();
      });
    });
    if (pageTabs.length) selectPage(pageTabs[0].dataset.pageTab, false);
    const tabs = [...document.querySelectorAll("[data-settings-tab]")];
    function select(section) {
      tabs.forEach((tab) => {
        const active = tab.dataset.settingsTab === section;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
        $(`#settings-${tab.dataset.settingsTab}`).classList.toggle("hidden", !active);
      });
    }
    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => select(tab.dataset.settingsTab));
      tab.addEventListener("keydown", (event) => {
        if (!["ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
          : (index + (["ArrowDown", "ArrowRight"].includes(event.key) ? 1 : -1) + tabs.length) % tabs.length;
        select(tabs[next].dataset.settingsTab); tabs[next].focus();
      });
    });
    const open = () => { $("#settings-status").textContent = ""; dialog.showModal(); };
    $("#settings-button").addEventListener("click", open);
    $("#change-download-settings").addEventListener("click", () => { select("library"); open(); });
    $("#close-settings").addEventListener("click", () => dialog.close());
    $("#save-settings").addEventListener("click", async () => {
      $("#save-settings").disabled = true;
      try { await save(); refreshSummary(); $("#settings-status").textContent = savedText(); }
      catch (error) { $("#settings-status").textContent = error.message; }
      finally { $("#save-settings").disabled = false; }
    });
    select("library"); refreshSummary();
  }
  globalThis.MusicSettings = { initialize, refreshSummary };
})();
