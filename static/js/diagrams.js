// diagrams.js — Interactive 4-Step Architectural SVG Whiteboard Diagrams with Play/Pause & Clickable Nodes

const SVG_NS = "http://www.w3.org/2000/svg";
const BOX_W = 154;
const BOX_H = 54;
const AUTO_PLAY_MS = 2800;

function svgEl(tag, attrs = {}, text = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v !== null && v !== undefined) node.setAttribute(k, String(v));
  }
  if (text !== null) node.textContent = String(text);
  return node;
}

function edgeEndpoints(a, b) {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const hw = BOX_W / 2 + 3;
  const hh = BOX_H / 2 + 3;
  if (dx === 0 && dy === 0) return { x1: a.x, y1: a.y, x2: b.x, y2: b.y };

  const scaleA = Math.min(
    dx !== 0 ? hw / Math.abs(dx) : Infinity,
    dy !== 0 ? hh / Math.abs(dy) : Infinity,
  );
  const scaleB = Math.min(
    dx !== 0 ? (hw + 4) / Math.abs(dx) : Infinity,
    dy !== 0 ? (hh + 4) / Math.abs(dy) : Infinity,
  );
  return {
    x1: a.x + dx * scaleA,
    y1: a.y + dy * scaleA,
    x2: b.x - dx * scaleB,
    y2: b.y - dy * scaleB,
  };
}

function truncateText(str, maxLen) {
  const s = String(str || "");
  return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
}

function shortStepLabel(rawTitle, idx) {
  const cleaned = String(rawTitle || "")
    .replace(/^Step\s*\d+\s*[—–\-:]\s*/i, "")
    .replace(/`/g, "")
    .trim();
  if (!cleaned) return `Step ${idx + 1}`;
  return cleaned.length > 26 ? `${cleaned.slice(0, 25).trim()}…` : cleaned;
}

function playIconSvg(playing) {
  const svg = svgEl("svg", {
    width: 12,
    height: 12,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": 2,
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    "aria-hidden": "true",
  });
  if (playing) {
    svg.appendChild(svgEl("rect", { x: 6, y: 5, width: 4, height: 14, rx: 1 }));
    svg.appendChild(svgEl("rect", { x: 14, y: 5, width: 4, height: 14, rx: 1 }));
  } else {
    svg.appendChild(svgEl("polygon", { points: "6 4 20 12 6 20 6 4" }));
  }
  return svg;
}

export function renderVisualDiagram(container, diagramSpec) {
  if (!container || !diagramSpec?.nodes?.length || !diagramSpec?.steps?.length) return () => {};

  const X_SCALE = 1.68;
  const scaledNodes = diagramSpec.nodes.map((n) => ({ ...n, x: Math.round(n.x * X_SCALE) }));
  const nodesById = new Map(scaledNodes.map((n) => [n.id, n]));
  let stepIdx = 0;
  let focusedNodeId = null;
  let playTimer = null;
  let observer = null;

  const card = document.createElement("div");
  card.className = "diagram-card";

  // Header: title + Play/Pause + Prev/Next controls
  const head = document.createElement("div");
  head.className = "diagram-head";

  const titleWrap = document.createElement("div");
  titleWrap.className = "diagram-title-wrap";
  const title = document.createElement("div");
  title.className = "diagram-title";
  title.textContent = diagramSpec.title || "Visual walkthrough";
  const hint = document.createElement("span");
  hint.className = "diagram-hint";
  hint.textContent = "Click a step or node";
  titleWrap.append(title, hint);

  const nav = document.createElement("div");
  nav.className = "diagram-nav";

  const playBtn = document.createElement("button");
  playBtn.type = "button";
  playBtn.className = "btn sm ghost diagram-play-btn";
  playBtn.title = "Auto-play walkthrough";

  const prevBtn = document.createElement("button");
  prevBtn.type = "button";
  prevBtn.className = "btn sm ghost diagram-step-arrow";
  prevBtn.textContent = "←";
  prevBtn.title = "Previous step";
  prevBtn.setAttribute("aria-label", "Previous diagram step");

  const nextBtn = document.createElement("button");
  nextBtn.type = "button";
  nextBtn.className = "btn sm ghost diagram-step-arrow";
  nextBtn.textContent = "→";
  nextBtn.title = "Next step";
  nextBtn.setAttribute("aria-label", "Next diagram step");

  nav.append(playBtn, prevBtn, nextBtn);
  head.append(titleWrap, nav);
  card.appendChild(head);

  // Rich step selector rail (number + concise step label)
  const stepRail = document.createElement("div");
  stepRail.className = "diagram-step-rail";
  stepRail.setAttribute("role", "tablist");
  stepRail.setAttribute("aria-label", "Walkthrough steps");
  card.appendChild(stepRail);

  // SVG Whiteboard
  const stage = document.createElement("div");
  stage.className = "diagram-stage";
  const svg = svgEl("svg", {
    viewBox: "0 -12 1210 284",
    class: "diagram-svg",
    role: "img",
    "aria-label": diagramSpec.title || "Architecture diagram",
  });

  const uid = `dg_${Math.random().toString(36).slice(2, 8)}`;
  const defs = svgEl("defs");

  const mkMuted = svgEl("marker", {
    id: `${uid}_arr`,
    viewBox: "0 0 10 10",
    refX: "8",
    refY: "5",
    markerWidth: "6",
    markerHeight: "6",
    orient: "auto-start-reverse",
  });
  mkMuted.appendChild(svgEl("path", { d: "M 0 1.5 L 8 5 L 0 8.5 z", class: "dg-arrow-muted" }));

  const mkActive = svgEl("marker", {
    id: `${uid}_arr_on`,
    viewBox: "0 0 10 10",
    refX: "8",
    refY: "5",
    markerWidth: "6.5",
    markerHeight: "6.5",
    orient: "auto-start-reverse",
  });
  mkActive.appendChild(svgEl("path", { d: "M 0 1.5 L 8 5 L 0 8.5 z", class: "dg-arrow-active" }));

  defs.append(mkMuted, mkActive);
  svg.appendChild(defs);

  const edgesLayer = svgEl("g", { class: "dg-edges" });
  const nodesLayer = svgEl("g", { class: "dg-nodes" });
  const labelsLayer = svgEl("g", { class: "dg-labels" });
  svg.append(edgesLayer, nodesLayer, labelsLayer);
  stage.appendChild(svg);
  card.appendChild(stage);

  // Caption bar
  const captionBar = document.createElement("div");
  captionBar.className = "diagram-caption";
  card.appendChild(captionBar);

  function stopAutoPlay() {
    if (playTimer) {
      clearInterval(playTimer);
      playTimer = null;
      syncPlayButton();
    }
  }

  function syncPlayButton() {
    const isPlaying = Boolean(playTimer);
    playBtn.innerHTML = "";
    playBtn.append(playIconSvg(isPlaying), document.createTextNode(isPlaying ? "Pause" : "Play"));
    playBtn.classList.toggle("accent-soft", isPlaying);
    playBtn.setAttribute("aria-pressed", String(isPlaying));
  }

  function startAutoPlay() {
    stopAutoPlay();
    playTimer = setInterval(() => {
      if (!card.isConnected) {
        cleanup();
        return;
      }
      stepIdx = (stepIdx + 1) % diagramSpec.steps.length;
      focusedNodeId = null;
      draw();
    }, AUTO_PLAY_MS);
    syncPlayButton();
  }

  function cleanup() {
    stopAutoPlay();
    if (observer) {
      observer.disconnect();
      observer = null;
    }
  }

  function jumpToNode(nodeId) {
    stopAutoPlay();
    focusedNodeId = nodeId;
    const steps = diagramSpec.steps;
    const brokenStepIdx = steps.findIndex((s) => (s.broken_nodes || []).includes(nodeId));
    const activeStepIdx = steps.findIndex((s) => (s.active_nodes || []).includes(nodeId));
    const targetIdx = activeStepIdx >= 0 ? activeStepIdx : brokenStepIdx;
    // If clicking a node that is already active on the current step, cycle to the next step referencing it
    const matching = [];
    steps.forEach((s, i) => {
      if ((s.active_nodes || []).includes(nodeId) || (s.broken_nodes || []).includes(nodeId)) {
        matching.push(i);
      }
    });
    if (matching.length > 0) {
      const curPos = matching.indexOf(stepIdx);
      stepIdx = curPos >= 0 ? matching[(curPos + 1) % matching.length] : (targetIdx >= 0 ? targetIdx : matching[0]);
    }
    draw();
  }

  function draw() {
    const step = diagramSpec.steps[stepIdx] || diagramSpec.steps[0];
    const activeNodes = new Set(step.active_nodes || []);
    const brokenNodes = new Set(step.broken_nodes || []);
    const activeEdges = new Set((step.active_edges || []).map(([s, d]) => `${s}->${d}`));
    const hasHighlight = activeNodes.size > 0 || brokenNodes.size > 0;

    // Update rich step selector rail
    stepRail.innerHTML = "";
    diagramSpec.steps.forEach((st, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = "diagram-step-chip" + (idx === stepIdx ? " on" : "") + (idx < stepIdx ? " seen" : "");
      btn.setAttribute("aria-selected", String(idx === stepIdx));
      btn.title = st.title;

      const num = document.createElement("span");
      num.className = "diagram-step-chip-num";
      num.textContent = String(idx + 1);
      const lbl = document.createElement("span");
      lbl.className = "diagram-step-chip-lbl";
      lbl.textContent = shortStepLabel(st.title, idx);

      btn.append(num, lbl);
      btn.onclick = () => {
        stopAutoPlay();
        stepIdx = idx;
        focusedNodeId = null;
        draw();
      };
      stepRail.appendChild(btn);
    });

    prevBtn.disabled = stepIdx === 0;
    nextBtn.disabled = stepIdx >= diagramSpec.steps.length - 1;

    // Render edges & elevated pill labels
    edgesLayer.innerHTML = "";
    labelsLayer.innerHTML = "";
    for (const edge of diagramSpec.edges || []) {
      const a = nodesById.get(edge.source);
      const b = nodesById.get(edge.target);
      if (!a || !b) continue;
      const pts = edgeEndpoints(a, b);
      const isOn = activeEdges.has(`${edge.source}->${edge.target}`);
      const g = svgEl("g", { class: `dg-edge${isOn ? " active" : ""}` });
      g.appendChild(svgEl("line", {
        x1: pts.x1.toFixed(1),
        y1: pts.y1.toFixed(1),
        x2: pts.x2.toFixed(1),
        y2: pts.y2.toFixed(1),
        "marker-end": `url(#${isOn ? `${uid}_arr_on` : `${uid}_arr`})`,
      }));
      if (edge.label) {
        const lbl = truncateText(edge.label, 24);
        const mx = (pts.x1 + pts.x2) / 2;
        const my = (pts.y1 + pts.y2) / 2 - 10;
        const pw = Math.max(44, lbl.length * 6.0 + 12);
        const ph = 18;
        labelsLayer.appendChild(svgEl("rect", {
          x: (mx - pw / 2).toFixed(1),
          y: (my - 12).toFixed(1),
          width: pw.toFixed(1),
          height: ph,
          rx: 5,
          ry: 5,
          class: `dg-label-bg${isOn ? " active" : ""}`,
        }));
        labelsLayer.appendChild(svgEl("text", {
          x: mx.toFixed(1),
          y: my.toFixed(1),
          "text-anchor": "middle",
          class: `dg-edge-label${isOn ? " active" : ""}`,
        }, lbl));
      }
      edgesLayer.appendChild(g);
    }

    // Render interactive clickable nodes
    nodesLayer.innerHTML = "";
    for (const n of scaledNodes) {
      const isBroken = brokenNodes.has(n.id);
      const isActive = activeNodes.has(n.id);
      const isSelected = focusedNodeId === n.id;
      const isDim = hasHighlight && !isActive && !isBroken && !isSelected;
      const rx = n.kind === "actor" ? 12 : 6;
      const cls = `dg-node kind-${n.kind || "box"}${isActive ? " active" : ""}${isBroken ? " broken" : ""}${isSelected ? " selected" : ""}${isDim ? " dim" : ""}`;
      const g = svgEl("g", {
        class: cls,
        role: "button",
        tabindex: "0",
        "aria-label": `${n.label}${n.sublabel ? `: ${n.sublabel}` : ""}`,
      });
      const left = n.x - BOX_W / 2;
      const top = n.y - BOX_H / 2;

      if (isSelected) {
        g.appendChild(svgEl("rect", {
          x: left - 4,
          y: top - 4,
          width: BOX_W + 8,
          height: BOX_H + 8,
          rx: rx + 3,
          ry: rx + 3,
          class: "dg-select-ring",
        }));
      }

      g.appendChild(svgEl("rect", {
        x: left,
        y: top,
        width: BOX_W,
        height: BOX_H,
        rx,
        ry: rx,
        class: "dg-box",
      }));

      if (n.kind === "store") {
        g.appendChild(svgEl("line", {
          x1: left + 10,
          y1: top + 9,
          x2: left + BOX_W - 10,
          y2: top + 9,
          class: "dg-decor-line",
        }));
      } else if (n.kind === "gate") {
        g.appendChild(svgEl("line", {
          x1: left + 6,
          y1: top + 8,
          x2: left + 6,
          y2: top + BOX_H - 8,
          class: "dg-decor-bar",
        }));
      }

      g.appendChild(svgEl("text", {
        x: n.x,
        y: n.y - 4,
        "text-anchor": "middle",
        class: "dg-node-title",
      }, truncateText(n.label, 23)));

      if (n.sublabel) {
        g.appendChild(svgEl("text", {
          x: n.x,
          y: n.y + 14,
          "text-anchor": "middle",
          class: "dg-node-sub",
        }, truncateText(n.sublabel, 26)));
      }

      const handleActivate = () => jumpToNode(n.id);
      g.addEventListener("click", handleActivate);
      g.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          handleActivate();
        }
      });

      nodesLayer.appendChild(g);
    }

    // Render narrator caption
    captionBar.innerHTML = "";
    const topLine = document.createElement("div");
    topLine.className = "diagram-cap-head";
    const stTitle = document.createElement("strong");
    stTitle.textContent = String(step.title || "").replace(/`/g, "");
    topLine.appendChild(stTitle);
    if (step.badge) {
      const bdg = document.createElement("span");
      bdg.className = "badge" + (brokenNodes.size ? " bad" : " accent");
      bdg.textContent = step.badge;
      topLine.appendChild(bdg);
    }

    const text = document.createElement("p");
    text.className = "diagram-cap-text";
    for (const seg of String(step.caption || "").split(/(`[^`]+`)/g)) {
      if (!seg) continue;
      if (seg.startsWith("`") && seg.endsWith("`") && seg.length > 2) {
        const code = document.createElement("code");
        code.className = "study-inline-code";
        code.textContent = seg.slice(1, -1);
        text.appendChild(code);
      } else {
        text.appendChild(document.createTextNode(seg));
      }
    }
    captionBar.append(topLine, text);

    if (focusedNodeId && nodesById.has(focusedNodeId)) {
      const fn = nodesById.get(focusedNodeId);
      const focusLine = document.createElement("div");
      focusLine.className = "diagram-node-focus";
      const lbl = document.createElement("strong");
      lbl.textContent = `Selected: ${fn.label}`;
      focusLine.appendChild(lbl);
      if (fn.sublabel) {
        const sub = document.createElement("span");
        sub.textContent = ` — ${fn.sublabel}`;
        focusLine.appendChild(sub);
      }
      captionBar.appendChild(focusLine);
    }
  }

  playBtn.onclick = () => {
    if (playTimer) stopAutoPlay();
    else startAutoPlay();
  };
  prevBtn.onclick = () => {
    stopAutoPlay();
    if (stepIdx > 0) {
      stepIdx -= 1;
      focusedNodeId = null;
      draw();
    }
  };
  nextBtn.onclick = () => {
    stopAutoPlay();
    if (stepIdx < diagramSpec.steps.length - 1) {
      stepIdx += 1;
      focusedNodeId = null;
      draw();
    }
  };

  syncPlayButton();
  draw();
  container.appendChild(card);

  // Guard against leaked intervals if the host removes card without calling cleanup()
  if (typeof MutationObserver !== "undefined" && container.parentNode) {
    observer = new MutationObserver(() => {
      if (!card.isConnected) cleanup();
    });
    observer.observe(container, { childList: true });
  }

  return cleanup;
}
