// settings.js — 3-node hardware telemetry cards, addon status badges, LLM provider & Clean Reset L2
import { api } from "./api.js?v=12.0";
import { el, toast, confirmDialog } from "./ui.js?v=12.0";
import { iconEl } from "./icons.js?v=12.0";

export function initSettings({ onPowerChanged, onPowerAction }) {
  function setSettingsTab(name) {
    const valid = ["cluster", "ai", "maintenance"].includes(name) ? name : "cluster";
    for (const k of ["cluster", "ai", "maintenance"]) {
      el(`settings-tab-${k}`)?.classList.toggle("on", k === valid);
      const pane = el(`settings-pane-${k}`);
      if (pane) pane.hidden = k !== valid;
    }
  }

  el("settings-tab-cluster")?.addEventListener("click", () => setSettingsTab("cluster"));
  el("settings-tab-ai")?.addEventListener("click", () => setSettingsTab("ai"));
  el("settings-tab-maintenance")?.addEventListener("click", () => setSettingsTab("maintenance"));
  el("settings-btn-power-start")?.addEventListener("click", () => onPowerAction?.("start"));
  el("settings-btn-power-restart")?.addEventListener("click", () => onPowerAction?.("restart"));
  el("settings-btn-power-stop")?.addEventListener("click", () => onPowerAction?.("stop"));

  function updatePowerState(status) {
    const st = status?.state || "unknown";
    const lbl = el("settings-power-state");
    if (lbl) lbl.textContent = st;
    const bStart = el("settings-btn-power-start");
    const bRestart = el("settings-btn-power-restart");
    const bStop = el("settings-btn-power-stop");
    if (bStart) bStart.disabled = st === "ready" || st === "starting";
    if (bRestart) bRestart.disabled = st === "off" || st === "starting" || st === "stopping";
    if (bStop) bStop.disabled = st === "off" || st === "stopping";
  }
  async function refreshHealth() {
    const summaryEl = el("health-summary");
    const nodesEl = el("health-nodes");
    const addonsEl = el("health-addons");
    const bootstrapEl = el("bootstrap-body");
    if (summaryEl) summaryEl.innerHTML = '<div class="row">Probing cluster nodes &amp; addons…</div>';
    if (nodesEl) nodesEl.innerHTML = "";
    if (addonsEl) addonsEl.innerHTML = "";

    try {
      const health = await api("/api/cluster/health");
      if (summaryEl) {
        summaryEl.innerHTML = "";
        const row = document.createElement("div");
        row.className = "row";
        row.style.color = health.nodes_ready === health.total_nodes && health.kubectl_ok ? "var(--pass)" : "var(--warn)";
        row.textContent = `${health.nodes_ready}/${health.total_nodes} nodes Ready · K8s ${health.k8s_version || "?"} · kubectl ${health.kubectl_ok ? "ok" : "unreachable"} · baseline files ${health.baseline_files ? "present" : "missing"}`;
        summaryEl.appendChild(row);
      }

      if (nodesEl) {
        nodesEl.innerHTML = "";
        for (const node of health.nodes || []) {
          const card = document.createElement("div");
          card.className = `node-card ${node.ready ? "ready" : "down"}`;
          const head = document.createElement("div");
          head.className = "node-card-head";
          const nameWrap = document.createElement("span");
          nameWrap.style.display = "inline-flex";
          nameWrap.style.alignItems = "center";
          nameWrap.style.gap = "6px";
          nameWrap.append(iconEl("server", 14), document.createTextNode(node.name));
          const pill = document.createElement("span");
          pill.className = `pill ${node.ready ? "pass" : "bad"}`;
          pill.textContent = node.ready ? "Ready" : "NotReady";
          head.append(nameWrap, pill);

          const ipLine = document.createElement("div");
          ipLine.className = "node-card-meta";
          ipLine.textContent = `IP ${node.ssh_ip || node.internal_ip || "-"}`;

          const sshLine = document.createElement("div");
          sshLine.className = "node-card-meta";
          sshLine.style.color = node.ssh_ok ? "var(--pass)" : "var(--fail)";
          sshLine.textContent = node.ssh_ok ? `SSH ok · ${node.ssh_ms}ms` : "SSH unreachable";

          card.append(head, ipLine, sshLine);
          nodesEl.appendChild(card);
        }
      }

      if (addonsEl) {
        addonsEl.innerHTML = "";
        for (const addon of health.addons || []) {
          const chip = document.createElement("span");
          chip.className = `pill ${addon.status === "present" ? "pass" : addon.status === "degraded" ? "warn" : "bad"}`;
          chip.append(
            iconEl(addon.status === "present" ? "checkCircle" : "alertTriangle", 13),
            document.createTextNode(`${addon.name}${addon.detail ? ` · ${addon.detail}` : ""}`),
          );
          addonsEl.appendChild(chip);
        }
      }

      if (bootstrapEl) {
        bootstrapEl.innerHTML = "";
        if (!health.bootstrap_plan || health.bootstrap_plan.length === 0) {
          const row = document.createElement("div");
          row.className = "row done";
          row.textContent = "All optional addons are present.";
          bootstrapEl.appendChild(row);
        } else {
          for (const item of health.bootstrap_plan) {
            const row = document.createElement("div");
            row.className = "row";
            row.textContent = `${item.addon} (${item.status}) — ${item.hint}`;
            bootstrapEl.appendChild(row);
          }
        }
      }
    } catch (error) {
      if (summaryEl) {
        summaryEl.innerHTML = "";
        const row = document.createElement("div");
        row.className = "row error";
        row.textContent = error.message;
        summaryEl.appendChild(row);
      }
    }
  }

  let llmConfig = null;
  let catalogModels = [];
  let catalogSource = "live";

  function llmPayload() {
    const model = el("llm-model").value.trim();
    const payload = {
      provider: el("llm-provider").value,
      base_url: el("llm-base-url").value.trim(),
      auth_mode: el("llm-auth-mode").value,
      thinking: el("llm-thinking").value,
      model,
      timeout_s: Number(el("llm-timeout").value || 120),
    };
    const key = el("llm-api-key").value.trim();
    if (key) payload.api_key = key;
    if (el("llm-clear-key").checked) payload.clear_key = true;
    return payload;
  }

  function currentPreset() {
    if (!llmConfig) return null;
    return llmConfig.providers.find((item) => item.id === el("llm-provider").value) || null;
  }

  function applyPreset() {
    const preset = currentPreset();
    if (!preset) return;
    el("llm-base-url").value = preset.base_url;
    el("llm-auth-mode").value = preset.auth_mode;
    el("llm-model").value = preset.model || "";
  }

  function renderLlmStatus(cfg) {
    const body = el("llm-body");
    body.innerHTML = "";
    const add = (text, kind) => {
      const row = document.createElement("div");
      row.className = "row" + (kind ? ` ${kind}` : "");
      row.textContent = text;
      body.appendChild(row);
    };
    const sourceLabel = {
      file: "stored in llm_config.json",
      env: "from environment",
      local: "local endpoint (no key required)",
      unconfigured: "not configured",
    }[cfg.source] || cfg.source;
    add(
      cfg.has_key ? `key: ${cfg.api_key_masked || "none"} · ${sourceLabel}` : `no API key — ${sourceLabel} (AI generation disabled)`,
      cfg.has_key ? "done" : "error",
    );
    add(`active: ${cfg.provider} · model ${cfg.model} · thinking ${cfg.thinking}`);
  }

  function renderCatalogList() {
    const list = el("llm-catalog-list");
    const countEl = el("llm-catalog-count");
    if (!list) return;
    const query = (el("llm-catalog-search")?.value || "").trim().toLowerCase();
    const currentModel = (el("llm-model")?.value || "").trim();
    const filtered = catalogModels.filter((m) => {
      if (!query) return true;
      const hay = `${m.id || ""} ${m.label || ""} ${m.owned_by || ""}`.toLowerCase();
      return hay.includes(query);
    });
    list.innerHTML = "";
    if (catalogSource === "preset" && filtered.length > 0) {
      const grp = document.createElement("div");
      grp.className = "palette-group";
      grp.textContent = "Built-in presets (fallback)";
      list.appendChild(grp);
    }
    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "row";
      empty.textContent = query ? `No models match "${query}".` : "No models returned by provider.";
      list.appendChild(empty);
    } else {
      for (const m of filtered) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "palette-item";
        const left = document.createElement("span");
        left.className = "palette-item-left";
        const idSpan = document.createElement("span");
        idSpan.className = "catalog-model-id";
        idSpan.textContent = m.id;
        left.appendChild(idSpan);
        if (m.label && m.label !== m.id) {
          const lblSpan = document.createElement("span");
          lblSpan.className = "catalog-model-meta";
          lblSpan.textContent = m.label;
          left.appendChild(lblSpan);
        }
        const right = document.createElement("span");
        right.className = m.id === currentModel ? "pill pass" : "catalog-model-meta";
        right.textContent = m.id === currentModel ? "selected" : (m.owned_by || "");
        btn.append(left, right);
        btn.addEventListener("click", () => {
          el("llm-model").value = m.id;
          el("llm-catalog-modal")?.close();
          toast(`Selected model: ${m.id} — click Save provider to persist`, "success");
        });
        list.appendChild(btn);
      }
    }
    if (countEl) {
      countEl.textContent = `${filtered.length} of ${catalogModels.length} model${catalogModels.length === 1 ? "" : "s"}`;
    }
  }

  async function loadModelCatalog() {
    const sub = el("llm-catalog-sub");
    const errBox = el("llm-catalog-error");
    const list = el("llm-catalog-list");
    const refreshBtn = el("llm-catalog-refresh");
    if (errBox) {
      errBox.hidden = true;
      errBox.textContent = "";
    }
    if (sub) sub.textContent = "Fetching available models from your configured provider…";
    if (list) {
      list.innerHTML = "";
      const row = document.createElement("div");
      row.className = "row";
      row.textContent = "Contacting provider model endpoint…";
      list.appendChild(row);
    }
    if (refreshBtn) refreshBtn.disabled = true;
    try {
      const res = await api("/api/llm/models", { method: "POST", body: llmPayload() });
      catalogModels = Array.isArray(res.models) ? res.models : [];
      catalogSource = "live";
      if (sub) sub.textContent = `Live catalog · ${res.count ?? catalogModels.length} models from ${res.provider} (${res.base_url})`;
      renderCatalogList();
    } catch (error) {
      const preset = currentPreset();
      catalogModels = (preset?.models || []).map((m) => ({
        id: m.id,
        label: m.label || m.id,
        owned_by: preset.id,
      }));
      catalogSource = "preset";
      if (errBox) {
        errBox.textContent = `Could not fetch live catalog: ${error.message}`;
        errBox.hidden = false;
      }
      if (sub) sub.textContent = `Showing built-in preset models for ${preset?.id || "provider"}.`;
      renderCatalogList();
    } finally {
      if (refreshBtn) refreshBtn.disabled = false;
    }
  }

  function openModelCatalog() {
    const dlg = el("llm-catalog-modal");
    if (!dlg) return;
    const search = el("llm-catalog-search");
    if (search) search.value = "";
    if (!dlg.open) dlg.showModal();
    loadModelCatalog();
  }

  async function refreshLlm() {
    try {
      const cfg = await api("/api/llm/config");
      llmConfig = cfg;
      const select = el("llm-provider");
      select.innerHTML = "";
      for (const preset of cfg.providers) {
        const option = document.createElement("option");
        option.value = preset.id;
        option.textContent = preset.id;
        select.appendChild(option);
      }
      select.value = cfg.provider;
      el("llm-base-url").value = cfg.base_url;
      el("llm-auth-mode").value = cfg.auth_mode;
      el("llm-thinking").value = cfg.thinking || "off";
      const preset = cfg.providers.find((item) => item.id === cfg.provider);
      el("llm-model").value = cfg.model || preset?.model || "";
      el("llm-timeout").value = cfg.timeout_s;
      el("llm-api-key").value = "";
      el("llm-api-key").placeholder = cfg.auth_mode === "none"
        ? "not required for local Ollama"
        : cfg.has_key
          ? `stored key ${cfg.api_key_masked} — leave blank to keep`
          : "paste your provider API key";
      el("llm-clear-key").checked = false;
      renderLlmStatus(cfg);
    } catch (error) {
      const body = el("llm-body");
      body.innerHTML = "";
      const errRow = document.createElement("div");
      errRow.className = "row error";
      errRow.textContent = error?.message || "Failed to load LLM config.";
      body.appendChild(errRow);
    }
  }

  el("llm-provider").onchange = applyPreset;
  el("btn-llm-catalog")?.addEventListener("click", openModelCatalog);
  el("llm-catalog-refresh")?.addEventListener("click", loadModelCatalog);
  el("llm-catalog-close")?.addEventListener("click", () => el("llm-catalog-modal")?.close());
  el("llm-catalog-search")?.addEventListener("input", renderCatalogList);
  el("btn-llm-save").onclick = async () => {
    const button = el("btn-llm-save");
    button.disabled = true;
    button.textContent = "Saving…";
    try {
      const cfg = await api("/api/llm/config", { method: "PUT", body: llmPayload() });
      llmConfig = cfg;
      el("llm-api-key").value = "";
      el("llm-clear-key").checked = false;
      renderLlmStatus(cfg);
      toast("AI provider saved", "success");
    } catch (error) {
      toast(`Save failed: ${error.message}`, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Save provider";
    }
  };

  el("btn-health-refresh").onclick = refreshHealth;
  el("btn-llm-test").onclick = async () => {
    const button = el("btn-llm-test");
    button.disabled = true;
    button.textContent = "Testing…";
    try {
      const result = await api("/api/llm/test", { method: "POST", body: llmPayload() });
      toast(`AI provider ok · ${result.provider} · ${result.latency_ms}ms`, "success");
    } catch (error) {
      toast(`AI test failed: ${error.message}`, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Test connection";
    }
  };

  el("btn-baseline").onclick = async () => {
    const ok = await confirmDialog(
      "Run clean baseline reset (L2)?",
      "Removes all scenario resources, restores node baseline files and restarts containerd/kubelet while keeping installed addons (~1–2 minutes).",
    );
    if (!ok) return;
    try {
      await api("/api/cluster/reset-baseline", { method: "POST" });
      toast("Clean reset started (L2) — cluster agents restarting");
      onPowerChanged?.();
    } catch (error) {
      toast(error.message, "error");
    }
  };

  async function refreshBackup() {
    const box = el("backup-status");
    if (!box) return;
    try {
      const st = await api("/api/backup/status");
      box.innerHTML = "";
      const row = document.createElement("div");
      row.className = "row";
      if (st.backup?.exists) {
        const kb = Math.round((st.backup.size_bytes || 0) / 1024);
        const pub = st.backup.counts?.published_questions ?? "?";
        const ts = st.manifest?.created_at_utc ? ` · ${st.manifest.created_at_utc}` : "";
        row.textContent = `Snapshot ready (${kb} KB · ${pub} published questions${ts}) — API keys excluded`;
      } else {
        row.textContent = "No portable backup snapshot created yet.";
      }
      box.appendChild(row);
    } catch (error) {
      box.innerHTML = "";
      const errRow = document.createElement("div");
      errRow.className = "row error";
      errRow.textContent = error?.message || "Failed to load backup status.";
      box.appendChild(errRow);
    }
  }

  el("btn-install-addons")?.addEventListener("click", async () => {
    const btn = el("btn-install-addons");
    btn.disabled = true;
    btn.textContent = "Installing…";
    try {
      const res = await api("/api/cluster/install-addons", { method: "POST" });
      toast(res.ok ? "Addons installed / verified" : "Some addons failed — check cluster logs", res.ok ? "success" : "warn");
      await refreshHealth();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Install missing addons";
    }
  });

  el("btn-backup-create")?.addEventListener("click", async () => {
    const btn = el("btn-backup-create");
    btn.disabled = true;
    btn.textContent = "Creating…";
    try {
      const meta = await api("/api/backup/create", { method: "POST" });
      toast(`Backup saved (${Math.round((meta.size_bytes || 0) / 1024)} KB)`, "success");
      await refreshBackup();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Create backup snapshot";
    }
  });

  async function refreshAll() {
    await Promise.all([refreshHealth(), refreshLlm(), refreshBackup()]);
  }

  return { refreshAll, refreshHealth, refreshLlm, refreshBackup, updatePowerState, setSettingsTab };
}
