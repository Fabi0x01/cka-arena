// diagrams.js — Interactive Animated CNCF Architecture Whiteboard (Play/Pause, Clickable Nodes, Step Timeline)
import { iconEl } from "./icons.js?v=12.0";
import { copyText } from "./ui.js?v=12.0";

const SVG_NS = "http://www.w3.org/2000/svg";
const BOX_W = 166;
const BOX_H = 64;

const KIND_LABELS = {
  actor: "CLIENT",
  gate: "POLICY",
  store: "STORE",
  cluster: "DECISION",
  box: "COMPONENT",
};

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
  const hw = BOX_W / 2 + 4;
  const hh = BOX_H / 2 + 4;
  if (dx === 0 && dy === 0) return { x1: a.x, y1: a.y, x2: b.x, y2: b.y };

  const scaleA = Math.min(
    dx !== 0 ? hw / Math.abs(dx) : Infinity,
    dy !== 0 ? hh / Math.abs(dy) : Infinity,
  );
  const scaleB = Math.min(
    dx !== 0 ? (hw + 5) / Math.abs(dx) : Infinity,
    dy !== 0 ? (hh + 5) / Math.abs(dy) : Infinity,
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

export function renderVisualDiagram(container, diagramSpec) {
  if (!container || !diagramSpec?.nodes?.length || !diagramSpec?.steps?.length) return;

  const X_SCALE = 1.68;
  const scaledNodes = diagramSpec.nodes.map((n) => ({ ...n, x: Math.round(n.x * X_SCALE) }));
  const nodesById = new Map(scaledNodes.map((n) => [n.id, n]));
  const totalSteps = diagramSpec.steps.length;
  let stepIdx = 0;
  let playTimer = null;

  const card = document.createElement("div");
  card.className = "diagram-card";

  // Header: title + Play/Pause + Prev/Next
  const head = document.createElement("div");
  head.className = "diagram-head";

  const titleWrap = document.createElement("div");
  titleWrap.className = "diagram-title-wrap";
  const title = document.createElement("div");
  title.className = "diagram-title";
  title.textContent = diagramSpec.title || "Architecture walkthrough";
  const hint = document.createElement("span");
  hint.className = "diagram-subhint";
  hint.textContent = "Click any node or step to trace";
  titleWrap.append(title, hint);

  const nav = document.createElement("div");
  nav.className = "diagram-nav";

  const playBtn = document.createElement("button");
  playBtn.type = "button";
  playBtn.className = "btn sm primary diagram-play-btn";
  playBtn.setAttribute("aria-pressed", "false");

  const prevBtn = document.createElement("button");
  prevBtn.type = "button";
  prevBtn.className = "btn sm ghost diagram-step-arrow";
  prevBtn.setAttribute("aria-label", "Previous step");
  prevBtn.appendChild(iconEl("arrowLeft", 13));

  const nextBtn = document.createElement("button");
  nextBtn.type = "button";
  nextBtn.className = "btn sm ghost diagram-step-arrow";
  nextBtn.setAttribute("aria-label", "Next step");
  nextBtn.appendChild(iconEl("arrowRight", 13));

  nav.append(playBtn, prevBtn, nextBtn);
  head.append(titleWrap, nav);
  card.appendChild(head);

  // Interactive Step Timeline Bar (shows badge / short label for each step)
  const timeline = document.createElement("div");
  timeline.className = "diagram-timeline";
  card.appendChild(timeline);

  // SVG Whiteboard on Blueprint Dot Grid
  const stage = document.createElement("div");
  stage.className = "diagram-stage";
  const svg = svgEl("svg", {
    viewBox: "0 -18 1220 296",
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

  // Narrator Caption Bar
  const captionBar = document.createElement("div");
  captionBar.className = "diagram-caption";
  card.appendChild(captionBar);

  function syncPlayButton() {
    playBtn.innerHTML = "";
    const playing = Boolean(playTimer);
    playBtn.setAttribute("aria-pressed", String(playing));
    playBtn.append(
      iconEl(playing ? "pause" : "play", 12),
      document.createTextNode(playing ? "Pause" : "Play"),
    );
  }

  function stopPlay() {
    if (playTimer) {
      clearInterval(playTimer);
      playTimer = null;
      syncPlayButton();
    }
  }

  function startPlay() {
    stopPlay();
    playTimer = setInterval(() => {
      if (!card.isConnected) {
        stopPlay();
        return;
      }
      stepIdx = (stepIdx + 1) % totalSteps;
      draw();
    }, 2800);
    syncPlayButton();
  }

  function jumpToNode(nodeId) {
    stopPlay();
    const matches = [];
    diagramSpec.steps.forEach((st, idx) => {
      if ((st.broken_nodes || []).includes(nodeId) || (st.active_nodes || []).includes(nodeId)) {
        matches.push(idx);
      }
    });
    if (!matches.length) return;
    const curPos = matches.indexOf(stepIdx);
    stepIdx = curPos === -1 ? matches[0] : matches[(curPos + 1) % matches.length];
    draw();
  }

  function draw() {
    const step = diagramSpec.steps[stepIdx] || diagramSpec.steps[0];
    const activeNodes = new Set(step.active_nodes || []);
    const brokenNodes = new Set(step.broken_nodes || []);
    const activeEdges = new Set((step.active_edges || []).map(([s, d]) => `${s}->${d}`));

    // Step Timeline Tabs
    timeline.innerHTML = "";
    diagramSpec.steps.forEach((st, idx) => {
      const tab = document.createElement("button");
      tab.type = "button";
      const hasFault = (st.broken_nodes || []).length > 0;
      tab.className = "diagram-step-tab"
        + (idx === stepIdx ? " on" : "")
        + (idx < stepIdx ? " past" : "")
        + (hasFault ? " fault" : "");
      const num = document.createElement("span");
      num.className = "diagram-step-num";
      num.textContent = String(idx + 1);
      const lbl = document.createElement("span");
      lbl.className = "diagram-step-lbl";
      const shortTitle = st.badge || String(st.title || "").replace(/^Step\s+\d+\s*[—–-]\s*/i, "");
      lbl.textContent = truncateText(shortTitle, 20);
      tab.title = st.title || `Step ${idx + 1}`;
      tab.append(num, lbl);
      tab.onclick = () => {
        stopPlay();
        stepIdx = idx;
        draw();
      };
      timeline.appendChild(tab);
    });
    prevBtn.disabled = stepIdx === 0;
    nextBtn.disabled = stepIdx >= totalSteps - 1;

    // Edges + Labels
    edgesLayer.innerHTML = "";
    labelsLayer.innerHTML = "";
    for (const edge of diagramSpec.edges || []) {
      const a = nodesById.get(edge.source);
      const b = nodesById.get(edge.target);
      if (!a || !b) continue;
      const pts = edgeEndpoints(a, b);
      const isOn = activeEdges.has(`${edge.source}->${edge.target}`);
      const g = svgEl("g", { class: `dg-edge${isOn ? " active" : ""}` });

      if (isOn) {
        g.appendChild(svgEl("line", {
          x1: pts.x1.toFixed(1),
          y1: pts.y1.toFixed(1),
          x2: pts.x2.toFixed(1),
          y2: pts.y2.toFixed(1),
          class: "dg-edge-rail",
        }));
      }
      g.appendChild(svgEl("line", {
        x1: pts.x1.toFixed(1),
        y1: pts.y1.toFixed(1),
        x2: pts.x2.toFixed(1),
        y2: pts.y2.toFixed(1),
        class: isOn ? "dg-edge-flow" : "",
        "marker-end": `url(#${isOn ? `${uid}_arr_on` : `${uid}_arr`})`,
      }));

      if (edge.label) {
        const lbl = truncateText(edge.label, 24);
        const mx = (pts.x1 + pts.x2) / 2;
        const my = (pts.y1 + pts.y2) / 2 - 11;
        const pw = Math.max(48, lbl.length * 6.2 + 14);
        const ph = 18;
        labelsLayer.appendChild(svgEl("rect", {
          x: (mx - pw / 2).toFixed(1),
          y: (my - 12).toFixed(1),
          width: pw.toFixed(1),
          height: ph,
          rx: 4,
          ry: 4,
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

    // Clickable Nodes
    nodesLayer.innerHTML = "";
    for (const n of scaledNodes) {
      const isBroken = brokenNodes.has(n.id);
      const isActive = activeNodes.has(n.id);
      const rx = n.kind === "actor" ? 8 : 5;
      const cls = `dg-node kind-${n.kind || "box"}${isActive ? " active" : ""}${isBroken ? " broken" : ""}`;
      const g = svgEl("g", {
        class: cls,
        role: "button",
        tabindex: "0",
        "aria-label": `Inspect ${n.label}`,
      });
      const left = n.x - BOX_W / 2;
      const top = n.y - BOX_H / 2;

      if (isActive || isBroken) {
        g.appendChild(svgEl("rect", {
          x: left - 4,
          y: top - 4,
          width: BOX_W + 8,
          height: BOX_H + 8,
          rx: rx + 2,
          ry: rx + 2,
          class: isBroken ? "dg-ring-broken" : "dg-ring-active",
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

      // Crisp left/top structural accent strip by node kind
      if (n.kind === "store") {
        g.appendChild(svgEl("line", {
          x1: left + 10,
          y1: top + 16,
          x2: left + BOX_W - 10,
          y2: top + 16,
          class: "dg-decor-line",
        }));
      } else if (n.kind === "gate") {
        g.appendChild(svgEl("line", {
          x1: left + 5,
          y1: top + 8,
          x2: left + 5,
          y2: top + BOX_H - 8,
          class: "dg-decor-bar",
        }));
      }

      // Micro kind label
      g.appendChild(svgEl("text", {
        x: left + 12,
        y: top + 14,
        class: "dg-node-kind",
      }, KIND_LABELS[n.kind] || "NODE"));

      if (isBroken) {
        g.appendChild(svgEl("circle", {
          cx: left + BOX_W - 13,
          cy: top + 11,
          r: 3.5,
          class: "dg-status-dot-broken",
        }));
      } else if (isActive) {
        g.appendChild(svgEl("circle", {
          cx: left + BOX_W - 13,
          cy: top + 11,
          r: 3.5,
          class: "dg-status-dot-active",
        }));
      }

      g.appendChild(svgEl("text", {
        x: left + 12,
        y: n.y + 4,
        class: "dg-node-title",
      }, truncateText(n.label, 21)));

      if (n.sublabel) {
        g.appendChild(svgEl("text", {
          x: left + 12,
          y: n.y + 21,
          class: "dg-node-sub",
        }, truncateText(n.sublabel, 24)));
      }

      g.onclick = () => jumpToNode(n.id);
      g.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          jumpToNode(n.id);
        }
      };
      nodesLayer.appendChild(g);
    }

    // Narrator Caption Bar
    captionBar.innerHTML = "";
    const topLine = document.createElement("div");
    topLine.className = "diagram-cap-head";
    const stepChip = document.createElement("span");
    stepChip.className = "diagram-cap-step";
    stepChip.textContent = `Step ${stepIdx + 1}/${totalSteps}`;
    const stTitle = document.createElement("strong");
    stTitle.textContent = String(step.title || "").replace(/^Step\s+\d+\s*[—–-]\s*/i, "");
    topLine.append(stepChip, stTitle);
    if (step.badge) {
      const bdg = document.createElement("span");
      bdg.className = `badge${brokenNodes.size ? " bad" : " accent"}`;
      bdg.textContent = step.badge;
      topLine.appendChild(bdg);
    }

    const text = document.createElement("p");
    text.className = "diagram-cap-text";
    for (const seg of String(step.caption || "").split(/(`[^`]+`)/g)) {
      if (!seg) continue;
      if (seg.startsWith("`") && seg.endsWith("`") && seg.length > 2) {
        const raw = seg.slice(1, -1);
        const code = document.createElement("code");
        code.className = "study-inline-code copyable";
        code.textContent = raw;
        code.title = "Click to copy";
        code.onclick = () => copyText(raw, code);
        text.appendChild(code);
      } else {
        text.appendChild(document.createTextNode(seg));
      }
    }
    captionBar.append(topLine, text);
  }

  playBtn.onclick = () => {
    if (playTimer) stopPlay();
    else startPlay();
  };
  prevBtn.onclick = () => {
    stopPlay();
    if (stepIdx > 0) {
      stepIdx -= 1;
      draw();
    }
  };
  nextBtn.onclick = () => {
    stopPlay();
    if (stepIdx < totalSteps - 1) {
      stepIdx += 1;
      draw();
    }
  };

  syncPlayButton();
  draw();
  container.appendChild(card);
}
