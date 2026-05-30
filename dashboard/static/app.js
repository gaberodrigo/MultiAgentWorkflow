// Poll project state and refresh the task tree, status, and logs.
const STATUS_CLASSES = ["done", "failed", "running", "needs_revision", "pending", "blocked"];

function statusBadge(s) {
  const span = document.createElement("span");
  span.className = "status status-" + s;
  span.textContent = s;
  return span;
}

async function refresh() {
  const id = window.PROJECT_ID;
  try {
    const res = await fetch(`/api/project/${id}/state`);
    const data = await res.json();

    const statusEl = document.getElementById("proj-status");
    if (statusEl) {
      statusEl.className = "status status-" + data.status;
      statusEl.textContent = data.status;
    }

    const tasks = document.getElementById("tasks");
    if (tasks) {
      tasks.innerHTML = "";
      for (const n of data.tasks) {
        const row = document.createElement("div");
        row.className = "task";
        row.style.marginLeft = (n.depth * 20) + "px";
        row.appendChild(statusBadge(n.status));
        const name = document.createElement("strong");
        name.textContent = " " + n.agent + " ";
        row.appendChild(name);
        const meta = document.createElement("span");
        meta.className = "dim";
        meta.textContent = `${n.type} · ${n.department || "-"} · ×${n.attempts}`;
        row.appendChild(meta);
        tasks.appendChild(row);
      }
    }

    const logs = document.getElementById("logs");
    if (logs) {
      logs.innerHTML = "";
      for (const l of data.logs) {
        const line = document.createElement("div");
        line.className = "logline lvl-" + l.level;
        const t = (l.created_at || "").slice(11);
        line.textContent = `${t} ${l.level.toUpperCase()} [${l.agent_id || "-"}] ${l.event}` +
          (l.content && (l.level === "warn" || l.level === "error") ? " — " + l.content.slice(0, 120) : "");
        logs.appendChild(line);
      }
      logs.scrollTop = logs.scrollHeight;
    }

    // Stop polling once the project is finished.
    if (data.status === "done" || data.status === "failed") {
      clearInterval(window._poll);
    }
  } catch (e) {
    /* transient; keep polling */
  }
}

refresh();
window._poll = setInterval(refresh, 2000);
