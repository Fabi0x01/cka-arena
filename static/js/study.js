// study.js — KubeCraft v4 Curriculum Syllabus Map & Interactive KubeBook Lesson Studio
import { api } from "./api.js?v=12.0";
import { el, toast, confirmDialog, copyText, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";
import { renderDrillCard, openFsrsDrillModal, openDiagnosticModal } from "./drills.js?v=12.0";
import { renderVisualDiagram } from "./diagrams.js?v=12.0";
import {
  inferK8sKind,
  makeK8sKindBadge,
  renderAnnotatedYamlSplit,
  renderHighlightedCmd,
  renderCodeBlock,
  detectCodeLang,
} from "./syntax.js?v=12.0";
import {
  appendCodeTokens,
  appendRichText,
  appendBulletText,
  buildTable,
  isTemplateOrNodeCommand,
  isDestructiveCommand,
  makeSection,
} from "./rich-text.js?v=12.0";

const DOMAIN_LABEL = {
  "Troubleshooting": "Troubleshooting",
  "Cluster Architecture, Installation & Configuration": "Cluster Architecture",
  "Services & Networking": "Services & Networking",
  "Workloads & Scheduling": "Workloads & Scheduling",
  "Storage": "Storage",
};

const DOMAIN_SHORT = {
  "Troubleshooting": "Troubleshooting",
  "Cluster Architecture, Installation & Configuration": "Architecture",
  "Services & Networking": "Networking",
  "Workloads & Scheduling": "Workloads",
  "Storage": "Storage",
};

const STAGE_LIST = [
  { id: "theory", label: "Understand" },
  { id: "practice", label: "Lab" },
  { id: "drills", label: "Drills" },
  { id: "cheatsheet", label: "Field Sheet" },
  { id: "quiz", label: "Quiz" },
];

const STAGE_DONE_FLAG = {
  theory: "theory_done",
  practice: "practice_done",
  drills: "drills_done",
  cheatsheet: "cheatsheet_done",
  quiz: "quiz_passed",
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
  onBreadcrumbChange,
  onOverviewUpdated,
  onRouteChange,
}) {
  let overview = null;
  let activeTopicId = null;
  let activeTopic = null;
  let activeStage = "theory";
  let viewMode = "roadmap"; // "roadmap" | "lesson"
  let domainFilter = "all";
  let activeQuizIdx = 0;
  let statusFilter = "all";
  let studyTrack = "full";
  let studyGrouping = localStorage.getItem("cka_study_grouping") === "domain" ? "domain" : "guided";
  let expressMode = localStorage.getItem("cka_study_density") === "express";
  let practiceFadeMode = "progressive"; // progressive | hidden | shown
  const revealedPracticeSteps = new Set();
  const checkedRules = new Set();
  const collapsedHooks = new Set();
  const activeBlockIdxByTopic = new Map();
  let cheatFilterQuery = "";
  let docLookupTimer = null;
  let docLookupSecLeft = 0;
  let docLookupTopicId = null;
  const docLookupDone = new Set();
  let activeFlowIdx = 0;
  const hookAnswered = new Map();
  const topicDrillsCache = new Map();
  const stepVerifyResults = new Map();
  const sandboxStates = new Map();
  let searchTimer = null;
  let sprintTimer = null;
  let sprintSecLeft = 0;
  let selectedChoice = null;
  let lastQuizResult = null;
  let stagePending = false;
  let quizPending = false;
  const openDomains = new Set();
  const expandedRoadmapGroups = new Set();
  let expandAllRoadmap = false;
  let outlineScrollHandler = null;

  const drillDialog = el("study-drill-modal");
  if (drillDialog) {
    wireDialogBackdropDismiss(drillDialog, () => closeDialog(drillDialog));
    el("study-drill-close")?.addEventListener("click", () => closeDialog(drillDialog));
  }

  function emitBreadcrumb() {
    if (!onBreadcrumbChange) return;
    if (viewMode === "lesson" && activeTopic) {
      const modSlug = activeTopic.learning_module_index
        ? `module-${String(activeTopic.learning_module_index).padStart(2, "0")}`
        : "topic";
      onBreadcrumbChange([
        { label: "curriculum", onClick: () => setViewMode("roadmap") },
        { label: modSlug, onClick: () => setViewMode("roadmap") },
        { label: activeTopic.id },
      ]);
    } else {
      onBreadcrumbChange([{ label: "curriculum" }]);
    }
  }

  function notifyOverview() {
    if (overview) onOverviewUpdated?.(overview);
  }

  function copyOnBlankClick(text, node) {
    return () => {
      if (window.getSelection()?.toString()) return;
      copyText(text, node);
    };
  }

  function makeCmdRow(cmdText, { allowRun = false } = {}) {
    const row = document.createElement("div");
    row.className = "study-cmd";
    row.title = "Click to copy";

    const prompt = document.createElement("span");
    prompt.className = "study-cmd-prompt";
    prompt.setAttribute("aria-hidden", "true");
    prompt.textContent = "$";

    const code = renderHighlightedCmd(cmdText);
    code.classList.add("study-cmd-code");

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
      runBtn.title = "Run command in docked Study terminal";
      runBtn.append(iconEl("play", 12), document.createTextNode("Run"));
      runBtn.onclick = async () => {
        if (isDestructiveCommand(cmdText)) {
          const ok = await confirmDialog("Execute destructive command in terminal?", cmdText);
          if (!ok) return;
        }
        runInTerminal(cmdText);
      };
      acts.appendChild(runBtn);
    }

    row.append(prompt, code, acts);
    row.onclick = (event) => {
      if (event.target.closest("button")) return;
      copyOnBlankClick(cmdText, row)();
    };
    return row;
  }

  function makePre(text, { lang = "auto" } = {}) {
    const detected = detectCodeLang(text, lang);
    const wrap = document.createElement("div");
    wrap.className = `study-pre-wrap lang-${detected}`;

    const block = renderCodeBlock(text, detected);
    block.classList.add("study-pre");
    block.title = "Click to copy snippet";
    block.onclick = copyOnBlankClick(text, wrap);

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn sm ghost study-pre-copy";
    copyBtn.setAttribute("aria-label", "Copy snippet");
    copyBtn.title = "Copy snippet";
    copyBtn.append(iconEl("copy", 12), document.createTextNode("Copy"));
    copyBtn.onclick = () => copyText(text, wrap);

    wrap.append(copyBtn, block);
    return wrap;
  }

  function makeFold(title, hint, content, { defaultOpen = false } = {}) {
    const fold = document.createElement("details");
    fold.className = "study-fold";
    if (defaultOpen) fold.open = true;
    const summary = document.createElement("summary");
    summary.appendChild(document.createTextNode(title));
    if (hint) {
      const hintEl = document.createElement("span");
      hintEl.className = "study-fold-hint";
      hintEl.textContent = hint;
      summary.appendChild(hintEl);
    }
    const body = document.createElement("div");
    body.className = "study-fold-body";
    body.appendChild(content);
    fold.append(summary, body);
    return fold;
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

  function renderSprintButton() {
    const btn = el("study-sprint-btn");
    if (!btn) return;
    btn.innerHTML = "";
    btn.classList.toggle("warn-active", Boolean(sprintTimer));
    if (sprintTimer) {
      const m = String(Math.floor(sprintSecLeft / 60)).padStart(2, "0");
      const s = String(sprintSecLeft % 60).padStart(2, "0");
      btn.textContent = `${m}:${s}`;
      btn.title = "Focus sprint running — click to stop";
    } else {
      btn.append(iconEl("clock", 13), document.createTextNode("Sprint"));
      btn.title = "Start a 15-minute focus sprint";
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

  function setViewMode(mode) {
    viewMode = mode === "lesson" ? "lesson" : "roadmap";
    const roadEl = el("study-roadmap-view");
    const lesEl = el("study-lesson-view");
    if (roadEl) roadEl.hidden = viewMode !== "roadmap";
    if (lesEl) lesEl.hidden = viewMode !== "lesson";
    closeChaptersDrawer();
    if (viewMode === "roadmap") {
      toggleTerminalDock?.(false);
      renderRoadmap();
      if (roadEl) roadEl.scrollTop = 0;
      onRouteChange?.(null);
    }
    emitBreadcrumb();
  }

  function isChaptersOpen() {
    const dr = el("study-chapters-drawer");
    return Boolean(dr && !dr.hidden);
  }

  function openChaptersDrawer() {
    const dr = el("study-chapters-drawer");
    const bd = el("study-chapters-backdrop");
    if (dr) dr.hidden = false;
    if (bd) bd.hidden = false;
    renderTopicList();
    revealActiveRow();
  }

  function closeChaptersDrawer() {
    const dr = el("study-chapters-drawer");
    const bd = el("study-chapters-backdrop");
    if (dr) dr.hidden = true;
    if (bd) bd.hidden = true;
  }

  function showRoadmap() {
    setViewMode("roadmap");
  }

  function openDomain(domain) {
    domainFilter = domain || "all";
    expandedRoadmapGroups.clear();
    const sel = el("roadmap-domain-select");
    if (sel) sel.value = domainFilter;
    setViewMode("roadmap");
    if (!overview) refresh();
    else renderRoadmap();
  }

  function topicStageFlags(topic) {
    const p = topic?.progress || {};
    return [
      Boolean(p.theory_done),
      Boolean(p.practice_done),
      (p.micro_drills_passed || 0) >= 3,
      Boolean(p.cheatsheet_done),
      Boolean(p.quiz_passed),
    ];
  }

  function renderDomainWeightStrip() {
    const strip = el("syl-domain-strip");
    if (!strip || !overview?.domain_shields?.length) return;
    strip.innerHTML = "";

    const head = document.createElement("div");
    head.className = "syl-ds-head";
    const hTitle = document.createElement("span");
    hTitle.className = "syl-ds-title";
    hTitle.textContent = "CNCF exam weighting";
    const hHint = document.createElement("span");
    hHint.className = "syl-ds-hint";
    hHint.textContent = domainFilter === "all" ? "Click a domain to filter" : "Click active domain to reset";
    head.append(hTitle, hHint);

    const bar = document.createElement("div");
    bar.className = "syl-ds-bar";
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", "Filter syllabus by CNCF domain weight");

    for (const sh of overview.domain_shields) {
      const seg = document.createElement("button");
      seg.type = "button";
      const isActive = domainFilter === sh.domain;
      seg.className = `syl-ds-seg${isActive ? " active" : ""}${domainFilter !== "all" && !isActive ? " muted" : ""}`;
      seg.style.flex = `${sh.weight_pct} 1 0`;
      const ratio = sh.total ? sh.completed / sh.total : 0;
      seg.title = `${DOMAIN_LABEL[sh.domain] || sh.domain}: ${sh.weight_pct}% exam weight (${sh.completed}/${sh.total} topics cleared)`;

      const fill = document.createElement("span");
      fill.className = `syl-ds-fill${ratio >= 1 ? " done" : ""}`;
      fill.style.setProperty("--p", String(Math.max(0, Math.min(1, ratio))));

      const lbl = document.createElement("span");
      lbl.className = "syl-ds-lbl";
      lbl.textContent = DOMAIN_SHORT[sh.domain] || sh.domain;

      const pct = document.createElement("span");
      pct.className = "syl-ds-pct";
      pct.textContent = `${sh.weight_pct}%`;

      seg.append(fill, lbl, pct);
      seg.onclick = () => {
        domainFilter = domainFilter === sh.domain ? "all" : sh.domain;
        const sel = el("roadmap-domain-select");
        if (sel) sel.value = domainFilter;
        expandedRoadmapGroups.clear();
        renderRoadmap();
      };
      bar.appendChild(seg);
    }

    strip.append(head, bar);
  }

  function renderRoadmap() {
    const spotlight = el("roadmap-spotlight");
    const domainSel = el("roadmap-domain-select");
    const expandBtn = el("study-expand-all");
    const modEl = el("study-roadmap-modules");
    if (!modEl || !overview) return;

    const recId = nextRecommendedForGrouping();
    const recTopic = overview.topics.find((t) => t.id === recId) || overview.topics[0] || null;

    if (spotlight) {
      spotlight.innerHTML = "";
      const copy = document.createElement("div");
      copy.className = "syl-rec-copy";

      const metaLine = document.createElement("div");
      metaLine.className = "syl-rec-meta";
      const rankChip = document.createElement("span");
      rankChip.className = "badge accent";
      rankChip.textContent = `${overview.rank.level} ${overview.rank.title}`;
      const xpWrap = document.createElement("span");
      xpWrap.className = "syl-xp-inline";
      const xpTrack = document.createElement("span");
      xpTrack.className = "syl-xp-track";
      const xpFill = document.createElement("span");
      xpFill.className = "syl-xp-fill";
      xpFill.style.setProperty("--p", String(overview.rank.progress_ratio || 0));
      xpTrack.appendChild(xpFill);
      const xpTxt = document.createElement("span");
      xpTxt.className = "mono";
      xpTxt.textContent = `${overview.total_xp} / ${overview.max_xp} XP`;
      xpWrap.append(xpTrack, xpTxt);
      const ctxTxt = document.createElement("span");
      ctxTxt.className = "syl-rec-ctx";
      ctxTxt.textContent = recTopic ? "Recommended next" : "Curriculum complete";
      metaLine.append(rankChip, xpWrap, ctxTxt);

      const titleLine = document.createElement("div");
      titleLine.className = "syl-rec-title-row";
      const titleElSpot = document.createElement("span");
      titleElSpot.className = "syl-rec-title";
      titleElSpot.textContent = recTopic ? recTopic.title.replace(/`/g, "") : "All 40 topics cleared";
      titleLine.appendChild(titleElSpot);
      if (recTopic) {
        titleLine.appendChild(makeK8sKindBadge(recTopic, { compact: true }));
        const flags = topicStageFlags(recTopic);
        const dots = document.createElement("span");
        dots.className = "syl-dot-strip";
        dots.title = `${flags.filter(Boolean).length}/5 stages completed`;
        flags.forEach((f) => {
          const d = document.createElement("span");
          d.className = `syl-dot${f ? " done" : ""}`;
          dots.appendChild(d);
        });
        titleLine.appendChild(dots);
      }

      copy.append(metaLine, titleLine);

      const right = document.createElement("div");
      right.className = "syl-rec-right";
      const drillBtn = document.createElement("button");
      drillBtn.type = "button";
      drillBtn.className = "btn sm";
      drillBtn.id = "study-drill-btn";
      drillBtn.append(iconEl("zap", 13), document.createTextNode("FSRS drills"));
      if (overview.drills_due_total > 0) {
        const duePill = document.createElement("span");
        duePill.className = "syl-due-pill";
        duePill.textContent = `${overview.drills_due_total} due`;
        drillBtn.appendChild(duePill);
      }
      drillBtn.onclick = openSpeedRecall;

      const diagBtn = document.createElement("button");
      diagBtn.type = "button";
      diagBtn.className = "btn sm";
      diagBtn.id = "study-diag-btn";
      diagBtn.textContent = "Diagnostic";
      diagBtn.onclick = () => openDiagnosticModal({ onFinished: () => refresh() });

      right.append(drillBtn, diagBtn);

      if (recTopic) {
        const cta = document.createElement("button");
        cta.type = "button";
        cta.className = "btn sm primary";
        cta.id = "spotlight-cta";
        cta.textContent = "Continue lesson";
        cta.onclick = () => selectTopic(recTopic.id);
        right.appendChild(cta);
      }

      spotlight.append(copy, right);
    }

    renderDomainWeightStrip();

    if (domainSel) {
      if (domainSel.options.length <= 1 && overview.domain_shields?.length) {
        for (const sh of overview.domain_shields) {
          const opt = document.createElement("option");
          opt.value = sh.domain;
          opt.textContent = `${DOMAIN_SHORT[sh.domain] || sh.domain} (${sh.weight_pct}%)`;
          domainSel.appendChild(opt);
        }
      }
      domainSel.value = domainFilter;
    }

    const query = (el("study-search")?.value || "").trim().toLowerCase();
    const isFiltering = Boolean(query) || domainFilter !== "all" || statusFilter !== "all" || studyTrack === "pareto";

    const filtered = orderedOverviewTopics().filter((t) => {
      if (domainFilter !== "all" && t.domain !== domainFilter) return false;
      if (studyTrack === "pareto" && !t.pareto_critical) return false;
      if (statusFilter === "cleared" && !t.progress.completed && !t.progress.tested_out) return false;
      if (statusFilter === "remaining" && (t.progress.completed || t.progress.tested_out)) return false;
      if (query && !t.search_blob.includes(query)) return false;
      return true;
    });

    if (expandBtn) {
      expandBtn.textContent = expandAllRoadmap ? "Collapse all" : "Expand all";
    }

    modEl.innerHTML = "";
    if (!filtered.length) {
      const emp = document.createElement("div");
      emp.className = "progress-list";
      const row = document.createElement("div");
      row.className = "row";
      row.textContent = "No topics match the active filters.";
      emp.appendChild(row);
      modEl.appendChild(emp);
      return;
    }

    const byGroup = new Map();
    for (const t of filtered) {
      const gKey = studyGrouping === "guided"
        ? `mod:${t.learning_module_index}:${t.learning_module}`
        : `dom:${t.domain}`;
      if (!byGroup.has(gKey)) byGroup.set(gKey, { key: gKey, topic: t, items: [] });
      byGroup.get(gKey).items.push(t);
    }

    if (!expandedRoadmapGroups.size && !isFiltering && recTopic) {
      const recKey = studyGrouping === "guided"
        ? `mod:${recTopic.learning_module_index}:${recTopic.learning_module}`
        : `dom:${recTopic.domain}`;
      if (byGroup.has(recKey)) expandedRoadmapGroups.add(recKey);
      else {
        const firstKey = byGroup.keys().next().value;
        if (firstKey) expandedRoadmapGroups.add(firstKey);
      }
    }

    for (const grp of byGroup.values()) {
      const gKey = grp.key;
      const firstT = grp.topic;
      const items = grp.items;
      const shield = overview.domain_shields.find((s) => s.domain === firstT.domain);
      const allInGroup = studyGrouping === "guided"
        ? overview.topics.filter((x) => x.learning_module === firstT.learning_module)
        : overview.topics.filter((x) => x.domain === firstT.domain);
      const doneInGroup = allInGroup.filter((x) => x.progress.completed || x.progress.tested_out).length;
      const totalInGroup = allInGroup.length || items.length;
      const isComplete = totalInGroup > 0 && doneInGroup === totalInGroup;
      const ratio = totalInGroup ? doneInGroup / totalInGroup : 0;

      const panel = document.createElement("details");
      panel.className = "syl-module-panel";
      panel.open = expandAllRoadmap || isFiltering || expandedRoadmapGroups.has(gKey);
      let ready = false;
      panel.addEventListener("toggle", () => {
        if (!ready || isFiltering || expandAllRoadmap) return;
        if (panel.open) expandedRoadmapGroups.add(gKey);
        else expandedRoadmapGroups.delete(gKey);
      });

      const summary = document.createElement("summary");
      summary.className = "syl-module-summary";

      const leftHead = document.createElement("div");
      leftHead.className = "syl-mod-left";
      const chev = document.createElement("span");
      chev.className = "syl-chevron";
      chev.setAttribute("aria-hidden", "true");
      const titleEl = document.createElement("span");
      titleEl.className = "syl-mod-title";
      titleEl.textContent = studyGrouping === "guided"
        ? `Module ${firstT.learning_module_index}: ${firstT.learning_module}`
        : (DOMAIN_LABEL[firstT.domain] || firstT.domain);
      leftHead.append(chev, titleEl);
      if (studyGrouping === "domain" && shield) {
        const wb = document.createElement("span");
        wb.className = "syl-mod-weight";
        wb.textContent = `${shield.weight_pct}%`;
        leftHead.appendChild(wb);
      }

      const rightHead = document.createElement("div");
      rightHead.className = "syl-mod-right";
      const progCount = document.createElement("span");
      progCount.className = `syl-mod-count${isComplete ? " done" : ""}`;
      progCount.textContent = `${doneInGroup}/${totalInGroup}`;
      const modBar = document.createElement("div");
      modBar.className = "syl-mod-bar";
      const modBarFill = document.createElement("div");
      modBarFill.className = `syl-mod-bar-fill${isComplete ? " done" : ""}`;
      modBarFill.style.setProperty("--p", String(ratio));
      modBar.appendChild(modBarFill);
      rightHead.append(progCount, modBar);

      if (studyGrouping === "guided" && overview.module_capstones?.length) {
        const cap = overview.module_capstones.find((c) => c.index === firstT.learning_module_index);
        if (cap) {
          const capBtn = document.createElement("button");
          capBtn.type = "button";
          capBtn.className = `btn sm ${cap.capstone_ready ? "primary" : ""}`;
          capBtn.textContent = cap.capstone_ready ? "Capstone" : `Capstone ${cap.labs_verified}/${cap.topics_total}`;
          capBtn.title = cap.capstone_ready
            ? "Launch module capstone exam"
            : `Verify ${cap.topics_total} module labs to unlock capstone exam`;
          capBtn.onclick = (e) => {
            e.preventDefault();
            e.stopPropagation();
            launchModuleCapstone(cap);
          };
          rightHead.appendChild(capBtn);
        }
      }

      summary.append(leftHead, rightHead);

      const list = document.createElement("div");
      list.className = "syl-module-list";

      for (const topic of items) {
        const p = topic.progress || {};
        const cleared = Boolean(p.completed || p.tested_out);
        const flags = topicStageFlags(topic);
        const doneStages = flags.filter(Boolean).length;

        const row = document.createElement("button");
        row.type = "button";
        row.className = "syl-row" + (cleared ? " cleared" : "");
        row.onclick = () => selectTopic(topic.id);

        const num = document.createElement("span");
        num.className = "syl-num";
        num.textContent = String(studyGrouping === "guided" ? (topic.learning_order || topic.order) : topic.order).padStart(2, "0");

        const kindBadge = makeK8sKindBadge(topic, { compact: true });

        const textCol = document.createElement("div");
        textCol.className = "syl-row-copy";
        const titleLine = document.createElement("div");
        titleLine.className = "syl-row-title-line";
        const cTitle = document.createElement("span");
        cTitle.className = "syl-topic-title";
        cTitle.textContent = topic.title.replace(/`/g, "");
        titleLine.appendChild(cTitle);
        if (!cleared && topic.id === recId) {
          const nextTag = document.createElement("span");
          nextTag.className = "syl-next-tag";
          nextTag.textContent = "Next";
          titleLine.appendChild(nextTag);
        }
        if (topic.pareto_critical && studyTrack !== "pareto") {
          const hy = document.createElement("span");
          hy.className = "syl-yield-tag";
          hy.textContent = "80/20";
          titleLine.appendChild(hy);
        }
        const sub = document.createElement("span");
        sub.className = "syl-topic-sub";
        sub.textContent = topic.subtitle.replace(/`/g, "");
        textCol.append(titleLine, sub);

        const meta = document.createElement("div");
        meta.className = "syl-row-meta";
        if (!cleared && topic.drills_due > 0) {
          const ds = document.createElement("span");
          ds.className = "syl-due-pill";
          ds.textContent = `${topic.drills_due} due`;
          meta.appendChild(ds);
        }

        const statusCell = document.createElement("span");
        statusCell.className = "syl-status-cell";
        if (cleared) {
          const done = document.createElement("span");
          done.className = "syl-done-text";
          done.append(iconEl("checkCircle", 13), document.createTextNode(p.tested_out ? "Tested out" : "Done"));
          statusCell.appendChild(done);
        } else {
          const strip = document.createElement("div");
          strip.className = "syl-stage-bar";
          strip.title = `Stages: ${doneStages}/5 (Understand, Lab, Drills, Field Sheet, Quiz)`;
          flags.forEach((f) => {
            const seg = document.createElement("span");
            seg.className = "syl-stage-seg" + (f ? " done" : "");
            strip.appendChild(seg);
          });
          statusCell.appendChild(strip);
        }

        meta.appendChild(statusCell);
        row.append(num, kindBadge, textCol, meta);
        list.appendChild(row);
      }

      panel.append(summary, list);
      modEl.appendChild(panel);
      ready = true;
    }
  }

  function renderPath() {
    if (!overview) return;
    studyTrack = overview.study_track || studyTrack || "full";
    el("study-track-pareto")?.classList.toggle("on", studyTrack === "pareto");
    el("study-track-full")?.classList.toggle("on", studyTrack === "full");
    el("study-group-guided")?.classList.toggle("on", studyGrouping === "guided");
    el("study-group-domain")?.classList.toggle("on", studyGrouping === "domain");

    const count = el("study-path-count");
    if (count) count.textContent = `${overview.completed_topics}/${overview.total_topics}`;
    const ratio = overview.total_topics ? overview.completed_topics / overview.total_topics : 0;
    el("study-path-fill")?.style.setProperty("--p", String(ratio));
    el("study-path-bar")?.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));

    const status = el("study-foot-status");
    if (status) {
      status.innerHTML = "";
      status.classList.add("study-foot-status");
      const rankSpan = document.createElement("span");
      rankSpan.textContent = `${overview.rank.level} ${overview.rank.title}`;
      const sep = document.createElement("span");
      sep.className = "study-foot-sep";
      sep.setAttribute("aria-hidden", "true");
      const cueSpan = document.createElement("span");
      cueSpan.textContent = overview.drills_due_total > 0
        ? `${overview.drills_due_total} drills due`
        : `Today ${overview.today_completed}/${overview.daily_goal}`;
      status.append(rankSpan, sep, cueSpan);
    }
    notifyOverview();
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

  function renderTopicList() {
    const container = el("study-topic-list");
    if (!container || !overview) return;
    const query = (el("study-search")?.value || "").trim().toLowerCase();
    const isFiltering = Boolean(query) || statusFilter !== "all" || studyTrack === "pareto";

    container.innerHTML = "";
    const filtered = orderedOverviewTopics().filter((t) => {
      if (studyTrack === "pareto" && !t.pareto_critical && t.id !== activeTopicId) return false;
      if (statusFilter === "cleared" && !t.progress.completed && !t.progress.tested_out) return false;
      if (statusFilter === "remaining" && (t.progress.completed || t.progress.tested_out)) return false;
      if (query && !t.search_blob.includes(query)) return false;
      return true;
    });

    if (!filtered.length) {
      const empty = document.createElement("p");
      empty.className = "study-empty";
      empty.textContent = "No topics match this filter.";
      container.appendChild(empty);
      return;
    }

    const byGroup = new Map();
    for (const t of filtered) {
      const gKey = studyGrouping === "guided" ? `mod:${t.learning_module_index}:${t.learning_module}` : `dom:${t.domain}`;
      if (!byGroup.has(gKey)) byGroup.set(gKey, { key: gKey, topic: t, items: [] });
      byGroup.get(gKey).items.push(t);
    }

    if (!openDomains.size && activeTopic) {
      const defKey = studyGrouping === "guided"
        ? `mod:${activeTopic.learning_module_index}:${activeTopic.learning_module}`
        : `dom:${activeTopic.domain}`;
      openDomains.add(defKey);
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
      group.open = isFiltering || openDomains.has(gKey);
      group.addEventListener("toggle", () => {
        if (isFiltering) return;
        if (group.open) openDomains.add(gKey);
        else openDomains.delete(gKey);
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
      dCount.textContent = studyGrouping === "guided"
        ? `${doneInGroup}/${totalInGroup}`
        : (shield ? `${shield.completed}/${shield.total}` : String(items.length));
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
          check.setAttribute("aria-label", "Cleared");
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
        } else if (p.stages_done > 0) {
          const frac = document.createElement("span");
          frac.className = "study-topic-badge";
          frac.textContent = `${p.stages_done}/4`;
          row.appendChild(frac);
        }

        row.onclick = () => selectTopic(topic.id);
        listWrap.appendChild(row);
      }

      if (studyGrouping === "guided" && overview.module_capstones?.length) {
        const cap = overview.module_capstones.find((c) => c.index === firstT.learning_module_index);
        if (cap) {
          const capBtn = document.createElement("button");
          capBtn.type = "button";
          capBtn.className = "study-topic-row" + (cap.capstone_ready ? " cleared" : "");
          const capNum = document.createElement("span");
          capNum.className = "study-topic-num";
          capNum.appendChild(iconEl("award", 12));
          const capTitle = document.createElement("span");
          capTitle.className = "study-topic-title";
          capTitle.textContent = `Module ${cap.index} Capstone`;
          const capBadge = document.createElement("span");
          capBadge.className = "study-topic-badge" + (cap.capstone_ready ? " next" : "");
          capBadge.textContent = `${cap.labs_verified}/${cap.topics_total}`;
          capBtn.append(capNum, capTitle, capBadge);
          capBtn.onclick = () => launchModuleCapstone(cap);
          listWrap.appendChild(capBtn);
        }
      }

      group.appendChild(listWrap);
      container.appendChild(group);
    }
  }

  function revealActiveRow() {
    el("study-topic-list")?.querySelector(".study-topic-row.active")?.scrollIntoView({ block: "nearest" });
  }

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

  function resetReaderScroll() {
    const scroller = el("study-reader-scroll");
    if (scroller) scroller.scrollTop = 0;
  }

  function setStage(stageId) {
    activeStage = stageId;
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
    return parts.join(", ");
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
      const rankUp = prevRank && overview.rank.level !== prevRank;
      const qList = activeTopic.quizzes || [activeTopic.quiz];
      if (res.correct && qList[qIdx]) {
        qList[qIdx].passed = true;
        qList[qIdx].correct_index = res.correct_index;
        qList[qIdx].explanation = res.explanation;
        const doneText = res.xp_delta > 0
          ? "Quiz complete"
          : `Question ${qIdx + 1} passed (${res.quiz_passed_count}/${res.quiz_total})`;
        toast(progressToast(res, doneText, rankUp), "success", res.newly_completed || rankUp ? 5000 : 2600);
      } else {
        toast("Not quite — review the feedback and try again", "error", 2800);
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

  // ==================== STICKY MINI-OUTLINE (Stage 1) ====================
  function renderOutline(items) {
    const outline = el("study-lesson-outline");
    const scroller = el("study-reader-scroll");
    if (scroller && outlineScrollHandler) {
      scroller.removeEventListener("scroll", outlineScrollHandler);
      outlineScrollHandler = null;
    }
    if (!outline) return;
    outline.innerHTML = "";
    if (!items.length || activeStage !== "theory") {
      outline.hidden = true;
      return;
    }
    outline.hidden = false;

    const head = document.createElement("div");
    head.className = "outline-head";
    head.textContent = "On this page";
    outline.appendChild(head);

    const list = document.createElement("nav");
    list.className = "outline-list";
    list.setAttribute("aria-label", "Lesson sections");

    const linkEls = [];
    items.forEach((item, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `outline-link${idx === 0 ? " active" : ""}`;
      btn.dataset.target = item.id;
      btn.textContent = item.label;
      btn.onclick = () => {
        const target = el(item.id);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      };
      linkEls.push(btn);
      list.appendChild(btn);
    });
    outline.appendChild(list);

    if (scroller) {
      outlineScrollHandler = () => {
        const scrollTop = scroller.scrollTop + 96;
        let activeIdx = 0;
        items.forEach((it, idx) => {
          const node = el(it.id);
          if (node && node.offsetTop <= scrollTop) activeIdx = idx;
        });
        linkEls.forEach((b, idx) => b.classList.toggle("active", idx === activeIdx));
      };
      scroller.addEventListener("scroll", outlineScrollHandler, { passive: true });
    }
  }

  // ==================== STAGE 1: UNDERSTAND (Interactive KubeBook) ====================
  function renderIncidentWarmup(t) {
    const hook = t.problem_hook;
    if (!hook) return null;
    const savedChoice = hookAnswered.get(t.id);
    const isCollapsed = collapsedHooks.has(t.id);

    const card = document.createElement("section");
    card.className = `incident-card${savedChoice !== undefined ? (savedChoice === hook.correct_index ? " solved" : " attempted") : ""}`;
    card.id = "sec-incident";

    const head = document.createElement("div");
    head.className = "incident-head";
    const headLeft = document.createElement("div");
    headLeft.className = "incident-title";
    headLeft.append(iconEl("alertTriangle", 15), document.createTextNode("30s cluster incident warm-up"));

    const headRight = document.createElement("div");
    headRight.className = "incident-actions";
    const kindInfo = inferK8sKind(t);
    const ctxTag = document.createElement("code");
    ctxTag.className = "incident-ctx";
    ctxTag.textContent = `kubectl describe ${kindInfo.kind.toLowerCase()}`;
    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "btn sm ghost";
    toggleBtn.textContent = isCollapsed ? "Expand" : "Hide";
    toggleBtn.onclick = () => {
      if (collapsedHooks.has(t.id)) collapsedHooks.delete(t.id);
      else collapsedHooks.add(t.id);
      renderReader();
    };
    headRight.append(ctxTag, toggleBtn);
    head.append(headLeft, headRight);
    card.appendChild(head);

    if (isCollapsed) return card;

    const sym = document.createElement("div");
    sym.className = "incident-symptom";
    appendRichText(sym, hook.symptom);
    card.appendChild(sym);

    const prm = document.createElement("p");
    prm.className = "incident-prompt";
    prm.textContent = hook.prompt || "What is the fastest root-cause diagnosis?";
    card.appendChild(prm);

    const opts = document.createElement("div");
    opts.className = "incident-choices";
    (hook.options || []).forEach((optText, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "incident-choice";
      if (savedChoice !== undefined) {
        if (idx === hook.correct_index) btn.classList.add("correct");
        else if (idx === savedChoice) btn.classList.add("wrong");
      }
      const k = document.createElement("kbd");
      k.textContent = String.fromCharCode(65 + idx);
      const sp = document.createElement("span");
      appendRichText(sp, optText);
      btn.append(k, sp);
      btn.onclick = () => {
        hookAnswered.set(t.id, idx);
        renderReader();
      };
      opts.appendChild(btn);
    });
    card.appendChild(opts);

    if (savedChoice !== undefined) {
      card.appendChild(makeVerdict(
        savedChoice === hook.correct_index,
        hook.insight,
        savedChoice === hook.correct_index ? "Sharp diagnosis" : "Key takeaway",
      ));
    }
    return card;
  }

  function renderBuildingBlocksExplorer(blocks, topicId) {
    const sec = makeSection("Building blocks");
    sec.id = "sec-blocks";

    const wrap = document.createElement("div");
    wrap.className = "blocks-explorer";

    const nav = document.createElement("div");
    nav.className = "blocks-tabs";
    nav.setAttribute("role", "tablist");

    const panel = document.createElement("div");
    panel.className = "blocks-detail";

    let activeIdx = Math.min(activeBlockIdxByTopic.get(topicId) || 0, blocks.length - 1);

    const drawDetail = () => {
      nav.querySelectorAll(".blocks-tab").forEach((elB, i) => {
        elB.classList.toggle("on", i === activeIdx);
        elB.setAttribute("aria-selected", String(i === activeIdx));
      });
      const b = blocks[activeIdx];
      panel.innerHTML = "";
      const head = document.createElement("div");
      head.className = "blocks-detail-head";
      head.appendChild(iconEl("box", 15));
      const term = document.createElement("strong");
      appendRichText(term, b.term);
      head.appendChild(term);

      const role = document.createElement("p");
      role.className = "blocks-detail-role";
      appendRichText(role, b.role, { copyable: true });

      panel.append(head, role);
      if (b.example) {
        const exWrap = document.createElement("div");
        exWrap.className = "blocks-detail-example";
        const exLbl = document.createElement("span");
        exLbl.className = "blocks-ex-label";
        exLbl.textContent = "In practice";
        const exText = document.createElement("div");
        exText.className = "blocks-ex-body";
        appendRichText(exText, b.example, { copyable: true });
        exWrap.append(exLbl, exText);
        panel.appendChild(exWrap);
      }
    };

    blocks.forEach((b, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = `blocks-tab${idx === activeIdx ? " on" : ""}`;
      const num = document.createElement("span");
      num.className = "blocks-tab-num";
      num.textContent = String(idx + 1);
      const lbl = document.createElement("span");
      lbl.className = "blocks-tab-lbl";
      lbl.textContent = String(b.term || "").replace(/`/g, "").split(/\s*\(/)[0];
      btn.append(num, lbl);
      btn.onclick = () => {
        activeIdx = idx;
        activeBlockIdxByTopic.set(topicId, idx);
        drawDetail();
      };
      nav.appendChild(btn);
    });

    wrap.append(nav, panel);
    drawDetail();
    sec.appendChild(wrap);
    return sec;
  }

  function renderInteractiveFlow(body, t) {
    const nodes = t.flow_nodes || [];
    if (!nodes.length) return null;
    const sec = makeSection("Interactive architecture flow");
    sec.id = "sec-diagram";

    const byBranch = new Map();
    nodes.forEach((n, globalIdx) => {
      if (!byBranch.has(n.branch)) byBranch.set(n.branch, []);
      byBranch.get(n.branch).push({ ...n, globalIdx });
    });

    const card = document.createElement("div");
    card.className = "diagram-card";
    const list = document.createElement("div");
    list.className = "study-flow-list";
    const safeIdx = Math.min(Math.max(0, activeFlowIdx), nodes.length - 1);

    const inspector = document.createElement("div");
    inspector.className = "study-flow-inspector";

    const updateInspector = (idx) => {
      activeFlowIdx = idx;
      const cur = nodes[idx];
      list.querySelectorAll(".study-flow-node").forEach((elNode) => {
        elNode.classList.toggle("active", Number(elNode.dataset.idx) === idx);
      });
      inspector.innerHTML = "";
      const ih = document.createElement("div");
      ih.className = "study-flow-inspector-head";
      ih.textContent = `Stage ${idx + 1} of ${nodes.length}: ${cur.label}`;
      const det = document.createElement("p");
      det.className = "study-text";
      appendRichText(det, cur.detail, { copyable: true });
      inspector.append(ih, det);
      if (cur.inspect_cmd) inspector.appendChild(makeCmdRow(cur.inspect_cmd, { allowRun: true }));
      if (cur.failure_mode) {
        const fm = document.createElement("p");
        fm.className = "study-expected";
        const st = document.createElement("strong");
        st.textContent = "Common failure here: ";
        fm.appendChild(st);
        appendRichText(fm, cur.failure_mode, { copyable: true });
        inspector.appendChild(fm);
      }
    };

    for (const branchItems of byBranch.values()) {
      const strip = document.createElement("div");
      strip.className = "study-flow-strip";
      branchItems.forEach((item, pos) => {
        if (pos > 0) {
          const arr = document.createElement("span");
          arr.className = "study-flow-arrow";
          arr.textContent = "›";
          strip.appendChild(arr);
        }
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `study-flow-node${item.globalIdx === safeIdx ? " active" : ""}`;
        btn.dataset.idx = String(item.globalIdx);
        btn.textContent = item.label;
        btn.onclick = () => updateInspector(item.globalIdx);
        strip.appendChild(btn);
      });
      list.appendChild(strip);
    }

    card.append(list, inspector);
    updateInspector(safeIdx);
    sec.appendChild(card);
    body.appendChild(sec);
    return { id: "sec-diagram", label: "Architecture flow" };
  }

  function renderConcept(body, t) {
    const outlineItems = [];

    // 1. Upfront 30s Cluster Incident Warm-Up (VISIBLE by default!)
    const hookCard = renderIncidentWarmup(t);
    if (hookCard) {
      body.appendChild(hookCard);
      outlineItems.push({ id: "sec-incident", label: "Incident warm-up" });
    }

    // 2. Asymmetric Mental Model Blueprint Split
    const lesson = t.lesson;
    const mentalSec = document.createElement("section");
    mentalSec.className = "mental-split";
    mentalSec.id = "sec-mental";
    if (lesson?.why_it_exists) {
      const leftCol = document.createElement("div");
      leftCol.className = "mental-prose-box";
      const h = document.createElement("h2");
      h.className = "study-h";
      h.textContent = "Why this exists";
      const why = document.createElement("p");
      why.className = "study-lead";
      appendRichText(why, lesson.why_it_exists, { copyable: true });
      leftCol.append(h, why);
      mentalSec.appendChild(leftCol);

      if (lesson.mental_model) {
        const rightCol = document.createElement("aside");
        rightCol.className = "mental-callout-box";
        const ch = document.createElement("div");
        ch.className = "mental-callout-head";
        ch.append(iconEl("compass", 15), document.createTextNode("Mental model"));
        const bodyP = document.createElement("p");
        bodyP.className = "mental-callout-text";
        appendRichText(bodyP, lesson.mental_model, { copyable: true });
        rightCol.append(ch, bodyP);
        mentalSec.appendChild(rightCol);
      } else {
        mentalSec.classList.add("single");
      }
    } else {
      mentalSec.classList.add("single");
      const leftCol = document.createElement("div");
      leftCol.className = "mental-prose-box";
      const h = document.createElement("h2");
      h.className = "study-h";
      h.textContent = "Core concept";
      const lead = document.createElement("p");
      lead.className = "study-lead";
      appendRichText(lead, t.summary, { copyable: true });
      leftCol.append(h, lead);
      mentalSec.appendChild(leftCol);
    }
    body.appendChild(mentalSec);
    outlineItems.push({ id: "sec-mental", label: "Mental model" });

    // 3. Interactive Animated Architecture Whiteboard
    if (lesson?.diagram) {
      const dgSec = makeSection("Architecture walkthrough");
      dgSec.id = "sec-diagram";
      const slot = document.createElement("div");
      renderVisualDiagram(slot, lesson.diagram);
      dgSec.appendChild(slot);
      body.appendChild(dgSec);
      outlineItems.push({ id: "sec-diagram", label: "Architecture flow" });
    } else if (t.flow_nodes?.length) {
      const res = renderInteractiveFlow(body, t);
      if (res) outlineItems.push(res);
    }

    // 4. Interactive Building Blocks Explorer
    if (lesson?.building_blocks?.length) {
      body.appendChild(renderBuildingBlocksExplorer(lesson.building_blocks, t.id));
      outlineItems.push({ id: "sec-blocks", label: "Building blocks" });
    }

    // 5. Split-Pane Interactive YAML Dissector
    if (lesson?.worked_example?.snippets?.length) {
      const we = lesson.worked_example;
      const weSec = makeSection(`Worked example: ${we.title}`);
      weSec.id = "sec-yaml";
      if (we.scenario) {
        const sc = document.createElement("p");
        sc.className = "study-text";
        appendRichText(sc, we.scenario, { copyable: true });
        weSec.appendChild(sc);
      }
      for (const snip of we.snippets) {
        weSec.appendChild(renderAnnotatedYamlSplit(snip, {
          copyTextFn: copyText,
          appendRichFn: appendRichText,
          copyIconEl: iconEl("copy", 12),
        }));
      }
      body.appendChild(weSec);
      outlineItems.push({ id: "sec-yaml", label: "YAML dissector" });
    }

    // 6. Visible Scannable Decision Matrix
    if (t.decision_matrix?.length) {
      const dmSec = makeSection("Decision matrix");
      dmSec.id = "sec-matrix";
      dmSec.appendChild(buildTable(
        ["Concept", "Behavior", "When to use"],
        t.decision_matrix.map((r) => [r.concept, r.behavior, r.when_to_use]),
        "Decision matrix",
      ));
      body.appendChild(dmSec);
      outlineItems.push({ id: "sec-matrix", label: "Decision matrix" });
    }

    // 7. Interactive Key Exam Rules Checklist + Admission-style Exam Trap Banner
    if (t.theory_points?.length || t.exam_trap) {
      const rSec = makeSection(expressMode ? "Core exam rules (Express)" : "Key exam rules");
      rSec.id = "sec-rules";

      if (t.theory_points?.length) {
        const pts = t.theory_points;
        const visiblePts = expressMode ? pts.slice(0, 3) : pts;
        const makeChecklist = (items, offset = 0) => {
          const ul = document.createElement("ul");
          ul.className = "exam-rules-list";
          items.forEach((point, i) => {
            const ruleKey = `${t.id}:rule:${offset + i}`;
            const checked = checkedRules.has(ruleKey);
            const li = document.createElement("li");
            li.className = `exam-rule-item${checked ? " checked" : ""}`;
            const label = document.createElement("label");
            label.className = "exam-rule-label";
            const cb = document.createElement("input");
            cb.type = "checkbox";
            cb.checked = checked;
            cb.onchange = () => {
              if (cb.checked) checkedRules.add(ruleKey);
              else checkedRules.delete(ruleKey);
              li.classList.toggle("checked", cb.checked);
            };
            const span = document.createElement("span");
            appendBulletText(span, point);
            label.append(cb, span);
            li.appendChild(label);
            ul.appendChild(li);
          });
          return ul;
        };

        rSec.appendChild(makeChecklist(visiblePts, 0));
        if (expressMode && pts.length > 3) {
          rSec.appendChild(makeFold("Deep-dive exam details", `${pts.length - 3} more`, makeChecklist(pts.slice(3), 3)));
        }
      }

      if (t.exam_trap) {
        const trap = document.createElement("aside");
        trap.className = "exam-trap-banner";
        const trapTop = document.createElement("div");
        trapTop.className = "exam-trap-head";
        trapTop.append(iconEl("alertTriangle", 14), document.createTextNode("Warning: Exam Trap (kube-apiserver)"));
        const trapBody = document.createElement("div");
        trapBody.className = "exam-trap-body";
        appendRichText(trapBody, t.exam_trap, { copyable: true });
        trap.append(trapTop, trapBody);
        rSec.appendChild(trap);
      }

      body.appendChild(rSec);
      outlineItems.push({ id: "sec-rules", label: "Exam rules & trap" });
    }

    // 8. Official Docs & Exam Search Terms
    if (t.docs_links?.length) {
      const docsSec = makeSection("Official docs & exam search terms");
      docsSec.id = "sec-docs";
      const docsList = document.createElement("ul");
      docsList.className = "study-docs";
      for (const d of t.docs_links) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.href = d.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.append(document.createTextNode(d.label), iconEl("externalLink", 12));
        const search = document.createElement("button");
        search.type = "button";
        search.className = "study-doc-search";
        search.title = "Copy search term for the exam docs browser";
        search.append(document.createTextNode("Docs: "));
        const code = document.createElement("code");
        code.textContent = d.exam_search_term;
        search.appendChild(code);
        search.onclick = () => copyText(d.exam_search_term, search);
        li.append(a, search);
        docsList.appendChild(li);
      }
      docsSec.appendChild(docsList);
      body.appendChild(docsSec);
      outlineItems.push({ id: "sec-docs", label: "Docs & search terms" });
    }

    renderOutline(outlineItems);
  }

  // ==================== STAGE 3: ACTIVE DRILLS ====================
  async function ensureTopicDrills(topicId) {
    if (topicDrillsCache.has(topicId)) return topicDrillsCache.get(topicId);
    const data = await api(`/api/study/topics/${encodeURIComponent(topicId)}/drills`);
    topicDrillsCache.set(topicId, data);
    return data;
  }

  function renderDrills(body, t) {
    renderOutline([]);
    const topInfo = document.createElement("p");
    topInfo.className = "study-lead";
    topInfo.textContent = "Focused active-recall deck: complete one drill at a time — CLI muscle memory, sequences, syntax-highlighted YAML bug hunts, and timed triage.";
    body.appendChild(topInfo);

    const mount = document.createElement("div");
    mount.className = "stack";
    mount.textContent = "Loading active drills…";
    body.appendChild(mount);

    let cardIdx = 0;
    let activeCleanup = null;
    const clearCard = () => {
      if (activeCleanup) {
        try { activeCleanup(); } catch { /* noop */ }
        activeCleanup = null;
      }
    };

    ensureTopicDrills(t.id).then((payload) => {
      if (activeTopicId !== t.id || activeStage !== "drills") return;
      const cards = payload.cards || [];
      if (!cards.length) {
        mount.textContent = "No drills available for this topic yet.";
        return;
      }
      const renderOne = () => {
        clearCard();
        if (activeTopicId !== t.id || activeStage !== "drills") return;
        mount.innerHTML = "";

        const nav = document.createElement("div");
        nav.className = "drill-deck-bar";
        const passed = Number(activeTopic?.progress?.micro_drills_passed || 0);
        const statusWrap = document.createElement("div");
        statusWrap.className = "drill-deck-status";
        const status = document.createElement("span");
        status.className = "mono";
        status.style.cssText = "font-size:var(--text-xs);color:var(--ink-muted)";
        status.textContent = passed >= 3
          ? `Card ${cardIdx + 1} of ${cards.length} (${passed} cleared)`
          : `Card ${cardIdx + 1} of ${cards.length} (${passed}/3 to clear)`;

        const dots = document.createElement("div");
        dots.className = "drill-deck-dots";
        cards.forEach((_, i) => {
          const dot = document.createElement("button");
          dot.type = "button";
          dot.className = `drill-deck-dot${i === cardIdx ? " active" : ""}${i < passed ? " passed" : ""}`;
          dot.setAttribute("aria-label", `Go to drill card ${i + 1}`);
          dot.onclick = () => { cardIdx = i; renderOne(); };
          dots.appendChild(dot);
        });
        statusWrap.append(status, dots);

        const btns = document.createElement("div");
        btns.className = "pill-row";
        const prevB = document.createElement("button");
        prevB.type = "button";
        prevB.className = "btn sm ghost";
        prevB.textContent = "Prev";
        prevB.disabled = cardIdx <= 0;
        prevB.onclick = () => { cardIdx = Math.max(0, cardIdx - 1); renderOne(); };
        const nextB = document.createElement("button");
        nextB.type = "button";
        nextB.className = "btn sm";
        nextB.textContent = "Next card";
        nextB.disabled = cardIdx >= cards.length - 1;
        nextB.onclick = () => { cardIdx = Math.min(cards.length - 1, cardIdx + 1); renderOne(); };
        btns.append(prevB, nextB);
        nav.append(statusWrap, btns);

        const slot = document.createElement("div");
        mount.append(nav, slot);
        activeCleanup = renderDrillCard(slot, cards[cardIdx], {
          onSubmitted: () => {
            topicDrillsCache.delete(t.id);
            api("/api/study/overview").then((ov) => {
              overview = ov;
              const updated = ov.topics.find((item) => item.id === t.id);
              if (updated && activeTopic) activeTopic.progress = updated.progress;
              renderPath();
              renderTabs();
            }).catch(() => {});
          },
        });
      };
      renderOne();
    }).catch((err) => {
      mount.textContent = `Could not load drills: ${err.message}`;
    });
  }

  // ==================== STAGE 2: GUIDED LAB ====================
  function renderPractice(body, t) {
    renderOutline([]);
    const sb = t.sandbox;
    const sbState = sandboxStates.get(t.id) || null;

    if (sb?.tasks?.length) {
      const box = document.createElement("div");
      box.className = "sandbox-bar";

      const top = document.createElement("div");
      top.className = "sandbox-bar-top";
      const titleWrap = document.createElement("div");
      titleWrap.className = "sandbox-title-wrap";
      const h = document.createElement("strong");
      h.textContent = sb.mode === "inspect" ? "Live cluster inspection lab" : "Isolated cluster sandbox lab";
      const meta = document.createElement("span");
      meta.className = "sandbox-meta";
      meta.textContent = sb.namespace ? `ns: ${sb.namespace}` : `workdir: ${sb.workdir}`;
      titleWrap.append(h, meta);

      const statusBadge = document.createElement("span");
      statusBadge.className = "pill" + (sbState?.ok ? " pass" : sbState && sbState.ok === false ? " bad" : "");
      statusBadge.textContent = sbState?.ok ? "Sandbox Ready" : (sbState?.error ? "Cluster Required" : "Not Started");
      top.append(titleWrap, statusBadge);

      const desc = document.createElement("p");
      desc.className = "study-text";
      appendRichText(desc, sb.summary, { copyable: true });

      const actions = document.createElement("div");
      actions.className = "sandbox-actions";

      const startBtn = document.createElement("button");
      startBtn.type = "button";
      startBtn.className = "btn sm primary";
      startBtn.append(iconEl("play", 13), document.createTextNode(sbState?.ok ? "Reset Sandbox" : "Start Guided Lab"));
      startBtn.onclick = async () => {
        startBtn.disabled = true;
        startBtn.textContent = "Preparing lab…";
        try {
          const res = await api(`/api/study/topics/${encodeURIComponent(t.id)}/sandbox/start`, { method: "POST" });
          if (res.ok) {
            sandboxStates.set(t.id, { ok: true, message: res.message, workdir: res.workdir });
            toggleTerminalDock?.(true);
            runInTerminal?.(`cd ${res.workdir}`);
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
      dockBtn.className = isTerminalDocked?.() ? "btn sm primary" : "btn sm";
      dockBtn.append(iconEl("terminal", 13), document.createTextNode(isTerminalDocked?.() ? "Hide Terminal" : "Dock Terminal"));
      dockBtn.onclick = () => {
        toggleTerminalDock?.();
        renderReader();
      };

      const fadeBtn = document.createElement("button");
      fadeBtn.type = "button";
      fadeBtn.className = practiceFadeMode === "shown" ? "btn sm ghost" : "btn sm";
      fadeBtn.textContent = practiceFadeMode === "progressive"
        ? "Fade: Progressive"
        : practiceFadeMode === "hidden"
          ? "Fade: Hidden"
          : "Fade: Shown";
      fadeBtn.title = "Cycle command scaffolding: Progressive -> All Hidden -> All Shown";
      fadeBtn.onclick = () => {
        practiceFadeMode = practiceFadeMode === "progressive"
          ? "hidden"
          : practiceFadeMode === "hidden"
            ? "shown"
            : "progressive";
        revealedPracticeSteps.clear();
        renderReader();
      };

      const cleanBtn = document.createElement("button");
      cleanBtn.type = "button";
      cleanBtn.className = "btn sm danger";
      cleanBtn.textContent = "Clean Up Lab";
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

      actions.append(startBtn, dockBtn, fadeBtn, cleanBtn);
      box.append(top, desc, actions);
      if (sbState?.error) {
        box.appendChild(makeVerdict(false, sbState.error, "Cluster needed"));
      }
      body.appendChild(box);
    }

    const verifiedSet = new Set(t.progress?.practice_verified_steps || []);
    const timeline = document.createElement("div");
    timeline.className = "lab-timeline";

    const tasks = sb?.tasks?.length ? sb.tasks : t.practice_steps;
    const isSandboxMode = Boolean(sb?.tasks?.length);

    tasks.forEach((step, idx) => {
      const isVerified = verifiedSet.has(idx);
      const sec = document.createElement("section");
      sec.className = `study-step${isVerified ? " verified" : ""}`;

      const railMarker = document.createElement("div");
      railMarker.className = `lab-step-node${isVerified ? " done" : ""}`;
      if (isVerified) railMarker.appendChild(iconEl("check", 13));
      else railMarker.textContent = String(idx + 1);

      const card = document.createElement("div");
      card.className = "lab-step-card";

      const head = document.createElement("h2");
      head.className = "study-step-title";
      appendRichText(head, step.title);
      if (isVerified) {
        const vb = document.createElement("span");
        vb.className = "study-step-verified";
        vb.textContent = "Verified";
        head.appendChild(vb);
      }
      card.appendChild(head);

      if (step.goal) {
        const gl = document.createElement("p");
        gl.className = "study-text";
        const strong = document.createElement("strong");
        strong.textContent = "Goal: ";
        gl.appendChild(strong);
        appendRichText(gl, step.goal, { copyable: true });
        card.appendChild(gl);
      }

      const exp = document.createElement("p");
      exp.className = "study-expected";
      appendRichText(exp, step.explanation, { copyable: true });
      card.appendChild(exp);

      const stepKey = `${t.id}:${idx}`;
      const isRevealed = revealedPracticeSteps.has(stepKey);
      const shouldHide = !isRevealed && (
        practiceFadeMode === "hidden" ||
        (practiceFadeMode === "progressive" && idx >= 1)
      );
      if (shouldHide) {
        const hiddenBox = document.createElement("div");
        hiddenBox.className = "lab-recall-gate";
        const hintP = document.createElement("span");
        if (practiceFadeMode === "progressive" && idx === 1) {
          const prefix = String(step.command || "").trim().split(/\s+/).slice(0, 3).join(" ");
          appendCodeTokens(hintP, `Partial recall — starts with: \`${prefix} …\` `);
        } else {
          hintP.textContent = "Command hidden for recall — run from memory in the docked terminal, then verify.";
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
      if (step.yaml_snippet) card.appendChild(makeFold("YAML equivalent", "syntax highlighted", makePre(step.yaml_snippet, { lang: "yaml" })));

      const verify = document.createElement("div");
      verify.className = "study-verify";
      const vhWrap = document.createElement("div");
      vhWrap.className = "study-verify-bar";
      const vh = document.createElement("div");
      vh.className = "study-verify-head";
      vh.append(iconEl("checkCircle", 13), document.createTextNode("Verification"));
      vhWrap.appendChild(vh);

      const vBtn = document.createElement("button");
      vBtn.type = "button";
      vBtn.className = "btn sm";
      vBtn.textContent = isSandboxMode ? "Verify Step" : "Verify on Cluster";
      vBtn.onclick = async () => {
        vBtn.disabled = true;
        vBtn.textContent = "Checking…";
        try {
          const endpoint = isSandboxMode
            ? `/api/study/topics/${encodeURIComponent(t.id)}/sandbox/verify`
            : `/api/study/topics/${encodeURIComponent(t.id)}/verify-step`;
          const payload = isSandboxMode ? { task_index: idx } : { step_index: idx };
          const res = await api(endpoint, { method: "POST", body: payload });
          stepVerifyResults.set(`${t.id}:${idx}`, res);
          if (res.ok) {
            if (res.overview) overview = res.overview;
            if (res.topic) activeTopic = res.topic;
            else if (activeTopic?.progress) activeTopic.progress.practice_verified_steps = res.verified_steps;
            toast("Step verified live", "success");
            renderPath();
            renderTopicList();
          }
          renderReader();
        } catch (err) {
          toast(err.message, "error");
          vBtn.disabled = false;
          vBtn.textContent = isSandboxMode ? "Verify Step" : "Verify on Cluster";
        }
      };
      vhWrap.appendChild(vBtn);
      verify.appendChild(vhWrap);

      const vRes = stepVerifyResults.get(`${t.id}:${idx}`);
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
      } else if (isVerified && step.takeaway) {
        const tk = document.createElement("p");
        tk.className = "study-expected";
        const st = document.createElement("strong");
        st.textContent = "Takeaway: ";
        tk.appendChild(st);
        appendRichText(tk, step.takeaway);
        verify.appendChild(tk);
      }
      card.appendChild(verify);
      sec.append(railMarker, card);
      timeline.appendChild(sec);
    });
    body.appendChild(timeline);

    if (t.doc_lookup_challenge) {
      const dlc = t.doc_lookup_challenge;
      const dlcSec = makeSection("Exam doc lookup sprint (90s)");
      const dlcCard = document.createElement("div");
      dlcCard.className = "dlc-card";
      const dlcPrompt = document.createElement("p");
      dlcPrompt.className = "study-text";
      appendRichText(dlcPrompt, dlc.prompt);
      dlcCard.appendChild(dlcPrompt);

      const isRunningHere = docLookupTimer && docLookupTopicId === t.id;
      const targetSec = dlc.target_seconds || 90;
      const track = document.createElement("div");
      track.className = "dlc-track";
      const fill = document.createElement("div");
      fill.className = "dlc-fill";
      fill.id = "study-doclookup-fill";
      fill.style.setProperty("--p", isRunningHere ? String(docLookupSecLeft / targetSec) : (docLookupDone.has(t.id) ? "1" : "0"));
      track.appendChild(fill);
      dlcCard.appendChild(track);

      const dlcBar = document.createElement("div");
      dlcBar.className = "sandbox-actions";

      const searchBtn = document.createElement("button");
      searchBtn.type = "button";
      searchBtn.className = "study-doc-search";
      searchBtn.title = "Copy search term for kubernetes.io/docs";
      searchBtn.append(document.createTextNode("Docs: "));
      const sCode = document.createElement("code");
      sCode.textContent = dlc.search_term;
      searchBtn.appendChild(sCode);
      searchBtn.onclick = () => copyText(dlc.search_term, searchBtn);

      const docLink = document.createElement("a");
      docLink.className = "btn sm";
      docLink.href = dlc.doc_url;
      docLink.target = "_blank";
      docLink.rel = "noopener noreferrer";
      docLink.append(document.createTextNode("Open k8s.io/docs"), iconEl("externalLink", 12));

      const timerBtn = document.createElement("button");
      timerBtn.type = "button";
      timerBtn.className = isRunningHere ? "btn sm primary" : "btn sm";
      timerBtn.textContent = docLookupDone.has(t.id)
        ? "Completed (<90s)"
        : isRunningHere
          ? `Done (${docLookupSecLeft}s left)`
          : `Start ${targetSec}s timer`;
      timerBtn.id = "study-doclookup-btn";
      timerBtn.onclick = () => {
        if (docLookupTimer && docLookupTopicId === t.id) {
          clearInterval(docLookupTimer);
          docLookupTimer = null;
          docLookupTopicId = null;
          docLookupDone.add(t.id);
          toast(`Doc lookup completed with ${docLookupSecLeft}s remaining`, "success");
          renderReader();
          return;
        }
        clearInterval(docLookupTimer);
        docLookupTopicId = t.id;
        docLookupSecLeft = targetSec;
        docLookupTimer = setInterval(() => {
          docLookupSecLeft -= 1;
          if (docLookupSecLeft <= 0) {
            clearInterval(docLookupTimer);
            docLookupTimer = null;
            docLookupTopicId = null;
            toast("90s up — practice locating this doc page faster for the exam.", "error");
            if (activeTopic?.id === t.id && activeStage === "practice") renderReader();
            return;
          }
          const liveBtn = el("study-doclookup-btn");
          if (liveBtn) liveBtn.textContent = `Done (${docLookupSecLeft}s left)`;
          const liveFill = el("study-doclookup-fill");
          if (liveFill) liveFill.style.setProperty("--p", String(Math.max(0, docLookupSecLeft / targetSec)));
        }, 1000);
        renderReader();
      };

      dlcBar.append(searchBtn, docLink, timerBtn);
      dlcCard.appendChild(dlcBar);
      dlcSec.appendChild(dlcCard);
      body.appendChild(dlcSec);
    }

    if (t.debug_playbook?.length) {
      body.appendChild(makeFold(
        "Troubleshooting playbook",
        `${t.debug_playbook.length} symptoms`,
        buildTable(
          ["Symptom", "Root cause", "Fast fix"],
          t.debug_playbook.map((r) => [r.symptom, r.cause, r.fix]),
          "Troubleshooting playbook",
        ),
      ));
    }

    if (t.archetypes?.length) {
      const sec = makeSection("Prove it blind in Exam Lab");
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
        const stText = arch.status && arch.status !== "unseen"
          ? `${arch.status.replace("_", " ")}, `
          : "";
        const action = document.createElement("button");
        action.type = "button";
        if (arch.bank_count > 0) {
          meta.textContent = `${stText}${arch.bank_count} scenario${arch.bank_count === 1 ? "" : "s"}`;
          action.className = "btn sm";
          action.textContent = "Launch Blind";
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
      sec.appendChild(list);
      body.appendChild(sec);
    }
  }

  // ==================== STAGE 4: FIELD SHEET ====================
  function renderCheatsheet(body, t) {
    renderOutline([]);
    const filterBar = document.createElement("div");
    filterBar.className = "cheat-filter-bar";
    const filterIcon = iconEl("filter", 14);
    const input = document.createElement("input");
    input.type = "search";
    input.className = "input cheat-filter-input";
    input.placeholder = "Filter commands, flags, or notes…";
    input.value = cheatFilterQuery;
    const countLbl = document.createElement("span");
    countLbl.className = "mono cheat-filter-count";
    filterBar.append(filterIcon, input, countLbl);
    body.appendChild(filterBar);

    const list = document.createElement("ul");
    list.className = "study-cheats";
    body.appendChild(list);

    const drawList = () => {
      list.innerHTML = "";
      const needle = cheatFilterQuery.trim().toLowerCase();
      const filtered = (t.cheatsheet || []).filter((item) => {
        if (!needle) return true;
        return `${item.label} ${item.command} ${item.note || ""}`.toLowerCase().includes(needle);
      });
      countLbl.textContent = `${filtered.length}/${(t.cheatsheet || []).length}`;
      if (!filtered.length) {
        const emp = document.createElement("li");
        emp.className = "study-cheat";
        emp.textContent = "No commands match your filter.";
        list.appendChild(emp);
        return;
      }
      for (const item of filtered) {
        const li = document.createElement("li");
        li.className = "study-cheat";
        const label = document.createElement("div");
        label.className = "study-cheat-label";
        const strong = document.createElement("strong");
        strong.textContent = item.label;
        label.appendChild(strong);
        if (item.note) {
          const note = document.createElement("span");
          note.className = "study-cheat-note";
          appendRichText(note, item.note);
          label.appendChild(note);
        }
        li.append(label, makeCmdRow(item.command, { allowRun: true }));
        list.appendChild(li);
      }
    };

    input.oninput = () => {
      cheatFilterQuery = input.value;
      drawList();
    };
    drawList();

    if (t.yaml_template) {
      body.appendChild(makeFold("Exam-ready YAML skeleton", "syntax highlighted", makePre(t.yaml_template, { lang: "yaml" }), { defaultOpen: true }));
    }
  }

  // ==================== STAGE 5: QUIZ ====================
  function renderQuiz(body, t) {
    renderOutline([]);
    const quizzes = t.quizzes?.length ? t.quizzes : [t.quiz];
    if (activeQuizIdx < 0 || activeQuizIdx >= quizzes.length) activeQuizIdx = 0;
    const q = quizzes[activeQuizIdx];

    const sec = makeSection();
    sec.classList.add("study-quiz");

    const topRow = document.createElement("div");
    topRow.className = "study-quiz-topbar";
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
    const kbHint = document.createElement("span");
    kbHint.className = "study-quiz-kb";
    kbHint.textContent = "Keys A–D select, Enter submits";
    topRow.append(steps, kbHint);
    sec.appendChild(topRow);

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
      if (q.passed && idx === q.correct_index) btn.classList.add("correct");
      else if (answeredWrong && idx === selectedChoice) btn.classList.add("wrong");
      else if (selectedChoice === idx) btn.classList.add("selected");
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
    const body = el("study-stage-body");
    if (!body) return;
    body.innerHTML = "";
    if (!activeTopic) {
      renderOutline([]);
      const loading = document.createElement("p");
      loading.className = "study-empty";
      loading.textContent = "Loading topic…";
      body.appendChild(loading);
      return;
    }
    if (activeStage === "theory") renderConcept(body, activeTopic);
    else if (activeStage === "drills") renderDrills(body, activeTopic);
    else if (activeStage === "practice") renderPractice(body, activeTopic);
    else if (activeStage === "cheatsheet") renderCheatsheet(body, activeTopic);
    else renderQuiz(body, activeTopic);
  }

  function renderFoot() {
    const left = el("study-foot-left");
    const cta = el("study-foot-cta");
    if (!left || !cta) return;
    left.innerHTML = "";
    cta.innerHTML = "";
    if (!activeTopic) return;

    const stageIdx = STAGE_LIST.findIndex((st) => st.id === activeStage);
    const prevStage = STAGE_LIST[stageIdx - 1];
    if (prevStage) {
      const back = document.createElement("button");
      back.type = "button";
      back.className = "btn sm ghost";
      back.append(iconEl("arrowLeft", 12), document.createTextNode(prevStage.label));
      back.onclick = () => setStage(prevStage.id);
      left.appendChild(back);
    }

    const t = activeTopic;
    if (activeStage !== "quiz") {
      const nextStage = STAGE_LIST[stageIdx + 1];
      if (activeStage === "drills") {
        cta.appendChild(makeCta(`Continue to ${nextStage.label}`, () => setStage(nextStage.id)));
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
          skipBtn.textContent = "Skip lab (no cluster)";
          skipBtn.onclick = async () => {
            const ok = await confirmDialog(
              "Mark Lab complete without verifying?",
              "For best CKA retention, verify all steps on a live cluster. Skip only if no cluster is running.",
            );
            if (ok) markStageAndAdvance(activeStage, nextStage.id);
          };
          const gateBtn = makeCta(`Verify steps (${verifiedSet.size}/${tasks.length})`, () => {
            const firstUnverified = tasks.findIndex((_, i) => !verifiedSet.has(i));
            const stepEls = document.querySelectorAll(".study-step");
            stepEls[firstUnverified]?.scrollIntoView({ behavior: "smooth", block: "center" });
            toast(`Verify step ${firstUnverified + 1} on the cluster to unlock completion.`, "info");
          });
          cta.append(skipBtn, gateBtn);
          return;
        }
      }
      const ctaBtn = makeCta(`Continue to ${nextStage.label}`, () => {
        if (done) setStage(nextStage.id);
        else markStageAndAdvance(activeStage, nextStage.id);
      });
      if (!done) ctaBtn.title = `Marks ${STAGE_LIST[stageIdx].label} as complete`;
      cta.appendChild(ctaBtn);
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
      cta.appendChild(makeCta("Next question", () => setQuestion(nextUnpassed)));
    } else if (navPn.nextId) {
      cta.appendChild(makeCta("Next topic", () => selectTopic(navPn.nextId)));
    } else {
      const done = document.createElement("span");
      done.className = "pill pass";
      done.textContent = "Topic cleared";
      cta.appendChild(done);
    }
  }

  function renderHeaderControls(t) {
    const densityBtn = el("study-density-btn");
    if (densityBtn) {
      densityBtn.textContent = expressMode ? "Express" : "Full";
      densityBtn.classList.toggle("primary", expressMode);
    }
    const testBtn = el("study-testout-btn");
    if (testBtn && t) {
      const tested = Boolean(t.progress?.tested_out);
      testBtn.textContent = tested ? "Tested out" : "Test out";
      testBtn.classList.toggle("primary", tested);
    }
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
      metaEl.appendChild(makeK8sKindBadge(t, { compact: true }));

      const addTag = (txt, cls = "study-meta-chip") => {
        const sp = document.createElement("span");
        sp.className = cls;
        sp.textContent = txt;
        metaEl.appendChild(sp);
      };
      addTag(
        studyGrouping === "guided" && t.learning_module
          ? `Module ${t.learning_module_index}`
          : `${DOMAIN_SHORT[t.domain] || t.domain}${shield ? ` ${shield.weight_pct}%` : ""}`,
      );
      addTag(`#${String(displayNum).padStart(2, "0")}`, "study-meta-mono");
      addTag(t.pareto_critical ? "High-yield 80/20" : t.exam_frequency);
      addTag(`${t.estimated_minutes} min`, "study-meta-mono");
      if (t.lab_verified) {
        const lab = document.createElement("span");
        lab.className = "study-meta-lab";
        lab.append(iconEl("checkCircle", 12), document.createTextNode("Lab verified"));
        metaEl.appendChild(lab);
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
    activeTopicId = topicId;
    activeFlowIdx = 0;
    cheatFilterQuery = "";
    setViewMode("lesson");
    onRouteChange?.(topicId);
    try {
      const topic = await api(`/api/study/topics/${encodeURIComponent(topicId)}`);
      if (activeTopicId !== topicId) return;
      activeTopic = topic;
      if (topic?.learning_module_index && topic?.learning_module) {
        openDomains.add(`mod:${topic.learning_module_index}:${topic.learning_module}`);
      }
      if (topic?.domain) openDomains.add(`dom:${topic.domain}`);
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
              : !p.cheatsheet_done
                ? "cheatsheet"
                : "quiz";
      } else {
        activeStage = "theory";
      }
      selectedChoice = null;
      lastQuizResult = null;
      emitBreadcrumb();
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
        const scroller = el("study-reader-scroll");
        const prevTop = scroller ? scroller.scrollTop : 0;
        await selectTopic(activeTopicId);
        if (scroller) scroller.scrollTop = prevTop;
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
      toast(nextTrack === "pareto" ? "80/20 high-yield track active" : "Showing all 40 topics");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function openSpeedRecall() {
    openFsrsDrillModal({
      domain: activeTopic?.domain || null,
      mode: "mixed",
      limit: 8,
      title: "FSRS active drills",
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
    if (overview?.recommended_topic_id) selectTopic(overview.recommended_topic_id);
    else refresh();
  }

  el("study-group-guided")?.addEventListener("click", () => {
    studyGrouping = "guided";
    localStorage.setItem("cka_study_grouping", "guided");
    openDomains.clear();
    expandedRoadmapGroups.clear();
    if (activeTopic?.learning_module_index && activeTopic?.learning_module) {
      openDomains.add(`mod:${activeTopic.learning_module_index}:${activeTopic.learning_module}`);
    }
    renderPath();
    renderTopicList();
    renderRoadmap();
    renderReader();
    toast("Guided learning path order active");
  });
  el("study-group-domain")?.addEventListener("click", () => {
    studyGrouping = "domain";
    localStorage.setItem("cka_study_grouping", "domain");
    openDomains.clear();
    expandedRoadmapGroups.clear();
    if (activeTopic?.domain) openDomains.add(`dom:${activeTopic.domain}`);
    renderPath();
    renderTopicList();
    renderRoadmap();
    renderReader();
    toast("Grouped by CNCF exam domains");
  });
  el("study-track-pareto")?.addEventListener("click", () => switchTrack("pareto"));
  el("study-track-full")?.addEventListener("click", () => switchTrack("full"));

  el("study-density-btn")?.addEventListener("click", () => {
    expressMode = !expressMode;
    localStorage.setItem("cka_study_density", expressMode ? "express" : "full");
    renderHeaderControls(activeTopic);
    if (activeStage === "theory") renderStageBody();
  });

  el("study-testout-btn")?.addEventListener("click", async () => {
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
      toast(nextVal ? "Topic marked Tested out" : "Test-out cleared", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  el("study-terminal-btn")?.addEventListener("click", () => {
    toggleTerminalDock?.();
    if (activeStage === "practice") renderStageBody();
  });

  el("study-back-roadmap")?.addEventListener("click", () => setViewMode("roadmap"));
  el("study-drawer-roadmap-btn")?.addEventListener("click", () => setViewMode("roadmap"));
  el("study-chapters-btn")?.addEventListener("click", () => openChaptersDrawer());
  el("study-chapters-close")?.addEventListener("click", () => closeChaptersDrawer());
  el("study-chapters-backdrop")?.addEventListener("click", () => closeChaptersDrawer());

  el("roadmap-domain-select")?.addEventListener("change", (ev) => {
    domainFilter = ev.target.value || "all";
    renderRoadmap();
  });
  el("study-expand-all")?.addEventListener("click", () => {
    expandAllRoadmap = !expandAllRoadmap;
    if (!expandAllRoadmap) expandedRoadmapGroups.clear();
    renderRoadmap();
  });
  el("study-status-select")?.addEventListener("change", (ev) => {
    statusFilter = ev.target.value || "all";
    renderTopicList();
    renderRoadmap();
  });
  el("study-search")?.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      renderTopicList();
      renderRoadmap();
    }, 120);
  });
  el("study-prev").onclick = () => {
    const { prevId } = prevNextForActive();
    if (prevId) selectTopic(prevId);
  };
  el("study-next").onclick = () => {
    const { nextId } = prevNextForActive();
    if (nextId) selectTopic(nextId);
  };

  if (el("study-sprint-btn")) el("study-sprint-btn").onclick = toggleSprint;
  renderSprintButton();

  document.addEventListener("keydown", (ev) => {
    if (!el("view-study")?.classList.contains("active")) return;
    if (viewMode !== "lesson" || document.querySelector("dialog[open]")) return;
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    if (ev.target?.closest?.("input, textarea, select, [contenteditable]")) return;
    const { prevId, nextId } = prevNextForActive();
    if (ev.key === "[" && prevId) {
      ev.preventDefault();
      selectTopic(prevId);
    } else if (ev.key === "]" && nextId) {
      ev.preventDefault();
      selectTopic(nextId);
    } else if (["1", "2", "3", "4", "5"].includes(ev.key) && activeTopic) {
      const idx = Number(ev.key) - 1;
      if (STAGE_LIST[idx]) {
        ev.preventDefault();
        setStage(STAGE_LIST[idx].id);
      }
    } else if (activeStage === "quiz" && activeTopic) {
      const quizzes = activeTopic.quizzes?.length ? activeTopic.quizzes : [activeTopic.quiz];
      const q = quizzes[activeQuizIdx];
      const lower = ev.key.toLowerCase();
      if (q && !q.passed && ["a", "b", "c", "d"].includes(lower)) {
        const idx = lower.charCodeAt(0) - 97;
        if (idx < (q.choices?.length || 0)) {
          ev.preventDefault();
          selectedChoice = idx;
          lastQuizResult = null;
          renderReader();
        }
      } else if (ev.key === "Enter" && q) {
        if (!q.passed && selectedChoice !== null) {
          ev.preventDefault();
          submitBossQuiz(activeQuizIdx);
        } else if (q.passed) {
          const nextUnpassed = quizzes.findIndex((item) => !item.passed);
          if (nextUnpassed !== -1) {
            ev.preventDefault();
            setQuestion(nextUnpassed);
          } else if (nextId) {
            ev.preventDefault();
            selectTopic(nextId);
          }
        }
      }
    }
  });

  return { refresh, selectTopic, openRecommended, openSpeedRecall, showRoadmap, openDomain, closeChaptersDrawer, isChaptersOpen };
}
