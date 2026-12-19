// home.js — CKA Pass Command Center v2 (100% real API data, zero fabricated metrics)
import { api } from "./api.js?v=9.0";
import { el, toast } from "./ui.js?v=9.0";
import { iconEl } from "./icons.js?v=9.0";

const DOMAIN_SHORT = {
  "Troubleshooting": "Troubleshooting",
  "Cluster Architecture, Installation & Configuration": "Cluster Architecture",
  "Services & Networking": "Services & Networking",
  "Workloads & Scheduling": "Workloads & Scheduling",
  "Storage": "Storage",
};

const CLUSTER_LABEL = {
  ready: "Online · 3/3 Ready",
  off: "Offline",
  starting: "Starting…",
  stopping: "Stopping…",
  degraded: "Degraded",
  daemon_down: "Daemon Down",
  unknown: "Checking…",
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

function critRatio(crit, invert = false) {
  if (!crit || crit.value === null || crit.value === undefined) return 0;
  if (invert) return Math.max(0.08, Math.min(1, crit.target / Math.max(0.2, crit.value)));
  return Math.max(0, Math.min(1, crit.value / Math.max(1, crit.target)));
}

export function initHome({
  onNavigate,
  onOpenTopic,
  onOpenDomain,
  onOpenProgressTab,
  onLaunchQuick,
  onLaunchArchetype,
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

  function triggerWorkoutBlock(block) {
    if (!block) return;
    if (block.action_type === "fsrs_drills") {
      onOpenDrills?.({
        mode: block.mode || "mixed",
        limit: block.limit || 6,
        title: block.title || "FSRS Active Drills",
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

    // 0. Active Session Banner (only when a session is active)
    if (sess) {
      const banner = mk("div", "ov-active-banner");
      const left = mk("div", "ov-active-left");
      left.appendChild(mk("span", "ov-active-dot"));
      const txtWrap = mk("div");
      const passed = sess.counts?.passed ?? 0;
      const total = sess.counts?.total ?? 0;
      txtWrap.append(
        mk("strong", "", `Active session: ${sess.title || "Practice Session"}`),
        document.createElement("br"),
        mk("span", "ov-active-sub", `${passed}/${total} passed · mode: ${sess.variant || sess.mode}`),
      );
      left.appendChild(txtWrap);
      const resumeBtn = mk("button", "btn sm primary", "Resume in Exam Lab →");
      resumeBtn.type = "button";
      resumeBtn.onclick = () => onNavigate?.(null);
      banner.append(left, resumeBtn);
      root.appendChild(banner);
    }

    // 1. Asymmetric 7/5 Hero + Certification Gate Readiness Card
    const heroGrid = mk("section", "ov-hero-grid");

    const heroCard = mk("div", "ov-hero-card");
    const heroTop = mk("div", "ov-hero-top");
    heroTop.appendChild(mk("span", "ov-eyebrow", "CKA Pass Command Center"));

    const datePill = mk("button", "ov-target-pill");
    datePill.type = "button";
    const dateLabel = p?.exam_target_date
      ? (p.days_remaining != null ? `Exam: ${p.exam_target_date} (${p.days_remaining}d left)` : `Exam: ${p.exam_target_date}`)
      : "Set Exam Date";
    datePill.append(iconEl("clock", 12), document.createTextNode(dateLabel));
    datePill.title = "Set or update your target CKA exam date";
    datePill.onclick = () => onOpenProgressTab?.("overview");
    heroTop.appendChild(datePill);

    const h1 = mk("h1", "ov-title", "Build exam-ready Kubernetes instincts.");
    const sub = mk(
      "p",
      "ov-sub",
      "Train inside a realistic 3-node kubeadm control plane paired with a 6-module visual course and an FSRS active-recall loop built to pass the CNCF CKA exam.",
    );

    const recTopic = s?.topics?.find((t) => t.id === s?.recommended_topic_id) || s?.topics?.[0] || null;
    const actions = mk("div", "ov-hero-actions");

    const resumeBtn = mk("button", "btn lg primary");
    resumeBtn.type = "button";
    resumeBtn.append(
      iconEl("play", 14),
      document.createTextNode(recTopic ? "Resume Next Lesson" : "Open Curriculum"),
    );
    resumeBtn.onclick = () => (recTopic ? onOpenTopic?.(recTopic.id) : onNavigate?.("study"));

    const mockBtn = mk("button", "btn lg");
    mockBtn.type = "button";
    mockBtn.append(iconEl("clock", 14), document.createTextNode("Launch 120m Blind Mock"));
    mockBtn.onclick = () => onLaunchQuick?.("blind_exam", 15);
    actions.append(resumeBtn, mockBtn);

    const metaRow = mk("div", "ov-hero-meta");
    const addMeta = (val, lbl) => {
      const sp = mk("span");
      sp.append(mk("strong", "", val), document.createTextNode(lbl));
      metaRow.appendChild(sp);
    };
    addMeta(s ? `${s.completed_topics}/${s.total_topics}` : "—", "Topics Cleared");
    addMeta(r ? `${r.mastered_or_passed_count}/${r.total_archetypes}` : "—", "Archetypes");
    addMeta(cov?.published != null ? String(cov.published) : "—", "Published Labs");
    addMeta(s?.streak_days != null ? `${s.streak_days}d` : "—", "Streak");

    heroCard.append(heroTop, h1, sub, actions, metaRow);

    // Right: Certification Gate Readiness Card
    const gateCard = mk("aside", "ov-gate-card");
    const gHead = mk("div", "ov-gate-head");
    gHead.appendChild(mk("span", "label", "Certification Gate Readiness"));
    const verdict = r?.verdict || "building";
    const verdictText = verdict === "go" ? "READY" : verdict === "almost" ? "ALMOST READY" : r ? "NOT YET" : "SYNCING";
    const verdictCls = verdict === "go" ? "pass" : verdict === "almost" ? "accent" : "bad";
    gHead.appendChild(mk("span", `badge ${r ? verdictCls : ""}`, verdictText));

    const scoreRow = mk("div", "ov-score-row");
    scoreRow.append(
      mk("span", "ov-score-val", r ? `${Number(r.readiness_score || 0).toFixed(1)}%` : "—"),
      mk("span", "ov-score-lbl", "composite · pass bar 66%"),
    );

    const milestones = mk("div", "ov-milestones");
    const critSpecs = [
      ["Mock Avg >= 75%", r?.criteria?.mock_exam_avg, "%", false],
      ["Domain Floor >= 55%", r?.criteria?.domain_floor, "%", false],
      ["Syllabus >= 85%", r?.criteria?.syllabus_coverage_pct, "%", false],
      ["Pacing <= 1.0x", r?.criteria?.median_pacing_ratio, "", true],
    ];
    for (const [label, crit, unit, inv] of critSpecs) {
      const m = mk("div", `ov-milestone${crit?.ok ? " ok" : ""}`);
      const mTop = mk("div", "ov-milestone-top");
      mTop.append(mk("span", "", label), mk("strong", "", fmtCrit(crit, unit, inv)));
      const track = mk("div", "ov-bar-track");
      const fill = mk("div", `ov-bar-fill${crit?.ok ? " pass" : ""}`);
      fill.style.setProperty("--p", String(critRatio(crit, inv)));
      track.appendChild(fill);
      m.append(mTop, track);
      milestones.appendChild(m);
    }

    const gate = r?.certification_gate;
    const streakStrip = mk("div", "ov-streak-strip");
    streakStrip.append(
      mk("span", "", "Qualifying Mock Streak (3× >= 75%, 0 hints)"),
      mk("strong", "", gate ? `${gate.consecutive_passes} / ${gate.required_consecutive}` : "—"),
    );

    gateCard.append(gHead, scoreRow, milestones, streakStrip);
    heroGrid.append(heroCard, gateCard);
    root.appendChild(heroGrid);

    // 2. Horizontal 3-Step Daily 15-Min Focus Plan Playlist
    const workoutCard = mk("section", "ov-surface-card");
    workoutCard.style.padding = "20px 22px";
    const wHead = mk("div", "ov-section-head");
    const wTitleWrap = mk("div", "ov-section-title");
    wTitleWrap.appendChild(document.createTextNode("Today's 15-Min Focus Plan"));
    const metaParts = [];
    if (r?.reviews_due != null) metaParts.push(`${r.reviews_due} SRS reviews`);
    if (w?.drills_due != null) metaParts.push(`${w.drills_due} drills due`);
    if (w?.avg_retrievability != null) metaParts.push(`${w.avg_retrievability}% avg recall`);
    if (metaParts.length) wTitleWrap.appendChild(mk("span", "ov-section-meta", metaParts.join(" · ")));
    const wLink = mk("button", "ov-section-link", "Open Progress →");
    wLink.type = "button";
    wLink.onclick = () => onOpenProgressTab?.("overview");
    wHead.append(wTitleWrap, wLink);

    const wGrid = mk("div", "ov-workout-grid");
    const blocks = (w?.blocks || []).slice(0, 3);
    if (blocks.length) {
      blocks.forEach((b, idx) => {
        const step = mk("div", "ov-workout-step");
        const info = mk("div", "ov-workout-step-info");
        const stTitle = mk("div", "ov-workout-step-title");
        stTitle.append(
          mk("span", "", String(idx + 1).padStart(2, "0")),
          document.createTextNode(`${b.title} · ${b.minutes} min`),
        );
        info.append(stTitle, mk("div", "ov-workout-step-desc", b.detail || ""));
        const btn = mk("button", `btn sm${idx === 0 ? " primary" : ""}`, idx === 0 ? "Start" : idx === 1 ? "Practice" : "Open");
        btn.type = "button";
        btn.onclick = () => triggerWorkoutBlock(b);
        step.append(info, btn);
        wGrid.appendChild(step);
      });
    } else {
      const emptyStep = mk("div", "ov-workout-step");
      emptyStep.style.gridColumn = "1 / -1";
      const info = mk("div", "ov-workout-step-info");
      info.append(
        mk("div", "ov-workout-step-title", "Loading daily interleaved workout…"),
        mk("div", "ov-workout-step-desc", "Combines FSRS active recall drills, weak archetypes, and live verification."),
      );
      emptyStep.appendChild(info);
      wGrid.appendChild(emptyStep);
    }
    workoutCard.append(wHead, wGrid);
    root.appendChild(workoutCard);

    // 3. CNCF Exam Domain Mastery (Proportional 30/25/20/15/10 bar + 5 domain cards)
    const domCard = mk("section", "ov-surface-card");
    domCard.style.padding = "22px";
    const dHead = mk("div", "ov-section-head");
    const dTitle = mk("div");
    dTitle.append(
      mk("div", "ov-section-title", "CNCF Exam Domain Mastery"),
      mk("div", "ov-section-meta", "Weighted by official CKA blueprint — click any domain to open its Curriculum roadmap"),
    );
    dHead.append(dTitle, mk("span", "ov-section-meta", "30% / 25% / 20% / 15% / 10%"));

    const shields = s?.domain_shields || [
      { domain: "Troubleshooting", weight_pct: 30, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Cluster Architecture, Installation & Configuration", weight_pct: 25, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Services & Networking", weight_pct: 20, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Workloads & Scheduling", weight_pct: 15, completed: 0, total: 0, progress_ratio: 0 },
      { domain: "Storage", weight_pct: 10, completed: 0, total: 0, progress_ratio: 0 },
    ];

    const weightBar = mk("div", "ov-weight-bar");
    for (const sh of shields) {
      const seg = mk("div", "ov-weight-seg");
      seg.style.flex = String(sh.weight_pct || 10);
      const ratio = sh.total ? sh.completed / sh.total : (sh.progress_ratio || 0);
      const fill = mk("div", `ov-weight-seg-fill${ratio >= 1 ? " pass" : ""}`);
      fill.style.setProperty("--p", String(Math.max(0.06, Math.min(1, ratio))));
      seg.title = `${DOMAIN_SHORT[sh.domain] || sh.domain}: ${sh.completed}/${sh.total} topics`;
      seg.appendChild(fill);
      weightBar.appendChild(seg);
    }

    const domGrid = mk("div", "ov-domains-grid");
    for (const sh of shields) {
      const card = mk("button", "ov-domain-card");
      card.type = "button";
      card.onclick = () => onOpenDomain?.(sh.domain);
      const top = mk("div", "ov-domain-top");
      top.append(mk("span", "", `${sh.weight_pct}%`), iconEl("arrowRight", 13));
      const body = mk("div");
      const ratio = sh.total ? sh.completed / sh.total : (sh.progress_ratio || 0);
      body.append(
        mk("div", "ov-domain-name", DOMAIN_SHORT[sh.domain] || sh.domain),
        mk("div", "ov-domain-meta", sh.total ? `${sh.completed} / ${sh.total} topics` : "loading"),
      );
      const track = mk("div", "ov-bar-track");
      const fill = mk("div", `ov-bar-fill${ratio >= 1 ? " pass" : ""}`);
      fill.style.setProperty("--p", String(Math.max(0, Math.min(1, ratio))));
      track.appendChild(fill);
      card.append(top, body, track);
      domGrid.appendChild(card);
    }

    domCard.append(dHead, weightBar, domGrid);
    root.appendChild(domCard);

    // 4. Bottom 8/4 Split: Quick Exam Launch + 3-Node Cluster Control
    const bottomGrid = mk("section", "ov-bottom-grid");

    const launchCard = mk("div", "ov-surface-card");
    launchCard.style.padding = "22px";
    const lHead = mk("div", "ov-section-head");
    lHead.append(
      mk("div", "ov-section-title", "Quick Exam Launch"),
      mk("span", "ov-section-meta", "Live 3-node kubeadm"),
    );
    const lGrid = mk("div", "ov-launch-grid");
    for (const [title, subText, iconName, fn] of [
      ["Blind Mock 120m", "15 tasks · Full exam", "clock", () => onLaunchQuick?.("blind_exam", 15)],
      ["Weakness Drill", "5 tasks · Targeted", "zap", () => onLaunchQuick?.("weakness_drill", 5)],
      ["Speed Sprint", "5 tasks · Rapid CLI", "play", () => onLaunchQuick?.("speed_blitz", 5)],
    ]) {
      const btn = mk("button", "ov-launch-btn");
      btn.type = "button";
      btn.onclick = fn;
      const left = mk("div");
      left.append(mk("strong", "", title), mk("small", "", subText));
      btn.append(left, iconEl(iconName, 16));
      lGrid.appendChild(btn);
    }
    launchCard.append(lHead, lGrid);

    const clusterCard = mk("div", "ov-surface-card");
    clusterCard.style.padding = "22px";
    const cHead = mk("div", "ov-section-head");
    cHead.append(
      mk("div", "ov-section-title", "3-Node Cluster Control"),
      mk("span", "ov-section-meta", CLUSTER_LABEL[cState] || cState),
    );
    const nodesList = mk("div", "ov-nodes-list");
    const vms = Array.isArray(clusterStatus?.vms) && clusterStatus.vms.length
      ? clusterStatus.vms
      : [
          { name: "controlplane", state: cState === "ready" ? "running" : cState === "off" ? "stopped" : cState },
          { name: "node01", state: cState === "ready" ? "running" : cState === "off" ? "stopped" : cState },
          { name: "node02", state: cState === "ready" ? "running" : cState === "off" ? "stopped" : cState },
        ];
    for (const vm of vms.slice(0, 3)) {
      const row = mk("div", "ov-node-row");
      const rawSt = String(vm.state || "unknown").toLowerCase();
      const cls = rawSt === "running" || rawSt === "ready" ? "ready" : rawSt === "daemon_down" ? "down" : rawSt.includes("start") || rawSt.includes("stop") ? "warn" : "";
      row.append(mk("span", "", vm.name), mk("span", `ov-node-state ${cls}`, rawSt));
      nodesList.appendChild(row);
    }
    const cActs = mk("div", "ov-cluster-actions");
    const btnStart = mk("button", "btn sm primary", "Power On");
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
    cActs.append(btnStart, btnRestart, btnStop);
    clusterCard.append(cHead, nodesList, cActs);

    bottomGrid.append(launchCard, clusterCard);
    root.appendChild(bottomGrid);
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
    render();
  }

  function updateSession(session) {
    activeSession = session || null;
    render();
  }

  render();
  return { refresh, updateCluster, updateSession };
}
