// lesson-blocks.js — Shared bite-sized, interactive lesson components for Curriculum & Lesson Modal
import { copyText } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";
import {
  appendRichText,
  appendBulletText,
  buildTable,
  isTemplateOrNodeCommand,
  isDestructiveCommand,
  makeCmdRow,
} from "./rich-text.js?v=12.0";

/* ============================================================
   Syntax-tinted YAML / Shell Line Renderer (safe DOM, no innerHTML)
   ============================================================ */
function tok(cls, text) {
  const sp = document.createElement("span");
  sp.className = cls;
  sp.textContent = text;
  return sp;
}

function appendHighlightedShell(parent, line) {
  // Split out trailing inline comment if present
  const hashIdx = line.indexOf(" #");
  const codePart = hashIdx >= 0 ? line.slice(0, hashIdx) : line;
  const commentPart = hashIdx >= 0 ? line.slice(hashIdx) : "";

  const mCmd = codePart.match(/^(\s*)(sudo\s+)?(kubectl|k|helm|kubeadm|etcdutl|etcdctl|crictl|systemctl|journalctl|curl|openssl|ssh)\b(.*)$/);
  if (mCmd) {
    if (mCmd[1]) parent.appendChild(document.createTextNode(mCmd[1]));
    if (mCmd[2]) parent.appendChild(tok("syn-kw", mCmd[2]));
    parent.appendChild(tok("syn-cmd", mCmd[3]));
    const rest = mCmd[4] || "";
    const parts = rest.split(/(--?[a-zA-Z0-9][a-zA-Z0-9._-]*|"[^"]*"|'[^']*')/g);
    for (const p of parts) {
      if (!p) continue;
      if (p.startsWith("-")) parent.appendChild(tok("syn-flag", p));
      else if (p.startsWith('"') || p.startsWith("'")) parent.appendChild(tok("syn-str", p));
      else parent.appendChild(document.createTextNode(p));
    }
  } else {
    parent.appendChild(document.createTextNode(codePart));
  }
  if (commentPart) parent.appendChild(tok("syn-comment", commentPart));
}

export function appendHighlightedLine(parent, line, { isYaml = true } = {}) {
  const raw = String(line ?? "");
  if (!raw.trim()) {
    parent.appendChild(document.createTextNode(" "));
    return;
  }
  if (/^\s*#/.test(raw)) {
    parent.appendChild(tok("syn-comment", raw));
    return;
  }
  if (/^\s*(sudo\s+)?(kubectl|k|helm|kubeadm|etcdutl|etcdctl|crictl|systemctl|journalctl|curl|openssl|ssh|export|echo|cat|grep|sed|awk|mkdir|chmod|cd)\b/.test(raw)) {
    appendHighlightedShell(parent, raw);
    return;
  }
  if (!isYaml) {
    parent.appendChild(document.createTextNode(raw));
    return;
  }
  // YAML key: value line
  const mYaml = raw.match(/^(\s*(?:-\s+)?)([A-Za-z0-9_./-]+)(:)(\s*)(.*)$/);
  if (mYaml) {
    if (mYaml[1]) parent.appendChild(document.createTextNode(mYaml[1]));
    parent.appendChild(tok("syn-key", mYaml[2]));
    parent.appendChild(tok("syn-punct", mYaml[3]));
    if (mYaml[4]) parent.appendChild(document.createTextNode(mYaml[4]));
    const val = mYaml[5];
    if (val) {
      const hashPos = val.indexOf(" #");
      const vCore = hashPos >= 0 ? val.slice(0, hashPos) : val;
      const vCom = hashPos >= 0 ? val.slice(hashPos) : "";
      if (/^(true|false|null|~|\d+)$/.test(vCore.trim())) {
        parent.appendChild(tok("syn-num", vCore));
      } else if (/^["'].*["']$/.test(vCore.trim())) {
        parent.appendChild(tok("syn-str", vCore));
      } else if (/^\{.*\}$|^\[.*\]$/.test(vCore.trim())) {
        parent.appendChild(tok("syn-str", vCore));
      } else {
        parent.appendChild(tok("syn-val", vCore));
      }
      if (vCom) parent.appendChild(tok("syn-comment", vCom));
    }
    return;
  }
  // YAML list scalar
  const mList = raw.match(/^(\s*-\s+)(.*)$/);
  if (mList) {
    parent.appendChild(document.createTextNode(mList[1]));
    parent.appendChild(tok("syn-val", mList[2]));
    return;
  }
  parent.appendChild(document.createTextNode(raw));
}

export function renderHighlightedCodeBlock(codeText, { label = "", onCopy } = {}) {
  const wrap = document.createElement("div");
  wrap.className = "hl-code-wrap";

  const head = document.createElement("div");
  head.className = "hl-code-head";
  const lbl = document.createElement("span");
  lbl.className = "hl-code-label";
  lbl.textContent = label || "YAML / Command";
  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "btn sm ghost";
  copyBtn.append(iconEl("copy", 12), document.createTextNode("Copy"));
  copyBtn.onclick = () => {
    if (onCopy) onCopy(codeText, copyBtn);
    else copyText(codeText, copyBtn);
  };
  head.append(lbl, copyBtn);

  const pre = document.createElement("div");
  pre.className = "hl-code-body";
  const lines = String(codeText || "").split("\n");
  lines.forEach((line, idx) => {
    const row = document.createElement("div");
    row.className = "hl-code-line";
    const ln = document.createElement("span");
    ln.className = "hl-ln";
    ln.textContent = String(idx + 1);
    const content = document.createElement("code");
    content.className = "hl-code-txt";
    appendHighlightedLine(content, line, { isYaml: true });
    row.append(ln, content);
    pre.appendChild(row);
  });

  wrap.append(head, pre);
  return wrap;
}

/* ============================================================
   1. Mental Model Hero + Intuition Warm-up
   ============================================================ */
export function renderMentalModelHero(t, { hookState = undefined, onAnswerHook = null } = {}) {
  const wrap = document.createElement("div");
  wrap.className = "mm-wrap";

  const lesson = t.lesson;
  if (lesson?.mental_model) {
    const card = document.createElement("div");
    card.className = "mm-hero";

    const head = document.createElement("div");
    head.className = "mm-hero-head";
    head.append(iconEl("lightbulb", 16), document.createTextNode("Mental model"));

    const body = document.createElement("p");
    body.className = "mm-hero-text";
    appendRichText(body, lesson.mental_model, { copyable: true });

    card.append(head, body);
    wrap.appendChild(card);
  }

  const whyText = lesson?.why_it_exists || t.summary;
  if (whyText) {
    const why = document.createElement("div");
    why.className = "mm-why";
    const lbl = document.createElement("span");
    lbl.className = "mm-why-lbl";
    lbl.textContent = "Why this exists";
    const p = document.createElement("p");
    p.className = "mm-why-text";
    appendRichText(p, whyText, { copyable: true });
    why.append(lbl, p);
    wrap.appendChild(why);
  }

  if (t.problem_hook && onAnswerHook) {
    const hook = t.problem_hook;
    let expanded = hookState !== undefined;
    const hookCard = document.createElement("div");
    hookCard.className = "hook-card";

    const drawHook = () => {
      hookCard.innerHTML = "";
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "hook-toggle";
      toggle.setAttribute("aria-expanded", String(expanded));
      const left = document.createElement("span");
      left.className = "hook-toggle-left";
      left.append(iconEl("zap", 14), document.createTextNode("Test your intuition first"));
      const right = document.createElement("span");
      right.className = "hook-toggle-meta";
      right.textContent = hookState !== undefined
        ? (hookState === hook.correct_index ? "Answered ✓" : "Reviewed")
        : (expanded ? "Hide" : "30s warm-up");
      toggle.append(left, right);
      toggle.onclick = () => {
        expanded = !expanded;
        drawHook();
      };
      hookCard.appendChild(toggle);

      if (!expanded) return;

      const body = document.createElement("div");
      body.className = "hook-body";

      const sym = document.createElement("div");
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
        if (hookState !== undefined) {
          if (idx === hook.correct_index) btn.classList.add("correct");
          else if (idx === hookState) btn.classList.add("wrong");
        }
        const k = document.createElement("kbd");
        k.textContent = String.fromCharCode(65 + idx);
        const sp = document.createElement("span");
        appendRichText(sp, optText);
        btn.append(k, sp);
        btn.onclick = () => onAnswerHook(idx);
        opts.appendChild(btn);
      });

      body.append(sym, prm, opts);
      if (hookState !== undefined) {
        const ok = hookState === hook.correct_index;
        const v = document.createElement("div");
        v.className = `check-item ${ok ? "pass" : "fail"}`;
        const row = document.createElement("div");
        row.className = "check-row";
        const badge = document.createElement("span");
        badge.className = `check-badge ${ok ? "PASS" : "FAIL"}`;
        badge.append(iconEl(ok ? "checkCircle" : "xCircle", 14), document.createTextNode(ok ? "Sharp instinct" : "Key insight"));
        const desc = document.createElement("span");
        desc.className = "check-desc";
        appendRichText(desc, hook.insight, { copyable: true });
        row.append(badge, desc);
        v.appendChild(row);
        body.appendChild(v);
      }
      hookCard.appendChild(body);
    };

    drawHook();
    wrap.appendChild(hookCard);
  }

  return wrap;
}

/* ============================================================
   2. Interactive Building Blocks Explorer (replaces static 2x2 wall)
   ============================================================ */
export function renderBuildingBlocksExplorer(blocks = [], { initialIdx = 0, exploredSet = null } = {}) {
  const wrap = document.createElement("section");
  wrap.className = "study-section";
  if (!blocks.length) return wrap;

  const seen = exploredSet || new Set();
  let activeIdx = Math.min(Math.max(0, initialIdx), blocks.length - 1);
  seen.add(activeIdx);

  const head = document.createElement("div");
  head.className = "bb-head";
  const h = document.createElement("h2");
  h.className = "study-h";
  h.textContent = "Core building blocks";
  const countEl = document.createElement("span");
  countEl.className = "bb-count";
  head.append(h, countEl);

  const tabs = document.createElement("div");
  tabs.className = "bb-tabs";
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "Building blocks");

  const detail = document.createElement("div");
  detail.className = "bb-detail";
  detail.setAttribute("role", "tabpanel");

  const render = () => {
    seen.add(activeIdx);
    countEl.textContent = `${seen.size} of ${blocks.length} explored`;

    tabs.innerHTML = "";
    blocks.forEach((b, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = "bb-tab" + (idx === activeIdx ? " on" : "") + (seen.has(idx) && idx !== activeIdx ? " seen" : "");
      btn.setAttribute("aria-selected", String(idx === activeIdx));

      const dot = document.createElement("span");
      dot.className = "bb-tab-dot";
      if (seen.has(idx)) dot.appendChild(iconEl("check", 10));
      else dot.textContent = String(idx + 1);

      const label = document.createElement("span");
      label.className = "bb-tab-label";
      label.textContent = String(b.term || "").replace(/`/g, "");

      btn.append(dot, label);
      btn.onclick = () => {
        activeIdx = idx;
        render();
      };
      tabs.appendChild(btn);
    });

    const cur = blocks[activeIdx];
    detail.innerHTML = "";

    const term = document.createElement("div");
    term.className = "bb-detail-term";
    appendRichText(term, cur.term);

    const roleWrap = document.createElement("div");
    roleWrap.className = "bb-detail-group";
    const roleLbl = document.createElement("span");
    roleLbl.className = "bb-detail-lbl";
    roleLbl.textContent = "What it does";
    const role = document.createElement("p");
    role.className = "bb-detail-text";
    appendRichText(role, cur.role, { copyable: true });
    roleWrap.append(roleLbl, role);

    detail.append(term, roleWrap);

    if (cur.example) {
      const exWrap = document.createElement("div");
      exWrap.className = "bb-detail-example";
      const exLbl = document.createElement("span");
      exLbl.className = "bb-detail-lbl";
      exLbl.textContent = "In practice";
      const ex = document.createElement("div");
      ex.className = "bb-detail-ex-text";
      appendRichText(ex, cur.example, { copyable: true });
      exWrap.append(exLbl, ex);
      detail.appendChild(exWrap);
    }

    const nav = document.createElement("div");
    nav.className = "bb-nav";
    const prevBtn = document.createElement("button");
    prevBtn.type = "button";
    prevBtn.className = "btn sm ghost";
    prevBtn.textContent = "← Previous";
    prevBtn.disabled = activeIdx <= 0;
    prevBtn.onclick = () => {
      activeIdx = Math.max(0, activeIdx - 1);
      render();
    };
    const nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "btn sm";
    nextBtn.textContent = activeIdx >= blocks.length - 1 ? "Review first" : "Next concept →";
    nextBtn.onclick = () => {
      activeIdx = (activeIdx + 1) % blocks.length;
      render();
    };
    nav.append(prevBtn, nextBtn);
    detail.appendChild(nav);
  };

  render();
  wrap.append(head, tabs, detail);
  return wrap;
}

/* ============================================================
   3. Interactive Decision Explorer ("When to use what?")
   ============================================================ */
export function renderDecisionExplorer(matrix = []) {
  const wrap = document.createElement("section");
  wrap.className = "study-section";
  if (!matrix.length) return wrap;

  let activeIdx = 0;
  let compareAll = false;

  const head = document.createElement("div");
  head.className = "bb-head";
  const h = document.createElement("h2");
  h.className = "study-h";
  h.textContent = "When to use what";
  const toggleBtn = document.createElement("button");
  toggleBtn.type = "button";
  toggleBtn.className = "btn sm ghost";
  head.append(h, toggleBtn);

  const body = document.createElement("div");
  body.className = "dm-body";

  const render = () => {
    toggleBtn.textContent = compareAll ? "Single view" : "Compare all";
    body.innerHTML = "";

    if (compareAll) {
      body.appendChild(buildTable(
        ["Option", "How it behaves", "When to choose it"],
        matrix.map((r) => [r.concept, r.behavior, r.when_to_use]),
        "Decision comparison",
      ));
      return;
    }

    const chips = document.createElement("div");
    chips.className = "dm-chips";
    matrix.forEach((row, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dm-chip" + (idx === activeIdx ? " on" : "");
      btn.textContent = String(row.concept || "").replace(/`/g, "");
      btn.onclick = () => {
        activeIdx = idx;
        render();
      };
      chips.appendChild(btn);
    });

    const cur = matrix[activeIdx];
    const card = document.createElement("div");
    card.className = "dm-card";

    const colA = document.createElement("div");
    colA.className = "dm-col";
    const lblA = document.createElement("span");
    lblA.className = "bb-detail-lbl";
    lblA.textContent = "How it behaves";
    const pA = document.createElement("p");
    pA.className = "dm-text";
    appendRichText(pA, cur.behavior, { copyable: true });
    colA.append(lblA, pA);

    const colB = document.createElement("div");
    colB.className = "dm-col";
    const lblB = document.createElement("span");
    lblB.className = "bb-detail-lbl accent";
    lblB.textContent = "When to choose it";
    const pB = document.createElement("p");
    pB.className = "dm-text";
    appendRichText(pB, cur.when_to_use, { copyable: true });
    colB.append(lblB, pB);

    card.append(colA, colB);
    body.append(chips, card);
  };

  toggleBtn.onclick = () => {
    compareAll = !compareAll;
    render();
  };

  render();
  wrap.append(head, body);
  return wrap;
}

/* ============================================================
   4. Interactive Linked Annotated Code Inspector (Split-Attention Fix)
   ============================================================ */
function mapAnnotationsToLines(codeLines, annotations) {
  const lowered = codeLines.map((l) => l.toLowerCase());
  const used = new Set();

  return (annotations || []).map((ann, annIdx) => {
    const rawHint = String(ann.line_hint || "").toLowerCase().replace(/`/g, "").trim();
    const hintParts = rawHint.split(/[,;&]+/).map((p) => p.trim()).filter(Boolean);
    const matched = [];

    // Strategy 1: Exact substring match for any comma-separated piece
    for (const part of hintParts) {
      const compact = part.replace(/\s+/g, " ");
      if (compact.length < 3) continue;
      lowered.forEach((line, idx) => {
        if (line.includes(compact) && !matched.includes(idx)) {
          matched.push(idx);
        }
      });
    }

    // Strategy 2: Match YAML key or CLI token overlap
    if (!matched.length) {
      const tokens = rawHint.match(/[a-z0-9_./:-]{3,}/g) || [];
      let bestIdx = -1;
      let bestScore = 0;
      lowered.forEach((line, idx) => {
        if (!line.trim() || /^\s*#/.test(line)) return;
        let score = 0;
        for (const t of tokens) {
          if (line.includes(t)) score += t.length >= 6 ? 3 : 2;
        }
        if (score > bestScore) {
          bestScore = score;
          bestIdx = idx;
        }
      });
      if (bestIdx >= 0 && bestScore >= 2) {
        matched.push(bestIdx);
      }
    }

    // Strategy 3: Proportional fallback so every annotation stays anchored to a real line
    if (!matched.length && codeLines.length > 0) {
      const nonEmpty = codeLines
        .map((l, i) => ({ l, i }))
        .filter(({ l }) => l.trim() && !/^\s*#/.test(l));
      const pool = nonEmpty.length ? nonEmpty.map((x) => x.i) : [0];
      const pick = pool[Math.min(pool.length - 1, Math.floor((annIdx / Math.max(1, annotations.length)) * pool.length))];
      if (!used.has(pick)) matched.push(pick);
      else matched.push(pool[Math.min(pool.length - 1, annIdx)]);
    }

    matched.sort((a, b) => a - b);
    matched.forEach((i) => used.add(i));
    return matched;
  });
}

export function renderAnnotatedCodeInspector(workedExample, { onRun = null } = {}) {
  const wrap = document.createElement("section");
  wrap.className = "study-section";
  const snippets = workedExample?.snippets || [];
  if (!snippets.length) return wrap;

  const head = document.createElement("div");
  head.className = "code-insp-head";
  const titleWrap = document.createElement("div");
  const h = document.createElement("h2");
  h.className = "study-h";
  h.textContent = workedExample.title || "Worked example";
  titleWrap.appendChild(h);
  if (workedExample.scenario) {
    const sc = document.createElement("p");
    sc.className = "study-text";
    appendRichText(sc, workedExample.scenario, { copyable: true });
    titleWrap.appendChild(sc);
  }
  head.appendChild(titleWrap);
  wrap.appendChild(head);

  let snipIdx = 0;
  let activeAnnIdx = 0;

  const snipTabs = document.createElement("div");
  snipTabs.className = "subtabs code-insp-tabs";
  const host = document.createElement("div");

  const renderSnippet = () => {
    const snip = snippets[snipIdx];
    const codeLines = String(snip.code || "").split("\n");
    const annotations = snip.annotations || [];
    const mapping = mapAnnotationsToLines(codeLines, annotations);
    if (activeAnnIdx >= annotations.length) activeAnnIdx = 0;

    // Reverse index: lineIdx -> annotation indices
    const lineToAnns = new Map();
    mapping.forEach((lineList, aIdx) => {
      lineList.forEach((lIdx) => {
        if (!lineToAnns.has(lIdx)) lineToAnns.set(lIdx, []);
        lineToAnns.get(lIdx).push(aIdx);
      });
    });

    snipTabs.innerHTML = "";
    snipTabs.hidden = snippets.length <= 1;
    if (snippets.length > 1) {
      snippets.forEach((s, i) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "subtab" + (i === snipIdx ? " on" : "");
        b.textContent = (s.label || `Example ${i + 1}`).replace(/`/g, "");
        b.onclick = () => {
          snipIdx = i;
          activeAnnIdx = 0;
          renderSnippet();
        };
        snipTabs.appendChild(b);
      });
    }

    host.innerHTML = "";
    const grid = document.createElement("div");
    grid.className = "code-insp-grid" + (annotations.length ? "" : " single");

    // Left: Line-numbered syntax-highlighted code pane
    const codePane = document.createElement("div");
    codePane.className = "code-insp-pane";

    const bar = document.createElement("div");
    bar.className = "hl-code-head";
    const sLbl = document.createElement("span");
    sLbl.className = "hl-code-label";
    sLbl.textContent = (snip.label || "Annotated manifest").replace(/`/g, "");
    const barActs = document.createElement("div");
    barActs.className = "study-cmd-actions";
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn sm ghost";
    copyBtn.append(iconEl("copy", 12), document.createTextNode("Copy"));
    copyBtn.onclick = () => copyText(snip.code, copyBtn);
    barActs.appendChild(copyBtn);
    bar.append(sLbl, barActs);

    const codeScroll = document.createElement("div");
    codeScroll.className = "code-insp-scroll";

    const lineEls = [];
    codeLines.forEach((lineText, lIdx) => {
      const linkedAnns = lineToAnns.get(lIdx) || [];
      const row = document.createElement("div");
      row.className = "code-line" + (linkedAnns.length ? " annotated" : "");
      if (linkedAnns.length) {
        row.title = "Click to inspect callout";
        row.onclick = () => {
          const nextA = linkedAnns[0];
          setActiveAnn(nextA, { scrollCode: false });
        };
      }

      const gutter = document.createElement("span");
      gutter.className = "code-gutter";
      if (linkedAnns.length) {
        const dot = document.createElement("button");
        dot.type = "button";
        dot.className = "code-gutter-dot";
        dot.textContent = String(linkedAnns[0] + 1);
        dot.setAttribute("aria-label", `Inspect callout ${linkedAnns[0] + 1}`);
        gutter.appendChild(dot);
      } else {
        const ln = document.createElement("span");
        ln.className = "hl-ln";
        ln.textContent = String(lIdx + 1);
        gutter.appendChild(ln);
      }

      const codeEl = document.createElement("code");
      codeEl.className = "hl-code-txt";
      appendHighlightedLine(codeEl, lineText, { isYaml: true });

      row.append(gutter, codeEl);
      codeScroll.appendChild(row);
      lineEls.push(row);
    });

    codePane.append(bar, codeScroll);
    grid.appendChild(codePane);

    // Right: Linked Annotation Callouts
    const annEls = [];
    let annCounter = null;

    if (annotations.length) {
      const side = document.createElement("div");
      side.className = "code-ann-panel";

      const sideHead = document.createElement("div");
      sideHead.className = "code-ann-head";
      const sideTitle = document.createElement("span");
      sideTitle.className = "code-ann-title";
      sideTitle.textContent = "Line callouts";
      annCounter = document.createElement("span");
      annCounter.className = "code-ann-counter";
      const sideNav = document.createElement("div");
      sideNav.className = "code-ann-nav";
      const prevA = document.createElement("button");
      prevA.type = "button";
      prevA.className = "btn sm ghost";
      prevA.textContent = "↑";
      prevA.setAttribute("aria-label", "Previous callout");
      prevA.onclick = () => setActiveAnn((activeAnnIdx - 1 + annotations.length) % annotations.length, { scrollCode: true });
      const nextA = document.createElement("button");
      nextA.type = "button";
      nextA.className = "btn sm ghost";
      nextA.textContent = "↓";
      nextA.setAttribute("aria-label", "Next callout");
      nextA.onclick = () => setActiveAnn((activeAnnIdx + 1) % annotations.length, { scrollCode: true });
      sideNav.append(annCounter, prevA, nextA);
      sideHead.append(sideTitle, sideNav);

      const list = document.createElement("div");
      list.className = "code-ann-list";

      annotations.forEach((ann, aIdx) => {
        const card = document.createElement("button");
        card.type = "button";
        card.className = "code-ann-card";
        card.onclick = () => setActiveAnn(aIdx, { scrollCode: true });

        const top = document.createElement("div");
        top.className = "code-ann-card-top";
        const num = document.createElement("span");
        num.className = "code-ann-num";
        num.textContent = String(aIdx + 1);
        const hint = document.createElement("code");
        hint.className = "code-ann-hint";
        hint.textContent = ann.line_hint;
        top.append(num, hint);

        const exp = document.createElement("div");
        exp.className = "code-ann-exp";
        appendRichText(exp, ann.explanation, { copyable: true });

        card.append(top, exp);
        list.appendChild(card);
        annEls.push(card);
      });

      // Extract runnable standalone commands inside snippet for optional quick-run hint
      if (onRun) {
        const runnable = codeLines
          .map((l) => l.trim())
          .filter((l) => /^(kubectl|k|helm)\s/.test(l) && !isTemplateOrNodeCommand(l) && !isDestructiveCommand(l));
        if (runnable.length === 1) {
          const runRow = makeCmdRow(runnable[0], { allowRun: true, onRun });
          side.append(sideHead, list, runRow);
        } else {
          side.append(sideHead, list);
        }
      } else {
        side.append(sideHead, list);
      }
      grid.appendChild(side);
    }

    function setActiveAnn(idx, { scrollCode = false } = {}) {
      activeAnnIdx = idx;
      const activeLines = new Set(mapping[idx] || []);
      lineEls.forEach((row, lIdx) => {
        const isAct = activeLines.has(lIdx);
        row.classList.toggle("active", isAct);
        const dot = row.querySelector(".code-gutter-dot");
        if (dot) dot.classList.toggle("active", isAct);
      });
      annEls.forEach((card, aIdx) => {
        card.classList.toggle("active", aIdx === idx);
      });
      if (annCounter) annCounter.textContent = `${idx + 1}/${annotations.length}`;
      if (scrollCode && mapping[idx]?.length) {
        const firstLine = lineEls[mapping[idx][0]];
        firstLine?.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
    }

    host.appendChild(grid);
    if (annotations.length) setActiveAnn(activeAnnIdx, { scrollCode: false });
  };

  renderSnippet();
  wrap.append(snipTabs, host);
  return wrap;
}

/* ============================================================
   5. Exam Radar: Trap + Interactive Rules + Symptom->Fix Cards + PSI Docs
   ============================================================ */
export function renderSymptomCards(playbook = []) {
  const wrap = document.createElement("div");
  wrap.className = "sym-list";
  const revealed = new Set();

  playbook.forEach((row, idx) => {
    const card = document.createElement("div");
    card.className = "sym-card";

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "sym-trigger";
    trigger.setAttribute("aria-expanded", "false");

    const symLeft = document.createElement("div");
    symLeft.className = "sym-left";
    const symLbl = document.createElement("span");
    symLbl.className = "sym-badge";
    symLbl.textContent = "Symptom";
    const symText = document.createElement("span");
    symText.className = "sym-text";
    appendRichText(symText, row.symptom);
    symLeft.append(symLbl, symText);

    const action = document.createElement("span");
    action.className = "sym-toggle-lbl";
    action.textContent = "Reveal fix";

    trigger.append(symLeft, action);

    const answer = document.createElement("div");
    answer.className = "sym-answer";
    answer.hidden = true;

    const causeBox = document.createElement("div");
    causeBox.className = "sym-ans-row";
    const cLbl = document.createElement("strong");
    cLbl.textContent = "Root cause: ";
    causeBox.append(cLbl);
    appendRichText(causeBox, row.cause, { copyable: true });

    const fixBox = document.createElement("div");
    fixBox.className = "sym-ans-row fix";
    const fLbl = document.createElement("strong");
    fLbl.textContent = "Fast fix: ";
    fixBox.append(fLbl);
    appendRichText(fixBox, row.fix, { copyable: true });

    answer.append(causeBox, fixBox);

    trigger.onclick = () => {
      const open = revealed.has(idx);
      if (open) revealed.delete(idx);
      else revealed.add(idx);
      const nextOpen = !open;
      card.classList.toggle("open", nextOpen);
      trigger.setAttribute("aria-expanded", String(nextOpen));
      answer.hidden = !nextOpen;
      action.textContent = nextOpen ? "Hide" : "Reveal fix";
    };

    card.append(trigger, answer);
    wrap.appendChild(card);
  });

  return wrap;
}

export function renderDocsStrip(docsLinks = []) {
  const ul = document.createElement("div");
  ul.className = "docs-strip";
  for (const d of docsLinks) {
    const item = document.createElement("div");
    item.className = "docs-strip-item";

    const a = document.createElement("a");
    a.href = d.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.className = "docs-strip-link";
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

    item.append(a, search);
    ul.appendChild(item);
  }
  return ul;
}

export function renderExamRadar(t, { showAllRules = false, ackSet = null } = {}) {
  const wrap = document.createElement("div");
  wrap.className = "radar-stack";
  const acked = ackSet || new Set();
  let expandedRules = Boolean(showAllRules);

  // 1. Exam Trap Callout (highest urgency first)
  if (t.exam_trap) {
    const trap = document.createElement("aside");
    trap.className = "study-trap";
    trap.appendChild(iconEl("alertTriangle", 17));
    const trapText = document.createElement("div");
    const trapTitle = document.createElement("strong");
    trapTitle.textContent = "Watch out on the exam: ";
    trapText.appendChild(trapTitle);
    appendRichText(trapText, t.exam_trap, { copyable: true });
    trap.appendChild(trapText);
    wrap.appendChild(trap);
  }

  // 2. Scannable Exam Rules with active "Got it" checkoff
  if (t.theory_points?.length) {
    const sec = document.createElement("section");
    sec.className = "study-section";

    const head = document.createElement("div");
    head.className = "bb-head";
    const h = document.createElement("h2");
    h.className = "study-h";
    h.textContent = "Key rules to remember";
    const prog = document.createElement("span");
    prog.className = "bb-count";
    head.append(h, prog);

    const list = document.createElement("div");
    list.className = "rules-list";

    const moreWrap = document.createElement("div");

    const drawRules = () => {
      const total = t.theory_points.length;
      const doneCount = t.theory_points.filter((_, i) => acked.has(`${t.id}:${i}`)).length;
      prog.textContent = `${doneCount} of ${total} checked`;

      list.innerHTML = "";
      const visible = expandedRules || total <= 3 ? t.theory_points : t.theory_points.slice(0, 3);
      visible.forEach((point, idx) => {
        const key = `${t.id}:${idx}`;
        const isDone = acked.has(key);
        const card = document.createElement("div");
        card.className = "rule-card" + (isDone ? " ack" : "");

        const check = document.createElement("button");
        check.type = "button";
        check.className = "rule-check" + (isDone ? " on" : "");
        check.setAttribute("aria-pressed", String(isDone));
        check.title = isDone ? "Checked" : "Mark rule understood";
        check.setAttribute("aria-label", isDone ? "Rule checked" : "Mark rule understood");
        if (isDone) check.appendChild(iconEl("check", 12));
        check.onclick = () => {
          if (acked.has(key)) acked.delete(key);
          else acked.add(key);
          drawRules();
        };

        const body = document.createElement("div");
        body.className = "rule-text";
        appendBulletText(body, point);

        card.append(check, body);
        list.appendChild(card);
      });

      moreWrap.innerHTML = "";
      if (total > 3) {
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "btn sm ghost";
        toggle.textContent = expandedRules
          ? "Show top 3 rules"
          : `Show ${total - 3} more rules`;
        toggle.onclick = () => {
          expandedRules = !expandedRules;
          drawRules();
        };
        moreWrap.appendChild(toggle);
      }
    };

    drawRules();
    sec.append(head, list, moreWrap);
    wrap.appendChild(sec);
  }

  // 3. Interactive Symptom -> Fix Troubleshooter
  if (t.debug_playbook?.length) {
    const sec = document.createElement("section");
    sec.className = "study-section";
    const head = document.createElement("div");
    head.className = "bb-head";
    const h = document.createElement("h2");
    h.className = "study-h";
    h.textContent = "Quick troubleshooter";
    const hint = document.createElement("span");
    hint.className = "bb-count";
    hint.textContent = "Guess the cause, then click to reveal";
    head.append(h, hint);
    sec.append(head, renderSymptomCards(t.debug_playbook));
    wrap.appendChild(sec);
  }

  // 4. Official docs & PSI search strip
  if (t.docs_links?.length) {
    const sec = document.createElement("section");
    sec.className = "study-section";
    const h = document.createElement("h2");
    h.className = "study-h";
    h.textContent = "Official exam docs";
    sec.append(h, renderDocsStrip(t.docs_links));
    wrap.appendChild(sec);
  }

  return wrap;
}

/* ============================================================
   6. Searchable Cheat Sheet & YAML Skeleton
   ============================================================ */
export function renderCheatsheetContent(t, { allowRun = false, onRun = null } = {}) {
  const wrap = document.createElement("div");
  wrap.className = "cheat-stack";
  const items = t.cheatsheet || [];

  let query = "";
  const list = document.createElement("ul");
  list.className = "study-cheats";

  const drawList = () => {
    list.innerHTML = "";
    const q = query.trim().toLowerCase();
    const filtered = q
      ? items.filter((it) => `${it.label} ${it.command} ${it.note || ""}`.toLowerCase().includes(q))
      : items;
    if (!filtered.length) {
      const empty = document.createElement("li");
      empty.className = "study-cheat-empty";
      empty.textContent = "No commands match your filter.";
      list.appendChild(empty);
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

      li.append(label, makeCmdRow(item.command, { allowRun: Boolean(allowRun && onRun), onRun }));
      list.appendChild(li);
    }
  };

  if (items.length >= 4) {
    const search = document.createElement("input");
    search.type = "search";
    search.className = "input cheat-search";
    search.placeholder = "Filter commands…";
    search.setAttribute("aria-label", "Filter cheat sheet commands");
    search.oninput = () => {
      query = search.value;
      drawList();
    };
    wrap.appendChild(search);
  }

  drawList();
  wrap.appendChild(list);

  if (t.yaml_template) {
    wrap.appendChild(renderHighlightedCodeBlock(t.yaml_template, { label: "Exam-ready YAML skeleton" }));
  }

  return wrap;
}

/* ============================================================
   7. Interactive Architecture Flow Fallback (when no SVG diagram)
   ============================================================ */
export function renderInteractiveFlowFallback(nodes = [], { onRun = null } = {}) {
  const sec = document.createElement("section");
  sec.className = "study-section";
  if (!nodes.length) return sec;

  const h = document.createElement("h2");
  h.className = "study-h";
  h.textContent = "Architecture flow";
  sec.appendChild(h);

  let activeIdx = 0;
  const byBranch = new Map();
  nodes.forEach((n, globalIdx) => {
    if (!byBranch.has(n.branch)) byBranch.set(n.branch, []);
    byBranch.get(n.branch).push({ ...n, globalIdx });
  });

  const list = document.createElement("div");
  list.className = "study-flow-list";
  const inspector = document.createElement("div");
  inspector.className = "study-flow-inspector";

  const update = (idx) => {
    activeIdx = idx;
    const cur = nodes[idx];
    list.querySelectorAll(".study-flow-node.interactive").forEach((node) => {
      node.classList.toggle("active", Number(node.dataset.idx) === idx);
    });
    inspector.innerHTML = "";
    const ih = document.createElement("div");
    ih.className = "study-flow-inspector-head";
    ih.textContent = `Stage ${idx + 1}/${nodes.length}: ${cur.label}`;
    const det = document.createElement("p");
    det.className = "study-text";
    appendRichText(det, cur.detail, { copyable: true });
    inspector.append(ih, det);
    if (cur.inspect_cmd) {
      inspector.appendChild(makeCmdRow(cur.inspect_cmd, { allowRun: Boolean(onRun), onRun }));
    }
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
      btn.className = "study-flow-node interactive" + (item.globalIdx === activeIdx ? " active" : "");
      btn.dataset.idx = String(item.globalIdx);
      btn.textContent = item.label;
      btn.onclick = () => update(item.globalIdx);
      strip.appendChild(btn);
    });
    list.appendChild(strip);
  }

  sec.append(list, inspector);
  update(activeIdx);
  return sec;
}
