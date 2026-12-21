// lesson-modal.js — In-place contextual Study Mode Lesson overlay (reuses rich-text.js & real .study-* classes)
import { api } from "./api.js?v=11.0";
import { el, toast, copyText, openDialog, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=11.0";
import { iconEl } from "./icons.js?v=11.0";
import { renderVisualDiagram } from "./diagrams.js?v=11.0";
import {
  appendRichText,
  appendBulletText,
  buildTable,
  makeSection,
  makeFold,
  makePre,
  makeCmdRow,
} from "./rich-text.js?v=11.0";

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
    { id: "cheatsheet", label: "Cheat sheet & YAML" },
    { id: "debug", label: "Debug & docs" },
  ];

  function handleClose() {
    if (!dialog) return;
    closeDialog(dialog);
    focusTerminal?.();
  }

  if (dialog) {
    wireDialogBackdropDismiss(dialog, handleClose);
  }
  closeBtn?.addEventListener("click", handleClose);
  xBtn?.addEventListener("click", handleClose);
  openCodexBtn?.addEventListener("click", () => {
    const tid = activeTopicId;
    if (dialog) closeDialog(dialog);
    if (tid && onOpenCodex) onOpenCodex(tid);
  });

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
      const introSec = makeSection("Mental model & why it matters");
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
            const exp = document.createElement("span");
            appendRichText(exp, ann.explanation, { copyable: true });
            li.append(hint, document.createTextNode(" — "), exp);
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
      for (const point of t.theory_points.slice(0, 4)) {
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
      const sec = makeSection("Exam cheat sheet");
      const list = document.createElement("ul");
      list.className = "study-cheats";
      const onRun = sendCommand
        ? (cmdText) => {
            sendCommand(cmdText);
            toast("Sent to active terminal", "info", 1400);
          }
        : null;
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
        li.append(label, makeCmdRow(item.command, { allowRun: Boolean(onRun), onRun }));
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
    if (titleEl) titleEl.textContent = t.title || "Topic lesson";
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
