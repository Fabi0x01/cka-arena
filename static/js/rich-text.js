// rich-text.js — Shared safe DOM rich-text, syntax-highlighted command row, code block, section, fold, and table builders
import { copyText } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";
import { renderCodeBlock, renderHighlightedCmd, detectCodeLang } from "./syntax.js?v=12.0";

export function appendCodeTokens(parent, text, { copyable = false } = {}) {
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

export function appendRichText(parent, text, { copyable = false } = {}) {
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

export function appendBulletText(parent, point) {
  const s = String(point || "");
  const colonIdx = s.indexOf(": ");
  if (!s.startsWith("**") && colonIdx > 3 && colonIdx <= 52 && !s.slice(0, colonIdx).includes("`")) {
    const lead = `**${s.slice(0, colonIdx)}**: `;
    appendRichText(parent, lead + s.slice(colonIdx + 2), { copyable: true });
    return;
  }
  appendRichText(parent, s, { copyable: true });
}

export function isTemplateOrNodeCommand(cmdText) {
  if (/<[A-Za-z0-9_.:-]+>|\bYOUR_[A-Z0-9_]+\b|\.\.\./.test(cmdText)) return true;
  if (/^\s*(?:sudo\s+)?(?:crictl|journalctl|systemctl|kubeadm|etcdutl|etcdctl)\b/.test(cmdText)) return true;
  if (/^\s*(?:sudo\s+)?(?:vi|vim|nano)\s+\/etc\//.test(cmdText)) return true;
  return false;
}

export function isDestructiveCommand(cmdText) {
  return /\b(delete|drain|cordon|uncordon|replace\s+--force|rm\s+-)\b/i.test(cmdText);
}

export function makeSection(heading) {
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

export function makeFold(summaryText, badgeText, contentNode, { defaultOpen = false } = {}) {
  const det = document.createElement("details");
  det.className = "study-fold";
  if (defaultOpen) det.open = true;
  const sum = document.createElement("summary");
  const lbl = document.createElement("span");
  lbl.textContent = summaryText;
  sum.appendChild(lbl);
  if (badgeText) {
    const badge = document.createElement("span");
    badge.className = "study-fold-hint";
    badge.textContent = badgeText;
    sum.appendChild(badge);
  }
  const body = document.createElement("div");
  body.className = "study-fold-body";
  body.appendChild(contentNode);
  det.append(sum, body);
  return det;
}

export function makePre(codeText, { lang = "auto" } = {}) {
  const wrap = document.createElement("div");
  const detected = detectCodeLang(codeText, lang);
  wrap.className = `study-pre-wrap lang-${detected}`;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn sm ghost study-pre-copy";
  btn.append(iconEl("copy", 12), document.createTextNode("Copy"));
  btn.onclick = () => copyText(codeText, btn);
  const block = renderCodeBlock(codeText, detected);
  block.classList.add("study-pre");
  block.title = "Click Copy to reuse";
  wrap.append(btn, block);
  return wrap;
}

export function makeCmdRow(cmdText, { allowRun = false, onRun = null } = {}) {
  const row = document.createElement("div");
  row.className = "study-cmd";
  row.title = "Click to copy";

  const prompt = document.createElement("span");
  prompt.className = "study-cmd-prompt";
  prompt.setAttribute("aria-hidden", "true");
  prompt.textContent = "$";

  const code = renderHighlightedCmd(cmdText);
  code.classList.add("study-cmd-code");
  code.onclick = () => copyText(cmdText, row);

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

  if (allowRun && onRun && !isTemplateOrNodeCommand(cmdText) && !isDestructiveCommand(cmdText)) {
    const runBtn = document.createElement("button");
    runBtn.type = "button";
    runBtn.className = "btn sm";
    runBtn.title = "Run command in active terminal";
    runBtn.append(iconEl("play", 12), document.createTextNode("Run"));
    runBtn.onclick = () => onRun(cmdText);
    acts.appendChild(runBtn);
  }

  row.append(prompt, code, acts);
  return row;
}

export function buildTable(headers, rows, caption, { copyableCols = true } = {}) {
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
