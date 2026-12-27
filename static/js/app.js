// app.js — KubeCraft v4 Left-Rail + Breadcrumb Shell, Exam Focus Mode, Command Palette (⌘K), dialogs
import { api, createEventBus } from "./api.js?v=12.0";
import { el, toast, openDialog, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";
import { initPower } from "./power.js?v=12.0";
import { initTerminal } from "./terminal.js?v=12.0";
import { initWorkspace } from "./workspace.js?v=12.0";
import { initStudio } from "./studio.js?v=12.0";
import { initReadiness } from "./readiness.js?v=12.1";
import { initStudy } from "./study.js?v=12.1";
import { initSettings } from "./settings.js?v=12.1";
import { initPalette } from "./palette.js?v=12.0";
import { initHome } from "./home.js?v=12.0";
import { openExamReview } from "./review.js?v=12.0";
import { openFsrsDrillModal, openDiagnosticModal } from "./drills.js?v=12.1";

const bus = createEventBus();
const state = { session: null, cluster: null, bank: null, panel: "home" };
let examTimerHandle = null;
let expiredNotifiedId = null;
let lastFinishedSessionId = null;
let navigatingFromHash = false;
let currentSubRoute = null;

function parseHash(rawHash = window.location.hash) {
  const cleaned = String(rawHash || "").replace(/^#\/?/, "").trim();
  if (!cleaned) return null;
  const parts = cleaned.split("/").filter(Boolean);
  const head = (parts[0] || "").toLowerCase();
  const tail = parts.slice(1).map((p) => {
    try { return decodeURIComponent(p); } catch { return p; }
  }).join("/") || null;
  if (head === "overview" || head === "home") return { panel: "home", sub: null };
  if (head === "curriculum" || head === "study") return { panel: "study", sub: tail };
  if (head === "exam" || head === "arena" || head === "lab") return { panel: null, sub: null };
  if (head === "progress" || head === "readiness") {
    const sub = ["overview", "skills", "mocks"].includes(tail) ? tail : null;
    return { panel: "readiness", sub };
  }
  if (head === "studio") {
    const sub = ["pipeline", "bank"].includes(tail) ? tail : null;
    return { panel: "studio", sub };
  }
  if (head === "settings") return { panel: "settings", sub: null };
  return null;
}

function formatHash(panel, sub = null) {
  if (panel === "home") return "#overview";
  if (panel === "study") return sub ? `#curriculum/${encodeURIComponent(sub)}` : "#curriculum";
  if (!panel) return "#exam";
  if (panel === "readiness") return sub && sub !== "overview" ? `#progress/${sub}` : "#progress";
  if (panel === "studio") return sub && sub !== "pipeline" ? `#studio/${sub}` : "#studio";
  if (panel === "settings") return "#settings";
  return "#overview";
}

function syncHash(panel, sub = null, { replace = false } = {}) {
  if (navigatingFromHash) return;
  currentSubRoute = sub || null;
  const next = formatHash(panel, sub);
  if (window.location.hash === next) return;
  if (replace) {
    window.history.replaceState(null, "", next);
  } else {
    window.location.hash = next;
  }
}

function openCodexTopic(topicId) {
  showPanel("study");
  study.selectTopic?.(topicId);
}

const terminal = initTerminal();

function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("cka_theme_v4", next);
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) meta.setAttribute("content", next);
  const btn = el("btn-theme-toggle");
  if (btn) {
    btn.innerHTML = "";
    btn.appendChild(iconEl(next === "dark" ? "sun" : "moon", 15));
    const lbl = document.createElement("span");
    lbl.className = "rail-label";
    lbl.textContent = next === "dark" ? "Light" : "Dark";
    btn.appendChild(lbl);
    const title = next === "dark" ? "Switch to Light Blueprint theme" : "Switch to Dark Carbon theme";
    btn.title = title;
    btn.setAttribute("aria-label", title);
  }
  terminal.setTheme?.(next);
}

function toggleTheme() {
  const cur = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  applyTheme(cur === "dark" ? "light" : "dark");
}

function syncRailCollapsed(collapsed) {
  const next = Boolean(collapsed);
  document.documentElement.dataset.rail = next ? "collapsed" : "expanded";
  document.body.classList.toggle("rail-collapsed", next);
  localStorage.setItem("cka_rail_collapsed", next ? "1" : "0");
  requestAnimationFrame(() => terminal.fitActive?.());
}

function closeMobileRail() {
  document.body.classList.remove("rail-mobile-open");
  const bd = el("rail-backdrop");
  if (bd) bd.hidden = true;
}

function toggleMobileRail() {
  const open = !document.body.classList.contains("rail-mobile-open");
  document.body.classList.toggle("rail-mobile-open", open);
  const bd = el("rail-backdrop");
  if (bd) bd.hidden = !open;
}

el("btn-rail-toggle")?.addEventListener("click", () => {
  const cur = document.body.classList.contains("rail-collapsed") || document.documentElement.dataset.rail === "collapsed";
  syncRailCollapsed(!cur);
});
el("btn-mobile-rail")?.addEventListener("click", toggleMobileRail);
el("rail-backdrop")?.addEventListener("click", closeMobileRail);
syncRailCollapsed(localStorage.getItem("cka_rail_collapsed") === "1");

function updateBreadcrumb(segments = []) {
  const nav = el("nav-breadcrumb");
  if (!nav) return;
  nav.innerHTML = "";
  const all = [{ label: "cka-arena", onClick: () => showPanel("home") }, ...segments];
  all.forEach((seg, idx) => {
    if (idx > 0) {
      const sep = document.createElement("span");
      sep.className = "bc-sep";
      sep.setAttribute("aria-hidden", "true");
      sep.textContent = "/";
      nav.appendChild(sep);
    }
    const isLast = idx === all.length - 1;
    if (seg.onClick && !isLast) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "bc-seg";
      btn.textContent = seg.label;
      btn.onclick = seg.onClick;
      nav.appendChild(btn);
    } else {
      const sp = document.createElement("span");
      sp.className = `bc-seg${isLast ? " current" : ""}`;
      sp.textContent = seg.label;
      nav.appendChild(sp);
    }
  });
}

function syncRailStudyProgress(ov) {
  const pill = el("rail-study-progress");
  if (!pill || !ov) return;
  pill.textContent = `${ov.completed_topics}/${ov.total_topics}`;
  pill.hidden = false;
}

el("btn-theme-toggle")?.addEventListener("click", toggleTheme);
applyTheme(localStorage.getItem("cka_theme_v4") || "light");

function syncStudioNavBadge(draftCount) {
  const badge = el("studio-nav-badge");
  if (!badge) return;
  const n = Number(draftCount || 0);
  badge.textContent = String(n);
  badge.hidden = n <= 0;
}

function syncExamFocusMode() {
  const active = state.session?.session?.status === "active";
  const inExamLab = !state.panel;
  document.body.classList.toggle("exam-focus-mode", inExamLab && active);
  const modeBadge = el("exam-mode-badge");
  if (modeBadge && active) {
    const v = state.session.session.variant || state.session.session.mode || "session";
    modeBadge.textContent = v.replace(/_/g, " ");
  }
}

const workspace = initWorkspace({
  onSessionChanged: (session) => {
    state.session = session;
    renderQueue();
    syncExamTimer();
    syncSessionControls();
    syncExamFocusMode();
    home?.updateSession(session);
  },
  onFinished: (session) => openEndModal(session),
  onSubmitExam: (session) => openEndModal(session),
  onBankInvalidated: () => {
    studio.refreshCoverage();
    home?.refresh();
  },
  onOpenCodex: (topicId) => openCodexTopic(topicId),
  onOpenScratch: () => {
    terminal.ensureHost?.().catch(() => {});
    requestAnimationFrame(() => terminal.fitActive?.());
  },
  onLayoutChanged: () => {
    requestAnimationFrame(() => terminal.fitActive?.());
  },
  focusTerminal: () => terminal.focus(),
  sendCommand: (cmd) => {
    if (document.body.classList.contains("native-mode")) toggleNative(false);
    terminal.sendCommand(cmd);
  },
});
let railK8sVersionInflight = false;
let railK8sVersionResolved = null;

async function syncRailK8sVersion(force = false) {
  const badge = el("rail-brand-ver");
  if (!badge || railK8sVersionInflight) return;
  if (!force && railK8sVersionResolved) {
    badge.textContent = `k8s ${railK8sVersionResolved}`;
    return;
  }
  railK8sVersionInflight = true;
  try {
    const health = await api("/api/cluster/health");
    if (health?.k8s_version) {
      railK8sVersionResolved = health.k8s_version;
      badge.textContent = `k8s ${health.k8s_version}`;
    }
  } catch { /* keep fallback badge */ } finally {
    railK8sVersionInflight = false;
  }
}

const power = initPower(bus, (status) => {
  state.cluster = status;
  home?.updateCluster(status);
  settings?.updatePowerState?.(status);
  if (status?.state === "ready" || status?.state === "degraded") {
    syncRailK8sVersion();
  } else if (status?.state === "off") {
    railK8sVersionResolved = null;
  }
});
const studio = initStudio({
  bus,
  onSessionStarted: (session) => {
    workspace.setSession(session);
    showPanel(null);
  },
  onBankChanged: (count) => {
    state.bank = count;
    renderBankLine();
    api("/api/bank/coverage").then((cov) => syncStudioNavBadge(cov?.states?.draft ?? 0)).catch(() => {});
  },
  openWorkspace: () => showPanel(null),
  getActiveSession: () => state.session,
  onEndActiveSession: () => {
    if (state.session?.session?.status === "active") openEndModal(state.session, { early: true });
  },
  onTabChange: (tab) => {
    if (state.panel === "studio") syncHash("studio", tab === "bank" ? "bank" : null, { replace: true });
  },
});
const readiness = initReadiness({
  onSessionStarted: (session) => {
    workspace.setSession(session);
    showPanel(null);
  },
  openWorkspace: () => showPanel(null),
  openStudio: () => showPanel("studio"),
  onOpenCodex: (topicId) => openCodexTopic(topicId),
  onTabChange: (tab) => {
    if (state.panel === "readiness") syncHash("readiness", tab === "overview" ? null : tab, { replace: true });
  },
});
function setStudyTerminalDocked(open) {
  const lessonView = el("study-lesson-view");
  const dock = el("study-terminal-dock");
  const termCol = el("col-terminal");
  const content = el("content");
  const btn = el("study-terminal-btn");
  if (!lessonView || !dock || !termCol || !content) return false;
  const want = Boolean(open);
  if (want) {
    if (document.body.classList.contains("native-mode")) toggleNative(false);
    dock.hidden = false;
    lessonView.classList.add("terminal-docked");
    if (termCol.parentElement !== dock) dock.appendChild(termCol);
    btn?.classList.add("primary");
    requestAnimationFrame(() => terminal.fitActive?.());
  } else {
    dock.hidden = true;
    lessonView.classList.remove("terminal-docked");
    if (termCol.parentElement !== content) content.appendChild(termCol);
    btn?.classList.remove("primary");
  }
  return want;
}

const study = initStudy({
  onSessionStarted: (session) => {
    workspace.setSession(session);
    showPanel(null);
  },
  openWorkspace: () => showPanel(null),
  openStudio: () => showPanel("studio"),
  getActiveSession: () => state.session,
  onEndActiveSession: () => {
    if (state.session?.session?.status === "active") openEndModal(state.session, { early: true });
  },
  isTerminalDocked: () => el("study-lesson-view")?.classList.contains("terminal-docked"),
  toggleTerminalDock: (force) => {
    const cur = el("study-lesson-view")?.classList.contains("terminal-docked");
    return setStudyTerminalDocked(typeof force === "boolean" ? force : !cur);
  },
  runInTerminal: (cmd) => {
    if (state.panel === "study") {
      setStudyTerminalDocked(true);
      terminal.sendCommand(cmd);
      return;
    }
    showPanel(null);
    if (document.body.classList.contains("native-mode")) toggleNative(false);
    terminal.sendCommand(cmd);
  },
  onBreadcrumbChange: (segs) => {
    if (state.panel === "study") updateBreadcrumb(segs);
  },
  onOverviewUpdated: (ov) => syncRailStudyProgress(ov),
  onRouteChange: (topicId) => {
    if (state.panel === "study") syncHash("study", topicId || null);
  },
});
const settings = initSettings({
  onPowerChanged: () => power.refresh(),
  onPowerAction: (kind) => power.action(kind),
});
const home = initHome({
  onNavigate: (panel) => showPanel(panel),
  onOpenTopic: (topicId) => openCodexTopic(topicId),
  onOpenDomain: (domain) => {
    showPanel("study");
    study.openDomain?.(domain);
  },
  onOpenProgressTab: (tabName) => {
    showPanel("readiness");
    readiness.openTab?.(tabName);
  },
  onLaunchQuick: (variant, count) => {
    showPanel(null);
    workspace.launchQuick(variant, count);
  },
  onLaunchArchetype: async (archId) => {
    showPanel(null);
    try {
      const sess = await api("/api/practice", {
        method: "POST",
        body: { count: 1, mode: "study", archetype_id: archId },
      });
      workspace.setSession(sess);
      toast(`Started practice for ${archId}`, "success");
    } catch (error) {
      toast(error.message, "error");
    }
  },
  onOpenScratch: () => {
    showPanel(null);
    workspace.openScratch?.();
  },
  onOpenDrills: (opts = {}) => {
    openFsrsDrillModal({
      ...opts,
      onFinished: () => { home.refresh(); study.refresh(); readiness.refresh(); },
    });
  },
  onPowerAction: (kind) => power.action(kind),
  getActiveSession: () => state.session,
  getClusterStatus: () => state.cluster,
});

bus.on("cluster.reset.done", (event) => {
  if (event.ok) {
    toast(`Clean reset finished (nodes ready: ${event.nodes_ready}) · drift: ${event.drift}`, event.drift ? "error" : "success", 6000);
  } else {
    toast(`Clean reset failed: ${event.error}`, "error", 6000);
  }
  power.refresh();
  settings.refreshAll();
});

// ------------------------------------------------------------ views & View Transitions

function applyPanelDOM(name, { sub = null, skipHash = false, replaceHash = false } = {}) {
  state.panel = name || null;
  closeMobileRail();
  if (name !== "study") setStudyTerminalDocked(false);
  el("content").hidden = Boolean(name);
  el("view-home")?.classList.toggle("active", name === "home");
  el("view-readiness")?.classList.toggle("active", name === "readiness");
  el("view-studio").classList.toggle("active", name === "studio");
  el("view-settings").classList.toggle("active", name === "settings");
  el("view-study")?.classList.toggle("active", name === "study");
  el("btn-view-home")?.classList.toggle("on", name === "home");
  el("btn-view-arena").classList.toggle("on", !name);
  el("btn-view-readiness")?.classList.toggle("on", name === "readiness");
  el("btn-view-studio").classList.toggle("on", name === "studio");
  el("btn-view-settings").classList.toggle("on", name === "settings");
  el("btn-view-study")?.classList.toggle("on", name === "study");

  const bcMap = {
    home: [{ label: "overview" }],
    study: [{ label: "curriculum" }],
    readiness: [{ label: "progress" }],
    studio: [{ label: "studio" }],
    settings: [{ label: "settings" }],
  };
  updateBreadcrumb(bcMap[name] || [{ label: "exam-lab" }]);

  el("queue").hidden = Boolean(name);
  syncExamFocusMode();

  if (!skipHash) syncHash(state.panel, sub, { replace: replaceHash });

  if (name === "home") home.refresh();
  if (name === "readiness") {
    if (sub) readiness.openTab?.(sub);
    readiness.refresh();
  }
  if (name === "settings") settings.refreshAll();
  if (name === "study") {
    if (sub) study.selectTopic?.(sub);
    else study.refresh();
  }
  if (name === "studio") {
    if (sub) studio.openTab?.(sub);
    studio.refreshCoverage();
    studio.recoverJob?.();
  }
  if (!name) requestAnimationFrame(() => terminal.fitActive?.());
}

function showPanel(name, opts = {}) {
  const target = name || null;
  if (target === state.panel && !opts.sub) {
    applyPanelDOM(target, opts);
    return;
  }
  if (document.startViewTransition) {
    document.startViewTransition(() => applyPanelDOM(target, opts));
  } else {
    applyPanelDOM(target, opts);
  }
}

function applyHashRoute(rawHash = window.location.hash) {
  const route = parseHash(rawHash);
  if (!route) return false;
  navigatingFromHash = true;
  try {
    currentSubRoute = route.sub || null;
    applyPanelDOM(route.panel, { sub: route.sub, skipHash: true });
    if (route.panel === "study" && !route.sub) study.showRoadmap?.();
    if (route.panel === "readiness") readiness.openTab?.(route.sub || "overview");
    if (route.panel === "studio") studio.openTab?.(route.sub || "pipeline");
  } finally {
    navigatingFromHash = false;
  }
  return true;
}

window.addEventListener("hashchange", () => {
  applyHashRoute(window.location.hash);
});

el("btn-brand-home")?.addEventListener("click", () => showPanel("home"));
el("btn-focus-brand")?.addEventListener("click", () => showPanel("home"));
el("btn-view-home")?.addEventListener("click", () => showPanel("home"));
el("btn-view-arena").onclick = () => showPanel(null);
el("btn-view-readiness")?.addEventListener("click", () => showPanel("readiness"));
el("btn-view-studio").onclick = () => showPanel("studio");
el("btn-view-settings").onclick = () => showPanel("settings");
el("btn-view-study")?.addEventListener("click", () => {
  if (state.panel === "study") study.showRoadmap?.();
  else showPanel("study");
});
el("empty-generate")?.addEventListener("click", () => showPanel("studio"));
document.addEventListener("open-settings", () => showPanel("settings"));

function toggleNative(force) {
  const next = typeof force === "boolean" ? force : !document.body.classList.contains("native-mode");
  if (next && document.body.classList.contains("zen-mode")) {
    document.body.classList.remove("zen-mode");
    const zenBtn = el("btn-zen");
    if (zenBtn) {
      zenBtn.classList.remove("primary");
      zenBtn.textContent = "Zen";
    }
  }
  document.body.classList.toggle("native-mode", next);
  el("btn-native")?.classList.toggle("primary", next);
  const showBtn = el("btn-show-terminal");
  if (showBtn) showBtn.hidden = !next;
  if (next) {
    toast("Built-in terminal hidden — click Show Terminal or press ⌘\\ to restore");
  } else {
    requestAnimationFrame(() => terminal.fitActive?.());
  }
}

function toggleZen(force) {
  const next = typeof force === "boolean" ? force : !document.body.classList.contains("zen-mode");
  if (next && document.body.classList.contains("native-mode")) toggleNative(false);
  document.body.classList.toggle("zen-mode", next);
  const zenBtn = el("btn-zen");
  if (zenBtn) {
    zenBtn.classList.toggle("primary", next);
    zenBtn.textContent = next ? "Exit Zen" : "Zen";
  }
  requestAnimationFrame(() => terminal.fitActive?.());
}

el("btn-native")?.addEventListener("click", () => toggleNative());
el("btn-show-terminal")?.addEventListener("click", () => toggleNative(false));
el("btn-zen")?.addEventListener("click", () => toggleZen());
if (el("btn-term-check")) el("btn-term-check").onclick = () => workspace.check();

function syncSessionControls() {
  const active = state.session?.session?.status === "active";
  if (el("btn-end-session")) el("btn-end-session").hidden = !active;
}

el("btn-end-session")?.addEventListener("click", () => {
  if (state.session?.session?.status === "active") openEndModal(state.session, { early: true });
});

// Resizable split-pane
(function initSplit() {
  const handle = el("split-handle");
  const saved = localStorage.getItem("cka_split_pct");
  if (saved) document.documentElement.style.setProperty("--split-left", `${saved}%`);
  if (!handle) return;
  let dragging = false;
  handle.addEventListener("mousedown", (e) => {
    dragging = true;
    handle.classList.add("dragging");
    e.preventDefault();
  });
  window.addEventListener("mousemove", (e) => {
    if (!dragging) return;
    const rect = el("content").getBoundingClientRect();
    if (!rect.width) return;
    const pct = Math.min(66, Math.max(26, Math.round(((e.clientX - rect.left) / rect.width) * 100)));
    document.documentElement.style.setProperty("--split-left", `${pct}%`);
    localStorage.setItem("cka_split_pct", String(pct));
    terminal.fitActive?.();
  });
  window.addEventListener("mouseup", () => {
    if (!dragging) return;
    dragging = false;
    handle.classList.remove("dragging");
    terminal.fitActive?.();
  });
})();

const shortcutsDialog = el("shortcuts-modal");
wireDialogBackdropDismiss(shortcutsDialog, () => closeDialog(shortcutsDialog));
el("btn-shortcuts")?.addEventListener("click", () => openDialog(shortcutsDialog));
el("shortcuts-close")?.addEventListener("click", () => closeDialog(shortcutsDialog));

// ------------------------------------------------------------ Command Palette (⌘K)
const palette = initPalette({
  getActions: () => {
    const hasActive = state.session?.session?.status === "active";
    const isNative = document.body.classList.contains("native-mode");
    return [
      { group: "Navigation", label: "Overview", icon: "home", shortcut: "⌘1", run: () => showPanel("home") },
      { group: "Navigation", label: "Curriculum", icon: "bookOpen", shortcut: "⌘2", run: () => showPanel("study") },
      { group: "Navigation", label: "Exam Lab", icon: "terminal", shortcut: "⌘3", run: () => showPanel(null) },
      { group: "Navigation", label: "Progress", icon: "gauge", shortcut: "⌘4", run: () => showPanel("readiness") },
      { group: "Navigation", label: "Studio", icon: "sparkles", shortcut: "⌘5", run: () => showPanel("studio") },
      { group: "Navigation", label: "Settings", icon: "sliders", shortcut: "⌘6", run: () => showPanel("settings") },
      { group: "Navigation", label: "Continue next lesson", icon: "award", run: () => { showPanel("study"); study.openRecommended(); } },
      { group: "Navigation", label: "FSRS active drills (CLI + Bug Hunt + Triage)", icon: "zap", run: () => { showPanel("study"); openFsrsDrillModal({ onFinished: () => study.refresh() }); } },
      { group: "Navigation", label: "CKA placement diagnostic (10 cards)", icon: "gauge", run: () => { showPanel("study"); openDiagnosticModal({ onFinished: () => study.refresh() }); } },
      { group: "Exam Actions", label: "Configure New Session…", icon: "play", run: () => studio.openPractice() },
      ...(hasActive
        ? [{ group: "Exam Actions", label: "End Active Session & Clean Cluster", icon: "square", run: () => openEndModal(state.session, { early: true }) }]
        : []),
      ...(hasActive && state.session?.session?.mode !== "mock_exam"
        ? [
            { group: "Exam Actions", label: "Open Topic Lesson for Active Question", icon: "bookOpen", run: () => { showPanel(null); workspace.openActiveLesson?.(); } },
            { group: "Exam Actions", label: "Open Live Network Topology", icon: "network", run: () => { showPanel(null); workspace.openActiveTopology?.(); } },
          ]
        : []),
      { group: "Exam Actions", label: "Run Check on Active Question", icon: "checkCircle", shortcut: "⌘↵", run: () => workspace.check() },
      { group: "Exam Actions", label: "Advance to Next Question", icon: "arrowRight", shortcut: "⌘⇧↵", run: () => workspace.next() },
      { group: "Exam Actions", label: "Start Study Mode (5)", icon: "check", run: () => { showPanel(null); workspace.launchQuick("study", 5); } },
      { group: "Exam Actions", label: "Start Blind Mock Exam (15)", icon: "clock", run: () => { showPanel(null); workspace.launchQuick("blind_exam", 15); } },
      { group: "Exam Actions", label: "Start Weakness Drill (5)", icon: "zap", run: () => { showPanel(null); workspace.launchQuick("weakness_drill", 5); } },
      { group: "Terminal & Nodes", label: isNative ? "Show Built-in Terminal" : "Hide Built-in Terminal (Native Mode)", icon: "layoutSplit", shortcut: "⌘\\", run: () => { showPanel(null); toggleNative(); } },
      { group: "Terminal & Nodes", label: "Toggle Zen Terminal", icon: "maximize", shortcut: "⌘B", run: () => { showPanel(null); toggleZen(); } },
      { group: "Terminal & Nodes", label: "Search Terminal Scrollback", icon: "search", shortcut: "⌘F", run: () => { showPanel(null); if (isNative) toggleNative(false); terminal.openSearch?.(); } },
      { group: "Terminal & Nodes", label: "Increase Terminal Font", icon: "plus", shortcut: "⌘+", run: () => { showPanel(null); terminal.adjustFont?.(1); } },
      { group: "Terminal & Nodes", label: "Decrease Terminal Font", icon: "command", shortcut: "⌘-", run: () => { showPanel(null); terminal.adjustFont?.(-1); } },
      { group: "Terminal & Nodes", label: "Reset Terminal Font", icon: "refreshCw", shortcut: "⌘0", run: () => { showPanel(null); terminal.resetFont?.(); } },
      { group: "Terminal & Nodes", label: "Open Local Scratch Tab", icon: "terminal", run: () => { showPanel(null); toggleNative(false); terminal.openTab("host", null, "workstation"); } },
      { group: "Terminal & Nodes", label: "Open SSH: controlplane", icon: "server", run: () => { showPanel(null); toggleNative(false); terminal.openTab("node", "controlplane", "controlplane"); } },
      { group: "Terminal & Nodes", label: "Open SSH: node01", icon: "server", run: () => { showPanel(null); toggleNative(false); terminal.openTab("node", "node01", "node01"); } },
      { group: "Terminal & Nodes", label: "Open SSH: node02", icon: "server", run: () => { showPanel(null); toggleNative(false); terminal.openTab("node", "node02", "node02"); } },
      { group: "Cluster & Reference", label: "Toggle Light / Dark Theme", icon: "sun", run: () => toggleTheme() },
      { group: "Cluster & Reference", label: "Keyboard Shortcuts & Shell Profile", icon: "helpCircle", shortcut: "⌘/", run: () => openDialog(shortcutsDialog) },
      { group: "Cluster & Reference", label: "Refresh Cluster Health", icon: "refreshCw", run: () => { power.refresh(); settings.refreshHealth?.(); } },
    ];
  },
});

el("btn-palette")?.addEventListener("click", () => palette.open());

// ------------------------------------------------------------ queue + mock/blitz exam timer
function syncExamTimer() {
  clearInterval(examTimerHandle);
  examTimerHandle = null;
  const badge = el("exam-timer");
  const paceEl = el("exam-pacing");
  const sess = state.session?.session;
  if (!sess || !sess.time_limit_minutes || sess.status !== "active") {
    badge.hidden = true;
    if (paceEl) paceEl.hidden = true;
    return;
  }
  badge.hidden = false;
  if (paceEl) paceEl.hidden = false;
  const label = sess.variant === "speed_blitz" ? "BLITZ" : "EXAM";
  const totalSec = sess.time_limit_minutes * 60;
  const startMs = (sess.started_at || Date.now() / 1000) * 1000;
  const targetPerItem = sess.time_limit_minutes / Math.max(1, sess.counts?.total || 15);
  const update = () => {
    const elapsed = Math.max(0, (Date.now() - startMs) / 1000);
    const rem = Math.max(0, totalSec - elapsed);
    const mins = Math.floor(rem / 60);
    const secs = Math.floor(rem % 60);
    badge.textContent = `${label} ${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    badge.classList.toggle("warn", rem <= 15 * 60 && rem > 5 * 60);
    badge.classList.toggle("bad", rem <= 5 * 60);
    if (paceEl) {
      const mountedOrDone = Math.max(1, sess.counts?.mounted || 1);
      const avgMin = (elapsed / 60) / mountedOrDone;
      paceEl.textContent = `pace ${avgMin.toFixed(1)}m/q · target ${targetPerItem.toFixed(1)}m`;
      paceEl.classList.toggle("ok", avgMin <= targetPerItem);
      paceEl.classList.toggle("slow", avgMin > targetPerItem * 1.15);
    }
    if (rem === 0 && expiredNotifiedId !== sess.id) {
      expiredNotifiedId = sess.id;
      toast("Time is up! Submit your session for grading.", "error", 6000);
      if (sess.mode === "mock_exam" && !endDialog.open && state.session) {
        openEndModal(state.session, { timedOut: true });
      }
    }
  };
  update();
  examTimerHandle = setInterval(update, 1000);
}

function renderQueue() {
  const queue = el("queue");
  queue.innerHTML = "";
  if (!state.session) return;
  const isMock = state.session.session?.mode === "mock_exam";
  for (const item of state.session.items) {
    const pill = document.createElement("span");
    const index = item.order_index + 1;
    if (item.state === "passed") {
      pill.className = "pill pass";
      pill.append(iconEl("checkCircle", 12), document.createTextNode(`Q${index}`));
    } else if (item.state === "active") {
      pill.className = "pill active";
      pill.append(iconEl("terminal", 12), document.createTextNode(`Q${index}`));
    } else if (item.state === "skipped") {
      pill.className = "pill bad";
      pill.append(iconEl("xCircle", 12), document.createTextNode(`Q${index}`));
    } else if (item.mounted) {
      pill.className = "pill warn";
      pill.append(iconEl("clock", 12), document.createTextNode(`Q${index}`));
    } else {
      pill.className = "pill";
      pill.textContent = `Q${index}`;
    }
    if (item.flagged) {
      pill.classList.add("flagged");
      const flg = iconEl("flag", 11);
      flg.style.color = "var(--flag)";
      pill.appendChild(flg);
    }
    if (isMock && item.state !== "active") {
      pill.classList.add("clickable");
      pill.title = `Switch to Q${index}: ${item.title}`;
      pill.onclick = () => workspace.selectItem(item.id);
    }
    queue.appendChild(pill);
  }
}

function renderBankLine() {
  el("bank-line").textContent = state.bank !== null
    ? `${state.bank} published scenarios · drawn by official CKA weights.`
    : "Bank …";
}

// ------------------------------------------------------------ session end <dialog>
let endingSession = null;
const endDialog = el("end-modal");
wireDialogBackdropDismiss(endDialog, () => {
  endingSession = null;
  closeDialog(endDialog);
});

function openEndModal(session, { early = false, timedOut = false } = {}) {
  endingSession = session;
  const variant = session.session.variant || (session.session.mode === "mock_exam" ? "guided_mock" : "study");
  const passed = session.session.counts?.passed ?? 0;
  const total = session.session.counts?.total ?? 0;
  const isBlind = variant === "blind_exam";
  if (el("end-title")) {
    el("end-title").textContent = timedOut
      ? "Time's Up — Submit Exam"
      : isBlind
        ? "Submit Blind Mock Exam"
        : early
          ? "End Active Session"
          : "Session Complete";
  }
  el("end-sub").textContent = timedOut
    ? "The exam timer reached 00:00. Submit now to grade all mounted tasks and clean the cluster."
    : isBlind
      ? "Submit your Blind Mock Exam? All mounted tasks will be graded before cluster cleanup."
      : early
        ? `${passed}/${total} passed so far · ending will stop this session and clean the mounted cluster scenario.`
        : `${passed}/${total} passed · choose how to clean the cluster.`;
  el("end-summary").innerHTML = "";
  el("end-cleanup-field").style.display = "";
  const finishLabel = isBlind ? "Grade Exam & clean up" : early ? "End & clean up" : "Finish & clean up";
  el("end-finish").textContent = finishLabel;
  el("end-finish").dataset.label = finishLabel;
  el("end-finish").hidden = false;
  el("end-cancel").hidden = false;
  if (el("end-review")) el("end-review").hidden = true;
  el("end-close").hidden = true;
  openDialog(endDialog);
}

el("end-cancel")?.addEventListener("click", () => {
  endingSession = null;
  closeDialog(endDialog);
});

el("end-finish").onclick = async () => {
  if (!endingSession) return;
  const reset = document.querySelector('input[name="end-reset"]:checked')?.value || "fast";
  const button = el("end-finish");
  button.disabled = true;
  button.textContent = "Grading & cleaning…";
  try {
    const result = await api(`/api/sessions/${endingSession.session.id}/finish`, {
      method: "POST",
      body: { reset },
    });
    const summary = result.summary;
    const list = el("end-summary");
    list.innerHTML = "";
    const addRow = (text, color = "var(--ink-muted)") => {
      const row = document.createElement("div");
      row.className = "row";
      row.style.color = color;
      row.textContent = text;
      list.appendChild(row);
    };
    const isMock = result.mode === "mock_exam";
    const scoreLine = isMock
      ? `score ${summary.score_pct}% (${summary.earned_weight}/${summary.total_weight} weight · ${summary.passed_exam ? "PASS >=66%" : "FAIL <66%"})`
      : `passed ${summary.passed}/${summary.total} · first try ${summary.first_try_passes} · accuracy ${summary.accuracy_pct}%`;
    addRow(scoreLine, isMock ? (summary.passed_exam ? "var(--pass)" : "var(--fail)") : "var(--ink)");
    addRow(`duration ${summary.duration_minutes} min · mode: ${result.variant || result.mode}`);
    for (const [domain, data] of Object.entries(summary.per_domain)) {
      const ew = data.earned_weight !== undefined ? ` · ${data.earned_weight}/${data.weight}w` : "";
      addRow(`${domain}: ${data.passed}/${data.total}${ew}`);
    }
    if (summary.items?.length) {
      const tbl = document.createElement("table");
      tbl.className = "score-table";
      tbl.innerHTML = "<thead><tr><th>Task</th><th>Result</th><th>Credit</th></tr></thead>";
      const tb = document.createElement("tbody");
      for (const it of summary.items) {
        const tr = document.createElement("tr");
        const stColor = it.state === "passed" ? "var(--pass)" : it.pass_ratio > 0 ? "var(--warn)" : "var(--fail)";
        const tdTitle = document.createElement("td");
        tdTitle.textContent = `${it.title}${it.flagged ? " [Flagged]" : ""}`;
        const tdRes = document.createElement("td");
        tdRes.style.color = stColor;
        tdRes.textContent = `${it.state} (${Math.round((it.pass_ratio || 0) * 100)}%)`;
        const tdCred = document.createElement("td");
        tdCred.textContent = `${it.earned_weight}/${it.weight}%`;
        tr.append(tdTitle, tdRes, tdCred);
        tb.appendChild(tr);
      }
      tbl.appendChild(tb);
      list.appendChild(tbl);
    }
    const level = result.cleanup.level || "L1";
    const drift = result.cleanup.drift?.drift;
    addRow(`cleanup ${level}${drift !== undefined ? ` · drift: ${drift}` : ""}`, drift ? "var(--warn)" : "var(--pass)");
    el("end-cleanup-field").style.display = "none";
    el("end-cancel").hidden = true;
    button.hidden = true;
    lastFinishedSessionId = result.session_id;
    const revBtn = el("end-review");
    if (revBtn) {
      revBtn.hidden = false;
      revBtn.onclick = () => {
        closeDialog(endDialog);
        openExamReview(lastFinishedSessionId, { onOpenCodex: (tid) => openCodexTopic(tid) });
      };
    }
    el("end-close").hidden = false;
    endingSession = null;
    workspace.clear();
    power.refresh();
    studio.refreshCoverage();
    readiness.refresh();
    toast("Session finished and cluster cleaned", "success");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = button.dataset.label || "Finish & clean up";
  }
};
el("end-close").onclick = () => closeDialog(endDialog);

// ------------------------------------------------------------ keyboard
document.addEventListener("keydown", (event) => {
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  const inTerm = Boolean(event.target?.closest?.(".xterm, #term-screen"));
  const mod = isMac
    ? (event.metaKey && !event.ctrlKey)
    : (inTerm ? (event.ctrlKey && event.shiftKey) : event.ctrlKey);
  const key = event.key.toLowerCase();

  if (mod && key === "k") {
    event.preventDefault();
    palette.toggle();
  } else if (mod && event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    workspace.check();
  } else if (mod && event.shiftKey && event.key === "Enter") {
    event.preventDefault();
    workspace.next();
  } else if (mod && key === "l") {
    if (inTerm || (!el("content").hidden)) {
      event.preventDefault();
      terminal.clearActive();
    }
  } else if (mod && key === "b") {
    event.preventDefault();
    if (!el("content").hidden) toggleZen();
  } else if (mod && event.key === "\\") {
    event.preventDefault();
    if (!el("content").hidden) toggleNative();
  } else if (mod && key === "f") {
    if (!el("content").hidden) {
      event.preventDefault();
      terminal.openSearch?.();
    }
  } else if (mod && (event.key === "=" || event.key === "+")) {
    if (inTerm || !el("content").hidden) {
      event.preventDefault();
      terminal.adjustFont?.(1);
    }
  } else if (mod && event.key === "-") {
    if (inTerm || !el("content").hidden) {
      event.preventDefault();
      terminal.adjustFont?.(-1);
    }
  } else if (mod && event.key === "0") {
    if (inTerm || !el("content").hidden) {
      event.preventDefault();
      terminal.resetFont?.();
    }
  } else if (mod && event.key === "/") {
    event.preventDefault();
    if (shortcutsDialog.open) closeDialog(shortcutsDialog);
    else openDialog(shortcutsDialog);
  } else if ((event.altKey && !mod && key === "h") || (mod && event.shiftKey && key === "h")) {
    event.preventDefault();
    showPanel("home");
  } else if (mod && ["1", "2", "3", "4", "5", "6"].includes(event.key)) {
    event.preventDefault();
    showPanel({ 1: "home", 2: "study", 3: null, 4: "readiness", 5: "studio", 6: "settings" }[event.key]);
  } else if (event.key === "Escape") {
    if (inTerm) {
      if (el("term-search") && !el("term-search").hidden) terminal.closeSearch?.();
      return;
    }
    terminal.closeSearch?.();
    if (study.isChaptersOpen?.()) {
      study.closeChaptersDrawer();
    }
  }
});

// ------------------------------------------------------------ boot
(async function boot() {
  let hasActive = false;
  try {
    const active = await api("/api/sessions/active");
    if (active.active) {
      hasActive = true;
      workspace.setSession(active.active);
    }
  } catch { /* no session */ }
  const initialRoute = parseHash(window.location.hash);
  if (initialRoute) {
    applyHashRoute(window.location.hash);
  } else {
    const defaultPanel = hasActive ? null : "home";
    applyPanelDOM(defaultPanel, { replaceHash: true });
  }
  terminal.ensureHost().catch(() => {});
  try {
    const coverage = await api("/api/bank/coverage");
    state.bank = coverage.published;
    syncStudioNavBadge(coverage?.states?.draft ?? 0);
  } catch { /* ignore */ }
  api("/api/study/overview").then((ov) => syncRailStudyProgress(ov)).catch(() => {});
  syncRailK8sVersion();
  renderBankLine();
  renderQueue();
  syncSessionControls();
  syncExamFocusMode();
})();
