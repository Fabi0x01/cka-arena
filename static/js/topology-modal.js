// topology-modal.js — Live Network Topology Visualizer (Feature #9)
import { api } from "./api.js?v=11.0";
import { el, toast, copyText, openDialog, closeDialog, wireDialogBackdropDismiss } from "./ui.js?v=11.0";
import { iconEl } from "./icons.js?v=11.0";

export function initTopologyModal({ sendCommand, focusTerminal }) {
  const dialog = el("workspace-topology-modal");
  const subEl = el("topo-modal-sub");
  const statsEl = el("topo-stats");
  const anomaliesEl = el("topo-anomalies");
  const canvasEl = el("topo-canvas");
  const netpolStripEl = el("topo-netpol-strip");
  const inspectorEl = el("topo-inspector");
  const refreshBtn = el("topo-refresh");
  const autoCheck = el("topo-autorefresh");
  const closeBtn = el("topo-modal-close");
  const xBtn = el("topo-modal-x");

  let activeSessionId = null;
  let lastData = null;
  let selectedId = null;
  let autoTimer = null;

  function stopAuto() {
    if (autoTimer) {
      clearInterval(autoTimer);
      autoTimer = null;
    }
  }

  function handleClose() {
    stopAuto();
    if (autoCheck) autoCheck.checked = false;
    closeDialog(dialog);
  }

  if (dialog) {
    wireDialogBackdropDismiss(dialog, handleClose);
    dialog.addEventListener("close", () => {
      stopAuto();
      if (autoCheck) autoCheck.checked = false;
    });
  }
  closeBtn?.addEventListener("click", handleClose);
  xBtn?.addEventListener("click", handleClose);

  refreshBtn?.addEventListener("click", () => {
    if (activeSessionId) void loadTopology(activeSessionId);
  });

  autoCheck?.addEventListener("change", () => {
    stopAuto();
    if (autoCheck.checked && activeSessionId) {
      autoTimer = setInterval(() => {
        if (dialog?.open && activeSessionId) void loadTopology(activeSessionId, { silent: true });
        else stopAuto();
      }, 5000);
    }
  });

  function findNodeById(id) {
    if (!lastData?.nodes || !id) return null;
    for (const group of ["gateways", "routes", "services", "pods", "network_policies"]) {
      const hit = (lastData.nodes[group] || []).find((n) => n.id === id);
      if (hit) return hit;
    }
    return null;
  }

  function renderInspector(node) {
    if (!inspectorEl) return;
    inspectorEl.innerHTML = "";
    if (!node) {
      inspectorEl.innerHTML = '<div class="topo-insp-empty">Click any Gateway, Route, Service, Pod, or NetworkPolicy node to inspect live selectors, ports, endpoints, and run <code>kubectl describe</code>.</div>';
      return;
    }
    const head = document.createElement("div");
    head.className = "topo-insp-head";
    const title = document.createElement("strong");
    title.textContent = `${node.kind}: ${node.namespace}/${node.name}`;
    const cmdText = `kubectl describe ${node.kind.toLowerCase()} ${node.name} -n ${node.namespace}`;
    const actWrap = document.createElement("span");
    actWrap.className = "pill-wrap-run";
    const cp = document.createElement("span");
    cp.className = "copy-pill";
    cp.textContent = cmdText;
    cp.title = "Copy describe command";
    cp.onclick = () => copyText(cmdText, cp);
    actWrap.appendChild(cp);
    if (sendCommand) {
      const runBtn = document.createElement("button");
      runBtn.type = "button";
      runBtn.className = "pill-run";
      runBtn.append(iconEl("play", 11), document.createTextNode("Run"));
      runBtn.onclick = () => {
        handleClose();
        sendCommand(cmdText);
        focusTerminal?.();
      };
      actWrap.appendChild(runBtn);
    }
    head.append(title, actWrap);
    inspectorEl.appendChild(head);

    const grid = document.createElement("div");
    grid.className = "topo-insp-meta";
    const addRow = (k, v) => {
      const row = document.createElement("div");
      row.className = "topo-insp-row";
      const ks = document.createElement("span");
      ks.className = "topo-insp-k";
      ks.textContent = k;
      const vs = document.createElement("code");
      vs.className = "topo-insp-v";
      vs.textContent = typeof v === "string" ? v : JSON.stringify(v);
      row.append(ks, vs);
      grid.appendChild(row);
    };

    if (node.kind === "Pod") {
      addRow("Phase / Ready", `${node.phase} · ready=${node.ready}${node.reason ? ` (${node.reason})` : ""}`);
      addRow("Pod IP", node.pod_ip || "—");
      addRow("Labels", node.labels || {});
      addRow("Container Ports", node.ports?.length ? node.ports : "none declared");
    } else if (node.kind === "Service") {
      addRow("Type / ClusterIP", `${node.type} · ${node.cluster_ip || "—"}`);
      addRow("Endpoints", `${node.ready_endpoints} ready / ${node.not_ready_endpoints} not-ready`);
      addRow("Selector", node.selector || {});
      addRow("Ports", node.ports || []);
    } else if (node.kind === "HTTPRoute" || node.kind === "Ingress") {
      addRow("Hostnames", node.hostnames?.length ? node.hostnames : ["*"]);
      addRow("Accepted", String(node.accepted));
      addRow("Backends", node.backends || []);
    } else if (node.kind === "Gateway") {
      addRow("GatewayClass", node.gatewayClassName || "—");
      addRow("Listeners", String(node.listeners ?? 0));
      addRow("Ready", String(node.ready));
    } else if (node.kind === "NetworkPolicy") {
      addRow("Policy Types", node.policyTypes || []);
      addRow("Pod Selector", node.podSelector || {});
      addRow("Rules", `ingress=${node.ingressRuleCount} · egress=${node.egressRuleCount}`);
      addRow("Matched Pods", `${(node.matched_pods || []).length} pod(s)`);
    }
    inspectorEl.appendChild(grid);
  }

  function renderGraph(data) {
    if (!canvasEl) return;
    canvasEl.innerHTML = "";
    const nodes = data.nodes || {};
    const columns = [
      { key: "gateways", label: "Gateway", items: nodes.gateways || [] },
      { key: "routes", label: "Route / Ingress", items: nodes.routes || [] },
      { key: "services", label: "Service", items: nodes.services || [] },
      { key: "pods", label: "Pod", items: nodes.pods || [] },
    ].filter((c) => c.items.length > 0);

    if (!columns.length) {
      canvasEl.innerHTML = '<div class="row" style="color:var(--ink-muted)">No networking resources found in active scenario namespaces yet.</div>';
      return;
    }

    const colW = 200;
    const colGap = 44;
    const padX = 18;
    const padY = 34;
    const nodeW = 184;
    const nodeH = 54;
    const rowGap = 16;
    const maxRows = Math.max(1, ...columns.map((c) => c.items.length));
    const width = Math.max(520, padX * 2 + columns.length * colW + (columns.length - 1) * colGap);
    const height = Math.max(180, padY + maxRows * (nodeH + rowGap) + 18);

    const pos = new Map();
    columns.forEach((col, cIdx) => {
      const x = padX + cIdx * (colW + colGap);
      col.items.forEach((item, rIdx) => {
        const y = padY + rIdx * (nodeH + rowGap);
        pos.set(item.id, { x, y, item });
      });
    });

    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.setAttribute("width", "100%");
    svg.setAttribute("class", "topo-svg");

    const selectedNetpol = selectedId?.startsWith("netpol:") ? findNodeById(selectedId) : null;
    const highlightedPods = new Set(selectedNetpol?.matched_pods || []);

    // Column headers
    columns.forEach((col, cIdx) => {
      const x = padX + cIdx * (colW + colGap) + nodeW / 2;
      const t = document.createElementNS(ns, "text");
      t.setAttribute("x", String(x));
      t.setAttribute("y", "18");
      t.setAttribute("text-anchor", "middle");
      t.setAttribute("class", "topo-col-hdr");
      t.textContent = col.label.toUpperCase();
      svg.appendChild(t);
    });

    // Edges
    for (const edge of data.edges || []) {
      if (edge.kind === "netpol_to_pod") continue;
      const from = pos.get(edge.from);
      const to = pos.get(edge.to);
      if (!from || !to) continue;
      const x1 = from.x + nodeW;
      const y1 = from.y + nodeH / 2;
      const x2 = to.x;
      const y2 = to.y + nodeH / 2;
      const mx = Math.round((x1 + x2) / 2);
      const path = document.createElementNS(ns, "path");
      path.setAttribute("d", `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`);
      path.setAttribute("class", `topo-edge ${edge.status || "ok"}`);
      svg.appendChild(path);

      if (edge.label) {
        const lbl = document.createElementNS(ns, "text");
        lbl.setAttribute("x", String(mx));
        lbl.setAttribute("y", String(Math.round((y1 + y2) / 2) - 5));
        lbl.setAttribute("text-anchor", "middle");
        lbl.setAttribute("class", "topo-edge-lbl");
        lbl.textContent = edge.label;
        svg.appendChild(lbl);
      }
    }

    // Nodes
    for (const [id, info] of pos.entries()) {
      const { x, y, item } = info;
      let statusCls = "ok";
      if (item.kind === "Pod" && !item.ready) statusCls = "bad";
      else if (item.kind === "Service" && Number(item.ready_endpoints || 0) === 0 && Object.keys(item.selector || {}).length) statusCls = "bad";
      else if ((item.kind === "HTTPRoute" || item.kind === "Gateway") && item.accepted === false) statusCls = "bad";
      else if (item.kind === "Gateway" && item.ready === false) statusCls = "warn";

      const g = document.createElementNS(ns, "g");
      const isSel = selectedId === id || highlightedPods.has(id);
      g.setAttribute("class", `topo-node ${statusCls}${isSel ? " selected" : ""}`);
      g.style.cursor = "pointer";
      g.onclick = () => {
        selectedId = id;
        renderGraph(data);
        renderNetpols(data);
        renderInspector(item);
      };

      const rect = document.createElementNS(ns, "rect");
      rect.setAttribute("x", String(x));
      rect.setAttribute("y", String(y));
      rect.setAttribute("width", String(nodeW));
      rect.setAttribute("height", String(nodeH));
      rect.setAttribute("rx", "6");
      rect.setAttribute("class", "topo-svg-node-box");
      g.appendChild(rect);

      const title = document.createElementNS(ns, "text");
      title.setAttribute("x", String(x + 10));
      title.setAttribute("y", String(y + 21));
      title.setAttribute("class", "topo-node-title");
      title.textContent = item.name.length > 22 ? `${item.name.slice(0, 21)}…` : item.name;
      g.appendChild(title);

      const sub = document.createElementNS(ns, "text");
      sub.setAttribute("x", String(x + 10));
      sub.setAttribute("y", String(y + 39));
      sub.setAttribute("class", "topo-node-sub");
      if (item.kind === "Pod") sub.textContent = `${item.phase} · ${item.ready ? "Ready" : (item.reason || "NotReady")}`;
      else if (item.kind === "Service") sub.textContent = `${item.type} · ep: ${item.ready_endpoints}`;
      else if (item.kind === "HTTPRoute") sub.textContent = item.accepted ? "Accepted" : "Route Error";
      else if (item.kind === "Ingress") sub.textContent = item.hostnames?.[0] || "Ingress";
      else if (item.kind === "Gateway") sub.textContent = `${item.gatewayClassName || "gateway"} · ${item.listeners}L`;
      g.appendChild(sub);

      svg.appendChild(g);
    }

    canvasEl.appendChild(svg);
  }

  function renderNetpols(data) {
    if (!netpolStripEl) return;
    const pols = data.nodes?.network_policies || [];
    netpolStripEl.innerHTML = "";
    netpolStripEl.hidden = pols.length === 0;
    if (!pols.length) return;
    const lbl = document.createElement("span");
    lbl.className = "label";
    lbl.textContent = "NetworkPolicies:";
    netpolStripEl.appendChild(lbl);
    for (const np of pols) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "topo-netpol-pill" + (selectedId === np.id ? " on" : "");
      btn.textContent = `${np.name} (${(np.policyTypes || []).join("+")} -> ${(np.matched_pods || []).length} pod${(np.matched_pods || []).length === 1 ? "" : "s"})`;
      btn.onclick = () => {
        selectedId = selectedId === np.id ? null : np.id;
        renderGraph(data);
        renderNetpols(data);
        renderInspector(selectedId ? np : null);
      };
      netpolStripEl.appendChild(btn);
    }
  }

  async function loadTopology(sessionId, { silent = false } = {}) {
    if (!silent && canvasEl) {
      canvasEl.innerHTML = '<div class="row">Probing live Kubernetes networking objects…</div>';
    }
    try {
      const data = await api(`/api/sessions/${encodeURIComponent(sessionId)}/topology`);
      lastData = data;
      const sum = data.summary || {};
      if (subEl) {
        subEl.textContent = `Namespaces: ${(data.namespaces || []).join(", ")} · Live snapshot`;
      }
      if (statsEl) {
        statsEl.innerHTML = "";
        for (const [k, v] of [
          ["Gateways", sum.gateways || 0],
          ["Routes", sum.routes || 0],
          ["Services", sum.services || 0],
          ["Pods", sum.pods || 0],
          ["NetPols", sum.network_policies || 0],
          ["Anomalies", sum.anomalies || 0],
        ]) {
          const pill = document.createElement("span");
          pill.className = `pill${k === "Anomalies" && v > 0 ? " bad" : ""}`;
          pill.textContent = `${k}: ${v}`;
          statsEl.appendChild(pill);
        }
      }
      if (anomaliesEl) {
        anomaliesEl.innerHTML = "";
        const anoms = data.anomalies || [];
        anomaliesEl.hidden = anoms.length === 0;
        for (const a of anoms) {
          const row = document.createElement("div");
          row.className = `topo-anom-item ${a.severity === "error" ? "error" : "warn"}`;
          const b = document.createElement("span");
          b.className = `pill ${a.severity === "error" ? "bad" : "warn"}`;
          b.textContent = a.code;
          const msg = document.createElement("span");
          msg.textContent = `${a.resource} — ${a.message}`;
          row.append(b, msg);
          anomaliesEl.appendChild(row);
        }
      }
      renderGraph(data);
      renderNetpols(data);
      renderInspector(selectedId ? findNodeById(selectedId) : null);
    } catch (error) {
      if (canvasEl) {
        canvasEl.innerHTML = "";
        const errRow = document.createElement("div");
        errRow.className = "row error";
        errRow.textContent = error?.message || "Failed to load topology.";
        canvasEl.appendChild(errRow);
      }
      if (!silent) toast(error.message, "error");
    }
  }

  function open(sessionId) {
    if (!dialog || !sessionId) return;
    activeSessionId = sessionId;
    selectedId = null;
    openDialog(dialog);
    void loadTopology(sessionId);
  }

  return { open, close: handleClose };
}
