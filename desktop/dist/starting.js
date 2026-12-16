//! The bundled startup screen. It renders only real state reported by the
//! Rust side (`startup_status`) and offers recovery controls. It never shows a
//! fake spinner: if the engine does not answer, it says so.
(() => {
  const invoke = window.__TAURI_INTERNALS__ ? window.__TAURI_INTERNALS__.invoke : null;
  const stagesEl = document.getElementById("stages");
  const stateEl = document.getElementById("state");
  const errorEl = document.getElementById("error");
  const actionsEl = document.getElementById("actions");
  const diagEl = document.getElementById("diag");
  const noteEl = document.getElementById("note");
  let diagnostics = "";
  let showDiagnostics = false;

  const seconds = (value) => (value == null ? "" : `${value.toFixed(1)}s`);

  function render(status) {
    stagesEl.innerHTML = "";
    for (const stage of status.stages || []) {
      const li = document.createElement("li");
      li.className = `stage ${stage.state}`;
      const head = document.createElement("div");
      head.className = "stage-head";
      const dot = document.createElement("span");
      dot.className = "dot";
      dot.setAttribute("aria-hidden", "true");
      const label = document.createElement("span");
      label.className = "stage-label";
      label.textContent = stage.label;
      const meta = document.createElement("span");
      meta.className = "stage-meta";
      if (stage.state === "active") {
        meta.textContent = stage.detail || "working";
      } else if (stage.started_at != null && stage.finished_at != null) {
        meta.textContent = seconds(stage.finished_at - stage.started_at);
      } else {
        meta.textContent = stage.state;
      }
      head.append(dot, label, meta);
      li.append(head);
      if (stage.detail && stage.state !== "active") {
        const detail = document.createElement("p");
        detail.className = "stage-detail";
        detail.textContent = stage.detail;
        li.append(detail);
      }
      stagesEl.append(li);
    }

    errorEl.hidden = true;
    actionsEl.hidden = true;
    diagEl.hidden = !showDiagnostics;

    if (status.state === "ready") {
      showDiagnostics = false;
      diagEl.hidden = true;
      stateEl.textContent = "Opening Clipdesk…";
    } else if (status.state === "already-running") {
      showDiagnostics = false;
      diagEl.hidden = true;
      stateEl.textContent = "Clipdesk is already running — opening it.";
    } else if (status.state === "failed") {
      stateEl.textContent = "Clipdesk could not start.";
      errorEl.hidden = false;
      errorEl.textContent = status.error || "The local engine failed.";
      actionsEl.hidden = false;
      noteEl.textContent = "Your recordings, channels, ideas and exports are untouched.";
    } else {
      const active = (status.stages || []).find((stage) => stage.state === "active");
      stateEl.textContent = active ? `${active.label}…` : "Starting your local engine…";
      if (status.optional && status.optional.length) {
        noteEl.textContent = status.optional[status.optional.length - 1];
      }
    }
  }

  function showFatal(message) {
    stateEl.textContent = "Clipdesk could not start.";
    errorEl.hidden = false;
    errorEl.textContent = message;
    actionsEl.hidden = false;
    noteEl.textContent = "Your recordings, channels, ideas and exports are untouched.";
  }

  async function poll() {
    if (!invoke) {
      showFatal("This window is not running inside Clipdesk, so it cannot start the local engine.");
      return;
    }
    try {
      const status = await invoke("startup_status");
      render(status);
      if (status.state === "ready" || status.state === "already-running") {
        // Rust navigates the window; this is a safety net if that was missed.
        if (status.url && location.protocol.indexOf("http") !== 0) {
          setTimeout(() => {
            location.href = status.url;
          }, 250);
        }
        return;
      }
    } catch (error) {
      showFatal(`The local engine stopped answering: ${error && error.message ? error.message : String(error)}`);
      return;
    }
    setTimeout(poll, 300);
  }

  async function run(command) {
    try {
      await invoke(command);
    } catch (error) {
      showFatal(error && error.message ? error.message : String(error));
    }
    setTimeout(poll, 200);
  }

  document.getElementById("retry").addEventListener("click", () => {
    showDiagnostics = false;
    run("retry_startup");
  });
  document.getElementById("restart").addEventListener("click", () => {
    showDiagnostics = false;
    run("restart_stack");
  });
  document.getElementById("diagnostics").addEventListener("click", async () => {
    try {
      diagnostics = await invoke("startup_report");
    } catch (error) {
      diagnostics = error && error.message ? error.message : String(error);
    }
    showDiagnostics = true;
    diagEl.hidden = false;
    diagEl.textContent = diagnostics;
  });
  document.getElementById("copy").addEventListener("click", async () => {
    const button = document.getElementById("copy");
    try {
      diagnostics = diagnostics || (await invoke("startup_report"));
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(diagnostics);
      } else {
        const area = document.createElement("textarea");
        area.value = diagnostics;
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        area.remove();
      }
      button.textContent = "Copied";
      setTimeout(() => {
        button.textContent = "Copy error report";
      }, 1600);
    } catch (error) {
      diagEl.hidden = false;
      diagEl.textContent = diagnostics || String(error);
    }
  });

  poll();
})();
