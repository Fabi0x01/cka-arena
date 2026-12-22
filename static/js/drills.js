// drills.js — Active CKA Micro-Drills (CLI Cloze / Blank Terminal, Parsons, YAML Bug Hunt, Triage Reflex), FSRS Deck & Placement Diagnostic
import { api } from "./api.js?v=12.0";
import { el, toast, copyText, openDialog, closeDialog } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";

const KIND_LABELS = {
  cli_cloze: "CLI Muscle Memory",
  parsons: "Sequence Assembly",
  bug_hunt: "YAML Bug Hunt",
  triage: "15s Triage Reflex",
};

function appendInlineCode(parent, text) {
  const segs = String(text || "").split(/(`[^`]+`)/g);
  for (const seg of segs) {
    if (!seg) continue;
    if (seg.startsWith("`") && seg.endsWith("`") && seg.length > 2) {
      const c = document.createElement("code");
      c.className = "study-inline-code";
      c.textContent = seg.slice(1, -1);
      parent.appendChild(c);
    } else {
      parent.appendChild(document.createTextNode(seg));
    }
  }
}

export function renderDrillCard(container, card, { onSubmitted, collectOnly = false } = {}) {
  container.innerHTML = "";
  const startedAt = performance.now();
  let timerHandle = null;

  const wrap = document.createElement("div");
  wrap.className = `drill-card drill-kind-${card.kind}`;

  const head = document.createElement("div");
  head.className = "drill-card-head";
  const badge = document.createElement("span");
  badge.className = "pill";
  badge.textContent = KIND_LABELS[card.kind] || card.kind;
  const rightMeta = document.createElement("span");
  rightMeta.className = "drill-fsrs-meta";
  if (card.fsrs?.reps > 0) {
    const rText = card.fsrs.retrievability != null ? `${card.fsrs.retrievability}% recall` : "";
    rightMeta.textContent = card.fsrs.due ? `Due · ${rText}` : `${card.fsrs.reps} reps · ${rText}`;
  } else {
    rightMeta.textContent = card.custom ? "Auto-queued from lab" : "New FSRS card";
  }
  head.append(badge, rightMeta);
  wrap.appendChild(head);

  const feedbackBox = document.createElement("div");
  feedbackBox.hidden = true;

  let showVerdict = function (res) {
    if (timerHandle) {
      clearInterval(timerHandle);
      timerHandle = null;
    }
    feedbackBox.hidden = false;
    feedbackBox.innerHTML = "";
    feedbackBox.className = `check-item ${res.correct ? "pass" : "fail"}`;

    const row = document.createElement("div");
    row.className = "check-row";
    const b = document.createElement("span");
    b.className = `check-badge ${res.correct ? "PASS" : "FAIL"}`;
    b.append(iconEl(res.correct ? "checkCircle" : "xCircle", 14), document.createTextNode(res.correct ? "PASS" : "REVIEW"));
    const desc = document.createElement("span");
    desc.className = "check-desc";
    appendInlineCode(desc, res.feedback || res.explanation);
    row.append(b, desc);
    feedbackBox.appendChild(row);

    if (res.explanation && res.explanation !== res.feedback) {
      const exp = document.createElement("p");
      exp.className = "drill-exp";
      appendInlineCode(exp, res.explanation);
      feedbackBox.appendChild(exp);
    }

    if (typeof res.canonical === "string" && res.canonical) {
      const can = document.createElement("button");
      can.type = "button";
      can.className = "drill-canonical-copy";
      can.title = "Click to copy canonical command";
      can.textContent = res.canonical;
      can.onclick = () => copyText(res.canonical, can);
      feedbackBox.appendChild(can);
    }

    if (res.fsrs) {
      const fMeta = document.createElement("div");
      fMeta.className = "drill-fsrs-next";
      const ratingName = { 1: "Again (6h)", 2: "Hard", 3: "Good", 4: "Easy" }[res.rating] || "Scheduled";
      fMeta.textContent = `FSRS: ${ratingName} · next review in ${res.fsrs.interval_days}d · stability ${res.fsrs.stability}d`;
      feedbackBox.appendChild(fMeta);
    }
  }

  async function submitAnswer(answerPayload) {
    const elapsedMs = Math.round(performance.now() - startedAt);
    if (collectOnly) {
      if (timerHandle) clearInterval(timerHandle);
      onSubmitted?.({ card_id: card.card_id, answer: answerPayload, elapsed_ms: elapsedMs });
      return;
    }
    try {
      const res = await api("/api/study/drills/submit", {
        method: "POST",
        body: { card_id: card.card_id, answer: answerPayload, elapsed_ms: elapsedMs, used_hint: false },
      });
      showVerdict(res);
      onSubmitted?.(res);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  if (card.kind === "cli_cloze") {
    const promptP = document.createElement("p");
    promptP.className = "drill-prompt";
    appendInlineCode(promptP, card.prompt);
    wrap.appendChild(promptP);

    let fullMode = !(card.blanks && card.blanks.length);
    const bodyBox = document.createElement("div");
    bodyBox.className = "drill-cli-box";

    const modeBtn = document.createElement("button");
    modeBtn.type = "button";
    modeBtn.className = "btn sm ghost";
    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.className = "btn sm primary";
    submitBtn.textContent = collectOnly ? "Save Answer" : "Check Command";

    let blankInputs = [];
    let fullInput = null;

    const renderCliInputs = () => {
      bodyBox.innerHTML = "";
      blankInputs = [];
      fullInput = null;
      modeBtn.textContent = fullMode ? "Fill blanks" : "Type from memory";

      if (fullMode) {
        const inp = document.createElement("input");
        inp.type = "text";
        inp.className = "input drill-full-input";
        inp.placeholder = "Type complete k / kubectl / helm / kubeadm command…";
        inp.autocomplete = "off";
        inp.spellcheck = false;
        inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); triggerCliSubmit(); } };
        fullInput = inp;
        bodyBox.appendChild(inp);
        requestAnimationFrame(() => inp.focus());
      } else {
        const line = document.createElement("div");
        line.className = "drill-cloze-line";
        const parts = String(card.template || "").split(/(___\d+___)/g);
        for (const p of parts) {
          const m = p.match(/^___(\d+)___$/);
          if (m) {
            const idx = Number(m[1]) - 1;
            const meta = (card.blanks || [])[idx] || { hint: "token", length: 10 };
            const inp = document.createElement("input");
            inp.type = "text";
            inp.className = "drill-blank-input";
            inp.placeholder = meta.hint;
            const ch = Math.max(10, (meta.hint || "").length + 2, (meta.length || 10) + 2);
            inp.style.setProperty("--ch", String(ch));
            inp.autocomplete = "off";
            inp.spellcheck = false;
            inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); triggerCliSubmit(); } };
            blankInputs.push(inp);
            line.appendChild(inp);
          } else if (p) {
            const txt = document.createElement("span");
            txt.textContent = p;
            line.appendChild(txt);
          }
        }
        bodyBox.appendChild(line);
        if (blankInputs[0]) requestAnimationFrame(() => blankInputs[0].focus());
      }
    };

    const triggerCliSubmit = () => {
      submitBtn.disabled = true;
      if (fullMode) {
        submitAnswer({ mode: "full", command: fullInput?.value || "" });
      } else {
        submitAnswer({ mode: "blanks", blanks: blankInputs.map((i) => i.value) });
      }
    };

    modeBtn.onclick = () => {
      fullMode = !fullMode;
      renderCliInputs();
    };
    submitBtn.onclick = triggerCliSubmit;

    const actions = document.createElement("div");
    actions.className = "drill-actions";
    if (card.blanks?.length) actions.appendChild(modeBtn);
    actions.appendChild(submitBtn);

    renderCliInputs();
    wrap.append(bodyBox, actions, feedbackBox);
  } else if (card.kind === "parsons") {
    const promptP = document.createElement("p");
    promptP.className = "drill-prompt";
    appendInlineCode(promptP, card.prompt);
    wrap.appendChild(promptP);

    const items = [...(card.steps || [])];
    const list = document.createElement("ol");
    list.className = "drill-parsons-list";

    const redrawParsons = () => {
      list.innerHTML = "";
      items.forEach((step, idx) => {
        const li = document.createElement("li");
        li.className = "drill-parsons-item";
        const num = document.createElement("span");
        num.className = "drill-parsons-pos";
        num.textContent = String(idx + 1);
        const txt = document.createElement("span");
        txt.className = "drill-parsons-text";
        appendInlineCode(txt, step.text);
        const ctrl = document.createElement("div");
        ctrl.className = "drill-parsons-ctrl";

        const up = document.createElement("button");
        up.type = "button";
        up.className = "btn sm ghost";
        up.textContent = "↑";
        up.disabled = idx === 0;
        up.setAttribute("aria-label", "Move step up");
        up.onclick = () => {
          [items[idx - 1], items[idx]] = [items[idx], items[idx - 1]];
          redrawParsons();
        };

        const dn = document.createElement("button");
        dn.type = "button";
        dn.className = "btn sm ghost";
        dn.textContent = "↓";
        dn.disabled = idx === items.length - 1;
        dn.setAttribute("aria-label", "Move step down");
        dn.onclick = () => {
          [items[idx], items[idx + 1]] = [items[idx + 1], items[idx]];
          redrawParsons();
        };

        ctrl.append(up, dn);
        li.append(num, txt, ctrl);
        list.appendChild(li);
      });
    };
    redrawParsons();

    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.className = "btn sm primary";
    submitBtn.textContent = collectOnly ? "Save Order" : "Verify Order";
    submitBtn.onclick = () => {
      submitBtn.disabled = true;
      submitAnswer({ order: items.map((s) => s.step_id) });
    };
    const actions = document.createElement("div");
    actions.className = "drill-actions";
    actions.appendChild(submitBtn);
    wrap.append(list, actions, feedbackBox);
  } else if (card.kind === "bug_hunt") {
    if (card.title) {
      const tEl = document.createElement("h3");
      tEl.className = "drill-title";
      tEl.textContent = card.title;
      wrap.appendChild(tEl);
    }
    const promptP = document.createElement("p");
    promptP.className = "drill-prompt";
    appendInlineCode(promptP, card.prompt);
    wrap.appendChild(promptP);

    let selectedLine = null;
    let selectedOpt = null;
    const stepGuide = document.createElement("div");
    stepGuide.className = "drill-step-guide";
    stepGuide.textContent = "Step 1: Click the broken line below";
    const codeBox = document.createElement("div");
    codeBox.className = "drill-bughunt-code";
    const optBox = document.createElement("div");
    optBox.className = "study-quiz-choices";
    optBox.hidden = true;
    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.className = "btn sm primary";
    submitBtn.textContent = collectOnly ? "Save Fix" : "Verify Fix";
    submitBtn.disabled = true;

    const lineButtons = [];
    (card.lines || []).forEach((lineText, idx) => {
      const lineNo = idx + 1;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "drill-bughunt-line";
      const ln = document.createElement("span");
      ln.className = "drill-bughunt-ln";
      ln.textContent = String(lineNo).padStart(2, " ");
      const txt = document.createElement("code");
      txt.textContent = lineText;
      btn.append(ln, txt);
      btn.onclick = () => {
        selectedLine = lineNo;
        lineButtons.forEach((b, j) => b.classList.toggle("selected", j === idx));
        stepGuide.textContent = `Step 2: Line ${lineNo} selected — choose the right fix`;
        stepGuide.classList.add("ready");
        optBox.hidden = false;
        submitBtn.disabled = selectedOpt === null;
      };
      lineButtons.push(btn);
      codeBox.appendChild(btn);
    });

    const optButtons = [];
    (card.options || []).forEach((optText, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "study-quiz-choice";
      const k = document.createElement("kbd");
      k.textContent = String.fromCharCode(65 + idx);
      const sp = document.createElement("span");
      appendInlineCode(sp, optText);
      btn.append(k, sp);
      btn.onclick = () => {
        selectedOpt = idx;
        optButtons.forEach((b, j) => b.classList.toggle("selected", j === idx));
        submitBtn.disabled = selectedLine === null;
      };
      optButtons.push(btn);
      optBox.appendChild(btn);
    });

    submitBtn.onclick = () => {
      if (selectedLine === null || selectedOpt === null) return;
      submitBtn.disabled = true;
      submitAnswer({ line: selectedLine, option_index: selectedOpt });
    };

    const actions = document.createElement("div");
    actions.className = "drill-actions";
    actions.appendChild(submitBtn);
    wrap.append(stepGuide, codeBox, optBox, actions, feedbackBox);
  } else if (card.kind === "triage") {
    const limitSec = Number(card.time_limit_seconds || 15);
    const barWrap = document.createElement("div");
    barWrap.className = "drill-timer-track";
    const barFill = document.createElement("div");
    barFill.className = "drill-timer-fill";
    barWrap.appendChild(barFill);
    wrap.appendChild(barWrap);

    const sym = document.createElement("div");
    sym.className = "drill-symptom";
    appendInlineCode(sym, card.symptom);
    wrap.appendChild(sym);

    const choices = document.createElement("div");
    choices.className = "study-quiz-choices";
    const choiceBtns = [];
    let pickedIdx = null;
    let locked = false;
    (card.options || []).forEach((optText, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "study-quiz-choice";
      const k = document.createElement("kbd");
      k.textContent = String(idx + 1);
      const sp = document.createElement("span");
      appendInlineCode(sp, optText);
      btn.append(k, sp);
      btn.onclick = () => {
        if (locked) return;
        locked = true;
        pickedIdx = idx;
        btn.classList.add("selected");
        submitAnswer({ choice_index: idx }).then?.(() => {});
      };
      choiceBtns.push(btn);
      choices.appendChild(btn);
    });
    const origShowVerdict = showVerdict;
    showVerdict = (res) => {
      if (pickedIdx !== null && choiceBtns[pickedIdx]) {
        choiceBtns[pickedIdx].classList.remove("selected");
        choiceBtns[pickedIdx].classList.add(res.correct ? "correct" : "wrong");
      }
      if (!res.correct && typeof res.correct_index === "number" && choiceBtns[res.correct_index]) {
        choiceBtns[res.correct_index].classList.add("correct");
      }
      origShowVerdict(res);
    };
    const startTimerBtn = document.createElement("button");
    startTimerBtn.type = "button";
    startTimerBtn.className = "btn sm";
    startTimerBtn.textContent = `Start ${limitSec}s timer`;
    startTimerBtn.onclick = () => {
      if (timerHandle || locked) return;
      startTimerBtn.remove();
      const startedClick = performance.now();
      timerHandle = setInterval(() => {
        const elSec = (performance.now() - startedClick) / 1000;
        const pct = Math.max(0, 100 - (elSec / limitSec) * 100);
        barFill.style.inlineSize = `${pct}%`;
        if (pct <= 25) barFill.classList.add("low");
        if (pct <= 0) {
          clearInterval(timerHandle);
          timerHandle = null;
        }
      }, 100);
    };
    wrap.append(startTimerBtn, choices, feedbackBox);
  }

  container.appendChild(wrap);
  return () => { if (timerHandle) clearInterval(timerHandle); };
}

export async function openFsrsDrillModal({ domain = null, mode = "mixed", limit = 8, title = "FSRS Active Drills", onFinished } = {}) {
  const dlg = el("study-drill-modal");
  if (!dlg) return;
  const params = new URLSearchParams({ limit: String(limit), mode });
  if (domain && domain !== "all") params.set("domain", domain);

  let deck;
  try {
    deck = await api(`/api/study/drills/fsrs?${params.toString()}`);
  } catch (error) {
    toast(error.message, "error");
    return;
  }

  const titleEl = el("study-drill-title");
  const subEl = el("study-drill-sub");
  const counterEl = el("study-drill-counter");
  const body = el("study-drill-body");
  const acts = el("study-drill-actions");
  if (titleEl) titleEl.textContent = title;
  if (subEl) subEl.textContent = `${deck.due_count || 0} FSRS card(s) due · Interleaved production drills across CKA domains`;

  const state = { items: deck.items || [], idx: 0, correct: 0, lastResult: null };
  let cleanupCard = null;

  const closeModal = () => {
    cleanupCard?.();
    cleanupCard = null;
    closeDialog(dlg);
    onFinished?.();
  };
  wireDialogBackdropDismiss(dlg, closeModal);

  const render = () => {
    cleanupCard?.();
    if (!body || !acts) return;
    body.innerHTML = "";
    acts.innerHTML = "";
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn ghost";
    closeBtn.textContent = "Close";
    closeBtn.onclick = closeModal;

    if (!state.items.length || state.idx >= state.items.length) {
      if (counterEl) counterEl.textContent = `${state.items.length} / ${state.items.length}`;
      const sum = document.createElement("div");
      sum.className = "study-card";
      const h = document.createElement("h3");
      h.textContent = "FSRS Session Complete";
      const p = document.createElement("p");
      p.textContent = `Score: ${state.correct} / ${state.items.length} passed cleanly. Next reviews scheduled via FSRS retrievability curves.`;
      sum.append(h, p);
      body.appendChild(sum);
      const again = document.createElement("button");
      again.type = "button";
      again.className = "btn primary";
      again.textContent = "Run Another Set";
      again.onclick = () => openFsrsDrillModal({ domain, mode, limit, title, onFinished });
      acts.append(closeBtn, again);
      return;
    }

    const item = state.items[state.idx];
    if (counterEl) counterEl.textContent = `${state.idx + 1} / ${state.items.length}`;
    const meta = document.createElement("div");
    meta.className = "study-drill-meta";
    meta.textContent = `${item.topic_title} · ${item.domain.split(",")[0]} · Score ${state.correct}/${state.idx}`;
    body.appendChild(meta);

    const cardSlot = document.createElement("div");
    body.appendChild(cardSlot);

    const nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "btn primary";
    nextBtn.textContent = state.idx + 1 >= state.items.length ? "Finish set" : "Next card";
    nextBtn.hidden = true;
    nextBtn.onclick = () => {
      state.idx += 1;
      state.lastResult = null;
      render();
    };
    acts.append(closeBtn, nextBtn);

    cleanupCard = renderDrillCard(cardSlot, item, {
      onSubmitted: (res) => {
        state.lastResult = res;
        if (res.correct) state.correct += 1;
        nextBtn.hidden = false;
      },
    });
  };

  render();
  openDialog(dlg);
}

export async function openDiagnosticModal({ onFinished } = {}) {
  const dlg = el("study-drill-modal");
  if (!dlg) return;
  let diag;
  try {
    diag = await api("/api/study/diagnostic");
  } catch (error) {
    toast(error.message, "error");
    return;
  }

  const titleEl = el("study-drill-title");
  const subEl = el("study-drill-sub");
  const counterEl = el("study-drill-counter");
  const body = el("study-drill-body");
  const acts = el("study-drill-actions");
  if (titleEl) titleEl.textContent = "CKA Placement Diagnostic";
  if (subEl) subEl.textContent = "10 rapid active challenges across all 5 CNCF domains to calibrate Pareto vs Full track & Test-Out.";

  const state = { items: diag.items || [], idx: 0, answers: [], report: null };
  let cleanupCard = null;

  const closeDiag = () => {
    cleanupCard?.();
    cleanupCard = null;
    closeDialog(dlg);
  };
  wireDialogBackdropDismiss(dlg, closeDiag);

  const render = () => {
    cleanupCard?.();
    if (!body || !acts) return;
    body.innerHTML = "";
    acts.innerHTML = "";
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn ghost";
    closeBtn.textContent = "Close";
    closeBtn.onclick = closeDiag;

    if (state.report) {
      const r = state.report;
      if (counterEl) counterEl.textContent = `${r.correct}/${r.total}`;
      const sum = document.createElement("div");
      sum.className = "study-card";
      const h = document.createElement("h3");
      h.textContent = `Diagnostic Score: ${r.score_pct}% (${r.correct}/${r.total})`;
      const p = document.createElement("p");
      p.textContent = `Recommended Track: ${r.recommended_track === "pareto" ? "Pareto 80/20 Fast-Track (Critical topics)" : "Complete 40-Topic Mastery"} · Tested out ${r.tested_out_count} topic(s).`;
      sum.append(h, p);
      const list = document.createElement("ul");
      list.className = "study-bullets";
      list.style.marginBlockStart = "10px";
      for (const d of r.per_domain || []) {
        const li = document.createElement("li");
        li.textContent = `${d.domain.split(",")[0]} (${d.weight_pct}%): ${d.correct}/${d.total}`;
        list.appendChild(li);
      }
      sum.appendChild(list);
      body.appendChild(sum);

      const applyBtn = document.createElement("button");
      applyBtn.type = "button";
      applyBtn.className = "btn primary";
      applyBtn.textContent = `Switch to ${r.recommended_track === "pareto" ? "Pareto 80/20" : "All 40 topics"}`;
      applyBtn.onclick = async () => {
        try {
          await api("/api/study/track", { method: "PUT", body: { track: r.recommended_track } });
          cleanupCard?.();
          closeDialog(dlg);
          onFinished?.(r);
          toast(`Study track set to ${r.recommended_track}`, "success");
        } catch (err) {
          toast(err.message, "error");
        }
      };
      acts.append(closeBtn, applyBtn);
      return;
    }

    const item = state.items[state.idx];
    if (counterEl) counterEl.textContent = `${state.idx + 1} / ${state.items.length}`;
    const meta = document.createElement("div");
    meta.className = "study-drill-meta";
    meta.textContent = `${item.domain.split(",")[0]} · ${item.topic_title}`;
    body.appendChild(meta);

    const slot = document.createElement("div");
    body.appendChild(slot);
    acts.appendChild(closeBtn);

    cleanupCard = renderDrillCard(slot, item, {
      collectOnly: true,
      onSubmitted: async (ans) => {
        state.answers.push(ans);
        state.idx += 1;
        if (state.idx >= state.items.length) {
          try {
            state.report = await api("/api/study/diagnostic/submit", {
              method: "POST",
              body: { answers: state.answers },
            });
            onFinished?.(state.report);
          } catch (error) {
            state.idx = Math.max(0, state.items.length - 1);
            state.answers.pop();
            toast(error.message || "Failed to submit diagnostic", "error");
          }
        }
        render();
      },
    });
  };

  render();
  openDialog(dlg);
}
