// diagrams.js — Interactive 4-Step Architectural SVG Whiteboard Diagrams (Study Path 3.0)
import { iconEl } from "./icons.js?v=10.0";

const SVG_NS = "http://www.w3.org/2000/svg";
const BOX_W = 154;
const BOX_H = 54;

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

export function renderVisualDiagram(container, diagramSpec) {
  if (!container || !diagramSpec?.nodes?.length || !diagramSpec?.steps?.length) return;

  // Spread nodes horizontally inside a wider viewBox so edge-label pills never overlap boxes
  const X_SCALE = 1.68;
  const scaledNodes = diagramSpec.nodes.map((n) => ({ ...n, x: Math.round(n.x * X_SCALE) }));
  const nodesById = new Map(scaledNodes.map((n) => [n.id, n]));
  let stepIdx = 0;

  const card = document.createElement("div");
  card.className = "diagram-card";

  // Header: title + step navigation
  const head = document.createElement("div");
  head.className = "diagram-head";

  const title = document.createElement("div");
  title.className = "diagram-title";
  title.textContent = diagramSpec.title || "Visual Walkthrough";

  const nav = document.createElement("div");
  nav.className = "diagram-nav";

  const prevBtn = document.createElement("button");
  prevBtn.type = "button";
  prevBtn.className = "btn sm ghost diagram-step-arrow";
  prevBtn.textContent = "←";
  prevBtn.title = "Previous step";

  const pillsWrap = document.createElement("div");
  pillsWrap.className = "diagram-pills";

  const nextBtn = document.createElement("button");
  nextBtn.type = "button";
  nextBtn.className = "btn sm ghost diagram-step-arrow";
  nextBtn.textContent = "→";
  nextBtn.title = "Next step";

  nav.append(prevBtn, pillsWrap, nextBtn);
  head.append(title, nav);
  card.appendChild(head);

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

  function draw() {
    const step = diagramSpec.steps[stepIdx] || diagramSpec.steps[0];
    const activeNodes = new Set(step.active_nodes || []);
    const brokenNodes = new Set(step.broken_nodes || []);
    const activeEdges = new Set((step.active_edges || []).map(([s, d]) => `${s}->${d}`));

    // Update pills
    pillsWrap.innerHTML = "";
    diagramSpec.steps.forEach((st, idx) => {
      const p = document.createElement("button");
      p.type = "button";
      p.className = "diagram-pill" + (idx === stepIdx ? " on" : "");
      p.textContent = String(idx + 1);
      p.title = st.title;
      p.onclick = () => {
        stepIdx = idx;
        draw();
      };
      pillsWrap.appendChild(p);
    });
    prevBtn.disabled = stepIdx === 0;
    nextBtn.disabled = stepIdx >= diagramSpec.steps.length - 1;

    // Render edges & elevated pill labels (above nodes so nothing clips)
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

    // Render nodes
    nodesLayer.innerHTML = "";
    for (const n of scaledNodes) {
      const isBroken = brokenNodes.has(n.id);
      const isActive = activeNodes.has(n.id);
      const rx = n.kind === "actor" ? 12 : 6;
      const cls = `dg-node kind-${n.kind || "box"}${isActive ? " active" : ""}${isBroken ? " broken" : ""}`;
      const g = svgEl("g", { class: cls });
      const left = n.x - BOX_W / 2;
      const top = n.y - BOX_H / 2;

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
      nodesLayer.appendChild(g);
    }

    // Render narrator caption
    captionBar.innerHTML = "";
    const topLine = document.createElement("div");
    topLine.className = "diagram-cap-head";
    const stTitle = document.createElement("strong");
    stTitle.textContent = step.title;
    topLine.appendChild(stTitle);
    if (step.badge) {
      const bdg = document.createElement("span");
      bdg.className = "badge" + (brokenNodes.size ? " bad" : "");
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
  }

  prevBtn.onclick = () => {
    if (stepIdx > 0) {
      stepIdx -= 1;
      draw();
    }
  };
  nextBtn.onclick = () => {
    if (stepIdx < diagramSpec.steps.length - 1) {
      stepIdx += 1;
      draw();
    }
  };

  draw();
  container.appendChild(card);
}
