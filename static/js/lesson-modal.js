// lesson-modal.js — In-place contextual Study Mode Lesson overlay reusing shared interactive lesson-blocks.js
import { api } from "./api.js?v=12.0";
import { el, toast, openDialog, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";
import { renderVisualDiagram } from "./diagrams.js?v=12.0";
import { appendRichText } from "./rich-text.js?v=12.0";
import {
  renderMentalModelHero,
  renderBuildingBlocksExplorer,
  renderDecisionExplorer,
  renderAnnotatedCodeInspector,
  renderSymptomCards,
  renderDocsStrip,
  renderCheatsheetContent,
  renderHighlightedCodeBlock,
  renderInteractiveFlowFallback,
} from "./lesson-blocks.js?v=12.0";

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
  let activeTab = "visual";
  let cleanupDiagram = null;

  const TAB_DEFS = [
    { id: "visual", label: "Visual & model" },
    { id: "code", label: "YAML & code" },
    { id: "commands", label: "Commands" },
    { id: "troubleshoot", label: "Troubleshoot" },
  ];

  function stopDiagram() {
    if (cleanupDiagram) {
      try { cleanupDiagram(); } catch { /* noop */ }
      cleanupDiagram = null;
    }
  }

  function handleClose() {
    stopDiagram();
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
    stopDiagram();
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

  function onRunCmd(cmdText) {
    if (!sendCommand) return;
    sendCommand(cmdText);
    toast("Sent to active terminal", "info", 1400);
  }

  function renderVisualTab(t) {
    bodyEl.appendChild(renderMentalModelHero(t));
    if (t.lesson?.diagram) {
      const dgSlot = document.createElement("div");
      cleanupDiagram = renderVisualDiagram(dgSlot, t.lesson.diagram);
      bodyEl.appendChild(dgSlot);
    } else if (t.flow_nodes?.length) {
      bodyEl.appendChild(renderInteractiveFlowFallback(t.flow_nodes, {
        onRun: sendCommand ? onRunCmd : null,
      }));
    }
    if (t.lesson?.building_blocks?.length) {
      bodyEl.appendChild(renderBuildingBlocksExplorer(t.lesson.building_blocks));
    }
  }

  function renderCodeTab(t) {
    if (t.lesson?.worked_example?.snippets?.length) {
      bodyEl.appendChild(renderAnnotatedCodeInspector(t.lesson.worked_example, {
        onRun: sendCommand ? onRunCmd : null,
      }));
    }
    if (t.yaml_template) {
      bodyEl.appendChild(renderHighlightedCodeBlock(t.yaml_template, { label: "Exam-ready YAML skeleton" }));
    }
  }

  function renderCommandsTab(t) {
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
    bodyEl.appendChild(renderCheatsheetContent(t, {
      allowRun: Boolean(sendCommand),
      onRun: onRunCmd,
    }));
  }

  function renderTroubleshootTab(t) {
    if (t.debug_playbook?.length) {
      const sec = document.createElement("section");
      sec.className = "study-section";
      const h = document.createElement("h2");
      h.className = "study-h";
      h.textContent = "Symptom → fix troubleshooter";
      sec.append(h, renderSymptomCards(t.debug_playbook));
      bodyEl.appendChild(sec);
    }
    if (t.decision_matrix?.length) {
      bodyEl.appendChild(renderDecisionExplorer(t.decision_matrix));
    }
    if (t.docs_links?.length) {
      const sec = document.createElement("section");
      sec.className = "study-section";
      const h = document.createElement("h2");
      h.className = "study-h";
      h.textContent = "Official exam docs";
      sec.append(h, renderDocsStrip(t.docs_links));
      bodyEl.appendChild(sec);
    }
  }

  function renderTopicBody(t) {
    stopDiagram();
    if (!bodyEl) return;
    bodyEl.innerHTML = "";
    bodyEl.scrollTop = 0;
    if (titleEl) titleEl.textContent = t.title || "Topic lesson";
    if (subEl) subEl.textContent = t.subtitle || "";
    if (metaEl) metaEl.textContent = `${t.domain} · ${t.exam_frequency || "Exam"} · ~${t.estimated_minutes || 6}m`;

    if (activeTab === "code") renderCodeTab(t);
    else if (activeTab === "commands") renderCommandsTab(t);
    else if (activeTab === "troubleshoot") renderTroubleshootTab(t);
    else renderVisualTab(t);
  }

  async function loadAndRenderTopic(topicId) {
    if (!topicId || !bodyEl) return;
    stopDiagram();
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
    activeTab = "visual";
    const targetId = initialTopicId && topics.some((t) => t.id === initialTopicId)
      ? initialTopicId
      : topics[0].id;
    openDialog(dialog);
    loadAndRenderTopic(targetId);
  }

  return { open, close: handleClose };
}
