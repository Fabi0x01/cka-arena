// study.js — Visual-First, Bite-Sized CKA Curriculum & Lesson Studio (4-Stage Mastery + Guided Beats + Cheat Sheet Drawer)
import { api } from "./api.js?v=12.0";
import { el, toast, confirmDialog, copyText, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";
import { renderDrillCard, openFsrsDrillModal, openDiagnosticModal } from "./drills.js?v=12.0";
import { renderVisualDiagram } from "./diagrams.js?v=12.0";
import {
  appendCodeTokens,
  appendRichText,
  isTemplateOrNodeCommand,
  isDestructiveCommand,
  makeSection,
  makeFold,
  makePre,
} from "./rich-text.js?v=12.0";
import {
  renderMentalModelHero,
  renderBuildingBlocksExplorer,
  renderDecisionExplorer,
  renderAnnotatedCodeInspector,
  renderExamRadar,
  renderCheatsheetContent,
  renderInteractiveFlowFallback,
} from "./lesson-blocks.js?v=12.0";

const DOMAIN_LABEL = {
  "Troubleshooting": "Troubleshooting",
  "Cluster Architecture, Installation & Configuration": "Cluster Architecture",
  "Services & Networking": "Services & Networking",
  "Workloads & Scheduling": "Workloads & Scheduling",
  "Storage": "Storage",
};

// Clean 4-stage mastery stepper (Cheat sheet lives in the persistent slide-over Reference Drawer)
const STAGE_LIST = [
  { id: "theory", label: "Learn" },
  { id: "practice", label: "Lab" },
  { id: "drills", label: "Drills" },
  { id: "quiz", label: "Quiz" },
];

const STAGE_DONE_FLAG = {
  theory: "theory_done",
  practice: "practice_done",
  drills: "drills_done",
  quiz: "quiz_passed",
};

const DRILL_SHORT_LABEL = {
  cli_cloze: "CLI",
  parsons: "Order",
  bug_hunt: "Bug",
  triage: "Triage",
};

export function initStudy({
  onSessionStarted,
  openWorkspace,
  openStudio,
  getActiveSession,
  onEndActiveSession,
  isTerminalDocked,
  toggleTerminalDock,
  runInTerminal,
}) {
  let overview = null;
  let activeTopicId = null;
  let activeTopic = null;
  let activeStage = "theory";
  let activeBeatIdx = 0;
  let viewMode = "roadmap"; // "roadmap" | "lesson"
  let domainFilter = "all";
  let selectedGroupKey = null;
  let activeQuizIdx = 0;
  let statusFilter = "all";
  let studyTrack = "full";
  let studyGrouping = localStorage.getItem("cka_study_grouping") === "domain" ? "domain" : "guided";
  let singlePageMode = localStorage.getItem("cka_study_view_mode") === "full";
  let practiceFadeMode = "progressive"; // progressive | hidden | shown
  const revealedPracticeSteps = new Set();
  const activeLabStepByTopic = new Map();
  let docLookupTimer = null;
  let docLookupSecLeft = 0;
  let docLookupTopicId = null;
  const docLookupDone = new Set();
  const hookAnswered = new Map();
  const rulesAcked = new Set();
  const exploredBlocksByTopic = new Map();
  const topicDrillsCache = new Map();
  const stepVerifyResults = new Map();
  const sandboxStates = new Map();
  let searchTimer = null;
  let drawerSearchTimer = null;
  let sprintTimer = null;
  let sprintSecLeft = 0;
  let selectedChoice = null;
  let lastQuizResult = null;
  let stagePending = false;
  let quizPending = false;
  let activeCleanup = null; // Cleanup handle for active diagram autoplay / drill timer
  const openDrawerGroups = new Set();

  const drillDialog = el("study-drill-modal");
  if (drillDialog) {
    wireDialogBackdropDismiss(drillDialog, () => closeDialog(drillDialog));
    el("study-drill-close")?.addEventListener("click", () => closeDialog(drillDialog));
  }

  function runCleanup() {
    if (activeCleanup) {
      try { activeCleanup(); } catch { /* noop */ }
      activeCleanup = null;
    }
  }

  function groupKeyForTopic(t) {
    return studyGrouping === "guided"
      ? `mod:${t.learning_module_index}:${t.learning_module}`
      : `dom:${t.domain}`;
  }

  function orderedOverviewTopics() {
    if (!overview?.topics?.length) return [];
    const list = [...overview.topics];
    if (studyGrouping === "guided") {
      list.sort((a, b) => (a.learning_order || a.order) - (b.learning_order || b.order));
    } else {
      list.sort((a, b) => a.order - b.order);
    }
    return list;
  }

  function nextRecommendedForGrouping() {
    const ordered = orderedOverviewTopics();
    const first = ordered.find((t) => !t.progress.completed && !t.progress.tested_out);
    return first?.id || overview?.recommended_topic_id || ordered[0]?.id || null;
  }

  function prevNextForActive() {
    const ordered = orderedOverviewTopics();
    const idx = ordered.findIndex((t) => t.id === activeTopicId);
    if (idx === -1) return { prevId: activeTopic?.prev_topic_id || null, nextId: activeTopic?.next_topic_id || null };
    return {
      prevId: idx > 0 ? ordered[idx - 1].id : null,
      nextId: idx + 1 < ordered.length ? ordered[idx + 1].id : null,
    };
  }

  function topicDisplayPips(topic) {
    const p = topic?.progress || {};
    return [
      Boolean(p.theory_done),
      Boolean(p.practice_done),
      (p.micro_drills_passed || 0) >= 3,
      Boolean(p.quiz_passed),
    ];
  }

  function copyOnBlankClick(text, node) {
    return () => {
      if (window.getSelection()?.toString()) return;
      copyText(text, node);
    };
  }

  function runTerminalCmd(cmdText) {
    if (!runInTerminal) return;
    runInTerminal(cmdText);
  }

  function makeCmdRow(cmdText, { allowRun = false } = {}) {
    const row = document.createElement("div");
    row.className = "study-cmd";
    row.title = "Click to copy";

    const code = document.createElement("code");
    code.textContent = cmdText;

    const acts = document.createElement("div");
    acts.className = "study-cmd-actions";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn sm ghost";
    copyBtn.title = "Copy command";
    copyBtn.setAttribute("aria-label", "Copy command");
    copyBtn.appendChild(iconEl("copy", 13));
    copyBtn.onclick = () => copyText(cmdText, row);
    acts.appendChild(copyBtn);

    if (allowRun && runInTerminal && !isTemplateOrNodeCommand(cmdText)) {
      const runBtn = document.createElement("button");
      runBtn.type = "button";
      runBtn.className = "btn sm";
      runBtn.title = "Run command in docked terminal";
      runBtn.append(iconEl("play", 12), document.createTextNode("Run"));
      runBtn.onclick = async () => {
        if (isDestructiveCommand(cmdText)) {
          const ok = await confirmDialog("Execute destructive command in terminal?", cmdText);
          if (!ok) return;
        }
        runTerminalCmd(cmdText);
      };
      acts.appendChild(runBtn);
    }

    row.append(code, acts);
    row.onclick = (event) => {
      if (event.target.closest("button")) return;
      copyOnBlankClick(cmdText, row)();
    };
    return row;
  }

  function makeVerdict(ok, explanation, label) {
    const box = document.createElement("div");
    box.className = `check-item ${ok ? "pass" : "fail"}`;
    const row = document.createElement("div");
    row.className = "check-row";
    const badge = document.createElement("span");
    badge.className = `check-badge ${ok ? "PASS" : "FAIL"}`;
    badge.append(iconEl(ok ? "checkCircle" : "xCircle", 14), document.createTextNode(label));
    const desc = document.createElement("span");
    desc.className = "check-desc";
    appendRichText(desc, explanation, { copyable: true });
    row.append(badge, desc);
    box.appendChild(row);
    return box;
  }

  function makeCta(label, onclick) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "check-btn";
    btn.textContent = label;
    btn.onclick = onclick;
    return btn;
  }

  /* ============================================================
     Sprint Timer (lives in More menu + active pill in subbar)
     ============================================================ */
  function renderSprintButton() {
    const pill = el("study-sprint-pill");
    const menuLbl = el("study-sprint-label");
    if (sprintTimer) {
      const m = String(Math.floor(sprintSecLeft / 60)).padStart(2, "0");
      const s = String(sprintSecLeft % 60).padStart(2, "0");
      if (pill) {
        pill.hidden = false;
        pill.textContent = `${m}:${s}`;
        pill.classList.add("warn-active");
      }
      if (menuLbl) menuLbl.textContent = `${m}:${s} (Stop)`;
    } else {
      if (pill) {
        pill.hidden = true;
        pill.classList.remove("warn-active");
      }
      if (menuLbl) menuLbl.textContent = "Off";
    }
  }

  function toggleSprint() {
    if (sprintTimer) {
      clearInterval(sprintTimer);
      sprintTimer = null;
      sprintSecLeft = 0;
      renderSprintButton();
      toast("Focus sprint stopped");
      return;
    }
    sprintSecLeft = 15 * 60;
    toast("Focus sprint started — 15 minutes on one topic", "success");
    sprintTimer = setInterval(() => {
      sprintSecLeft = Math.max(0, sprintSecLeft - 1);
      if (sprintSecLeft === 0) {
        clearInterval(sprintTimer);
        sprintTimer = null;
        toast("Focus sprint finished — take a short break", "success", 5500);
      }
      renderSprintButton();
    }, 1000);
    renderSprintButton();
  }

  /* ============================================================
     View Mode & Drawers (Chapters Left, Cheat Sheet Right)
     ============================================================ */
  function setViewMode(mode) {
    viewMode = mode === "lesson" ? "lesson" : "roadmap";
    const roadEl = el("study-roadmap-view");
    const lesEl = el("study-lesson-view");
    if (roadEl) roadEl.hidden = viewMode !== "roadmap";
    if (lesEl) lesEl.hidden = viewMode !== "lesson";
    closeChaptersDrawer();
    closeCheatsheetDrawer();
    if (viewMode === "roadmap") {
      runCleanup();
      toggleTerminalDock?.(false);
      renderRoadmap();
      if (roadEl) roadEl.scrollTop = 0;
    }
  }

  function isChaptersOpen() {
    const dr = el("study-chapters-drawer");
    const cs = el("study-cheatsheet-drawer");
    return Boolean((dr && !dr.hidden) || (cs && !cs.hidden));
  }

  function openChaptersDrawer() {
    closeCheatsheetDrawer();
    const dr = el("study-chapters-drawer");
    const bd = el("study-chapters-backdrop");
    if (dr) dr.hidden = false;
    if (bd) bd.hidden = false;
    renderTopicList();
    revealActiveRow();
    requestAnimationFrame(() => el("study-drawer-search")?.focus());
  }

  function closeChaptersDrawer() {
    const dr = el("study-chapters-drawer");
    const bd = el("study-chapters-backdrop");
    if (dr) dr.hidden = true;
    if (bd) bd.hidden = true;
  }

  function openCheatsheetDrawer() {
    if (!activeTopic) return;
    closeChaptersDrawer();
    const dr = el("study-cheatsheet-drawer");
    const bd = el("study-cheatsheet-backdrop");
    const sub = el("study-cheatsheet-sub");
    const body = el("study-cheatsheet-body");
    if (sub) sub.textContent = activeTopic.title.replace(/`/g, "");
    if (body) {
      body.innerHTML = "";
      body.appendChild(renderCheatsheetContent(activeTopic, {
        allowRun: Boolean(runInTerminal),
        onRun: (cmd) => {
          if (isDestructiveCommand(cmd)) {
            confirmDialog("Execute destructive command in terminal?", cmd).then((ok) => {
              if (ok) runTerminalCmd(cmd);
            });
          } else {
            runTerminalCmd(cmd);
          }
        },
      }));
    }
    if (dr) dr.hidden = false;
    if (bd) bd.hidden = false;
    el("study-cheatsheet-btn")?.classList.add("primary");

    // Quietly mark backend cheatsheet stage complete for seamless XP / 4-of-4 sync
    if (!activeTopic.progress?.cheatsheet_done) {
      api(`/api/study/topics/${encodeURIComponent(activeTopic.id)}/stage`, {
        method: "POST",
        body: { stage: "cheatsheet", done: true },
      }).then((res) => {
        overview = res.overview;
        if (activeTopic && activeTopic.id === res.topic_id) {
          activeTopic.progress = res.progress;
        }
        renderPath();
        renderTopicList();
      }).catch(() => {});
    }
  }

  function closeCheatsheetDrawer() {
    const dr = el("study-cheatsheet-drawer");
    const bd = el("study-cheatsheet-backdrop");
    if (dr) dr.hidden = true;
    if (bd) bd.hidden = true;
    el("study-cheatsheet-btn")?.classList.remove("primary");
  }

  function toggleCheatsheetDrawer() {
    const dr = el("study-cheatsheet-drawer");
    if (dr && !dr.hidden) closeCheatsheetDrawer();
    else openCheatsheetDrawer();
  }

  function showRoadmap() {
    setViewMode("roadmap");
  }

  function openDomain(domain) {
    if (domain && domain !== "all") {
      studyGrouping = "domain";
      localStorage.setItem("cka_study_grouping", "domain");
      domainFilter = domain;
      selectedGroupKey = `dom:${domain}`;
    } else {
      domainFilter = "all";
      selectedGroupKey = null;
    }
    setViewMode("roadmap");
    if (!overview) refresh();
    else {
      renderPath();
      renderRoadmap();
    }
  }

  /* ============================================================
     Course Map (Focus Hero + 6-Module Grid + Focused Single Track)
     ============================================================ */
  function buildGroupsList() {
    const byKey = new Map();
    for (const t of orderedOverviewTopics()) {
      const k = groupKeyForTopic(t);
      if (!byKey.has(k)) {
        const modMeta = studyGrouping === "guided"
          ? overview.learning_modules?.find((m) => m.index === t.learning_module_index)
          : null;
        const shield = overview.domain_shields?.find((s) => s.domain === t.domain);
        const cap = studyGrouping === "guided"
          ? overview.module_capstones?.find((c) => c.index === t.learning_module_index)
          : null;
        byKey.set(k, {
          key: k,
          index: studyGrouping === "guided" ? t.learning_module_index : 0,
          title: studyGrouping === "guided"
            ? t.learning_module
            : (DOMAIN_LABEL[t.domain] || t.domain),
          subtitle: modMeta?.subtitle || (shield ? `${shield.weight_pct}% of the CKA exam` : ""),
          domain: t.domain,
          weightPct: shield?.weight_pct || 0,
          capstone: cap || null,
          topics: [],
        });
      }
      byKey.get(k).topics.push(t);
    }
    return [...byKey.values()].map((g) => {
      const done = g.topics.filter((t) => t.progress.completed || t.progress.tested_out).length;
      const total = g.topics.length;
      const mins = g.topics.reduce((acc, t) => acc + (t.progress.completed || t.progress.tested_out ? 0 : (t.estimated_minutes || 5)), 0);
      return { ...g, done, total, remainingMins: mins, complete: total > 0 && done === total };
    });
  }

  function renderLessonRow(topic, recId, { showModuleTag = false } = {}) {
    const p = topic.progress || {};
    const cleared = Boolean(p.completed || p.tested_out);
    const pips = topicDisplayPips(topic);
    const doneCount = pips.filter(Boolean).length;

    const row = document.createElement("button");
    row.type = "button";
    row.className = "syl-lesson-row" + (cleared ? " cleared" : "") + (topic.id === recId && !cleared ? " next" : "");
    row.onclick = () => selectTopic(topic.id);

    const num = document.createElement("span");
    num.className = "syl-lesson-num";
    const ord = studyGrouping === "guided" ? (topic.learning_order || topic.order) : topic.order;
    num.textContent = String(ord).padStart(2, "0");

    const info = document.createElement("div");
    info.className = "syl-lesson-info";
    const title = document.createElement("span");
    title.className = "syl-lesson-title";
    title.textContent = topic.title.replace(/`/g, "");
    const sub = document.createElement("span");
    sub.className = "syl-lesson-sub";
    sub.textContent = showModuleTag
      ? `M${topic.learning_module_index} · ${topic.subtitle.replace(/`/g, "")}`
      : topic.subtitle.replace(/`/g, "");
    info.append(title, sub);

    const meta = document.createElement("div");
    meta.className = "syl-lesson-meta";

    if (!cleared && topic.id === recId) {
      const nextTag = document.createElement("span");
      nextTag.className = "syl-next-tag";
      nextTag.textContent = "Up next";
      meta.appendChild(nextTag);
    }
    if (topic.pareto_critical && studyTrack !== "pareto") {
      const hy = document.createElement("span");
      hy.className = "syl-yield-tag";
      hy.textContent = "80/20";
      meta.appendChild(hy);
    }
    if (!cleared && topic.drills_due > 0) {
      const ds = document.createElement("span");
      ds.className = "syl-due";
      ds.textContent = `${topic.drills_due} due`;
      meta.appendChild(ds);
    }

    const status = document.createElement("div");
    status.className = "syl-lesson-status";
    if (cleared) {
      const done = document.createElement("span");
      done.className = "syl-done-text";
      done.append(iconEl("check", 12), document.createTextNode(p.tested_out ? "Tested out" : "Done"));
      status.appendChild(done);
    } else {
      if (doneCount > 0) {
        const strip = document.createElement("div");
        strip.className = "syl-stage-bar four";
        strip.title = `Progress: ${doneCount}/4 (Learn, Lab, Drills, Quiz)`;
        pips.forEach((f) => {
          const seg = document.createElement("span");
          seg.className = "syl-stage-seg" + (f ? " done" : "");
          strip.appendChild(seg);
        });
        status.appendChild(strip);
      }
      const tm = document.createElement("span");
      tm.className = "syl-time";
      tm.textContent = `${topic.estimated_minutes}m`;
      status.appendChild(tm);
    }

    meta.appendChild(status);
    row.append(num, info, meta);
    return row;
  }

  function renderRoadmap() {
    const ctxEl = el("spotlight-ctx");
    const titleElSpot = el("spotlight-title");
    const subElSpot = el("spotlight-sub");
    const progElSpot = el("spotlight-progress");
    const ctaEl = el("spotlight-cta");
    const gridEl = el("study-module-grid");
    const modEl = el("study-roadmap-modules");
    if (!modEl || !overview) return;

    const recId = nextRecommendedForGrouping();
    const recTopic = overview.topics.find((t) => t.id === recId) || overview.topics[0] || null;

    // 1. Focus Hero
    if (ctxEl && titleElSpot && ctaEl) {
      if (recTopic) {
        const p = recTopic.progress || {};
        const pips = topicDisplayPips(recTopic);
        const donePips = pips.filter(Boolean).length;
        const modLabel = studyGrouping === "guided"
          ? `Module ${recTopic.learning_module_index}: ${recTopic.learning_module}`
          : (DOMAIN_LABEL[recTopic.domain] || recTopic.domain);
        ctxEl.textContent = donePips > 0 ? `Continue · ${modLabel}` : `Up next · ${modLabel}`;
        titleElSpot.textContent = recTopic.title.replace(/`/g, "");
        if (subElSpot) subElSpot.textContent = recTopic.subtitle.replace(/`/g, "");
        if (progElSpot) {
          progElSpot.innerHTML = "";
          const tSpan = document.createElement("span");
          tSpan.textContent = `~${recTopic.estimated_minutes} min`;
          const sSpan = document.createElement("span");
          sSpan.textContent = `${donePips}/4 stages done`;
          progElSpot.append(tSpan, sSpan);
          if (overview.drills_due_total > 0) {
            const dSpan = document.createElement("span");
            dSpan.className = "syl-due";
            dSpan.textContent = `${overview.drills_due_total} drills due`;
            progElSpot.appendChild(dSpan);
          }
        }
        ctaEl.textContent = donePips > 0 ? "Continue lesson →" : "Start lesson →";
        ctaEl.hidden = false;
        ctaEl.onclick = () => selectTopic(recTopic.id);
      } else {
        ctxEl.textContent = "Complete";
        titleElSpot.textContent = "All 40 lessons cleared";
        if (subElSpot) subElSpot.textContent = "Keep recall sharp with FSRS drills and blind mock exams.";
        if (progElSpot) progElSpot.innerHTML = "";
        ctaEl.hidden = true;
      }
    }

    // 2. Build module/domain groups & resolve selectedGroupKey
    const groups = buildGroupsList();
    if (!selectedGroupKey || !groups.some((g) => g.key === selectedGroupKey)) {
      if (domainFilter !== "all" && studyGrouping === "domain") {
        selectedGroupKey = `dom:${domainFilter}`;
      } else if (recTopic) {
        selectedGroupKey = groupKeyForTopic(recTopic);
      } else {
        selectedGroupKey = groups[0]?.key || null;
      }
    }

    const query = (el("study-search")?.value || "").trim().toLowerCase();
    const isFiltering = Boolean(query) || statusFilter !== "all" || studyTrack === "pareto";

    // 3. Visual Module Cards Grid
    if (gridEl) {
      gridEl.innerHTML = "";
      gridEl.hidden = Boolean(query); // Hide module cards while actively searching so matches take top spot
      groups.forEach((grp) => {
        const card = document.createElement("button");
        card.type = "button";
        const isActive = !isFiltering && grp.key === selectedGroupKey;
        card.className = "syl-mod-card" + (isActive ? " active" : "") + (grp.complete ? " done" : "");
        card.setAttribute("aria-pressed", String(isActive));
        card.onclick = () => {
          selectedGroupKey = grp.key;
          if (studyGrouping === "domain") domainFilter = grp.domain;
          renderRoadmap();
        };

        const top = document.createElement("div");
        top.className = "syl-mod-card-top";
        const tag = document.createElement("span");
        tag.className = "syl-mod-card-idx";
        tag.textContent = studyGrouping === "guided" ? `Module ${grp.index}` : `${grp.weightPct}% weight`;
        const cnt = document.createElement("span");
        cnt.className = `syl-mod-count${grp.complete ? " done" : ""}`;
        cnt.textContent = grp.complete ? "Done ✓" : `${grp.done}/${grp.total}`;
        top.append(tag, cnt);

        const title = document.createElement("div");
        title.className = "syl-mod-card-title";
        title.textContent = grp.title;

        const sub = document.createElement("div");
        sub.className = "syl-mod-card-sub";
        sub.textContent = grp.complete
          ? "All lessons cleared"
          : `~${grp.remainingMins}m left`;

        const bar = document.createElement("div");
        bar.className = "syl-mod-card-bar";
        const fill = document.createElement("div");
        fill.className = `syl-mod-bar-fill${grp.complete ? " done" : ""}`;
        fill.style.setProperty("--p", String(grp.total ? grp.done / grp.total : 0));
        bar.appendChild(fill);

        card.append(top, title, sub, bar);
        gridEl.appendChild(card);
      });
    }

    // 4. Focused Active Module Track OR Cross-Module Filtered Results
    modEl.innerHTML = "";
    if (isFiltering) {
      const matched = orderedOverviewTopics().filter((t) => {
        if (studyTrack === "pareto" && !t.pareto_critical) return false;
        if (statusFilter === "cleared" && !t.progress.completed && !t.progress.tested_out) return false;
        if (statusFilter === "remaining" && (t.progress.completed || t.progress.tested_out)) return false;
        if (query && !t.search_blob.includes(query)) return false;
        return true;
      });

      const panel = document.createElement("div");
      panel.className = "syl-active-module";

      const head = document.createElement("div");
      head.className = "syl-active-head";
      const hLeft = document.createElement("div");
      const hTitle = document.createElement("h2");
      hTitle.className = "syl-active-title";
      hTitle.textContent = `${matched.length} matching lesson${matched.length === 1 ? "" : "s"}`;
      const hSub = document.createElement("p");
      hSub.className = "syl-active-sub";
      const bits = [];
      if (query) bits.push(`"${query}"`);
      if (studyTrack === "pareto") bits.push("80/20 High-Yield");
      if (statusFilter !== "all") bits.push(statusFilter === "cleared" ? "Cleared" : "To do");
      hSub.textContent = `Active filters: ${bits.join(", ")}`;
      hLeft.append(hTitle, hSub);

      const clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.className = "btn sm ghost";
      clearBtn.textContent = "Clear filters";
      clearBtn.onclick = () => {
        const s = el("study-search");
        if (s) s.value = "";
        statusFilter = "all";
        const stSel = el("study-status-select");
        if (stSel) stSel.value = "all";
        if (studyTrack === "pareto") switchTrack("full");
        else renderRoadmap();
      };
      head.append(hLeft, clearBtn);

      const list = document.createElement("div");
      list.className = "syl-lesson-list";
      if (!matched.length) {
        const emp = document.createElement("div");
        emp.className = "syl-empty-row";
        emp.textContent = "No lessons match those filters. Try clearing your search.";
        list.appendChild(emp);
      } else {
        matched.forEach((t) => list.appendChild(renderLessonRow(t, recId, { showModuleTag: true })));
      }
      panel.append(head, list);
      modEl.appendChild(panel);
      return;
    }

    const activeGrp = groups.find((g) => g.key === selectedGroupKey) || groups[0];
    if (!activeGrp) return;

    const panel = document.createElement("div");
    panel.className = "syl-active-module";

    const head = document.createElement("div");
    head.className = "syl-active-head";
    const hLeft = document.createElement("div");
    const hTitle = document.createElement("h2");
    hTitle.className = "syl-active-title";
    hTitle.textContent = studyGrouping === "guided"
      ? `Module ${activeGrp.index}: ${activeGrp.title}`
      : activeGrp.title;
    const hSub = document.createElement("p");
    hSub.className = "syl-active-sub";
    hSub.textContent = activeGrp.subtitle;
    hLeft.append(hTitle, hSub);

    const hRight = document.createElement("div");
    hRight.className = "pill-row";
    const countBadge = document.createElement("span");
    countBadge.className = `badge${activeGrp.complete ? " pass" : ""}`;
    countBadge.textContent = `${activeGrp.done}/${activeGrp.total} done`;
    hRight.appendChild(countBadge);

    if (activeGrp.capstone) {
      const cap = activeGrp.capstone;
      const capBtn = document.createElement("button");
      capBtn.type = "button";
      capBtn.className = `btn sm ${cap.capstone_ready ? "primary" : ""}`;
      capBtn.textContent = cap.capstone_ready ? "Start capstone" : `Capstone ${cap.labs_verified}/${cap.topics_total}`;
      capBtn.title = cap.capstone_ready
        ? "Launch timed module capstone exam"
        : `Verify ${cap.topics_total} module labs to unlock capstone exam`;
      capBtn.onclick = () => launchModuleCapstone(cap);
      hRight.appendChild(capBtn);
    }

    head.append(hLeft, hRight);

    const list = document.createElement("div");
    list.className = "syl-lesson-list";
    activeGrp.topics.forEach((t) => list.appendChild(renderLessonRow(t, recId)));

    panel.append(head, list);
    modEl.appendChild(panel);
  }

  function renderPath() {
    if (!overview) return;
    studyTrack = overview.study_track || studyTrack || "full";
    el("study-group-guided")?.classList.toggle("on", studyGrouping === "guided");
    el("study-group-domain")?.classList.toggle("on", studyGrouping === "domain");

    const trackToggle = el("study-track-toggle");
    if (trackToggle) {
      const isPareto = studyTrack === "pareto";
      trackToggle.classList.toggle("primary", isPareto);
      trackToggle.setAttribute("aria-pressed", String(isPareto));
      trackToggle.textContent = isPareto ? "80/20 High-Yield ✓" : "80/20 High-Yield";
    }

    const count = el("study-path-count");
    if (count) count.textContent = `${overview.completed_topics}/${overview.total_topics} cleared`;
    const ratio = overview.total_topics ? overview.completed_topics / overview.total_topics : 0;
    el("study-path-fill")?.style.setProperty("--p", String(ratio));
    el("study-path-bar")?.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));

    const status = el("study-foot-status");
    if (!status) return;
    const bits = [`${overview.rank.level}`];
    if (overview.drills_due_total > 0) bits.push(`${overview.drills_due_total} due`);
    else bits.push(`Today ${overview.today_completed}/${overview.daily_goal}`);
    if (overview.streak_days > 0) bits.push(`${overview.streak_days}d`);
    status.textContent = bits.join(" · ");
    status.title = `${overview.rank.level} ${overview.rank.title} · ${overview.total_xp} XP · ${overview.passed_questions}/${overview.total_questions} quizzes`;
  }

  /* ============================================================
     Chapters Slide-Over Drawer (with quick search)
     ============================================================ */
  function renderTopicList() {
    const container = el("study-topic-list");
    if (!container || !overview) return;
    const query = (el("study-drawer-search")?.value || "").trim().toLowerCase();
    const isFiltering = Boolean(query) || studyTrack === "pareto";

    container.innerHTML = "";
    const filtered = orderedOverviewTopics().filter((t) => {
      if (studyTrack === "pareto" && !t.pareto_critical && t.id !== activeTopicId) return false;
      if (query && !t.search_blob.includes(query)) return false;
      return true;
    });

    if (!filtered.length) {
      const empty = document.createElement("p");
      empty.className = "study-empty";
      empty.textContent = "No chapters match your search.";
      container.appendChild(empty);
      return;
    }

    const byGroup = new Map();
    for (const t of filtered) {
      const gKey = groupKeyForTopic(t);
      if (!byGroup.has(gKey)) byGroup.set(gKey, { key: gKey, topic: t, items: [] });
      byGroup.get(gKey).items.push(t);
    }

    if (!openDrawerGroups.size && activeTopic) {
      openDrawerGroups.add(groupKeyForTopic(activeTopic));
    }

    const nextTargetId = nextRecommendedForGrouping();

    for (const grp of byGroup.values()) {
      const gKey = grp.key;
      const items = grp.items;
      const firstT = grp.topic;
      const shield = overview.domain_shields.find((s) => s.domain === firstT.domain);
      const doneInGroup = items.filter((i) => i.progress.completed || i.progress.tested_out).length;
      const totalInGroup = studyGrouping === "guided"
        ? (overview.topics.filter((x) => x.learning_module === firstT.learning_module).length || items.length)
        : (shield ? shield.total : items.length);

      const group = document.createElement("details");
      group.className = "study-domain-group";
      group.open = isFiltering || openDrawerGroups.has(gKey);
      group.addEventListener("toggle", () => {
        if (isFiltering) return;
        if (group.open) openDrawerGroups.add(gKey);
        else openDrawerGroups.delete(gKey);
      });

      const summary = document.createElement("summary");
      summary.className = "study-domain-summary";

      const dName = document.createElement("span");
      dName.className = "study-domain-name";
      dName.textContent = studyGrouping === "guided"
        ? `${firstT.learning_module_index}. ${firstT.learning_module}`
        : (DOMAIN_LABEL[firstT.domain] || firstT.domain);

      const dWeight = document.createElement("span");
      dWeight.className = "study-domain-weight";
      if (studyGrouping === "domain" && shield) dWeight.textContent = `${shield.weight_pct}%`;

      const dCount = document.createElement("span");
      dCount.className = "study-domain-count";
      dCount.textContent = `${doneInGroup}/${totalInGroup}`;

      summary.append(dName, dWeight, dCount);
      group.appendChild(summary);

      const listWrap = document.createElement("div");
      listWrap.className = "study-domain-items";

      for (const topic of items) {
        const p = topic.progress;
        const row = document.createElement("button");
        row.type = "button";
        row.dataset.topicId = topic.id;
        row.className = "study-topic-row"
          + (topic.id === activeTopicId ? " active" : "")
          + (p.completed || p.tested_out ? " cleared" : "");

        const num = document.createElement("span");
        num.className = "study-topic-num";
        num.textContent = String(studyGrouping === "guided" ? (topic.learning_order || topic.order) : topic.order).padStart(2, "0");

        const cleanTitle = topic.title.replace(/`/g, "");
        const title = document.createElement("span");
        title.className = "study-topic-title";
        title.title = cleanTitle;
        title.textContent = cleanTitle;

        row.append(num, title);

        if (p.completed) {
          const check = iconEl("checkCircle", 14);
          check.classList.add("study-topic-check");
          row.appendChild(check);
        } else if (p.tested_out) {
          const tested = document.createElement("span");
          tested.className = "study-topic-badge tested";
          tested.textContent = "Tested";
          row.appendChild(tested);
        } else if (topic.id === nextTargetId) {
          const next = document.createElement("span");
          next.className = "study-topic-badge next";
          next.textContent = "Next";
          row.appendChild(next);
        } else {
          const pipsDone = topicDisplayPips(topic).filter(Boolean).length;
          if (pipsDone > 0) {
            const frac = document.createElement("span");
            frac.className = "study-topic-badge";
            frac.textContent = `${pipsDone}/4`;
            row.appendChild(frac);
          }
        }

        row.onclick = () => selectTopic(topic.id);
        listWrap.appendChild(row);
      }

      group.appendChild(listWrap);
      container.appendChild(group);
    }
  }

  function revealActiveRow() {
    el("study-topic-list")?.querySelector(".study-topic-row.active")?.scrollIntoView({ block: "nearest" });
  }

  /* ============================================================
     Session Launch Helpers
     ============================================================ */
  async function launchPracticeLab(archId) {
    if (getActiveSession?.()?.session?.status === "active") {
      const ok = await confirmDialog(
        "End current active session?",
        `Starting a focused lab for ${archId} requires closing the currently active session first.`,
      );
      if (!ok) return;
      onEndActiveSession?.();
      return;
    }
    try {
      const sess = await api("/api/practice", {
        method: "POST",
        body: { count: 1, mode: "study", archetype_id: archId },
      });
      onSessionStarted?.(sess);
      openWorkspace?.();
      toast(`Started practice lab: ${archId}`, "success");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function launchModuleCapstone(capstone) {
    if (getActiveSession?.()?.session?.status === "active") {
      const ok = await confirmDialog(
        "End current active session?",
        `Starting Module ${capstone.index} Capstone requires closing the currently active session first.`,
      );
      if (!ok) return;
      onEndActiveSession?.();
      return;
    }
    try {
      const sess = await api("/api/practice", {
        method: "POST",
        body: {
          count: capstone.recommended_count || 3,
          mode: "exam",
          domains: capstone.domains,
          strict_psi: true,
        },
      });
      onSessionStarted?.(sess);
      openWorkspace?.();
      toast(`Started Module ${capstone.index} Timed Capstone`, "success");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function launchGenerateLab(archId) {
    const ok = await confirmDialog(
      `Generate new lab for ${archId}?`,
      "Starts verified AI generation in Scenario Studio targeting this archetype.",
    );
    if (!ok) return;
    try {
      await api(`/api/generate/archetype/${encodeURIComponent(archId)}`, { method: "POST" });
      toast(`Generating lab for ${archId}…`, "success");
      openStudio?.();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  /* ============================================================
     Stage, Beat & Progress API Mutations
     ============================================================ */
  function resetReaderScroll() {
    const scroller = el("study-reader-scroll");
    if (scroller) scroller.scrollTop = 0;
  }

  function setStage(stageId) {
    runCleanup();
    activeStage = stageId;
    renderReader();
    resetReaderScroll();
  }

  function setBeat(idx) {
    runCleanup();
    activeBeatIdx = idx;
    renderReader();
    resetReaderScroll();
  }

  function setQuestion(idx) {
    activeQuizIdx = idx;
    selectedChoice = null;
    lastQuizResult = null;
    renderReader();
    resetReaderScroll();
  }

  function progressToast(res, doneText, rankUp) {
    const parts = [];
    if (res.xp_delta > 0) parts.push(`+${res.xp_delta} XP`);
    parts.push(doneText);
    if (res.newly_completed) parts.push("topic cleared");
    if (rankUp) parts.push(`rank up: ${overview.rank.level} ${overview.rank.title}`);
    return parts.join(" · ");
  }

  async function markStageAndAdvance(stageId, nextStageId) {
    if (!activeTopic || stagePending) return;
    const ctaBtn = el("study-foot-cta")?.firstElementChild;
    if (ctaBtn) ctaBtn.disabled = true;
    stagePending = true;
    try {
      const res = await api(`/api/study/topics/${encodeURIComponent(activeTopic.id)}/stage`, {
        method: "POST",
        body: { stage: stageId, done: true },
      });
      const prevRank = overview?.rank?.level;
      overview = res.overview;
      activeTopic.progress = res.progress;
      const rankUp = prevRank && overview.rank.level !== prevRank;
      activeStage = nextStageId;
      const label = STAGE_LIST.find((s) => s.id === stageId)?.label ?? stageId;
      toast(progressToast(res, `${label} complete`, rankUp), "success", res.newly_completed || rankUp ? 5000 : 2600);
      renderPath();
      renderTopicList();
      renderRoadmap();
      renderReader();
      resetReaderScroll();
    } catch (error) {
      if (ctaBtn) ctaBtn.disabled = false;
      toast(error.message, "error");
    } finally {
      stagePending = false;
    }
  }

  async function submitBossQuiz(qIdx = activeQuizIdx) {
    if (!activeTopic || selectedChoice === null || quizPending) return;
    quizPending = true;
    try {
      const res = await api(`/api/study/topics/${encodeURIComponent(activeTopic.id)}/quiz`, {
        method: "POST",
        body: { choice_index: selectedChoice, question_index: qIdx },
      });
      lastQuizResult = res;
      const prevRank = overview?.rank?.level;
      overview = res.overview;
      activeTopic.progress = res.progress;
      const qList = activeTopic.quizzes || [activeTopic.quiz];
      if (res.correct && qList[qIdx]) {
        qList[qIdx].passed = true;
        qList[qIdx].correct_index = res.correct_index;
        qList[qIdx].explanation = res.explanation;

        // Auto-sync cheatsheet backend flag once Quiz passes so topics smoothly hit 100% cleared (4/4 backend XP)
        if (
          activeTopic.progress.quiz_passed
          && activeTopic.progress.theory_done
          && activeTopic.progress.practice_done
          && !activeTopic.progress.cheatsheet_done
        ) {
          try {
            const csRes = await api(`/api/study/topics/${encodeURIComponent(activeTopic.id)}/stage`, {
              method: "POST",
              body: { stage: "cheatsheet", done: true },
            });
            overview = csRes.overview;
            activeTopic.progress = csRes.progress;
            res.newly_completed = csRes.newly_completed || res.newly_completed;
            res.xp_delta = (res.xp_delta || 0) + (csRes.xp_delta || 0);
          } catch { /* non-blocking */ }
        }

        const rankUp = prevRank && overview.rank.level !== prevRank;
        const doneText = res.xp_delta > 0
          ? "Quiz complete"
          : `Question ${qIdx + 1} passed (${res.quiz_passed_count}/${res.quiz_total})`;
        toast(progressToast(res, doneText, rankUp), "success", res.newly_completed || rankUp ? 5000 : 2600);
      } else {
        toast("Not quite — read the feedback and try again", "error", 2800);
      }
      renderPath();
      renderTopicList();
      renderRoadmap();
      renderReader();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      quizPending = false;
    }
  }

  /* ============================================================
     Stage 1: Learn (4 Bite-Sized Interactive Beats OR Full Page)
     ============================================================ */
  function getLearnBeats(t) {
    const lesson = t.lesson;
    const beats = [
      {
        id: "model",
        label: "Visual model",
        render: (host) => {
          host.appendChild(renderMentalModelHero(t, {
            hookState: hookAnswered.get(t.id),
            onAnswerHook: (choiceIdx) => {
              hookAnswered.set(t.id, choiceIdx);
              renderReader();
            },
          }));
          if (lesson?.diagram) {
            const dgSlot = document.createElement("div");
            activeCleanup = renderVisualDiagram(dgSlot, lesson.diagram);
            host.appendChild(dgSlot);
          } else if (t.flow_nodes?.length) {
            host.appendChild(renderInteractiveFlowFallback(t.flow_nodes, {
              onRun: runInTerminal ? (cmd) => runTerminalCmd(cmd) : null,
            }));
          }
        },
      },
    ];

    if (lesson?.building_blocks?.length || t.decision_matrix?.length) {
      beats.push({
        id: "blocks",
        label: "Core pieces",
        render: (host) => {
          if (lesson?.building_blocks?.length) {
            if (!exploredBlocksByTopic.has(t.id)) exploredBlocksByTopic.set(t.id, new Set());
            host.appendChild(renderBuildingBlocksExplorer(lesson.building_blocks, {
              exploredSet: exploredBlocksByTopic.get(t.id),
            }));
          }
          if (t.decision_matrix?.length) {
            host.appendChild(renderDecisionExplorer(t.decision_matrix));
          }
        },
      });
    }

    if (lesson?.worked_example?.snippets?.length) {
      beats.push({
        id: "code",
        label: "YAML walkthrough",
        render: (host) => {
          host.appendChild(renderAnnotatedCodeInspector(lesson.worked_example, {
            onRun: runInTerminal ? (cmd) => runTerminalCmd(cmd) : null,
          }));
        },
      });
    }

    beats.push({
      id: "radar",
      label: "Exam radar",
      render: (host) => {
        host.appendChild(renderExamRadar(t, {
          showAllRules: singlePageMode,
          ackSet: rulesAcked,
        }));
      },
    });

    return beats;
  }

  function renderConcept(body, t) {
    const beats = getLearnBeats(t);
    if (activeBeatIdx < 0 || activeBeatIdx >= beats.length) activeBeatIdx = 0;

    if (singlePageMode) {
      beats.forEach((beat, idx) => {
        const secWrap = document.createElement("div");
        secWrap.className = "learn-full-section";
        if (idx > 0) {
          const divider = document.createElement("div");
          divider.className = "learn-beat-divider";
          divider.textContent = `${idx + 1}. ${beat.label}`;
          secWrap.appendChild(divider);
        }
        beat.render(secWrap);
        body.appendChild(secWrap);
      });
      return;
    }

    // Guided Beats mode: show concise segmented progress rail + ONLY active beat
    const rail = document.createElement("nav");
    rail.className = "beat-rail";
    rail.setAttribute("aria-label", "Lesson steps");
    beats.forEach((beat, idx) => {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = "beat-pill" + (idx === activeBeatIdx ? " on" : "") + (idx < activeBeatIdx ? " seen" : "");
      pill.setAttribute("aria-current", idx === activeBeatIdx ? "step" : "false");
      const n = document.createElement("span");
      n.className = "beat-pill-num";
      if (idx < activeBeatIdx) n.appendChild(iconEl("check", 10));
      else n.textContent = String(idx + 1);
      const lbl = document.createElement("span");
      lbl.textContent = beat.label;
      pill.append(n, lbl);
      pill.onclick = () => setBeat(idx);
      rail.appendChild(pill);
    });

    const host = document.createElement("div");
    host.className = "beat-stage";
    beats[activeBeatIdx].render(host);

    body.append(rail, host);
  }

  /* ============================================================
     Stage 2: Guided Lab (One Step at a Time Cockpit)
     ============================================================ */
  function renderPractice(body, t) {
    const sb = t.sandbox;
    const sbState = sandboxStates.get(t.id) || null;
    const tasks = sb?.tasks?.length ? sb.tasks : (t.practice_steps || []);
    const isSandboxMode = Boolean(sb?.tasks?.length);
    const verifiedSet = new Set(t.progress?.practice_verified_steps || []);

    // Compact Sandbox Control Strip
    if (isSandboxMode) {
      const strip = document.createElement("div");
      strip.className = "lab-strip";

      const left = document.createElement("div");
      left.className = "lab-strip-info";
      const badge = document.createElement("span");
      badge.className = "pill" + (sbState?.ok ? " pass" : sbState?.error ? " bad" : "");
      badge.textContent = sbState?.ok ? "Lab ready" : (sbState?.error ? "Cluster needed" : "Not started");
      const meta = document.createElement("span");
      meta.className = "sandbox-meta";
      meta.textContent = sb.namespace ? `ns: ${sb.namespace}` : (sb.workdir || "inspect");
      left.append(badge, meta);

      const acts = document.createElement("div");
      acts.className = "lab-strip-actions";

      const startBtn = document.createElement("button");
      startBtn.type = "button";
      startBtn.className = "btn sm primary";
      startBtn.append(iconEl("play", 12), document.createTextNode(sbState?.ok ? "Reset lab" : "Start lab"));
      startBtn.onclick = async () => {
        startBtn.disabled = true;
        startBtn.textContent = "Preparing…";
        try {
          const res = await api(`/api/study/topics/${encodeURIComponent(t.id)}/sandbox/start`, { method: "POST" });
          if (res.ok) {
            sandboxStates.set(t.id, { ok: true, message: res.message, workdir: res.workdir });
            toggleTerminalDock?.(true);
            runTerminalCmd(`cd ${res.workdir}`);
            toast(res.message, "success");
          } else {
            sandboxStates.set(t.id, { ok: false, error: res.message });
            toast(res.message, "error", 4500);
          }
        } catch (err) {
          sandboxStates.set(t.id, { ok: false, error: err.message });
          toast(err.message, "error");
        }
        renderReader();
      };

      const dockBtn = document.createElement("button");
      dockBtn.type = "button";
      dockBtn.className = isTerminalDocked?.() ? "btn sm accent-soft" : "btn sm";
      dockBtn.append(iconEl("terminal", 12), document.createTextNode(isTerminalDocked?.() ? "Hide terminal" : "Terminal"));
      dockBtn.onclick = () => {
        toggleTerminalDock?.();
        renderReader();
      };

      acts.append(startBtn, dockBtn);

      if (sbState?.ok) {
        const cleanBtn = document.createElement("button");
        cleanBtn.type = "button";
        cleanBtn.className = "btn sm ghost";
        cleanBtn.textContent = "Clean up";
        cleanBtn.onclick = async () => {
          cleanBtn.disabled = true;
          cleanBtn.textContent = "Cleaning…";
          try {
            const res = await api(`/api/study/topics/${encodeURIComponent(t.id)}/sandbox/cleanup`, { method: "POST" });
            sandboxStates.delete(t.id);
            toast(res.message || "Sandbox cleaned up", "success");
          } catch (err) {
            toast(err.message, "error");
          }
          renderReader();
        };
        acts.appendChild(cleanBtn);
      }

      strip.append(left, acts);
      body.appendChild(strip);

      if (sb.summary) {
        const sumP = document.createElement("p");
        sumP.className = "study-text";
        appendRichText(sumP, sb.summary, { copyable: true });
        body.appendChild(sumP);
      }
      if (sbState?.error) {
        body.appendChild(makeVerdict(false, sbState.error, "Cluster needed"));
      }
    }

    if (!tasks.length) {
      const emp = document.createElement("p");
      emp.className = "study-empty";
      emp.textContent = "No lab steps configured for this topic.";
      body.appendChild(emp);
      return;
    }

    // Resolve active step index (auto-pick first unverified step)
    let curIdx = activeLabStepByTopic.get(t.id);
    if (curIdx === undefined || curIdx < 0 || curIdx >= tasks.length) {
      const firstUnv = tasks.findIndex((_, i) => !verifiedSet.has(i));
      curIdx = firstUnv >= 0 ? firstUnv : 0;
      activeLabStepByTopic.set(t.id, curIdx);
    }

    // Horizontal Step Stepper
    const stepper = document.createElement("div");
    stepper.className = "lab-stepper";
    stepper.setAttribute("role", "tablist");
    stepper.setAttribute("aria-label", "Lab steps");
    tasks.forEach((_, idx) => {
      const done = verifiedSet.has(idx);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = "lab-step-pill" + (idx === curIdx ? " on" : "") + (done ? " done" : "");
      btn.setAttribute("aria-selected", String(idx === curIdx));
      const dot = document.createElement("span");
      dot.className = "beat-pill-num";
      if (done) dot.appendChild(iconEl("check", 10));
      else dot.textContent = String(idx + 1);
      btn.append(dot, document.createTextNode(`Step ${idx + 1}`));
      btn.onclick = () => {
        activeLabStepByTopic.set(t.id, idx);
        renderReader();
      };
      stepper.appendChild(btn);
    });
    body.appendChild(stepper);

    // Focused Active Step Card
    const step = tasks[curIdx];
    const card = document.createElement("section");
    card.className = "lab-step-card";

    const sHead = document.createElement("div");
    sHead.className = "lab-step-head";
    const sTitle = document.createElement("h2");
    sTitle.className = "study-step-title";
    const num = document.createElement("span");
    num.className = "study-step-num";
    num.textContent = String(curIdx + 1);
    sTitle.appendChild(num);
    appendRichText(sTitle, step.title);
    sHead.appendChild(sTitle);
    if (verifiedSet.has(curIdx)) {
      const vb = document.createElement("span");
      vb.className = "study-step-verified";
      vb.textContent = "Verified ✓";
      sHead.appendChild(vb);
    }
    card.appendChild(sHead);

    if (step.goal) {
      const goalBox = document.createElement("div");
      goalBox.className = "lab-goal-box";
      const gl = document.createElement("strong");
      gl.textContent = "Goal: ";
      goalBox.appendChild(gl);
      appendRichText(goalBox, step.goal, { copyable: true });
      card.appendChild(goalBox);
    }

    if (step.explanation) {
      const tip = document.createElement("p");
      tip.className = "study-text";
      appendRichText(tip, step.explanation, { copyable: true });
      card.appendChild(tip);
    }

    // Recall mode toggle + command area
    const cmdHead = document.createElement("div");
    cmdHead.className = "lab-cmd-head";
    const cmdLbl = document.createElement("span");
    cmdLbl.className = "bb-detail-lbl";
    cmdLbl.textContent = "Command";
    const recallSeg = document.createElement("div");
    recallSeg.className = "study-track-switch";
    [
      { id: "progressive", lbl: "Guided" },
      { id: "hidden", lbl: "From memory" },
      { id: "shown", lbl: "Show all" },
    ].forEach((m) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "study-track-btn" + (practiceFadeMode === m.id ? " on" : "");
      b.textContent = m.lbl;
      b.onclick = () => {
        practiceFadeMode = m.id;
        revealedPracticeSteps.clear();
        renderReader();
      };
      recallSeg.appendChild(b);
    });
    cmdHead.append(cmdLbl, recallSeg);
    card.appendChild(cmdHead);

    const stepKey = `${t.id}:${curIdx}`;
    const isRevealed = revealedPracticeSteps.has(stepKey);
    const shouldHide = !isRevealed && (
      practiceFadeMode === "hidden" ||
      (practiceFadeMode === "progressive" && curIdx >= 1)
    );

    if (shouldHide) {
      const hiddenBox = document.createElement("div");
      hiddenBox.className = "lab-recall-box";
      const hintP = document.createElement("span");
      if (practiceFadeMode === "progressive" && curIdx === 1) {
        const prefix = String(step.command || "").trim().split(/\s+/).slice(0, 3).join(" ");
        appendCodeTokens(hintP, `Try from memory — starts with: \`${prefix} …\``);
      } else {
        hintP.textContent = "Try running this from memory in your terminal, then verify.";
      }
      const revBtn = document.createElement("button");
      revBtn.type = "button";
      revBtn.className = "btn sm";
      revBtn.textContent = "Reveal command";
      revBtn.onclick = () => {
        revealedPracticeSteps.add(stepKey);
        renderReader();
      };
      hiddenBox.append(hintP, revBtn);
      card.appendChild(hiddenBox);
    } else {
      card.appendChild(makeCmdRow(step.command, { allowRun: true }));
    }

    if (step.yaml_snippet) {
      card.appendChild(makeFold("YAML equivalent", "", makePre(step.yaml_snippet)));
    }

    // Verification Row
    const verify = document.createElement("div");
    verify.className = "study-verify";
    const vhWrap = document.createElement("div");
    vhWrap.className = "study-verify-bar";

    const vBtn = document.createElement("button");
    vBtn.type = "button";
    vBtn.className = verifiedSet.has(curIdx) ? "btn sm" : "btn sm primary";
    vBtn.textContent = isSandboxMode ? "Verify step" : "Verify on cluster";
    vBtn.onclick = async () => {
      vBtn.disabled = true;
      vBtn.textContent = "Checking…";
      try {
        const endpoint = isSandboxMode
          ? `/api/study/topics/${encodeURIComponent(t.id)}/sandbox/verify`
          : `/api/study/topics/${encodeURIComponent(t.id)}/verify-step`;
        const payload = isSandboxMode ? { task_index: curIdx } : { step_index: curIdx };
        const res = await api(endpoint, { method: "POST", body: payload });
        stepVerifyResults.set(`${t.id}:${curIdx}`, res);
        if (res.ok) {
          if (res.overview) overview = res.overview;
          if (res.topic) activeTopic = res.topic;
          else if (activeTopic?.progress) activeTopic.progress.practice_verified_steps = res.verified_steps;
          toast("Step verified!", "success");
          renderPath();
          renderTopicList();
        }
        renderReader();
      } catch (err) {
        toast(err.message, "error");
        vBtn.disabled = false;
        vBtn.textContent = isSandboxMode ? "Verify step" : "Verify on cluster";
      }
    };

    const stepNavActs = document.createElement("div");
    stepNavActs.className = "pill-row";
    if (curIdx > 0) {
      const pBtn = document.createElement("button");
      pBtn.type = "button";
      pBtn.className = "btn sm ghost";
      pBtn.textContent = "← Prev step";
      pBtn.onclick = () => {
        activeLabStepByTopic.set(t.id, curIdx - 1);
        renderReader();
      };
      stepNavActs.appendChild(pBtn);
    }
    stepNavActs.appendChild(vBtn);
    if (curIdx < tasks.length - 1) {
      const nBtn = document.createElement("button");
      nBtn.type = "button";
      nBtn.className = verifiedSet.has(curIdx) ? "btn sm primary" : "btn sm";
      nBtn.textContent = "Next step →";
      nBtn.onclick = () => {
        activeLabStepByTopic.set(t.id, curIdx + 1);
        renderReader();
      };
      stepNavActs.appendChild(nBtn);
    }

    const vLabel = document.createElement("span");
    vLabel.className = "study-verify-head";
    vLabel.append(iconEl("checkCircle", 13), document.createTextNode(`${verifiedSet.size}/${tasks.length} steps verified`));

    vhWrap.append(vLabel, stepNavActs);
    verify.appendChild(vhWrap);

    const vRes = stepVerifyResults.get(`${t.id}:${curIdx}`);
    if (vRes) {
      const line = vRes.stdout ? `${vRes.message}\n${vRes.stdout}` : vRes.message;
      verify.appendChild(makeVerdict(Boolean(vRes.ok), line, vRes.ok ? "PASS" : "INFO"));
      if (vRes.ok && vRes.takeaway) {
        const tk = document.createElement("p");
        tk.className = "study-expected";
        const st = document.createElement("strong");
        st.textContent = "Takeaway: ";
        tk.appendChild(st);
        appendRichText(tk, vRes.takeaway);
        verify.appendChild(tk);
      }
    } else if (verifiedSet.has(curIdx) && step.takeaway) {
      const tk = document.createElement("p");
      tk.className = "study-expected";
      const st = document.createElement("strong");
      st.textContent = "Takeaway: ";
      tk.appendChild(st);
      appendRichText(tk, step.takeaway);
      verify.appendChild(tk);
    }
    card.appendChild(verify);
    body.appendChild(card);

    // Collapsible "Practice further" (PSI 90s doc lookup + Prove it blind in Exam Lab)
    if (t.doc_lookup_challenge || t.archetypes?.length) {
      const extra = document.createElement("div");
      extra.className = "stack";
      extra.style.gap = "14px";

      if (t.doc_lookup_challenge) {
        const dlc = t.doc_lookup_challenge;
        const dlcBox = document.createElement("div");
        dlcBox.className = "study-section";
        const dlcH = document.createElement("h3");
        dlcH.className = "study-h";
        dlcH.textContent = "PSI doc lookup drill (90s)";
        const dlcPrompt = document.createElement("p");
        dlcPrompt.className = "study-text";
        appendRichText(dlcPrompt, dlc.prompt);
        const dlcBar = document.createElement("div");
        dlcBar.className = "sandbox-actions";

        const searchBtn = document.createElement("button");
        searchBtn.type = "button";
        searchBtn.className = "study-doc-search";
        searchBtn.append(document.createTextNode("PSI: "));
        const sCode = document.createElement("code");
        sCode.textContent = dlc.search_term;
        searchBtn.appendChild(sCode);
        searchBtn.onclick = () => copyText(dlc.search_term, searchBtn);

        const docLink = document.createElement("a");
        docLink.className = "btn sm ghost";
        docLink.href = dlc.doc_url;
        docLink.target = "_blank";
        docLink.rel = "noopener noreferrer";
        docLink.append(document.createTextNode("Open k8s.io/docs "), iconEl("externalLink", 12));

        const isRunningHere = docLookupTimer && docLookupTopicId === t.id;
        const timerBtn = document.createElement("button");
        timerBtn.type = "button";
        timerBtn.className = isRunningHere ? "btn sm primary" : "btn sm";
        timerBtn.id = "study-doclookup-btn";
        timerBtn.textContent = docLookupDone.has(t.id)
          ? "Completed ✓"
          : isRunningHere
            ? `Done! (${docLookupSecLeft}s)`
            : `Start ${dlc.target_seconds}s timer`;
        timerBtn.onclick = () => {
          if (docLookupTimer && docLookupTopicId === t.id) {
            clearInterval(docLookupTimer);
            docLookupTimer = null;
            docLookupTopicId = null;
            docLookupDone.add(t.id);
            toast(`Doc lookup completed with ${docLookupSecLeft}s left!`, "success");
            renderReader();
            return;
          }
          clearInterval(docLookupTimer);
          docLookupTopicId = t.id;
          docLookupSecLeft = dlc.target_seconds || 90;
          docLookupTimer = setInterval(() => {
            docLookupSecLeft -= 1;
            if (docLookupSecLeft <= 0) {
              clearInterval(docLookupTimer);
              docLookupTimer = null;
              docLookupTopicId = null;
              toast("90s up — practice locating this doc page faster.", "error");
              if (activeTopic?.id === t.id && activeStage === "practice") renderReader();
              return;
            }
            const liveBtn = el("study-doclookup-btn");
            if (liveBtn) liveBtn.textContent = `Done! (${docLookupSecLeft}s)`;
          }, 1000);
          renderReader();
        };

        dlcBar.append(searchBtn, docLink, timerBtn);
        dlcBox.append(dlcH, dlcPrompt, dlcBar);
        extra.appendChild(dlcBox);
      }

      if (t.archetypes?.length) {
        const archSec = makeSection("Prove it blind in Exam Lab");
        const list = document.createElement("ul");
        list.className = "study-labs";
        for (const arch of t.archetypes) {
          const li = document.createElement("li");
          li.className = "study-lab";
          const info = document.createElement("div");
          info.className = "study-lab-info";
          const id = document.createElement("span");
          id.className = "study-lab-id";
          id.textContent = arch.id;
          info.appendChild(id);
          if (arch.subtopics?.length) {
            const sub = document.createElement("span");
            sub.className = "study-lab-sub";
            sub.textContent = arch.subtopics.join(", ");
            info.appendChild(sub);
          }
          const meta = document.createElement("span");
          meta.className = "study-lab-meta";
          const stText = arch.status && arch.status !== "unseen" ? `${arch.status.replace("_", " ")} · ` : "";
          const action = document.createElement("button");
          action.type = "button";
          if (arch.bank_count > 0) {
            meta.textContent = `${stText}${arch.bank_count} scenario${arch.bank_count === 1 ? "" : "s"}`;
            action.className = "btn sm";
            action.textContent = "Launch blind";
            action.onclick = () => launchPracticeLab(arch.id);
          } else {
            meta.textContent = `${stText}0 scenarios`;
            action.className = "btn sm ghost";
            action.textContent = "Generate";
            action.onclick = () => launchGenerateLab(arch.id);
          }
          li.append(info, meta, action);
          list.appendChild(li);
        }
        archSec.appendChild(list);
        extra.appendChild(archSec);
      }

      body.appendChild(makeFold("Practice further", "PSI lookup & blind labs", extra));
    }
  }

  /* ============================================================
     Stage 3: Active Micro-Drills (Card Rail + Inline Advance)
     ============================================================ */
  async function ensureTopicDrills(topicId) {
    if (topicDrillsCache.has(topicId)) return topicDrillsCache.get(topicId);
    const data = await api(`/api/study/topics/${encodeURIComponent(topicId)}/drills`);
    topicDrillsCache.set(topicId, data);
    return data;
  }

  function renderDrills(body, t) {
    const mount = document.createElement("div");
    mount.className = "stack";
    mount.textContent = "Loading active drills…";
    body.appendChild(mount);

    let cardIdx = 0;
    const sessionResults = new Map();

    ensureTopicDrills(t.id).then((payload) => {
      if (activeTopicId !== t.id || activeStage !== "drills") return;
      const cards = payload.cards || [];
      if (!cards.length) {
        mount.textContent = "No drills available for this topic yet.";
        return;
      }

      const renderOne = () => {
        runCleanup();
        if (activeTopicId !== t.id || activeStage !== "drills") return;
        mount.innerHTML = "";

        // Visual drill card rail
        const railRow = document.createElement("div");
        railRow.className = "drill-rail-row";
        const rail = document.createElement("div");
        rail.className = "drill-rail";
        cards.forEach((c, idx) => {
          const pill = document.createElement("button");
          pill.type = "button";
          const res = sessionResults.get(idx);
          pill.className = "beat-pill"
            + (idx === cardIdx ? " on" : "")
            + (res === true ? " pass" : res === false ? " seen" : "");
          const n = document.createElement("span");
          n.className = "beat-pill-num";
          if (res === true) n.appendChild(iconEl("check", 10));
          else n.textContent = String(idx + 1);
          const lbl = document.createElement("span");
          lbl.textContent = DRILL_SHORT_LABEL[c.kind] || c.kind;
          pill.append(n, lbl);
          pill.onclick = () => {
            cardIdx = idx;
            renderOne();
          };
          rail.appendChild(pill);
        });

        const passed = Number(activeTopic?.progress?.micro_drills_passed || 0);
        const goal = document.createElement("span");
        goal.className = "bb-count";
        goal.textContent = `${passed}/3 cleared`;
        railRow.append(rail, goal);

        const slot = document.createElement("div");
        const nextRow = document.createElement("div");
        nextRow.className = "drill-next-row";
        nextRow.hidden = true;

        mount.append(railRow, slot, nextRow);
        activeCleanup = renderDrillCard(slot, cards[cardIdx], {
          onSubmitted: (res) => {
            sessionResults.set(cardIdx, Boolean(res?.correct));
            topicDrillsCache.delete(t.id);
            nextRow.hidden = false;
            nextRow.innerHTML = "";
            if (cardIdx < cards.length - 1) {
              const btn = document.createElement("button");
              btn.type = "button";
              btn.className = "btn sm primary";
              btn.textContent = `Next drill (${DRILL_SHORT_LABEL[cards[cardIdx + 1].kind] || "card"}) →`;
              btn.onclick = () => {
                cardIdx += 1;
                renderOne();
              };
              nextRow.appendChild(btn);
            } else {
              const btn = document.createElement("button");
              btn.type = "button";
              btn.className = "btn sm primary";
              btn.textContent = "Continue to Quiz →";
              btn.onclick = () => setStage("quiz");
              nextRow.appendChild(btn);
            }

            api("/api/study/overview").then((ov) => {
              overview = ov;
              const updated = ov.topics.find((item) => item.id === t.id);
              if (updated && activeTopic) activeTopic.progress = updated.progress;
              renderPath();
              renderTabs();
              const goalEl = mount.querySelector(".bb-count");
              if (goalEl) goalEl.textContent = `${activeTopic?.progress?.micro_drills_passed || 0}/3 cleared`;
            }).catch(() => {});
          },
        });
      };
      renderOne();
    }).catch((err) => {
      mount.textContent = `Could not load drills: ${err.message}`;
    });
  }

  /* ============================================================
     Stage 4: Quiz (with Completion Card + Keyboard A-D / Enter)
     ============================================================ */
  function renderQuiz(body, t) {
    const quizzes = t.quizzes?.length ? t.quizzes : [t.quiz];
    if (activeQuizIdx < 0 || activeQuizIdx >= quizzes.length) activeQuizIdx = 0;
    const allPassed = quizzes.every((item) => item.passed);
    const q = quizzes[activeQuizIdx];

    if (allPassed) {
      const doneCard = document.createElement("div");
      doneCard.className = "quiz-complete-card";
      const dHead = document.createElement("div");
      dHead.className = "quiz-complete-head";
      dHead.append(iconEl("award", 18), document.createTextNode("Lesson quiz mastered"));
      const dSub = document.createElement("p");
      dSub.className = "study-text";
      dSub.textContent = `${t.progress?.xp_earned || 0}/${t.progress?.max_xp || 120} XP earned on this lesson. Ready to prove it blind on the live cluster?`;
      const dActs = document.createElement("div");
      dActs.className = "pill-row";
      const availArch = (t.archetypes || []).find((a) => a.bank_count > 0);
      if (availArch) {
        const labBtn = document.createElement("button");
        labBtn.type = "button";
        labBtn.className = "btn sm";
        labBtn.textContent = "Launch blind Exam Lab";
        labBtn.onclick = () => launchPracticeLab(availArch.id);
        dActs.appendChild(labBtn);
      }
      const { nextId } = prevNextForActive();
      if (nextId) {
        const nx = document.createElement("button");
        nx.type = "button";
        nx.className = "btn sm primary";
        nx.textContent = "Next lesson →";
        nx.onclick = () => selectTopic(nextId);
        dActs.appendChild(nx);
      }
      doneCard.append(dHead, dSub, dActs);
      body.appendChild(doneCard);
    }

    const sec = makeSection();
    sec.classList.add("study-quiz");

    const steps = document.createElement("div");
    steps.className = "subtabs study-quiz-steps";
    quizzes.forEach((item, idx) => {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = `subtab${idx === activeQuizIdx ? " on" : ""}${item.passed ? " passed" : ""}`;
      pill.title = item.tag || "Question";
      pill.setAttribute("aria-pressed", String(idx === activeQuizIdx));
      if (item.passed) pill.appendChild(iconEl("check", 13));
      pill.appendChild(document.createTextNode(`Q${idx + 1}`));
      pill.onclick = () => setQuestion(idx);
      steps.appendChild(pill);
    });
    sec.appendChild(steps);

    const head = document.createElement("h2");
    head.className = "study-quiz-title";
    head.appendChild(document.createTextNode(`Question ${activeQuizIdx + 1} of ${quizzes.length}`));
    if (q.tag) {
      const tag = document.createElement("span");
      tag.className = "study-quiz-tag";
      tag.textContent = q.tag;
      head.appendChild(tag);
    }
    sec.appendChild(head);

    const qText = document.createElement("p");
    qText.className = "study-question";
    appendRichText(qText, q.question, { copyable: true });
    sec.appendChild(qText);

    const choicesBox = document.createElement("div");
    choicesBox.className = "study-quiz-choices";
    q.choices.forEach((choiceText, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "study-quiz-choice";
      const answeredWrong = lastQuizResult && !lastQuizResult.correct && lastQuizResult.question_index === activeQuizIdx;
      if (q.passed && idx === q.correct_index) {
        btn.classList.add("correct");
      } else if (answeredWrong && idx === selectedChoice) {
        btn.classList.add("wrong");
      } else if (selectedChoice === idx) {
        btn.classList.add("selected");
      }
      const keyTag = document.createElement("kbd");
      keyTag.textContent = String.fromCharCode(65 + idx);
      const span = document.createElement("span");
      appendRichText(span, choiceText);
      btn.append(keyTag, span);
      btn.onclick = () => {
        selectedChoice = idx;
        lastQuizResult = null;
        renderReader();
      };
      choicesBox.appendChild(btn);
    });
    sec.appendChild(choicesBox);

    if (q.passed && q.explanation) {
      sec.appendChild(makeVerdict(true, q.explanation, "Correct"));
    } else if (lastQuizResult && !lastQuizResult.correct && lastQuizResult.question_index === activeQuizIdx) {
      sec.appendChild(makeVerdict(false, lastQuizResult.explanation, "Try again"));
    }

    body.appendChild(sec);
  }

  /* ============================================================
     Tabs, Footer & Header Controls
     ============================================================ */
  function renderTabs() {
    const tabsEl = el("study-stage-tabs");
    const bodyEl = el("study-stage-body");
    if (!tabsEl) return;
    tabsEl.innerHTML = "";
    tabsEl.hidden = !activeTopic;
    if (!activeTopic) return;
    const p = activeTopic.progress;
    STAGE_LIST.forEach((st, idx) => {
      if (idx > 0) {
        const connector = document.createElement("span");
        connector.className = "lesson-step-line";
        tabsEl.appendChild(connector);
      }
      const done = st.id === "drills"
        ? (p.micro_drills_passed || 0) >= 3
        : Boolean(p[STAGE_DONE_FLAG[st.id]]);
      const isSelected = activeStage === st.id;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.id = `study-tab-${st.id}`;
      btn.dataset.stage = st.id;
      btn.className = "lesson-step-btn" + (done ? " passed" : "") + (isSelected ? " active" : "");
      btn.setAttribute("aria-selected", String(isSelected));
      btn.tabIndex = isSelected ? 0 : -1;
      const num = document.createElement("span");
      num.className = "lesson-step-num";
      if (done) num.appendChild(iconEl("check", 11));
      else num.textContent = String(idx + 1);
      btn.append(num, document.createTextNode(st.label));
      if (st.id === "quiz") {
        const badge = document.createElement("span");
        badge.className = "study-tab-count";
        badge.textContent = `${p.quiz_passed_count || 0}/${p.quiz_total || 3}`;
        btn.appendChild(badge);
      } else if (st.id === "drills" && (p.micro_drills_passed || 0) > 0) {
        const badge = document.createElement("span");
        badge.className = "study-tab-count";
        badge.textContent = `${p.micro_drills_passed}`;
        btn.appendChild(badge);
      }
      btn.onclick = () => setStage(st.id);
      btn.onkeydown = (ev) => {
        let nextIdx = -1;
        if (ev.key === "ArrowRight") nextIdx = (idx + 1) % STAGE_LIST.length;
        else if (ev.key === "ArrowLeft") nextIdx = (idx - 1 + STAGE_LIST.length) % STAGE_LIST.length;
        else if (ev.key === "Home") nextIdx = 0;
        else if (ev.key === "End") nextIdx = STAGE_LIST.length - 1;
        if (nextIdx >= 0) {
          ev.preventDefault();
          const targetId = STAGE_LIST[nextIdx].id;
          setStage(targetId);
          el(`study-tab-${targetId}`)?.focus();
        }
      };
      tabsEl.appendChild(btn);
      if (isSelected && bodyEl) bodyEl.setAttribute("aria-labelledby", btn.id);
    });
  }

  function renderStageBody() {
    runCleanup();
    const body = el("study-stage-body");
    if (!body) return;
    body.innerHTML = "";
    if (!activeTopic) {
      const loading = document.createElement("p");
      loading.className = "study-empty";
      loading.textContent = "Loading topic…";
      body.appendChild(loading);
      return;
    }
    if (activeStage === "theory") renderConcept(body, activeTopic);
    else if (activeStage === "practice") renderPractice(body, activeTopic);
    else if (activeStage === "drills") renderDrills(body, activeTopic);
    else renderQuiz(body, activeTopic);
  }

  function renderFoot() {
    const left = el("study-foot-left");
    const cta = el("study-foot-cta");
    if (!left || !cta) return;
    left.innerHTML = "";
    cta.innerHTML = "";
    if (!activeTopic) return;
    const t = activeTopic;

    // Learn stage beat-aware footer
    if (activeStage === "theory") {
      if (!singlePageMode) {
        const beats = getLearnBeats(t);
        if (activeBeatIdx > 0) {
          const prevBeat = document.createElement("button");
          prevBeat.type = "button";
          prevBeat.className = "btn sm ghost";
          prevBeat.textContent = `← ${beats[activeBeatIdx - 1].label}`;
          prevBeat.onclick = () => setBeat(activeBeatIdx - 1);
          left.appendChild(prevBeat);
        }
        if (activeBeatIdx < beats.length - 1) {
          const nextBeat = beats[activeBeatIdx + 1];
          cta.appendChild(makeCta(`Next: ${nextBeat.label} →`, () => setBeat(activeBeatIdx + 1)));
          return;
        }
      }
      const done = Boolean(t.progress?.theory_done);
      cta.appendChild(makeCta(done ? "Continue to Lab →" : "Complete Learn & Start Lab →", () => {
        if (done) setStage("practice");
        else markStageAndAdvance("theory", "practice");
      }));
      return;
    }

    const stageIdx = STAGE_LIST.findIndex((st) => st.id === activeStage);
    const prevStage = STAGE_LIST[stageIdx - 1];
    if (prevStage) {
      const back = document.createElement("button");
      back.type = "button";
      back.className = "btn sm ghost";
      back.textContent = `← ${prevStage.label}`;
      back.onclick = () => setStage(prevStage.id);
      left.appendChild(back);
    }

    if (activeStage !== "quiz") {
      const nextStage = STAGE_LIST[stageIdx + 1];
      if (activeStage === "drills") {
        cta.appendChild(makeCta(`Continue to ${nextStage.label} →`, () => setStage(nextStage.id)));
        return;
      }
      const done = t.progress[STAGE_DONE_FLAG[activeStage]];
      if (activeStage === "practice" && !done) {
        const tasks = t.sandbox?.tasks?.length ? t.sandbox.tasks : (t.practice_steps || []);
        const verifiedSet = new Set(t.progress?.practice_verified_steps || []);
        if (tasks.length > 0 && verifiedSet.size < tasks.length) {
          const skipBtn = document.createElement("button");
          skipBtn.type = "button";
          skipBtn.className = "btn sm ghost";
          skipBtn.textContent = "Skip lab →";
          skipBtn.title = "Continue without verifying on a live cluster";
          skipBtn.onclick = async () => {
            const ok = await confirmDialog(
              "Mark Lab complete without verifying?",
              "For best CKA retention, verify all steps on a live cluster. Skip only if no cluster is running.",
            );
            if (ok) markStageAndAdvance(activeStage, nextStage.id);
          };
          const gateBtn = makeCta(`Verify steps (${verifiedSet.size}/${tasks.length})`, () => {
            const firstUnv = tasks.findIndex((_, i) => !verifiedSet.has(i));
            if (firstUnv >= 0) {
              activeLabStepByTopic.set(t.id, firstUnv);
              renderReader();
            }
            toast(`Verify step ${firstUnv + 1} to complete the lab.`, "info");
          });
          cta.append(skipBtn, gateBtn);
          return;
        }
      }
      cta.appendChild(makeCta(`Continue to ${nextStage.label} →`, () => {
        if (done) setStage(nextStage.id);
        else markStageAndAdvance(activeStage, nextStage.id);
      }));
      return;
    }

    const quizzes = t.quizzes?.length ? t.quizzes : [t.quiz];
    if (!quizzes[activeQuizIdx].passed) {
      const submit = makeCta("Submit answer", () => submitBossQuiz(activeQuizIdx));
      submit.disabled = selectedChoice === null;
      cta.appendChild(submit);
      return;
    }
    const nextUnpassed = quizzes.findIndex((item) => !item.passed);
    const navPn = prevNextForActive();
    if (nextUnpassed !== -1) {
      cta.appendChild(makeCta("Next question →", () => setQuestion(nextUnpassed)));
    } else if (navPn.nextId) {
      cta.appendChild(makeCta("Next lesson →", () => selectTopic(navPn.nextId)));
    } else {
      const done = document.createElement("span");
      done.className = "pill pass";
      done.textContent = "Lesson cleared";
      cta.appendChild(done);
    }
  }

  function renderHeaderControls(t) {
    const densityLbl = el("study-density-label");
    if (densityLbl) densityLbl.textContent = singlePageMode ? "Full page" : "Guided beats";
    const testLbl = el("study-testout-label");
    if (testLbl && t) testLbl.textContent = t.progress?.tested_out ? "Yes ✓" : "No";
    renderSprintButton();
  }

  function renderReader() {
    const scroller = el("study-reader-scroll");
    const prevTop = scroller ? scroller.scrollTop : 0;
    const t = activeTopic;
    const metaEl = el("study-topic-meta");
    const titleEl = el("study-topic-title");
    const subEl = el("study-topic-sub");
    if (metaEl) metaEl.innerHTML = "";
    if (t && metaEl) {
      const shield = overview?.domain_shields?.find((s) => s.domain === t.domain);
      const displayNum = studyGrouping === "guided" ? (t.learning_order || t.order) : t.order;
      const parts = [
        studyGrouping === "guided" && t.learning_module
          ? `Module ${t.learning_module_index}: ${t.learning_module}`
          : `${DOMAIN_LABEL[t.domain] || t.domain}${shield ? ` (${shield.weight_pct}%)` : ""}`,
        `#${String(displayNum).padStart(2, "0")}`,
        t.pareto_critical ? "80/20" : t.exam_frequency,
        `~${t.estimated_minutes}m`,
      ];
      parts.forEach((seg, idx) => {
        if (idx > 0) {
          const sep = document.createElement("span");
          sep.className = "study-meta-sep";
          sep.textContent = "·";
          metaEl.appendChild(sep);
        }
        const span = document.createElement("span");
        span.textContent = seg;
        metaEl.appendChild(span);
      });
      if (t.lab_verified) {
        const sep = document.createElement("span");
        sep.className = "study-meta-sep";
        sep.textContent = "·";
        const lab = document.createElement("span");
        lab.className = "study-meta-lab";
        lab.textContent = "Lab verified";
        metaEl.append(sep, lab);
      }
      if (titleEl) {
        titleEl.textContent = "";
        appendRichText(titleEl, t.title);
      }
      if (subEl) {
        subEl.textContent = "";
        appendRichText(subEl, t.subtitle);
      }
    }
    const navPn = prevNextForActive();
    el("study-prev").disabled = !navPn.prevId;
    el("study-next").disabled = !navPn.nextId;
    renderHeaderControls(t);
    renderTabs();
    renderStageBody();
    renderFoot();
    if (scroller) scroller.scrollTop = prevTop;
  }

  async function selectTopic(topicId) {
    runCleanup();
    activeTopicId = topicId;
    activeBeatIdx = 0;
    setViewMode("lesson");
    try {
      const topic = await api(`/api/study/topics/${encodeURIComponent(topicId)}`);
      if (activeTopicId !== topicId) return;
      activeTopic = topic;
      openDrawerGroups.add(groupKeyForTopic(topic));
      selectedGroupKey = groupKeyForTopic(topic);
      const qList = topic?.quizzes || [];
      const firstUnpassedQ = qList.findIndex((item) => !item.passed);
      activeQuizIdx = firstUnpassedQ >= 0 ? firstUnpassedQ : 0;
      const p = topic?.progress;
      if (p && !p.completed) {
        activeStage = !p.theory_done
          ? "theory"
          : !p.practice_done
            ? "practice"
            : (p.micro_drills_passed || 0) === 0
              ? "drills"
              : "quiz";
      } else {
        activeStage = "theory";
      }
      selectedChoice = null;
      lastQuizResult = null;
      renderTopicList();
      revealActiveRow();
      renderReader();
      resetReaderScroll();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function refresh() {
    try {
      overview = await api("/api/study/overview");
      renderPath();
      renderRoadmap();
      renderTopicList();
      if (viewMode === "lesson" && activeTopicId) {
        await selectTopic(activeTopicId);
      } else {
        setViewMode(viewMode);
      }
    } catch (error) {
      toast(`Failed to load the study path: ${error.message}`, "error");
    }
  }

  async function switchTrack(nextTrack) {
    try {
      const res = await api("/api/study/track", { method: "PUT", body: { track: nextTrack } });
      overview = res.overview;
      studyTrack = res.track;
      renderPath();
      renderTopicList();
      renderRoadmap();
      toast(nextTrack === "pareto" ? "80/20 High-Yield filter active" : "Showing all 40 lessons");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function openSpeedRecall() {
    openFsrsDrillModal({
      domain: activeTopic?.domain || null,
      mode: "mixed",
      limit: 8,
      title: "FSRS Active Drills",
      onFinished: () => {
        api("/api/study/overview").then((ov) => {
          overview = ov;
          renderPath();
          renderTopicList();
          renderRoadmap();
        }).catch(() => {});
      },
    });
  }

  function openRecommended() {
    const recId = nextRecommendedForGrouping();
    if (recId) selectTopic(recId);
    else refresh();
  }

  /* ============================================================
     Event Bindings
     ============================================================ */
  el("study-group-guided")?.addEventListener("click", () => {
    studyGrouping = "guided";
    localStorage.setItem("cka_study_grouping", "guided");
    selectedGroupKey = null;
    domainFilter = "all";
    openDrawerGroups.clear();
    if (activeTopic) openDrawerGroups.add(groupKeyForTopic(activeTopic));
    renderPath();
    renderTopicList();
    renderRoadmap();
    if (viewMode === "lesson") renderReader();
    toast("6-Module learning order active");
  });

  el("study-group-domain")?.addEventListener("click", () => {
    studyGrouping = "domain";
    localStorage.setItem("cka_study_grouping", "domain");
    selectedGroupKey = null;
    openDrawerGroups.clear();
    if (activeTopic) openDrawerGroups.add(groupKeyForTopic(activeTopic));
    renderPath();
    renderTopicList();
    renderRoadmap();
    if (viewMode === "lesson") renderReader();
    toast("Grouped by CNCF exam domains");
  });

  el("study-track-toggle")?.addEventListener("click", () => {
    switchTrack(studyTrack === "pareto" ? "full" : "pareto");
  });

  el("study-diag-btn")?.addEventListener("click", () => openDiagnosticModal({ onFinished: () => refresh() }));

  el("study-density-btn")?.addEventListener("click", () => {
    singlePageMode = !singlePageMode;
    localStorage.setItem("cka_study_view_mode", singlePageMode ? "full" : "beats");
    el("study-more-menu")?.hidePopover?.();
    renderHeaderControls(activeTopic);
    if (activeStage === "theory") {
      renderStageBody();
      renderFoot();
      resetReaderScroll();
    }
    toast(singlePageMode ? "Full-page reading mode" : "Guided beats mode");
  });

  el("study-testout-btn")?.addEventListener("click", async () => {
    el("study-more-menu")?.hidePopover?.();
    if (!activeTopic) return;
    const nextVal = !activeTopic.progress?.tested_out;
    try {
      const res = await api(`/api/study/topics/${encodeURIComponent(activeTopic.id)}/test-out`, {
        method: "POST",
        body: { tested_out: nextVal },
      });
      overview = res.overview;
      activeTopic.progress = res.progress;
      renderPath();
      renderTopicList();
      renderRoadmap();
      renderHeaderControls(activeTopic);
      toast(nextVal ? "Marked as tested out" : "Test-out cleared", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  el("study-sprint-btn")?.addEventListener("click", () => {
    el("study-more-menu")?.hidePopover?.();
    toggleSprint();
  });
  el("study-sprint-pill")?.addEventListener("click", toggleSprint);

  el("study-terminal-btn")?.addEventListener("click", () => {
    toggleTerminalDock?.();
    if (activeStage === "practice") renderStageBody();
  });

  el("study-cheatsheet-btn")?.addEventListener("click", toggleCheatsheetDrawer);
  el("study-cheatsheet-close")?.addEventListener("click", closeCheatsheetDrawer);
  el("study-cheatsheet-backdrop")?.addEventListener("click", closeCheatsheetDrawer);

  el("study-back-roadmap")?.addEventListener("click", () => setViewMode("roadmap"));
  el("study-drawer-roadmap-btn")?.addEventListener("click", () => setViewMode("roadmap"));
  el("study-chapters-btn")?.addEventListener("click", openChaptersDrawer);
  el("study-chapters-close")?.addEventListener("click", closeChaptersDrawer);
  el("study-chapters-backdrop")?.addEventListener("click", closeChaptersDrawer);

  el("study-status-select")?.addEventListener("change", (ev) => {
    statusFilter = ev.target.value || "all";
    renderRoadmap();
  });

  el("study-search")?.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => renderRoadmap(), 120);
  });

  el("study-drawer-search")?.addEventListener("input", () => {
    clearTimeout(drawerSearchTimer);
    drawerSearchTimer = setTimeout(() => renderTopicList(), 120);
  });

  el("study-prev").onclick = () => {
    const { prevId } = prevNextForActive();
    if (prevId) selectTopic(prevId);
  };
  el("study-next").onclick = () => {
    const { nextId } = prevNextForActive();
    if (nextId) selectTopic(nextId);
  };

  const drillBtn = el("study-drill-btn");
  if (drillBtn) {
    drillBtn.prepend(iconEl("zap", 13));
    drillBtn.onclick = openSpeedRecall;
  }

  renderSprintButton();

  document.addEventListener("keydown", (ev) => {
    if (!el("view-study")?.classList.contains("active")) return;
    if (viewMode !== "lesson" || document.querySelector("dialog[open]")) return;
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    if (ev.target?.closest?.("input, textarea, select, [contenteditable]")) return;

    const k = ev.key.toLowerCase();
    const { prevId, nextId } = prevNextForActive();
    if (ev.key === "[" && prevId) {
      ev.preventDefault();
      selectTopic(prevId);
    } else if (ev.key === "]" && nextId) {
      ev.preventDefault();
      selectTopic(nextId);
    } else if (k === "c" && activeTopic) {
      ev.preventDefault();
      toggleCheatsheetDrawer();
    } else if (["1", "2", "3", "4"].includes(ev.key) && activeTopic) {
      const idx = Number(ev.key) - 1;
      if (STAGE_LIST[idx]) {
        ev.preventDefault();
        setStage(STAGE_LIST[idx].id);
      }
    } else if (activeStage === "quiz" && activeTopic && ["a", "b", "c", "d"].includes(k)) {
      const quizzes = activeTopic.quizzes?.length ? activeTopic.quizzes : [activeTopic.quiz];
      const q = quizzes[activeQuizIdx];
      const choiceIdx = k.charCodeAt(0) - 97;
      if (q && !q.passed && choiceIdx < q.choices.length) {
        ev.preventDefault();
        selectedChoice = choiceIdx;
        lastQuizResult = null;
        renderReader();
      }
    } else if (activeStage === "quiz" && ev.key === "Enter" && activeTopic) {
      const quizzes = activeTopic.quizzes?.length ? activeTopic.quizzes : [activeTopic.quiz];
      const q = quizzes[activeQuizIdx];
      if (q && !q.passed && selectedChoice !== null) {
        ev.preventDefault();
        submitBossQuiz(activeQuizIdx);
      } else if (q?.passed) {
        const nextUnp = quizzes.findIndex((it) => !it.passed);
        if (nextUnp !== -1) {
          ev.preventDefault();
          setQuestion(nextUnp);
        }
      }
    }
  });

  function closeAllDrawers() {
    closeChaptersDrawer();
    closeCheatsheetDrawer();
  }

  return {
    refresh,
    selectTopic,
    openRecommended,
    openSpeedRecall,
    showRoadmap,
    openDomain,
    closeChaptersDrawer: closeAllDrawers,
    isChaptersOpen,
  };
}
