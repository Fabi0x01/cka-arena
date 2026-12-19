// lesson-modal.js — In-place contextual Study Mode Lesson overlay for the active Arena question
import { api } from "./api.js?v=10.0";
import { el, toast, copyText, openDialog, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=10.0";
import { iconEl } from "./icons.js?v=10.0";
import { renderVisualDiagram } from "./diagrams.js?v=10.0";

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

function makeSection(titleText) {
  const sec = document.createElement("section");
  sec.className = "study-sec";
  if (titleText) {
    const h = document.createElement("h3");
    h.className = "study-sec-title";
    h.textContent = titleText;
    sec.appendChild(h);
  }
  return sec;
}

function makeFold(summaryText, badgeText, contentNode, { defaultOpen = false } = {}) {
  const det = document.createElement("details");
  det.className = "study-fold";
  if (defaultOpen) det.open = true;
  const sum = document.createElement("summary");
  sum.className = "study-fold-sum";
  const lbl = document.createElement("span");
  lbl.textContent = summaryText;
  sum.appendChild(lbl);
  if (badgeText) {
    const badge = document.createElement("span");
    badge.className = "study-fold-badge";
    badge.textContent = badgeText;
    sum.appendChild(badge);
  }
  const body = document.createElement("div");
  body.className = "study-fold-body";
  body.appendChild(contentNode);
  det.append(sum, body);
  return det;
}

function makePre(codeText) {
  const wrap = document.createElement("div");
  wrap.className = "study-pre-wrap";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn sm ghost study-pre-copy";
  btn.append(iconEl("copy", 12), document.createTextNode("Copy"));
  btn.onclick = () => copyText(codeText, btn);
  const pre = document.createElement("pre");
  pre.className = "study-pre";
  pre.textContent = codeText;
  wrap.append(btn, pre);
  return wrap;
}

function buildTable(headers, rows, caption) {
  const wrap = document.createElement("div");
  wrap.className = "study-table-wrap";
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", caption || headers.join(", "));
  const table = document.createElement("table");
  table.className = "study-table";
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
      appendRichText(cellEl, cell, { copyable: cIdx > 0 });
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

export function initLessonModal({ onOpenCodex, sendCommand, focusTerminal }) {
  const dialog = el("workspace-lesson-modal");
  const titleEl = el("lesson-modal-title");
  const metaEl = el("lesson-modal-meta");
  const subEl = el("lesson-modal-sub");
  const topicsEl = el("lesson-modal-topics");
  const tabsEl = el("lesson-modal-tabs");
  const bodyEl = el("lesson-modal-body");
  const closeBtn = el("lesson-modal-close");
  const xBtn = el("lesson-modal-x");
  const openCodexBtn = el("lesson-modal-open-codex");

  const topicCache = new Map();
  let currentTopics = [];
  let activeTopicId = null;
  let activeTab = "lesson";

  const TAB_DEFS = [
    { id: "lesson", label: "Lesson" },
    { id: "cheatsheet", label: "Cheat Sheet & YAML" },
    { id: "debug", label: "Debug & Docs" },
  ];

  function handleClose() {
    if (!dialog) return;
    closeDialog(dialog);
    focusTerminal?.();
  }

  if (dialog) {
    wireDialogBackdropDismiss(dialog, handleClose);
    dialog.addEventListener("cancel", () => focusTerminal?.());
  }
  closeBtn?.addEventListener("click", handleClose);
  xBtn?.addEventListener("click", handleClose);
  openCodexBtn?.addEventListener("click", () => {
    const tid = activeTopicId;
    if (dialog) closeDialog(dialog);
    if (tid && onOpenCodex) onOpenCodex(tid);
  });

  function makeCmdRow(cmdText, { allowRun = false } = {}) {
    const row = document.createElement("div");
    row.className = "study-cmd-row";
    const code = document.createElement("code");
    code.className = "study-cmd-code";
    code.textContent = cmdText;
    code.title = "Click to copy";
    code.onclick = () => copyText(cmdText, code);

    const actions = document.createElement("div");
    actions.className = "study-cmd-actions";
    const cp = document.createElement("button");
    cp.type = "button";
    cp.className = "btn sm ghost";
    cp.append(iconEl("copy", 12), document.createTextNode("Copy"));
    cp.onclick = () => copyText(cmdText, cp);
    actions.appendChild(cp);

    const canRun = allowRun && sendCommand && !isTemplateOrNodeCommand(cmdText) && !isDestructiveCommand(cmdText);
    if (canRun) {
      const run = document.createElement("button");
      run.type = "button";
      run.className = "btn sm";
      run.append(iconEl("play", 11), document.createTextNode("Run"));
      run.title = "Send command to active terminal";
      run.onclick = () => {
        sendCommand(cmdText);
        toast("Sent to active terminal", "info", 1400);
      };
      actions.appendChild(run);
    }

    row.append(code, actions);
    return row;
  }

  function renderTopicSwitcher() {
    if (!topicsEl) return;
    topicsEl.innerHTML = "";
    if (currentTopics.length <= 1) {
      topicsEl.hidden = true;
      return;
    }
    topicsEl.hidden = false;
    for (const item of currentTopics) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lesson-topic-pill" + (item.id === activeTopicId ? " on" : "");
      btn.textContent = item.title;
      btn.title = item.subtitle || item.domain;
      btn.onclick = () => loadAndRenderTopic(item.id);
      topicsEl.appendChild(btn);
    }
  }

  function renderTabs() {
    if (!tabsEl) return;
    tabsEl.innerHTML = "";
    for (const tab of TAB_DEFS) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "subtab" + (activeTab === tab.id ? " on" : "");
      btn.textContent = tab.label;
      btn.onclick = () => {
        activeTab = tab.id;
        renderTabs();
        const cached = topicCache.get(activeTopicId);
        if (cached) renderTopicBody(cached);
      };
      tabsEl.appendChild(btn);
    }
  }

  function renderLessonTab(t) {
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
      bodyEl.appendChild(introSec);
    } else if (t.summary) {
      const lead = document.createElement("p");
      lead.className = "study-lead";
      appendRichText(lead, t.summary, { copyable: true });
      bodyEl.appendChild(lead);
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
      bodyEl.appendChild(bbSec);
    }

    if (lesson?.diagram) {
      const dgSec = makeSection("Interactive visual walkthrough");
      const slot = document.createElement("div");
      renderVisualDiagram(slot, lesson.diagram);
      dgSec.appendChild(slot);
      bodyEl.appendChild(dgSec);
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
      bodyEl.appendChild(weSec);
    }

    if (t.theory_points?.length) {
      const sec = makeSection("Key exam rules");
      const ul = document.createElement("ul");
      ul.className = "study-bullets";
      for (const point of t.theory_points) {
        const li = document.createElement("li");
        appendBulletText(li, point);
        ul.appendChild(li);
      }
      sec.appendChild(ul);
      bodyEl.appendChild(sec);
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
      bodyEl.appendChild(trap);
    }

    if (t.decision_matrix?.length) {
      bodyEl.appendChild(makeFold(
        "Decision matrix",
        `${t.decision_matrix.length} comparisons`,
        buildTable(
          ["Concept", "Behavior", "When to use"],
          t.decision_matrix.map((r) => [r.concept, r.behavior, r.when_to_use]),
          "Decision matrix",
        ),
      ));
    }
  }

  function renderCheatsheetTab(t) {
    if (t.cheatsheet?.length) {
      const sec = makeSection("Exam Cheat Sheet");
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
        li.append(label, makeCmdRow(item.command, { allowRun: true }));
        list.appendChild(li);
      }
      sec.appendChild(list);
      bodyEl.appendChild(sec);
    }

    if (t.yaml_template) {
      bodyEl.appendChild(makeFold(
        "Exam-ready YAML & command skeleton",
        "Click Copy to reuse",
        makePre(t.yaml_template),
        { defaultOpen: true },
      ));
    }
  }

  function renderDebugTab(t) {
    if (t.debug_playbook?.length) {
      const sec = makeSection("Troubleshooting playbook");
      sec.appendChild(buildTable(
        ["Symptom", "Root cause", "Fast fix"],
        t.debug_playbook.map((r) => [r.symptom, r.cause, r.fix]),
        "Troubleshooting playbook",
      ));
      bodyEl.appendChild(sec);
    }

    if (t.docs_links?.length) {
      const sec = makeSection("Official docs & PSI search terms");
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
      sec.appendChild(docsList);
      bodyEl.appendChild(sec);
    }
  }

  function renderTopicBody(t) {
    if (!bodyEl) return;
    bodyEl.innerHTML = "";
    bodyEl.scrollTop = 0;
    if (titleEl) titleEl.textContent = t.title || "Topic Lesson";
    if (subEl) subEl.textContent = t.subtitle || "";
    if (metaEl) metaEl.textContent = `${t.domain} · ${t.exam_frequency || "Exam"} · ~${t.estimated_minutes || 6}m`;

    if (activeTab === "cheatsheet") {
      renderCheatsheetTab(t);
    } else if (activeTab === "debug") {
      renderDebugTab(t);
    } else {
      renderLessonTab(t);
    }
  }

  async function loadAndRenderTopic(topicId) {
    if (!topicId || !bodyEl) return;
    activeTopicId = topicId;
    renderTopicSwitcher();
    renderTabs();

    const cached = topicCache.get(topicId);
    if (cached) {
      renderTopicBody(cached);
      return;
    }

    const preview = currentTopics.find((item) => item.id === topicId);
    if (titleEl && preview?.title) titleEl.textContent = preview.title;
    if (subEl) subEl.textContent = preview?.subtitle || "";
    if (metaEl && preview?.domain) metaEl.textContent = preview.domain;
    bodyEl.innerHTML = "";
    const loadingRow = document.createElement("div");
    loadingRow.className = "row";
    loadingRow.textContent = "Loading lesson…";
    bodyEl.appendChild(loadingRow);

    try {
      const data = await api(`/api/study/topics/${encodeURIComponent(topicId)}`);
      topicCache.set(topicId, data);
      if (activeTopicId === topicId) {
        renderTopicBody(data);
      }
    } catch (err) {
      bodyEl.innerHTML = "";
      const errRow = document.createElement("div");
      errRow.className = "row";
      errRow.textContent = err?.message || "Failed to load lesson.";
      bodyEl.appendChild(errRow);
    }
  }

  function open(topics, initialTopicId = null) {
    if (!dialog || !topics?.length) return;
    currentTopics = topics;
    activeTab = "lesson";
    const targetId = initialTopicId && topics.some((t) => t.id === initialTopicId)
      ? initialTopicId
      : topics[0].id;
    openDialog(dialog);
    loadAndRenderTopic(targetId);
  }

  return { open, close: handleClose };
}
