// review.js — Post-Mock Exam Detailed Review modal with filters, domain bars & copyable CLI
import { api } from "./api.js?v=11.0";
import { el, toast, copyText, openDialog, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=11.0";

let bound = false;

function bindModal() {
  if (bound) return;
  const dlg = el("review-modal");
  if (!dlg) return;
  bound = true;
  wireDialogBackdropDismiss(dlg);
  el("review-close")?.addEventListener("click", () => closeDialog(dlg));
}

export async function openExamReview(sessionId, { onOpenCodex } = {}) {
  bindModal();
  const dlg = el("review-modal");
  const body = el("review-body");
  const sub = el("review-sub");
  if (!dlg || !body) return;
  body.innerHTML = "";
  const loading = document.createElement("div");
  loading.className = "row";
  loading.textContent = "Loading detailed exam review…";
  body.appendChild(loading);
  openDialog(dlg);

  try {
    const data = await api(`/api/sessions/${encodeURIComponent(sessionId)}/review`);
    const s = data.summary || {};
    if (sub) {
      sub.textContent = `${data.title} · Score ${s.score_pct}% (${s.earned_weight}/${s.total_weight} weight · ${s.passed_exam ? "Pass" : "Fail"}) · ${s.duration_minutes}m`;
    }

    let filter = "all";
    const items = data.items || [];

    const render = () => {
      body.innerHTML = "";

      const domWrap = document.createElement("div");
      domWrap.className = "kp-panel";
      domWrap.style.marginBlockEnd = "12px";
      const domBody = document.createElement("div");
      domBody.className = "kp-panel-body";
      domBody.style.gap = "8px";
      for (const [dom, st] of Object.entries(s.per_domain || {})) {
        const pct = st.weight ? Math.round((Number(st.earned_weight || 0) / Number(st.weight)) * 100) : (st.total ? Math.round((st.passed / st.total) * 100) : 0);
        const row = document.createElement("div");
        row.style.cssText = "display:grid;grid-template-columns:minmax(160px,1.2fr) 1fr auto;gap:10px;align-items:center;font-size:var(--text-xs)";
        const name = document.createElement("span");
        name.textContent = dom.split(",")[0];
        const track = document.createElement("div");
        track.className = "kp-bar-track";
        const fill = document.createElement("div");
        fill.className = `kp-bar-fill${pct >= 66 ? " pass" : ""}`;
        fill.style.setProperty("--p", String(Math.max(0, Math.min(1, pct / 100))));
        track.appendChild(fill);
        const val = document.createElement("span");
        val.className = "mono";
        val.style.color = "var(--ink-muted)";
        val.textContent = `${st.passed}/${st.total} (${st.earned_weight}/${st.weight}w)`;
        row.append(name, track, val);
        domBody.appendChild(row);
      }
      domWrap.appendChild(domBody);
      body.appendChild(domWrap);

      const filterBar = document.createElement("div");
      filterBar.className = "pill-row";
      filterBar.style.marginBlockEnd = "12px";
      const failedCount = items.filter((it) => it.state !== "passed").length;
      const flaggedCount = items.filter((it) => it.flagged).length;
      for (const [id, label] of [
        ["all", `All (${items.length})`],
        ["failed", `Failed / partial (${failedCount})`],
        ["flagged", `Flagged (${flaggedCount})`],
      ]) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = `btn sm${filter === id ? " primary" : ""}`;
        b.textContent = label;
        b.onclick = () => { filter = id; render(); };
        filterBar.appendChild(b);
      }
      body.appendChild(filterBar);

      const filtered = items.filter((it) => {
        if (filter === "failed") return it.state !== "passed";
        if (filter === "flagged") return Boolean(it.flagged);
        return true;
      });
      if (!filtered.length) {
        const empty = document.createElement("div");
        empty.className = "row";
        empty.textContent = "No tasks match this filter.";
        body.appendChild(empty);
        return;
      }

      for (const item of filtered) {
        const card = document.createElement("div");
        card.className = `review-card ${item.state === "passed" ? "pass" : "fail"}`;

        const head = document.createElement("div");
        head.className = "review-card-head";
        const title = document.createElement("strong");
        title.textContent = `Q${Number(item.order_index) + 1}. ${item.title}`;
        const badges = document.createElement("span");
        badges.className = "bank-item-meta";
        const mins = (Number(item.active_seconds || 0) / 60).toFixed(1);
        const ctxBadge = item.context_switched ? "ctx ok" : `ctx ${item.context_name}`;
        badges.textContent = `${item.domain.split(",")[0]} · ${item.difficulty} · ${item.earned_weight}/${item.weight}% · ${mins}m/${item.estimated_minutes}m · ${ctxBadge}${item.flagged ? " · Flagged" : ""}`;
        head.append(title, badges);
        card.appendChild(head);

        if (item.check_results?.length) {
          const ul = document.createElement("div");
          ul.className = "review-checks";
          for (const cr of item.check_results) {
            const line = document.createElement("div");
            line.className = cr.status === "PASS" ? "row done" : "row error";
            line.textContent = `[${cr.status}] ${cr.description}`;
            ul.appendChild(line);
          }
          card.appendChild(ul);
        }

        if (item.coach?.tips?.length) {
          const tips = document.createElement("div");
          tips.className = "bank-item-meta";
          tips.style.marginBlock = "4px";
          tips.textContent = `Speed Coach (${item.coach.command_count || 0} cmds · ${item.coach.pacing_ratio}x): ${item.coach.tips[0]}`;
          card.appendChild(tips);
        }

        if (item.reference_solution || item.fast_solution_commands?.length) {
          const det = document.createElement("details");
          det.style.marginBlockStart = "6px";
          if (item.state !== "passed") det.open = true;
          const sum = document.createElement("summary");
          sum.style.cursor = "pointer";
          sum.style.fontSize = "var(--text-xs)";
          sum.textContent = "Reference solution & fast CLI";
          const solWrap = document.createElement("div");
          solWrap.style.marginBlockStart = "6px";
          const fast = item.fast_solution_commands?.length
            ? `Fast CLI:\n${item.fast_solution_commands.join("\n")}\n\n`
            : "";
          const solText = `${fast}${item.reference_solution || ""}`.trim();
          const cpBtn = document.createElement("button");
          cpBtn.type = "button";
          cpBtn.className = "btn sm ghost";
          cpBtn.style.marginBlockEnd = "6px";
          cpBtn.textContent = "Copy CLI / solution";
          cpBtn.onclick = () => copyText(item.fast_solution_commands?.join(" && ") || solText, cpBtn);
          const pre = document.createElement("pre");
          pre.className = "code-block";
          pre.textContent = solText;
          solWrap.append(cpBtn, pre);
          det.append(sum, solWrap);
          card.appendChild(det);
        }

        if (item.codex_topic_id && onOpenCodex) {
          const actRow = document.createElement("div");
          actRow.style.marginBlockStart = "6px";
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn sm ghost";
          btn.textContent = "Open lesson in Curriculum";
          btn.onclick = () => {
            closeDialog(dlg);
            onOpenCodex(item.codex_topic_id);
          };
          actRow.appendChild(btn);
          card.appendChild(actRow);
        }

        body.appendChild(card);
      }
    };

    render();
  } catch (error) {
    body.innerHTML = "";
    const errRow = document.createElement("div");
    errRow.className = "row error";
    errRow.textContent = error?.message || "Failed to load exam review.";
    body.appendChild(errRow);
    toast(error.message, "error");
  }
}
