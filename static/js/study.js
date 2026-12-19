// study.js — Study Path 3.0: Guided 6-Module Course, Visual SVG Diagrams, Annotated Worked Examples & 1-Click Live Sandbox Labs
import { api } from "./api.js?v=10.0";
import { el, toast, confirmDialog, copyText, openDialog, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=10.0";
import { iconEl } from "./icons.js?v=10.0";
import { renderDrillCard, openFsrsDrillModal, openDiagnosticModal } from "./drills.js?v=10.0";
import { renderVisualDiagram } from "./diagrams.js?v=10.0";

const DOMAIN_LABEL = {
  "Troubleshooting": "Troubleshooting",
  "Cluster Architecture, Installation & Configuration": "Cluster Architecture",
  "Services & Networking": "Services & Networking",
  "Workloads & Scheduling": "Workloads & Scheduling",
  "Storage": "Storage",
};

const STAGE_LIST = [
  { id: "theory", label: "Learn" },
  { id: "practice", label: "Guided Lab" },
  { id: "drills", label: "Drills" },
  { id: "cheatsheet", label: "Cheat sheet" },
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
  let docLookupTimer = null;
  let docLookupSecLeft = 0;
  let docLookupTopicId = null;
  const docLookupDone = new Set();
  let activeFlowIdx = 0;
  let hookAnswered = new Map();
  let topicDrillsCache = new Map();
  let stepVerifyResults = new Map();
  let sandboxStates = new Map();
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

  const drillDialog = el("study-drill-modal");
  if (drillDialog) {
    wireDialogBackdropDismiss(drillDialog, () => closeDialog(drillDialog));
    el("study-drill-close")?.addEventListener("click", () => closeDialog(drillDialog));
  }

  function appendCodeTokens(parent, text, { copyable = false } = {}) {
    const segs = String(text || "").split(/(`[^`]+`)/g);
    for (const seg of segs) {
      if (!seg) continue;
      if (seg.startsWith("`") && seg.endsWith("`") && seg.length > 2) {
        const raw = seg.slice(1, -1);
        const code = document.createElement("code");
        code.className = copyable ? "study-inline-code copyable" : "study-inline-code";
        code.textContent = raw;
        if (copyable) {
          code.title = "Click to copy";
          code.onclick = () => copyText(raw, code);
        }
        parent.appendChild(code);
      } else {
        parent.appendChild(document.createTextNode(seg));
      }
    }
  }

  function appendRichText(parent, text, { copyable = false } = {}) {
    const s = String(text || "");
    let i = 0;
    while (i < s.length) {
      if (s[i] === "`") {
        const end = s.indexOf("`", i + 1);
        if (end > i + 1) {
          appendCodeTokens(parent, s.slice(i, end + 1), { copyable });
          i = end + 1;
          continue;
        }
      }
      if (s[i] === "*" && s[i + 1] === "*") {
        let end = i + 2;
        while (end < s.length - 1) {
          if (s[end] === "`") {
            const ce = s.indexOf("`", end + 1);
            if (ce !== -1) {
              end = ce + 1;
              continue;
            }
          }
          if (s[end] === "*" && s[end + 1] === "*") break;
          end += 1;
        }
        if (end < s.length - 1 && s[end] === "*" && s[end + 1] === "*" && end > i + 2) {
          const strong = document.createElement("strong");
          strong.style.color = "var(--ink)";
          appendCodeTokens(strong, s.slice(i + 2, end), { copyable });
          parent.appendChild(strong);
          i = end + 2;
          continue;
        }
      }
      let next = s.length;
      const nb = s.indexOf("`", i);
      const ns = s.indexOf("**", i);
      if (nb !== -1) next = Math.min(next, nb);
      if (ns !== -1) next = Math.min(next, ns);
      if (next === i) next = i + 1;
      parent.appendChild(document.createTextNode(s.slice(i, next)));
      i = next;
    }
  }

  function appendBulletText(parent, point) {
    const s = String(point || "");
    const colonIdx = s.indexOf(": ");
    if (!s.startsWith("**") && colonIdx > 3 && colonIdx <= 52 && !s.slice(0, colonIdx).includes("`")) {
      const lead = `**${s.slice(0, colonIdx)}**: `;
      appendRichText(parent, lead + s.slice(colonIdx + 2), { copyable: true });
      return;
    }
    appendRichText(parent, s, { copyable: true });
  }

  function buildTable(headers, rows, caption, { copyableCols = true } = {}) {
    const wrap = document.createElement("div");
    wrap.className = "study-table-wrap";
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", caption || headers.join(", "));

    const table = document.createElement("table");
    table.className = "study-table";
    if (headers[1]) table.style.setProperty("--col-2", JSON.stringify(headers[1]));
    if (headers[2]) table.style.setProperty("--col-3", JSON.stringify(headers[2]));

    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    for (const h of headers) {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = h;
      hr.appendChild(th);
    }
    thead.appendChild(hr);

    const tbody = document.createElement("tbody");
    for (const cells of rows) {
      const tr = document.createElement("tr");
      cells.forEach((cell, cIdx) => {
        const cellEl = document.createElement(cIdx === 0 ? "th" : "td");
        if (cIdx === 0) cellEl.scope = "row";
        appendRichText(cellEl, cell, { copyable: copyableCols && cIdx > 0 });
        tr.appendChild(cellEl);
      });
      tbody.appendChild(tr);
    }
    table.append(thead, tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function isTemplateOrNodeCommand(cmdText) {
    if (/<[A-Za-z0-9_.:-]+>|\bYOUR_[A-Z0-9_]+\b|\.\.\./.test(cmdText)) return true;
    if (/^\s*(?:sudo\s+)?(?:crictl|journalctl|systemctl|kubeadm|etcdutl|etcdctl)\b/.test(cmdText)) return true;
    if (/^\s*(?:sudo\s+)?(?:vi|vim|nano)\s+\/etc\//.test(cmdText)) return true;
    return false;
  }

  function isDestructiveCommand(cmdText) {
    return /\b(delete|drain|cordon|uncordon|replace\s+--force|rm\s+-)\b/i.test(cmdText);
  }

  function makeSection(heading) {
    const sec = document.createElement("section");
    sec.className = "study-section";
    if (heading) {
      const h = document.createElement("h2");
      h.className = "study-h";
      appendCodeTokens(h, heading);
      sec.appendChild(h);
    }
    return sec;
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

    row.append(code, acts);
    row.onclick = (event) => {
      if (event.target.closest("button")) return;
      copyOnBlankClick(cmdText, row)();
    };
    return row;
  }

  function makePre(text) {
    const wrap = document.createElement("div");
    wrap.className = "study-pre-wrap";

    const pre = document.createElement("pre");
    pre.className = "study-pre";
    pre.textContent = text;
    pre.title = "Click to copy snippet";
    pre.onclick = copyOnBlankClick(text, pre);

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn sm ghost study-pre-copy";
    copyBtn.setAttribute("aria-label", "Copy snippet");
    copyBtn.title = "Copy snippet";
    copyBtn.appendChild(iconEl("copy", 13));
    copyBtn.onclick = () => copyText(text, pre);

    wrap.append(pre, copyBtn);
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
    }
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

  function renderRoadmap() {
    const ctxEl = el("spotlight-ctx");
    const titleElSpot = el("spotlight-title");
    const ctaEl = el("spotlight-cta");
    const domainSel = el("roadmap-domain-select");
    const expandBtn = el("study-expand-all");
    const modEl = el("study-roadmap-modules");
    if (!modEl || !overview) return;

    const recId = nextRecommendedForGrouping();
    const recTopic = overview.topics.find((t) => t.id === recId) || overview.topics[0] || null;

    if (ctxEl && titleElSpot && ctaEl) {
      if (recTopic) {
        const modLabel = recTopic.learning_module
          ? `Module ${recTopic.learning_module_index || 1}: ${recTopic.learning_module}`
          : (DOMAIN_LABEL[recTopic.domain] || recTopic.domain);
        ctxEl.textContent = `Up next · ${modLabel}`;
        titleElSpot.textContent = recTopic.title.replace(/`/g, "");
        ctaEl.hidden = false;
        ctaEl.onclick = () => selectTopic(recTopic.id);
      } else {
        ctxEl.textContent = "Up next";
        titleElSpot.textContent = "All topics cleared";
        ctaEl.hidden = true;
      }
    }

    if (domainSel) {
      if (domainSel.options.length <= 1 && overview.domain_shields?.length) {
        for (const sh of overview.domain_shields) {
          const short = {
            "Troubleshooting": "Troubleshooting",
            "Cluster Architecture, Installation & Configuration": "Architecture",
            "Services & Networking": "Networking",
            "Workloads & Scheduling": "Workloads",
            "Storage": "Storage",
          }[sh.domain] || sh.domain;
          const opt = document.createElement("option");
          opt.value = sh.domain;
          opt.textContent = `${short} (${sh.weight_pct}%)`;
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
      const shouldOpen = expandAllRoadmap || isFiltering || expandedRoadmapGroups.has(gKey);
      panel.open = shouldOpen;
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
          capBtn.className = `btn sm ${cap.capstone_ready ? "primary" : "ghost"}`;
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
        row.title = topic.subtitle.replace(/`/g, "");
        row.onclick = () => selectTopic(topic.id);

        const main = document.createElement("div");
        main.className = "syl-row-main";
        const num = document.createElement("span");
        num.className = "syl-num";
        num.textContent = String(studyGrouping === "guided" ? (topic.learning_order || topic.order) : topic.order).padStart(2, "0");
        const cTitle = document.createElement("span");
        cTitle.className = "syl-topic-title";
        cTitle.textContent = topic.title.replace(/`/g, "");
        main.append(num, cTitle);

        const meta = document.createElement("div");
        meta.className = "syl-row-meta";

        if (!cleared && topic.id === recId) {
          const nextTag = document.createElement("span");
          nextTag.className = "syl-next-tag";
          nextTag.textContent = "Next";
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

        const statusCell = document.createElement("span");
        statusCell.className = "syl-status-cell";
        if (cleared) {
          const done = document.createElement("span");
          done.className = "syl-done-text";
          done.append(iconEl("check", 12), document.createTextNode(p.tested_out ? "Tested out" : "Done"));
          statusCell.appendChild(done);
        } else if (doneStages > 0) {
          const strip = document.createElement("div");
          strip.className = "syl-stage-bar";
          strip.title = `Stages: ${doneStages}/5 (Learn, Guided Lab, Drills, Cheat sheet, Quiz)`;
          flags.forEach((f) => {
            const seg = document.createElement("span");
            seg.className = "syl-stage-seg" + (f ? " done" : "");
            strip.appendChild(seg);
          });
          statusCell.appendChild(strip);
        } else {
          statusCell.textContent = `${topic.estimated_minutes}m`;
        }

        meta.appendChild(statusCell);
        row.append(main, meta);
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
    if (!status) return;
    const bits = [`${overview.rank.level}`];
    if (overview.drills_due_total > 0) bits.push(`${overview.drills_due_total} due`);
    else bits.push(`Today ${overview.today_completed}/${overview.daily_goal}`);
    if (overview.streak_days > 0) bits.push(`${overview.streak_days}d`);
    status.textContent = bits.join(" · ");
    status.title = `${overview.rank.level} ${overview.rank.title} · ${overview.total_xp} XP · ${overview.passed_questions}/${overview.total_questions} quizzes`;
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
        const displayNum = studyGrouping === "guided" ? (topic.learning_order || topic.order) : topic.order;
        num.textContent = String(displayNum).padStart(2, "0");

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
        } else if (topic.lab_verified) {
          const dot = document.createElement("span");
          dot.className = "study-topic-badge lab";
          dot.title = "Verified on cluster";
          row.appendChild(dot);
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
          capBtn.title = `Timed ${cap.recommended_count}-scenario Exam Mode checkpoint for ${cap.title}`;
          const capNum = document.createElement("span");
          capNum.className = "study-topic-num";
          capNum.textContent = "★";
          const capTitle = document.createElement("span");
          capTitle.className = "study-topic-title";
          capTitle.textContent = `Module ${cap.index} Capstone (Exam)`;
          const capBadge = document.createElement("span");
          capBadge.className = "study-topic-badge" + (cap.capstone_ready ? " next" : "");
          capBadge.textContent = `${cap.labs_verified}/${cap.topics_total} labs`;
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
      toast(`Started Module ${capstone.index} Timed Capstone (${capstone.recommended_count || 3} scenarios, Exam Mode)`, "success");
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

  function renderProblemHook(body, t) {
    const hook = t.problem_hook;
    if (!hook) return;
    const savedChoice = hookAnswered.get(t.id);

    const box = document.createElement("section");
    box.className = "study-hook";
    const head = document.createElement("div");
    head.className = "study-hook-head";
    head.append(iconEl("zap", 14), document.createTextNode("Problem-First Challenge (30s Warm-Up)"));
    const sym = document.createElement("p");
    sym.className = "study-hook-sym";
    appendRichText(sym, hook.symptom);
    const prm = document.createElement("p");
    prm.className = "study-text";
    prm.textContent = hook.prompt;

    const opts = document.createElement("div");
    opts.className = "study-quiz-choices";
    (hook.options || []).forEach((optText, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "study-quiz-choice";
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

    box.append(head, sym, prm, opts);
    if (savedChoice !== undefined) {
      box.appendChild(makeVerdict(savedChoice === hook.correct_index, hook.insight, savedChoice === hook.correct_index ? "Sharp diagnosis" : "Key takeaway"));
    }
    body.appendChild(box);
  }

  function renderInteractiveFlow(body, t) {
    const nodes = t.flow_nodes || [];
    if (!nodes.length) return;
    const sec = makeSection("Interactive architecture flow (click a stage)");

    const byBranch = new Map();
    nodes.forEach((n, globalIdx) => {
      if (!byBranch.has(n.branch)) byBranch.set(n.branch, []);
      byBranch.get(n.branch).push({ ...n, globalIdx });
    });

    const list = document.createElement("div");
    list.className = "study-flow-list";
    const safeIdx = Math.min(Math.max(0, activeFlowIdx), nodes.length - 1);

    const inspector = document.createElement("div");
    inspector.className = "study-flow-inspector";

    const updateInspector = (idx) => {
      activeFlowIdx = idx;
      const cur = nodes[idx];
      list.querySelectorAll(".study-flow-node.interactive").forEach((elNode) => {
        elNode.classList.toggle("active", Number(elNode.dataset.idx) === idx);
      });
      inspector.innerHTML = "";
      const ih = document.createElement("div");
      ih.className = "study-flow-inspector-head";
      ih.textContent = `Stage ${idx + 1}/${nodes.length}: ${cur.label}`;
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
          arr.textContent = "→";
          strip.appendChild(arr);
        }
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "study-flow-node interactive" + (item.globalIdx === safeIdx ? " active" : "");
        btn.dataset.idx = String(item.globalIdx);
        btn.textContent = item.label;
        btn.onclick = () => updateInspector(item.globalIdx);
        strip.appendChild(btn);
      });
      list.appendChild(strip);
    }

    sec.append(list, inspector);
    updateInspector(safeIdx);
    body.appendChild(sec);
  }

  function renderConcept(body, t) {
    if (t.problem_hook) {
      const hookHost = document.createElement("div");
      renderProblemHook(hookHost, t);
      if (hookHost.firstElementChild) {
        body.appendChild(makeFold("Quick warm-up before reading (Productive Failure)", "30s", hookHost.firstElementChild, {
          defaultOpen: true,
        }));
      }
    }

    const lesson = t.lesson;
    if (lesson?.why_it_exists) {
      const introSec = makeSection("Why this exists & mental model");
      const why = document.createElement("p");
      why.className = "study-lead";
      appendRichText(why, lesson.why_it_exists, { copyable: true });
      introSec.appendChild(why);

      if (lesson.mental_model) {
        const mm = document.createElement("aside");
        mm.className = "lesson-mental-model";
        const lbl = document.createElement("strong");
        lbl.textContent = "Mental model: ";
        mm.appendChild(lbl);
        appendRichText(mm, lesson.mental_model, { copyable: true });
        introSec.appendChild(mm);
      }
      body.appendChild(introSec);
    } else {
      const lead = document.createElement("p");
      lead.className = "study-lead";
      appendRichText(lead, t.summary, { copyable: true });
      body.appendChild(lead);
    }

    if (lesson?.building_blocks?.length) {
      const bbSec = makeSection("Building blocks");
      const grid = document.createElement("div");
      grid.className = "lesson-blocks-grid";
      for (const b of lesson.building_blocks) {
        const item = document.createElement("div");
        item.className = "lesson-block";
        const term = document.createElement("div");
        term.className = "lesson-block-term";
        appendRichText(term, b.term);
        const role = document.createElement("p");
        role.className = "lesson-block-role";
        appendRichText(role, b.role, { copyable: true });
        item.append(term, role);
        if (b.example) {
          const ex = document.createElement("div");
          ex.className = "lesson-block-ex";
          appendRichText(ex, b.example, { copyable: true });
          item.appendChild(ex);
        }
        grid.appendChild(item);
      }
      bbSec.appendChild(grid);
      body.appendChild(bbSec);
    }

    if (lesson?.diagram) {
      const dgSec = makeSection("Interactive visual walkthrough");
      const slot = document.createElement("div");
      renderVisualDiagram(slot, lesson.diagram);
      dgSec.appendChild(slot);
      body.appendChild(dgSec);
    } else if (t.flow_nodes?.length) {
      renderInteractiveFlow(body, t);
    }

    if (lesson?.worked_example?.snippets?.length) {
      const we = lesson.worked_example;
      const weSec = makeSection(`Worked example: ${we.title}`);
      if (we.scenario) {
        const sc = document.createElement("p");
        sc.className = "study-text";
        appendRichText(sc, we.scenario, { copyable: true });
        weSec.appendChild(sc);
      }
      for (const snip of we.snippets) {
        const card = document.createElement("div");
        card.className = "worked-snippet";
        if (snip.label) {
          const lbl = document.createElement("div");
          lbl.className = "worked-snippet-label";
          appendRichText(lbl, snip.label);
          card.appendChild(lbl);
        }
        card.appendChild(makePre(snip.code));
        if (snip.annotations?.length) {
          const ol = document.createElement("ol");
          ol.className = "worked-annotations";
          for (const ann of snip.annotations) {
            const li = document.createElement("li");
            const hint = document.createElement("code");
            hint.className = "study-inline-code";
            hint.textContent = ann.line_hint;
            const sep = document.createTextNode(" — ");
            const exp = document.createElement("span");
            appendRichText(exp, ann.explanation, { copyable: true });
            li.append(hint, sep, exp);
            ol.appendChild(li);
          }
          card.appendChild(ol);
        }
        weSec.appendChild(card);
      }
      body.appendChild(weSec);
    }

    if (t.theory_points?.length) {
      const sec = makeSection(expressMode ? "Core exam rules (Express)" : "Key exam rules");
      const pts = t.theory_points;
      const visiblePts = expressMode ? pts.slice(0, 3) : pts;
      const ul = document.createElement("ul");
      ul.className = "study-bullets";
      for (const point of visiblePts) {
        const li = document.createElement("li");
        appendBulletText(li, point);
        ul.appendChild(li);
      }
      sec.appendChild(ul);
      if (expressMode && pts.length > 3) {
        const extraUl = document.createElement("ul");
        extraUl.className = "study-bullets";
        for (const point of pts.slice(3)) {
          const li = document.createElement("li");
          appendBulletText(li, point);
          extraUl.appendChild(li);
        }
        sec.appendChild(makeFold("Deep-dive exam details", `${pts.length - 3} more`, extraUl));
      }
      body.appendChild(sec);
    }

    if (t.exam_trap) {
      const trap = document.createElement("aside");
      trap.className = "study-trap";
      trap.appendChild(iconEl("alertTriangle", 16));
      const trapText = document.createElement("div");
      const trapTitle = document.createElement("strong");
      trapTitle.textContent = "Exam trap: ";
      trapText.appendChild(trapTitle);
      appendRichText(trapText, t.exam_trap, { copyable: true });
      trap.appendChild(trapText);
      body.appendChild(trap);
    }

    if (t.decision_matrix?.length) {
      body.appendChild(makeFold(
        "Decision matrix",
        `${t.decision_matrix.length} comparisons`,
        buildTable(
          ["Concept", "Behavior", "When to use"],
          t.decision_matrix.map((r) => [r.concept, r.behavior, r.when_to_use]),
          "Decision matrix",
        ),
        { defaultOpen: !expressMode },
      ));
    }

    if (t.docs_links?.length) {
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
        search.title = "Copy search term for the PSI exam browser";
        search.append(document.createTextNode("PSI: "));
        const code = document.createElement("code");
        code.textContent = d.exam_search_term;
        search.appendChild(code);
        search.onclick = () => copyText(d.exam_search_term, search);
        li.append(a, search);
        docsList.appendChild(li);
      }
      body.appendChild(makeFold("Official docs & PSI search terms", `${t.docs_links.length} links`, docsList));
    }
  }

  async function ensureTopicDrills(topicId) {
    if (topicDrillsCache.has(topicId)) return topicDrillsCache.get(topicId);
    const data = await api(`/api/study/topics/${encodeURIComponent(topicId)}/drills`);
    topicDrillsCache.set(topicId, data);
    return data;
  }

  function renderDrills(body, t) {
    const topInfo = document.createElement("p");
    topInfo.className = "study-lead";
    topInfo.textContent = "Active production micro-drills: complete commands from memory, assemble sequences, hunt YAML bugs, and triage symptoms in 15s.";
    body.appendChild(topInfo);

    const mount = document.createElement("div");
    mount.className = "stack";
    mount.textContent = "Loading active drills…";
    body.appendChild(mount);

    ensureTopicDrills(t.id).then((payload) => {
      if (activeTopicId !== t.id || activeStage !== "drills") return;
      mount.innerHTML = "";
      for (const card of payload.cards || []) {
        const slot = document.createElement("div");
        mount.appendChild(slot);
        renderDrillCard(slot, card, {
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
      }
    }).catch((err) => {
      mount.textContent = `Could not load drills: ${err.message}`;
    });
  }

  function renderPractice(body, t) {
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
      h.textContent = sb.mode === "inspect" ? "Live Cluster Inspection Lab" : "Isolated Cluster Sandbox Lab";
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
      dockBtn.append(iconEl("terminal", 13), document.createTextNode(isTerminalDocked?.() ? "Hide Terminal" : "Open Terminal"));
      dockBtn.onclick = () => {
        toggleTerminalDock?.();
        renderReader();
      };

      const fadeBtn = document.createElement("button");
      fadeBtn.type = "button";
      fadeBtn.className = practiceFadeMode === "shown" ? "btn sm ghost" : "btn sm primary";
      const fadeLabel = practiceFadeMode === "progressive"
        ? "Fade: Progressive"
        : practiceFadeMode === "hidden"
          ? "Fade: All Hidden"
          : "Fade: All Shown";
      fadeBtn.textContent = fadeLabel;
      fadeBtn.title = "Cycle command scaffolding: Progressive (1 shown, 2 hint, 3+ hidden) → All Hidden → All Shown";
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
    timeline.className = "study-timeline";

    const tasks = sb?.tasks?.length ? sb.tasks : t.practice_steps;
    const isSandboxMode = Boolean(sb?.tasks?.length);

    tasks.forEach((step, idx) => {
      const sec = document.createElement("section");
      sec.className = "study-step";

      const head = document.createElement("h2");
      head.className = "study-step-title";
      const num = document.createElement("span");
      num.className = "study-step-num";
      num.textContent = String(idx + 1);
      head.appendChild(num);
      appendRichText(head, step.title);
      if (verifiedSet.has(idx)) {
        const vb = document.createElement("span");
        vb.className = "study-step-verified";
        vb.textContent = "✓ Verified";
        head.appendChild(vb);
      }
      sec.appendChild(head);

      if (step.goal) {
        const gl = document.createElement("p");
        gl.className = "study-text";
        const strong = document.createElement("strong");
        strong.textContent = "Goal: ";
        gl.appendChild(strong);
        appendRichText(gl, step.goal, { copyable: true });
        sec.appendChild(gl);
      }

      const exp = document.createElement("p");
      exp.className = "study-expected";
      appendRichText(exp, step.explanation, { copyable: true });
      sec.appendChild(exp);

      const stepKey = `${t.id}:${idx}`;
      const isRevealed = revealedPracticeSteps.has(stepKey);
      const shouldHide = !isRevealed && (
        practiceFadeMode === "hidden" ||
        (practiceFadeMode === "progressive" && idx >= 1)
      );
      if (shouldHide) {
        const hiddenBox = document.createElement("div");
        hiddenBox.className = "study-expected";
        const hintP = document.createElement("span");
        if (practiceFadeMode === "progressive" && idx === 1) {
          const prefix = String(step.command || "").trim().split(/\s+/).slice(0, 3).join(" ");
          hintP.textContent = `Partial recall — starts with: \`${prefix} …\` `;
        } else {
          hintP.textContent = "Command hidden for recall — run from memory in the docked terminal, then click Verify Step. ";
        }
        const revBtn = document.createElement("button");
        revBtn.type = "button";
        revBtn.className = "btn sm ghost";
        revBtn.textContent = "Reveal command";
        revBtn.onclick = () => {
          revealedPracticeSteps.add(stepKey);
          renderReader();
        };
        hiddenBox.append(hintP, revBtn);
        sec.appendChild(hiddenBox);
      } else {
        sec.appendChild(makeCmdRow(step.command, { allowRun: true }));
      }
      if (step.yaml_snippet) sec.appendChild(makeFold("YAML equivalent", "", makePre(step.yaml_snippet)));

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
            toast("Step verified live!", "success");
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
      } else if (verifiedSet.has(idx) && step.takeaway) {
        const tk = document.createElement("p");
        tk.className = "study-expected";
        const st = document.createElement("strong");
        st.textContent = "Takeaway: ";
        tk.appendChild(st);
        appendRichText(tk, step.takeaway);
        verify.appendChild(tk);
      }
      sec.appendChild(verify);
      timeline.appendChild(sec);
    });
    body.appendChild(timeline);

    if (t.doc_lookup_challenge) {
      const dlc = t.doc_lookup_challenge;
      const dlcSec = makeSection("PSI Doc Lookup Drill (90s)");
      const dlcPrompt = document.createElement("p");
      dlcPrompt.className = "study-text";
      appendRichText(dlcPrompt, dlc.prompt);
      dlcSec.appendChild(dlcPrompt);

      const dlcBar = document.createElement("div");
      dlcBar.className = "sandbox-actions";

      const searchBtn = document.createElement("button");
      searchBtn.type = "button";
      searchBtn.className = "study-doc-search";
      searchBtn.title = "Copy search term for kubernetes.io/docs";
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
      timerBtn.textContent = docLookupDone.has(t.id)
        ? "✓ Completed (<90s)"
        : isRunningHere
          ? `Done! (${docLookupSecLeft}s left)`
          : `Start ${dlc.target_seconds}s Timer`;
      timerBtn.onclick = () => {
        if (docLookupTimer && docLookupTopicId === t.id) {
          clearInterval(docLookupTimer);
          docLookupTimer = null;
          docLookupTopicId = null;
          docLookupDone.add(t.id);
          toast(`Doc lookup completed with ${docLookupSecLeft}s remaining!`, "success");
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
            toast("90s up — practice locating this doc page faster for the PSI exam.", "error");
          }
          if (activeTopic?.id === t.id && activeStage === "practice") renderReader();
        }, 1000);
        renderReader();
      };

      dlcBar.append(searchBtn, docLink, timerBtn);
      dlcSec.appendChild(dlcBar);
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
      const sec = makeSection("Prove it blind in Arena");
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
          ? `${arch.status.replace("_", " ")} · `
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
          action.title = "Generate a lab with AI in Scenario Studio";
          action.onclick = () => launchGenerateLab(arch.id);
        }

        li.append(info, meta, action);
        list.appendChild(li);
      }
      sec.appendChild(list);
      body.appendChild(sec);
    }
  }

  function renderCheatsheet(body, t) {
    const list = document.createElement("ul");
    list.className = "study-cheats";
    for (const item of t.cheatsheet) {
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

      li.append(label, makeCmdRow(item.command));
      list.appendChild(li);
    }
    body.appendChild(list);

    if (t.yaml_template) {
      body.appendChild(makeFold("Exam-ready YAML & command skeleton", "Click snippet to copy", makePre(t.yaml_template), { defaultOpen: true }));
    }
  }

  function renderQuiz(body, t) {
    const quizzes = t.quizzes?.length ? t.quizzes : [t.quiz];
    if (activeQuizIdx < 0 || activeQuizIdx >= quizzes.length) activeQuizIdx = 0;
    const q = quizzes[activeQuizIdx];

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
    const activeTab = el(`study-tab-${activeStage}`);
    if (activeTab && tabsEl.scrollWidth > tabsEl.clientWidth) {
      const left = activeTab.offsetLeft - tabsEl.clientWidth / 2 + activeTab.offsetWidth / 2;
      tabsEl.scrollLeft = Math.max(0, left);
    }
  }

  function renderStageBody() {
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
      back.textContent = `← ${prevStage.label}`;
      back.onclick = () => setStage(prevStage.id);
      left.appendChild(back);
    }

    const t = activeTopic;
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
          skipBtn.textContent = "Skip lab (no cluster) →";
          skipBtn.onclick = async () => {
            const ok = await confirmDialog(
              "Mark Guided Lab complete without verifying?",
              "For best CKA retention, verify all steps on a live cluster. Skip only if you do not have a cluster running.",
            );
            if (ok) markStageAndAdvance(activeStage, nextStage.id);
          };
          const gateBtn = makeCta(`Verify steps (${verifiedSet.size}/${tasks.length}) to complete`, () => {
            const firstUnverified = tasks.findIndex((_, i) => !verifiedSet.has(i));
            const stepEls = document.querySelectorAll(".study-step");
            stepEls[firstUnverified]?.scrollIntoView({ behavior: "smooth", block: "center" });
            toast(`Verify step ${firstUnverified + 1} on the cluster to unlock completion.`, "info");
          });
          cta.append(skipBtn, gateBtn);
          return;
        }
      }
      const ctaBtn = makeCta(`Continue to ${nextStage.label} →`, () => {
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
      cta.appendChild(makeCta("Next question →", () => setQuestion(nextUnpassed)));
    } else if (navPn.nextId) {
      cta.appendChild(makeCta("Next topic →", () => selectTopic(navPn.nextId)));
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
      testBtn.textContent = tested ? "Tested out ✓" : "Test out";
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
      const parts = [
        studyGrouping === "guided" && t.learning_module
          ? `Module ${t.learning_module_index}: ${t.learning_module}`
          : `${DOMAIN_LABEL[t.domain] || t.domain}${shield ? ` (${shield.weight_pct}%)` : ""}`,
        `#${String(displayNum).padStart(2, "0")}`,
        t.pareto_critical ? "Pareto 80/20" : t.exam_frequency,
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
    activeTopicId = topicId;
    activeFlowIdx = 0;
    setViewMode("lesson");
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
      toast(nextTrack === "pareto" ? "Pareto 80/20 Fast-Track active" : "Showing all 40 topics");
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
        }).catch(() => {});
      },
    });
  }

  function openRecommended() {
    if (overview?.recommended_topic_id) {
      selectTopic(overview.recommended_topic_id);
    } else {
      refresh();
    }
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
    toast("Guided Learning Path order active");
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
    toast("Grouped by CNCF Exam Domains");
  });
  el("study-track-pareto")?.addEventListener("click", () => switchTrack("pareto"));
  el("study-track-full")?.addEventListener("click", () => switchTrack("full"));
  el("study-diag-btn")?.addEventListener("click", () => openDiagnosticModal({ onFinished: () => refresh() }));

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
      toast(nextVal ? "Topic marked Tested Out" : "Test-Out cleared", "success");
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

  const drillBtn = el("study-drill-btn");
  if (drillBtn) {
    drillBtn.prepend(iconEl("zap", 13));
    drillBtn.onclick = openSpeedRecall;
  }
  if (el("study-sprint-btn")) el("study-sprint-btn").onclick = toggleSprint;
  renderSprintButton();

  document.addEventListener("keydown", (ev) => {
    if (!el("view-study")?.classList.contains("active")) return;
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
    }
  });

  return { refresh, selectTopic, openRecommended, openSpeedRecall, showRoadmap, openDomain, closeChaptersDrawer, isChaptersOpen };
}
