// syntax.js — XSS-safe DOM YAML/CLI syntax highlighter, Interactive YAML Dissector & K8s Kind classifier

const K8S_COMMANDS = new Set([
  "k", "kubectl", "kubeadm", "etcdctl", "etcdutl", "helm", "kustomize",
  "systemctl", "journalctl", "crictl", "ctr", "docker", "podman",
  "openssl", "curl", "wget", "dig", "nslookup", "ip", "ss", "nft",
  "iptables", "cat", "grep", "awk", "sed", "jq", "vim", "vi", "nano",
  "ssh", "scp", "export", "sudo", "chmod", "chown", "ls", "find",
  "echo", "tee", "cp", "mv", "rm", "mkdir", "cd", "tar", "mount",
  "umount", "df", "du", "ps", "top", "free", "uname", "hostname",
  "apt", "apt-get", "swapoff", "modprobe", "sysctl", "ETCDCTL_API=3",
]);

const K8S_SUBCMDS = new Set([
  "get", "apply", "create", "delete", "describe", "edit", "patch",
  "replace", "explain", "logs", "exec", "attach", "cp", "port-forward",
  "run", "expose", "scale", "autoscale", "rollout", "status", "history",
  "undo", "restart", "pause", "resume", "set", "image", "env", "label",
  "annotate", "taint", "cordon", "uncordon", "drain", "top", "auth",
  "can-i", "config", "use-context", "get-contexts", "current-context",
  "view", "certificate", "approve", "deny", "diff", "api-resources",
  "api-versions", "cluster-info", "version", "debug", "wait", "events",
  "init", "join", "upgrade", "plan", "certs", "check-expiration", "renew",
  "token", "reset", "snapshot", "save", "restore", "endpoint", "install",
  "uninstall", "list", "show", "repo", "values", "template", "rollback",
  "start", "stop", "enable", "disable", "daemon-reload", "is-active",
]);

const KIND_TONE_MAP = {
  control: ["RBAC", "etcd", "kubeadm", "Kubeconfig", "CSR", "API", "Helm", "Kustomize", "CRD", "JSONPath"],
  workload: ["Deployment", "Pod", "DaemonSet", "Job", "CronJob", "StatefulSet", "HPA", "Metrics", "PDB", "Quota", "Scheduling", "Probe", "Sidecar", "StaticPod"],
  network: ["Service", "NetPol", "Ingress", "GatewayAPI", "CoreDNS", "CNI", "DNS", "Endpoint"],
  storage: ["PVC", "PV", "StorageClass", "ConfigMap", "Secret", "Volume", "Mount"],
  debug: ["Node", "kubelet", "apiserver", "scheduler", "controller", "containerd", "Troubleshoot"],
};

function toneForKind(kind) {
  for (const [tone, list] of Object.entries(KIND_TONE_MAP)) {
    if (list.includes(kind)) return tone;
  }
  return "control";
}

export function inferK8sKind(topicOrId) {
  const id = typeof topicOrId === "string" ? topicOrId.toLowerCase() : String(topicOrId?.id || "").toLowerCase();
  const title = typeof topicOrId === "object" ? String(topicOrId?.title || "").toLowerCase() : "";
  const domain = typeof topicOrId === "object" ? String(topicOrId?.domain || "").toLowerCase() : "";
  const hay = `${id} ${title}`;

  const rules = [
    [/rbac|clusterrole|rolebinding|serviceaccount/, "RBAC"],
    [/etcd/, "etcd"],
    [/kubeadm|upgrade|bootstrap/, "kubeadm"],
    [/static.?pod|mirror/, "StaticPod"],
    [/csr|x\.509|certificate|cert/, "CSR"],
    [/sidecar|init.?container|multi.?container|security.?context/, "Sidecar"],
    [/kubeconfig|\bcontext\b/, "Kubeconfig"],
    [/helm/, "Helm"],
    [/kustomize/, "Kustomize"],
    [/crd|operator|custom.?resource/, "CRD"],
    [/jsonpath|custom.?col|sort-by/, "JSONPath"],
    [/gateway|httproute/, "GatewayAPI"],
    [/netpol|network.?polic/, "NetPol"],
    [/ingress/, "Ingress"],
    [/coredns|kube-dns|\bdns\b/, "CoreDNS"],
    [/\bcni\b|calico|flannel|cilium/, "CNI"],
    [/service|clusterip|nodeport|targetport|endpoint/, "Service"],
    [/storageclass|\bsc\b/, "StorageClass"],
    [/claimref|\bpv\b|persistentvolume\b/, "PV"],
    [/\bpvc\b|persistentvolumeclaim|expansion/, "PVC"],
    [/secret/, "Secret"],
    [/configmap/, "ConfigMap"],
    [/volume|emptydir|hostpath|subpath/, "Volume"],
    [/\bqos\b|capacity|eviction/, "Metrics"],
    [/hpa|autoscale|metrics-server/, "HPA"],
    [/pdb|priority|disruption/, "PDB"],
    [/quota|limitrange|request.*limit/, "Quota"],
    [/taint|toleration|affinity|selector|schedul/, "Scheduling"],
    [/deployment|rollout|rolling|canary/, "Deployment"],
    [/daemonset/, "DaemonSet"],
    [/cronjob/, "CronJob"],
    [/\bjob\b/, "Job"],
    [/statefulset/, "StatefulSet"],
    [/probe|readiness|liveness|startup/, "Probe"],
    [/kubelet/, "kubelet"],
    [/apiserver/, "apiserver"],
    [/controller.?manager/, "controller"],
    [/scheduler/, "scheduler"],
    [/containerd|cri|crictl/, "containerd"],
    [/drain|cordon|notready|\bnode\b/, "Node"],
    [/crashloop|oom|image.?pull|debug|troubleshoot/, "Troubleshoot"],
    [/\bpod\b/, "Pod"],
  ];

  for (const [re, kind] of rules) {
    if (re.test(hay)) return { kind, tone: toneForKind(kind) };
  }

  if (domain.includes("storage")) return { kind: "Volume", tone: "storage" };
  if (domain.includes("network")) return { kind: "Service", tone: "network" };
  if (domain.includes("workload")) return { kind: "Deployment", tone: "workload" };
  if (domain.includes("trouble")) return { kind: "Troubleshoot", tone: "debug" };
  return { kind: "API", tone: "control" };
}

export function makeK8sKindBadge(kindOrTopic, { compact = false } = {}) {
  const info = typeof kindOrTopic === "object" && kindOrTopic?.kind && kindOrTopic?.tone
    ? kindOrTopic
    : inferK8sKind(kindOrTopic);
  const badge = document.createElement("span");
  badge.className = `k8s-kind-badge tone-${info.tone}${compact ? " compact" : ""}`;
  badge.textContent = info.kind;
  return badge;
}

function makeSpan(cls, text) {
  const sp = document.createElement("span");
  sp.className = cls;
  sp.textContent = text;
  return sp;
}

export function detectCodeLang(codeText, hint = "auto") {
  if (hint && hint !== "auto") {
    const h = String(hint).toLowerCase();
    if (h === "yaml" || h === "yml") return "yaml";
    if (["bash", "sh", "shell", "zsh", "cli", "console"].includes(h)) return "shell";
    return h;
  }
  const s = String(codeText || "");
  if (/^\s*(apiVersion:|kind:|metadata:|spec:|rules:|data:|subjects:|roleRef:|---\s*$)/m.test(s)) {
    return "yaml";
  }
  if (/^\s*(\$\s*)?(k|kubectl|kubeadm|etcdctl|etcdutl|helm|systemctl|journalctl|crictl|openssl|curl|sudo|cat|grep)\b/m.test(s)) {
    return "shell";
  }
  if (/^\s*[a-zA-Z_][a-zA-Z0-9_.-]*:\s/m.test(s) && s.includes("\n")) {
    return "yaml";
  }
  return "plain";
}

function appendYamlValue(parent, valueText, keyName = "") {
  const val = String(valueText);
  if (!val) return;

  // Handle trailing inline comment outside quotes
  let body = val;
  let comment = "";
  let inSingle = false;
  let inDouble = false;
  for (let i = 0; i < val.length; i += 1) {
    const ch = val[i];
    if (ch === "'" && !inDouble) inSingle = !inSingle;
    else if (ch === '"' && !inSingle) inDouble = !inDouble;
    else if (ch === "#" && !inSingle && !inDouble && (i === 0 || /\s/.test(val[i - 1]))) {
      body = val.slice(0, i);
      comment = val.slice(i);
      break;
    }
  }

  const trimmed = body.trim();
  const leadLen = body.length - body.trimStart().length;
  if (leadLen > 0) parent.appendChild(document.createTextNode(body.slice(0, leadLen)));

  if (!trimmed) {
    // nothing
  } else if (trimmed === "kind" || keyName === "kind") {
    parent.appendChild(makeSpan("syn-kind", body.trimStart()));
  } else if (/^(\[.*\]|\{.*\})$/.test(trimmed)) {
    parent.appendChild(makeSpan("syn-punct", trimmed[0]));
    const inner = trimmed.slice(1, -1);
    if (inner) {
      const parts = inner.split(",");
      parts.forEach((p, idx) => {
        if (idx > 0) parent.appendChild(makeSpan("syn-punct", ","));
        const pt = p.trim();
        const lead = p.slice(0, p.length - p.trimStart().length);
        const trail = p.slice(p.trimEnd().length);
        if (lead) parent.appendChild(document.createTextNode(lead));
        if (pt) {
          if (/^["'].*["']$/.test(pt)) parent.appendChild(makeSpan("syn-str", pt));
          else if (/^-?\d+(\.\d+)?$/.test(pt)) parent.appendChild(makeSpan("syn-num", pt));
          else if (/^(true|false|null|~)$/i.test(pt)) parent.appendChild(makeSpan("syn-bool", pt));
          else parent.appendChild(makeSpan("syn-val", pt));
        }
        if (trail) parent.appendChild(document.createTextNode(trail));
      });
    }
    parent.appendChild(makeSpan("syn-punct", trimmed[trimmed.length - 1]));
    const tail = body.slice(body.trimEnd().length);
    if (tail) parent.appendChild(document.createTextNode(tail));
  } else if (/^["'].*["']$/.test(trimmed)) {
    parent.appendChild(makeSpan("syn-str", body.trimStart()));
  } else if (/^(true|false|yes|no|null|~)$/i.test(trimmed)) {
    parent.appendChild(makeSpan("syn-bool", body.trimStart()));
  } else if (/^-?\d+(\.\d+)?(m|Mi|Gi|Ki|Ti|s|h)?$/.test(trimmed)) {
    parent.appendChild(makeSpan("syn-num", body.trimStart()));
  } else if (/^[|>][+-]?$/.test(trimmed)) {
    parent.appendChild(makeSpan("syn-punct", body.trimStart()));
  } else if (trimmed.includes("<") && trimmed.includes(">")) {
    parent.appendChild(makeSpan("syn-var", body.trimStart()));
  } else {
    parent.appendChild(makeSpan("syn-val", body.trimStart()));
  }

  if (comment) parent.appendChild(makeSpan("syn-comment", comment));
}

export function highlightYamlLine(parent, lineText) {
  const line = String(lineText ?? "");
  if (!line.length) {
    parent.appendChild(document.createTextNode(" "));
    return;
  }
  const trimmed = line.trim();
  if (trimmed.startsWith("#")) {
    parent.appendChild(makeSpan("syn-comment", line));
    return;
  }
  if (/^---\s*$/.test(trimmed) || /^\.\.\.\s*$/.test(trimmed)) {
    parent.appendChild(makeSpan("syn-doc", line));
    return;
  }

  // Leading indentation + optional list marker "- "
  const listMatch = line.match(/^(\s*)(-\s+)(.*)$/);
  let rest = line;
  if (listMatch) {
    if (listMatch[1]) parent.appendChild(document.createTextNode(listMatch[1]));
    parent.appendChild(makeSpan("syn-punct", listMatch[2]));
    rest = listMatch[3];
  }

  const kvMatch = rest.match(/^(\s*)("?[a-zA-Z0-9_./*-]+"?)(\s*:)(.*)$/);
  if (kvMatch) {
    if (kvMatch[1]) parent.appendChild(document.createTextNode(kvMatch[1]));
    parent.appendChild(makeSpan("syn-key", kvMatch[2]));
    parent.appendChild(makeSpan("syn-punct", kvMatch[3]));
    appendYamlValue(parent, kvMatch[4], kvMatch[2].replace(/["']/g, ""));
    return;
  }

  appendYamlValue(parent, rest, "");
}

export function highlightShellLine(parent, lineText) {
  const line = String(lineText ?? "");
  const trimmed = line.trim();
  if (!trimmed) {
    parent.appendChild(document.createTextNode(" "));
    return;
  }
  if (trimmed.startsWith("#")) {
    parent.appendChild(makeSpan("syn-comment", line));
    return;
  }

  // Tokenize preserving whitespace
  const tokens = line.match(/(\s+|"(?:\\.|[^"])*"|'(?:\\.|[^'])*'|\|\||&&|[|;><]+|[^\s|;><"']+)/g) || [line];
  let expectCmd = true;
  let expectSubcmd = false;
  let seenRootK8s = false;

  for (const tok of tokens) {
    if (/^\s+$/.test(tok)) {
      parent.appendChild(document.createTextNode(tok));
      continue;
    }
    if (tok === "$" && expectCmd) {
      parent.appendChild(makeSpan("syn-punct", tok));
      continue;
    }
    if (/^(\|\||&&|[|;><]+)$/.test(tok)) {
      parent.appendChild(makeSpan("syn-op", tok));
      expectCmd = true;
      expectSubcmd = false;
      seenRootK8s = false;
      continue;
    }
    if (/^["']/.test(tok)) {
      parent.appendChild(makeSpan("syn-str", tok));
      expectCmd = false;
      continue;
    }
    if (expectCmd) {
      if (tok.includes("=") && /^[A-Z_][A-Z0-9_]*=/.test(tok)) {
        parent.appendChild(makeSpan("syn-var", tok));
        continue;
      }
      if (K8S_COMMANDS.has(tok)) {
        parent.appendChild(makeSpan("syn-cmd", tok));
        seenRootK8s = ["k", "kubectl", "kubeadm", "etcdctl", "etcdutl", "helm", "systemctl"].includes(tok);
        expectSubcmd = seenRootK8s;
      } else {
        parent.appendChild(makeSpan("syn-cmd", tok));
        expectSubcmd = false;
      }
      expectCmd = false;
      continue;
    }
    if (/^--?[a-zA-Z0-9_-]+(=.*)?$/.test(tok)) {
      const eq = tok.indexOf("=");
      if (eq !== -1) {
        parent.appendChild(makeSpan("syn-flag", tok.slice(0, eq + 1)));
        const rhs = tok.slice(eq + 1);
        if (/^<.*>$/.test(rhs) || rhs.includes("$")) parent.appendChild(makeSpan("syn-var", rhs));
        else parent.appendChild(makeSpan("syn-str", rhs));
      } else {
        parent.appendChild(makeSpan("syn-flag", tok));
      }
      continue;
    }
    if (/^<[A-Za-z0-9_.:/-]+>$/.test(tok) || /^\$[A-Za-z_][A-Za-z0-9_]*$/.test(tok)) {
      parent.appendChild(makeSpan("syn-var", tok));
      continue;
    }
    if (expectSubcmd && K8S_SUBCMDS.has(tok)) {
      parent.appendChild(makeSpan("syn-subcmd", tok));
      expectSubcmd = tok === "auth" || tok === "config" || tok === "rollout" || tok === "snapshot" || tok === "certificate";
      continue;
    }
    if (/^\/[a-zA-Z0-9_./-]+$/.test(tok)) {
      parent.appendChild(makeSpan("syn-path", tok));
      continue;
    }
    if (/^\d+$/.test(tok)) {
      parent.appendChild(makeSpan("syn-num", tok));
      continue;
    }
    parent.appendChild(document.createTextNode(tok));
    if (seenRootK8s && !tok.startsWith("-")) expectSubcmd = false;
  }
}

export function renderHighlightedCmd(cmdText) {
  const code = document.createElement("code");
  code.className = "syn-cmd-inline";
  const lines = String(cmdText || "").split("\n");
  lines.forEach((line, idx) => {
    if (idx > 0) code.appendChild(document.createTextNode("\n"));
    highlightShellLine(code, line);
  });
  return code;
}

function matchAnnotationLines(lines, lineHint) {
  const hint = String(lineHint || "").trim();
  if (!hint) return [];
  const normHint = hint.toLowerCase();
  const hits = [];

  // Pass 1: exact substring match (strip trailing parenthetical notes like "(immutable)")
  const stripped = normHint.replace(/\s*\([^)]*\)\s*/g, " ").trim();
  lines.forEach((line, idx) => {
    const low = line.toLowerCase();
    if (stripped && stripped.length >= 3 && low.includes(stripped)) {
      hits.push(idx);
    }
  });
  if (hits.length) return hits;

  // Pass 2: key-only match before ':'
  const keyCandidate = stripped.split(/[:=]/)[0].trim();
  if (keyCandidate && keyCandidate.length >= 3) {
    lines.forEach((line, idx) => {
      if (line.toLowerCase().includes(keyCandidate)) hits.push(idx);
    });
    if (hits.length) return hits;
  }

  // Pass 3: token overlap score
  const tokens = (stripped.match(/[a-z0-9_.-]{3,}/g) || []);
  let bestScore = 0;
  let bestIdx = -1;
  lines.forEach((line, idx) => {
    const low = line.toLowerCase();
    const score = tokens.reduce((acc, t) => acc + (low.includes(t) ? 1 : 0), 0);
    if (score > bestScore) {
      bestScore = score;
      bestIdx = idx;
    }
  });
  return bestIdx >= 0 && bestScore > 0 ? [bestIdx] : [];
}

export function renderHighlightedYaml(codeText, { annotations = [], onLineSelect = null } = {}) {
  const lines = String(codeText || "").replace(/\r/g, "").split("\n");
  const container = document.createElement("div");
  container.className = "syn-yaml-block";

  // Map each annotation index to its best matched lines
  const annToLines = annotations.map((ann) => matchAnnotationLines(lines, ann.line_hint));
  const linePrimaryAnn = new Map();
  annToLines.forEach((lineIdxs, annIdx) => {
    if (lineIdxs.length > 0 && !linePrimaryAnn.has(lineIdxs[0])) {
      linePrimaryAnn.set(lineIdxs[0], annIdx);
    }
  });

  const lineEls = [];
  lines.forEach((lineText, idx) => {
    const row = document.createElement("div");
    row.className = "syn-yaml-line";
    row.dataset.line = String(idx + 1);

    const annIdx = linePrimaryAnn.has(idx) ? linePrimaryAnn.get(idx) : null;
    if (annIdx !== null) {
      row.dataset.annIdx = String(annIdx);
      row.classList.add("is-annotated");
    }

    const ln = document.createElement("span");
    ln.className = "syn-ln";
    ln.textContent = String(idx + 1);

    const gutter = document.createElement("span");
    gutter.className = "syn-marker-gutter";
    if (annIdx !== null) {
      const marker = document.createElement("span");
      marker.className = "syn-ann-dot";
      marker.textContent = String(annIdx + 1);
      gutter.appendChild(marker);
    }

    const content = document.createElement("span");
    content.className = "syn-code-content";
    highlightYamlLine(content, lineText);

    row.append(ln, gutter, content);
    if (annIdx !== null && onLineSelect) {
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      row.onclick = () => onLineSelect(annIdx);
      row.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onLineSelect(annIdx);
        }
      };
    }

    lineEls.push(row);
    container.appendChild(row);
  });

  function highlightAnnotation(activeIdx) {
    const activeSet = new Set(activeIdx !== null && activeIdx >= 0 ? (annToLines[activeIdx] || []) : []);
    lineEls.forEach((row, idx) => {
      const isActive = activeSet.has(idx);
      row.classList.toggle("is-active", isActive);
    });
    if (activeIdx !== null && activeIdx >= 0 && annToLines[activeIdx]?.length) {
      const firstLine = lineEls[annToLines[activeIdx][0]];
      firstLine?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
    }
  }

  return { element: container, lineCount: lines.length, annToLines, highlightAnnotation };
}

export function renderCodeBlock(codeText, lang = "auto") {
  const detected = detectCodeLang(codeText, lang);
  if (detected === "yaml") {
    return renderHighlightedYaml(codeText).element;
  }
  const pre = document.createElement("pre");
  pre.className = `syn-pre lang-${detected}`;
  if (detected === "shell") {
    const lines = String(codeText || "").replace(/\r/g, "").split("\n");
    lines.forEach((line, idx) => {
      if (idx > 0) pre.appendChild(document.createTextNode("\n"));
      highlightShellLine(pre, line);
    });
  } else {
    pre.textContent = String(codeText || "");
  }
  return pre;
}

export function extractYamlKinds(codeText) {
  const matches = [...String(codeText || "").matchAll(/^\s*kind:\s*([A-Za-z0-9]+)/gm)].map((m) => m[1]);
  return [...new Set(matches)].slice(0, 3);
}

export function renderAnnotatedYamlSplit(snippet, { copyTextFn = null, appendRichFn = null, copyIconEl = null } = {}) {
  const code = String(snippet?.code || "");
  const annotations = Array.isArray(snippet?.annotations) ? snippet.annotations : [];
  const lineCount = code.replace(/\r/g, "").split("\n").length;
  const detected = detectCodeLang(code, "auto");
  const kinds = detected === "yaml" ? extractYamlKinds(code) : [];

  const root = document.createElement("div");
  root.className = "yaml-dissector" + (annotations.length ? " has-callouts" : "");

  // Header bar
  const head = document.createElement("div");
  head.className = "yaml-dissector-head";
  const headLeft = document.createElement("div");
  headLeft.className = "yaml-dissector-meta";
  if (kinds.length) {
    headLeft.appendChild(makeK8sKindBadge(kinds.join(" + "), { compact: true }));
  }
  const label = document.createElement("span");
  label.className = "yaml-dissector-title";
  label.textContent = snippet?.label || (detected === "yaml" ? "Manifest" : "Snippet");
  headLeft.appendChild(label);

  const headRight = document.createElement("div");
  headRight.className = "yaml-dissector-actions";
  const countSpan = document.createElement("span");
  countSpan.className = "yaml-dissector-lines";
  countSpan.textContent = `${lineCount} lines`;
  headRight.appendChild(countSpan);

  if (copyTextFn) {
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn sm ghost";
    if (copyIconEl) copyBtn.appendChild(copyIconEl);
    copyBtn.appendChild(document.createTextNode("Copy"));
    copyBtn.onclick = () => copyTextFn(code, copyBtn);
    headRight.appendChild(copyBtn);
  }
  head.append(headLeft, headRight);
  root.appendChild(head);

  const grid = document.createElement("div");
  grid.className = annotations.length ? "yaml-dissector-grid" : "yaml-dissector-single";

  let activeIdx = annotations.length ? 0 : -1;
  const cardEls = [];
  let yamlView = null;

  const setActive = (idx) => {
    activeIdx = idx;
    cardEls.forEach((c, i) => {
      c.classList.toggle("is-active", i === idx);
      c.setAttribute("aria-pressed", String(i === idx));
    });
    yamlView?.highlightAnnotation?.(idx);
  };

  const codePane = document.createElement("div");
  codePane.className = "yaml-dissector-code";
  if (detected === "yaml") {
    yamlView = renderHighlightedYaml(code, {
      annotations,
      onLineSelect: (idx) => setActive(idx),
    });
    codePane.appendChild(yamlView.element);
  } else {
    codePane.appendChild(renderCodeBlock(code, detected));
  }
  grid.appendChild(codePane);

  if (annotations.length) {
    const calloutsPane = document.createElement("div");
    calloutsPane.className = "yaml-dissector-callouts";

    annotations.forEach((ann, idx) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "yaml-callout-card";
      card.setAttribute("aria-pressed", "false");

      const top = document.createElement("div");
      top.className = "yaml-callout-top";
      const num = document.createElement("span");
      num.className = "yaml-callout-num";
      num.textContent = String(idx + 1);
      const hint = document.createElement("code");
      hint.className = "yaml-callout-hint";
      hint.textContent = ann.line_hint;
      top.append(num, hint);

      const exp = document.createElement("div");
      exp.className = "yaml-callout-body";
      if (appendRichFn) {
        appendRichFn(exp, ann.explanation, { copyable: false });
      } else {
        exp.textContent = ann.explanation;
      }

      card.append(top, exp);
      card.onclick = () => setActive(idx);
      card.onmouseenter = () => setActive(idx);
      cardEls.push(card);
      calloutsPane.appendChild(card);
    });
    grid.appendChild(calloutsPane);
  }

  root.appendChild(grid);
  if (annotations.length) {
    setActive(0);
  }
  return root;
}
