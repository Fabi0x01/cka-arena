// home.js — KubeCraft v4 Overview (Live 3-Node Topology Strip, CNCF Blueprint Table, Focus Queue, Certification Gate & Quick Launch)
import { api } from "./api.js?v=12.0";
import { el } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";
import { makeK8sKindBadge } from "./syntax.js?v=12.0";

const DOMAIN_LABEL = {
  "Troubleshooting": "Troubleshooting",
  "Cluster Architecture, Installation & Configuration": "Cluster Architecture",
  "Services & Networking": "Services & Networking",
  "Workloads & Scheduling": "Workloads & Scheduling",
  "Storage": "Storage",
};

function mk(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function fmtCrit(crit, unit = "%", invert = false) {
  if (!crit || crit.value === null || crit.value === undefined) return "—";
  return invert ? `${crit.value}x` : `${crit.value}${unit}`;
}

export function initHome({
  onNavigate,
  onOpenTopic,
  onOpenDomain,
  onOpenProgressTab,
  onLaunchQuick,
  onLaunchArchetype,
  onOpenScratch,
  onOpenDrills,
  onPowerAction,
  getActiveSession,
  getClusterStatus,
}) {
  const root = el("home-root");
  let data = {
    readiness: null,
    study: null,
    plan: null,
    workout: null,
    coverage: null,
  };
  let clusterStatus = getClusterStatus?.() || { state: "unknown" };
  let activeSession = getActiveSession?.() || null;
  let lastClusterRenderKey = "";

  function clusterKey(status) {
    const vms = (status?.vms || []).map((v) => `${v.name}:${v.state}`).join(",");
    return `${status?.state || "unknown"}|${vms}`;
  }

  function triggerWorkoutBlock(block) {
    if (!block) return;
    if (block.action_type === "fsrs_drills") {
      onOpenDrills?.({
        mode: block.mode || "mixed",
        limit: block.limit || 6,
        title: block.title || "FSRS active drills",
      });
    } else if (block.action_type === "practice_archetype" && block.archetype_id) {
      onLaunchArchetype?.(block.archetype_id);
    } else {
      onLaunchQuick?.(block.variant || "study", block.count || 5);
    }
  }

  function render() {
    if (!root) return;
    root.innerHTML = "";

    const r = data.readiness;
    const s = data.study;
    const p = data.plan;
    const w = data.workout;
    const cov = data.coverage;
    const cState = clusterStatus?.state || "unknown";
    const sess = activeSession?.session?.status === "active" ? activeSession.session : null;

    // Active session banner
    if (sess) {
      const banner = mk("div", "ov-active-banner");
      const left = mk("div", "ov-active-left");
      left.appendChild(mk("span", "ov-active-dot"));
      const txtWrap = mk("div");
      const passed = sess.counts?.passed ?? 0;
      const total = sess.counts?.total ?? 0;
      txtWrap.append(
        mk("strong", "", `Active session: ${sess.title || "Practice session"}`),
        document.createElement("br"),
        mk("span", "ov-active-sub", `${passed}/${total} passed (${sess.variant || sess.mode})`),
      );
      left.appendChild(txtWrap);
      const resumeBtn = mk("button", "btn sm primary", "Resume in Exam Lab");
      resumeBtn.type = "button";
      resumeBtn.onclick = () => onNavigate?.(null);
      banner.append(left, resumeBtn);
      root.appendChild(banner);
    }

    const cReady = cState === "ready";
    if (!cReady) {
      const cb = mk("div", "ov-status-banner");
      const left = mk("div", "ov-active-left");
      left.appendChild(mk("span", `topo-dot ${cState === "starting" ? "warn" : "down"}`));
      const txtWrap = mk("div");
      const stateTitle = cState === "starting"
        ? "Cluster is starting up…"
        : cState === "degraded"
          ? "Cluster is degraded — API server unreachable"
          : "Local lab cluster is stopped";
      const stateSub = cState === "starting"
        ? (clusterStatus?.detail || "Waiting for nodes and kube-apiserver to become Ready.")
        : "Curriculum reading and FSRS drills work offline. Power on the 3-node cluster to run live labs and mock exams.";
      txtWrap.append(
        mk("strong", "", stateTitle),
        document.createElement("br"),
        mk("span", "ov-active-sub", stateSub),
      );
      left.appendChild(txtWrap);
      if (cState !== "starting") {
        const bootBtn = mk("button", "btn sm primary", "Power on cluster");
        bootBtn.type = "button";
        bootBtn.onclick = () => onPowerAction?.("start");
        cb.append(left, bootBtn);
      } else {
        cb.appendChild(left);
      }
      root.appendChild(cb);
    }

    // New-user onboarding strip
    if (s && r && Number(s.completed_topics || 0) === 0 && Number(r.mastered_or_passed_count || 0) === 0) {
      const ob = mk("section", "kp-panel");
      const obHead = mk("div", "kp-panel-head");
      obHead.append(mk("span", "kp-panel-title", "First time here? Choose where to start"), mk("span", "badge accent", "No cluster needed"));
      const obBody = mk("div", "kp-panel-body");
      obBody.style.cssText = "flex-direction:row;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px";
      obBody.appendChild(mk("span", "ov-active-sub", "Calibrate your study track in 3 minutes, or jump straight into Module 1."));
      const acts = mk("div", "pill-row");
      const diagBtn = mk("button", "btn sm primary", "Open curriculum");
      diagBtn.type = "button";
      diagBtn.onclick = () => onNavigate?.("study");
      const mod1Btn = mk("button", "btn sm", "Start RBAC lesson");
      mod1Btn.type = "button";
      mod1Btn.onclick = () => onOpenTopic?.("ca-rbac-foundations");
      acts.append(diagBtn, mod1Btn);
      obBody.appendChild(acts);
      ob.append(obHead, obBody);
      root.appendChild(ob);
    }

    // 1. Operational Command Header
    const cmdHead = mk("section", "ov-cmd-head");
    const cmdLeft = mk("div", "ov-cmd-left");
    const titleRow = mk("div", "ov-cmd-title-row");
    titleRow.appendChild(mk("h1", "ov-cmd-title", "Cluster exam readiness"));

    const dateBtn = mk("button", "ov-date-btn");
    dateBtn.type = "button";
    const dateLabel = p?.exam_target_date
      ? (p.days_remaining != null ? `Exam ${p.exam_target_date} (${p.days_remaining}d left)` : `Exam ${p.exam_target_date}`)
      : "Set exam date";
    dateBtn.append(iconEl("clock", 12), document.createTextNode(dateLabel));
    dateBtn.onclick = () => onOpenProgressTab?.("overview");
    titleRow.appendChild(dateBtn);

    const cmdSub = mk("div", "ov-cmd-sub");
    const addStat = (val, text) => {
      const sp = mk("span");
      sp.append(mk("strong", "", val), document.createTextNode(` ${text}`));
      cmdSub.appendChild(sp);
    };
    addStat(s ? `${s.completed_topics}/${s.total_topics}` : "—", "topics cleared");
    addStat(r ? `${r.mastered_or_passed_count}/${r.total_archetypes}` : "—", "archetypes");
    addStat(cov?.published != null ? String(cov.published) : "—", "published labs");
    if (s?.streak_days) addStat(`${s.streak_days}d`, "streak");
    cmdLeft.append(titleRow, cmdSub);

    const recTopic = s?.topics?.find((t) => t.id === s?.recommended_topic_id) || s?.topics?.[0] || null;
    const cmdActions = mk("div", "pill-row");
    const mockBtn = mk("button", "btn lg", "Start 120m mock exam");
    mockBtn.type = "button";
    mockBtn.disabled = !cReady;
    mockBtn.title = cReady ? "Start full 120-minute blind mock exam" : "Power on cluster first";
    mockBtn.onclick = () => onLaunchQuick?.("blind_exam", 15);
    const nextBtn = mk("button", "btn lg primary", recTopic ? "Continue next lesson" : "Open curriculum");
    nextBtn.type = "button";
    nextBtn.onclick = () => (recTopic ? onOpenTopic?.(recTopic.id) : onNavigate?.("study"));
    cmdActions.append(mockBtn, nextBtn);

    cmdHead.append(cmdLeft, cmdActions);
    root.appendChild(cmdHead);

    // 2. Live 3-Node Kubernetes Cluster Topology Strip
    const strip = mk("section", "topo-strip");
    strip.setAttribute("aria-label", "Cluster node topology");
    const chain = mk("div", "topo-nodes-chain");

    const vms = Array.isArray(clusterStatus?.vms) && clusterStatus.vms.length
      ? clusterStatus.vms
      : [
          { name: "controlplane", state: cState === "ready" ? "running" : cState === "off" ? "stopped" : cState },
          { name: "node01", state: cState === "ready" ? "running" : cState === "off" ? "stopped" : cState },
          { name: "node02", state: cState === "ready" ? "running" : cState === "off" ? "stopped" : cState },
        ];

    vms.slice(0, 3).forEach((vm, idx) => {
      if (idx > 0) chain.appendChild(mk("div", "topo-connector"));
      const rawSt = String(vm.state || "unknown").toLowerCase();
      const cls = rawSt === "running" || rawSt === "ready"
        ? "ready"
        : rawSt === "daemon_down"
          ? "down"
          : (rawSt.includes("start") || rawSt.includes("stop") || rawSt === "degraded")
            ? "warn"
            : "";
      const box = mk("div", `topo-node-box${cls === "ready" ? " ready" : cls === "down" ? " down" : ""}`);

      const top = mk("div", "topo-node-top");
      const nameWrap = mk("span", "topo-node-name");
      nameWrap.append(mk("span", `topo-dot ${cls}`), document.createTextNode(vm.name));
      const stateLabel = rawSt === "running" || rawSt === "ready" ? "Ready" : rawSt === "stopped" || rawSt === "off" ? "Stopped" : rawSt;
      top.append(nameWrap, mk("span", `topo-node-state ${cls}`, stateLabel));

      const tags = mk("div", "topo-node-tags");
      const isCp = String(vm.name).includes("control");
      const comps = isCp ? ["apiserver", "etcd", "scheduler"] : ["kubelet", "containerd", "worker"];
      for (const comp of comps) {
        tags.appendChild(mk("span", "topo-comp-tag", comp));
      }
      box.append(top, tags);
      chain.appendChild(box);
    });

    const controls = mk("div", "topo-controls");
    const btnStart = mk("button", "btn sm primary", "Power on");
    btnStart.type = "button";
    btnStart.disabled = cState === "ready" || cState === "starting";
    btnStart.onclick = () => onPowerAction?.("start");
    const btnRestart = mk("button", "btn sm", "Restart");
    btnRestart.type = "button";
    btnRestart.disabled = cState === "off" || cState === "stopping" || cState === "starting";
    btnRestart.onclick = () => onPowerAction?.("restart");
    const btnStop = mk("button", "btn sm", "Stop");
    btnStop.type = "button";
    btnStop.disabled = cState === "off" || cState === "stopping";
    btnStop.onclick = () => onPowerAction?.("stop");
    controls.append(btnStart, btnRestart, btnStop);

    strip.append(chain, controls);
    root.appendChild(strip);

    // 3. 62 / 38 Two-Column Blueprint Workspace
    const mainGrid = mk("section", "ov-main-grid");
    const leftCol = mk("div", "stack");
    const rightCol = mk("div", "stack");

    // Left Panel 1: CNCF Exam Blueprint Table
    const bpPanel = mk("section", "kp-panel");
    const bpHead = mk("div", "kp-panel-head");
    bpHead.append(
      mk("span", "kp-panel-title", "CNCF exam blueprint"),
      mk("span", "kp-panel-meta", "kubectl get domains"),
    );
    const tbl = mk("table", "bp-table");
    const thead = mk("thead");
    const hr = mk("tr");
    for (const h of ["Domain", "Weight", "Topics", "Mastery"]) {
      hr.appendChild(mk("th", "", h));
    }
    thead.appendChild(hr);
    const tbody = mk("tbody");
    const shields = s?.domain_shields || [
      { domain: "Troubleshooting", weight_pct: 30, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Cluster Architecture, Installation & Configuration", weight_pct: 25, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Services & Networking", weight_pct: 20, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Workloads & Scheduling", weight_pct: 15, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Storage", weight_pct: 10, completed: 0, total: 0, progress_ratio: 0 },
    ];
    for (const sh of shields) {
      const tr = mk("tr");
      tr.tabIndex = 0;
      tr.setAttribute("role", "button");
      tr.onclick = () => onOpenDomain?.(sh.domain);
      tr.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onOpenDomain?.(sh.domain);
        }
      };
      tr.title = `Open ${sh.domain} in Curriculum`;
      const ratio = sh.total ? sh.completed / sh.total : (sh.progress_ratio || 0);
      const pct = Math.round(Math.max(0, Math.min(1, ratio)) * 100);
      const tdDom = mk("td", "bp-domain", DOMAIN_LABEL[sh.domain] || sh.domain);
      const tdW = mk("td", "bp-weight", `${sh.weight_pct}%`);
      const tdT = mk("td", "bp-topics", sh.total ? `${sh.completed}/${sh.total}` : "—");
      const tdM = mk("td");
      const mCell = mk("div", "bp-mastery-cell");
      const track = mk("div", "kp-bar-track");
      const fill = mk("div", `kp-bar-fill${pct >= 100 ? " pass" : ""}`);
      fill.style.setProperty("--p", String(Math.max(0, Math.min(1, ratio))));
      track.appendChild(fill);
      mCell.append(track, mk("span", "bp-pct", `${pct}%`));
      tdM.appendChild(mCell);
      tr.append(tdDom, tdW, tdT, tdM);
      tbody.appendChild(tr);
    }
    tbl.append(thead, tbody);
    bpPanel.append(bpHead, tbl);
    leftCol.appendChild(bpPanel);

    // Left Panel 2: Today's 15-minute focus queue
    const qPanel = mk("section", "kp-panel");
    const qHead = mk("div", "kp-panel-head");
    const qMetaParts = [];
    if (r?.reviews_due != null) qMetaParts.push(`${r.reviews_due} reviews`);
    if (w?.drills_due != null) qMetaParts.push(`${w.drills_due} drills`);
    if (w?.avg_retrievability != null) qMetaParts.push(`${w.avg_retrievability}% recall`);
    qHead.append(
      mk("span", "kp-panel-title", "Today's 15-minute focus queue"),
      mk("span", "kp-panel-meta", qMetaParts.join(", ") || "Daily plan"),
    );
    const qList = mk("div", "kp-list");
    const blocks = (w?.blocks || []).slice(0, 3);
    if (blocks.length) {
      blocks.forEach((b, idx) => {
        const row = mk("div", "kp-list-row");
        const info = mk("div", "queue-row-info");
        const titleLine = mk("div", "queue-row-title-line");
        if (b.archetype_id) titleLine.appendChild(makeK8sKindBadge(b.archetype_id, { compact: true }));
        titleLine.appendChild(mk("span", "queue-row-title", b.title));
        const sub = mk("div", "queue-row-sub");
        sub.append(mk("span", "badge", `${b.minutes} min`), mk("span", "", b.detail || ""));
        info.append(titleLine, sub);
        const btn = mk("button", `btn sm${idx === 0 ? " primary" : ""}`, idx === 0 ? "Start" : idx === 1 ? "Practice" : "Open");
        btn.type = "button";
        btn.onclick = () => triggerWorkoutBlock(b);
        row.append(info, btn);
        qList.appendChild(row);
      });
    } else {
      const row = mk("div", "kp-list-row");
      row.appendChild(mk("span", "kp-panel-meta", "Loading daily workout queue…"));
      qList.appendChild(row);
    }
    qPanel.append(qHead, qList);
    leftCol.appendChild(qPanel);

    // Right Panel 1: Certification Gate
    const gPanel = mk("section", "kp-panel");
    const gHead = mk("div", "kp-panel-head");
    const verdict = r?.verdict || "building";
    const vText = verdict === "go" ? "Ready" : verdict === "almost" ? "Almost ready" : r ? "Not ready" : "Syncing";
    const vCls = verdict === "go" ? "pass" : verdict === "almost" ? "warn" : "bad";
    gHead.append(
      mk("span", "kp-panel-title", "Certification gate"),
      mk("span", `badge ${r ? vCls : ""}`, vText),
    );
    const gBody = mk("div", "kp-panel-body");
    const scoreRow = mk("div", "gate-score-row");
    scoreRow.append(
      mk("span", "gate-score-val", r ? `${Number(r.readiness_score || 0).toFixed(1)}%` : "—"),
      mk("span", "kp-panel-meta", "Pass bar 66%"),
    );

    const gateRows = mk("div", "gate-rows");
    for (const [label, crit, unit, inv] of [
      ["Mock exam avg (>= 75%)", r?.criteria?.mock_exam_avg, "%", false],
      ["Domain floor (>= 55%)", r?.criteria?.domain_floor, "%", false],
      ["Syllabus coverage (>= 85%)", r?.criteria?.syllabus_coverage_pct, "%", false],
      ["Median pacing (<= 1.0x)", r?.criteria?.median_pacing_ratio, "", true],
    ]) {
      const gr = mk("div", "gate-row");
      gr.append(
        mk("span", "", label),
        mk("strong", crit?.ok ? "ok" : (crit?.value != null ? "miss" : ""), fmtCrit(crit, unit, inv)),
      );
      gateRows.appendChild(gr);
    }

    const gate = r?.certification_gate;
    const slotLabelRow = mk("div", "gate-score-row");
    slotLabelRow.append(
      mk("span", "label", "Qualifying mock slots"),
      mk("span", "kp-panel-meta", gate ? `${gate.consecutive_passes} of ${gate.required_consecutive} mocks` : "—"),
    );
    const slots = mk("div", "gate-slots");
    const req = gate?.required_consecutive || 3;
    const passes = gate?.consecutive_passes || 0;
    const recentQual = (gate?.qualifying_attempts || []).slice(0, req).reverse();
    for (let i = 0; i < req; i += 1) {
      const att = i < passes ? recentQual[recentQual.length - passes + i] : null;
      slots.appendChild(mk("div", `gate-slot${att ? " pass" : ""}`, att ? `${att.score_pct}% pass` : `Slot ${i + 1}`));
    }
    gBody.append(scoreRow, gateRows, slotLabelRow, slots);
    gPanel.append(gHead, gBody);
    rightCol.appendChild(gPanel);

    // Right Panel 2: Quick Launch (clean hairline buttons, zero trailing arrows)
    const qlPanel = mk("section", "kp-panel");
    const qlHead = mk("div", "kp-panel-head");
    qlHead.append(
      mk("span", "kp-panel-title", "Quick launch"),
      mk("span", "kp-panel-meta", "Direct CLI"),
    );
    const qlList = mk("div", "kp-list");
    const quickItems = [
      { label: "Blind mock exam (120m)", meta: "Exam sim", icon: "clock", action: () => onLaunchQuick?.("blind_exam", 15) },
      { label: "Weakness repair lab", meta: "Adaptive", icon: "target", action: () => onLaunchQuick?.("weakness_drill", 5) },
      { label: "Speed blitz", meta: "5m sprint", icon: "zap", action: () => onLaunchQuick?.("speed_blitz", 5) },
      { label: "Scratch terminal", meta: "kubectl", icon: "terminal", action: () => onOpenScratch?.() },
    ];
    for (const item of quickItems) {
      const btn = mk("button", "kp-list-row-btn");
      btn.type = "button";
      const l = mk("span", "kp-list-left");
      l.append(iconEl(item.icon, 14), document.createTextNode(item.label));
      btn.append(l, mk("span", "kp-list-meta", item.meta));
      btn.onclick = item.action;
      qlList.appendChild(btn);
    }
    qlPanel.append(qlHead, qlList);
    rightCol.appendChild(qlPanel);

    mainGrid.append(leftCol, rightCol);
    root.appendChild(mainGrid);
  }

  async function refresh() {
    const [readiness, study, plan, workout, coverage] = await Promise.allSettled([
      api("/api/readiness"),
      api("/api/study/overview"),
      api("/api/study-plan/today"),
      api("/api/readiness/workout"),
      api("/api/bank/coverage"),
    ]);
    if (readiness.status === "fulfilled") data.readiness = readiness.value;
    if (study.status === "fulfilled") data.study = study.value;
    if (plan.status === "fulfilled") data.plan = plan.value;
    if (workout.status === "fulfilled") data.workout = workout.value;
    if (coverage.status === "fulfilled") data.coverage = coverage.value;
    render();
  }

  function updateCluster(status) {
    clusterStatus = status || { state: "unknown" };
    const nextKey = clusterKey(clusterStatus);
    if (nextKey === lastClusterRenderKey) return;
    lastClusterRenderKey = nextKey;
    render();
  }

  function updateSession(session) {
    activeSession = session || null;
    render();
  }

  render();
  return { refresh, updateCluster, updateSession };
}
