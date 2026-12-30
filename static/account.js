const byId = (id) => document.getElementById(id);
let selectedResult = null;
let selectedFilename = "";
let refreshId = 0;
let dockingEnabled = false;

async function request(url, options = {}) {
  const response = await fetch(url, { ...options, cache: "no-store" });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === "string" ? data.detail : `Request failed (${response.status}).`);
  }
  return response;
}

function cell(row, text) {
  const element = document.createElement("td");
  element.textContent = text;
  row.appendChild(element);
  return element;
}

function button(text, action) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = "text-button";
  element.textContent = text;
  element.addEventListener("click", async () => {
    byId("account-error").textContent = "";
    element.disabled = true;
    try {
      await action();
    } catch (error) {
      byId("account-error").textContent = error.message;
    } finally {
      element.disabled = false;
    }
  });
  return element;
}

function download(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function jsonFile(data, filename) {
  download(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), filename);
}

function fileRow(body, name, type, action, remove) {
  const row = document.createElement("tr");
  cell(row, name);
  cell(row, type);
  const actions = cell(row, "");
  if (action) actions.appendChild(button("Download", action));
  if (remove) actions.appendChild(button(remove.label, remove.action));
  body.appendChild(row);
}

function deleteAction(kind, id, label, message) {
  return {
    label,
    action: async () => {
      if (!confirm(message)) return;
      await request(`/api/account/${kind}/${encodeURIComponent(id)}`, { method: "DELETE" });
      await refreshAccount();
    },
  };
}

function formatMegabytes(bytes) {
  return `${(bytes / 1000000).toFixed(1)} MB`;
}

function showComparison(result, id) {
  selectedResult = result;
  selectedFilename = `comparison-${id}.json`;
  byId("account-result").hidden = false;
  byId("account-result-table").hidden = false;
  byId("account-result-workspace").hidden = true;
  byId("account-result-summary").textContent = `${result.target} · ${result.created_at}`;
  byId("account-result-status").textContent = "Descriptors and similarity are not docking scores or biological activity predictions.";
  showComparisonDetails(byId("account-comparison-details"), result);
  const body = byId("account-result-rows");
  body.replaceChildren();
  for (const compound of result.results) {
    const row = document.createElement("tr");
    cell(row, compound.name);
    cell(row, compound.molecular_weight.toFixed(2));
    cell(row, compound.logp.toFixed(2));
    cell(row, compound.tpsa.toFixed(2));
    cell(row, compound.similarity_to_first === undefined ? "—" : compound.similarity_to_first.toFixed(3));
    body.appendChild(row);
  }
  byId("account-result").scrollIntoView({ behavior: "smooth" });
}

function showDocking(job) {
  selectedResult = job;
  selectedFilename = `docking-${job.id}.json`;
  byId("account-result").hidden = false;
  byId("account-result-table").hidden = true;
  byId("account-comparison-details").replaceChildren();
  const workspaceLink = byId("account-result-workspace");
  workspaceLink.hidden = !dockingEnabled || !/^[0-9a-f]{32}$/.test(job.id) || !job.project_id;
  if (!workspaceLink.hidden) {
    workspaceLink.href = `/#${new URLSearchParams({ project: job.project_id, job: job.id })}`;
  }
  byId("account-result-summary").textContent = `${job.name} · ${job.created_at} UTC`;
  const score = job.result?.score;
  byId("account-result-status").textContent = `${job.status}${score == null ? "" : ` · rDock score ${score.toFixed(3)}`}${job.error ? ` · ${job.error}` : ""}. Export JSON for full results and provenance.`;
  byId("account-result-rows").replaceChildren();
  byId("account-result").scrollIntoView({ behavior: "smooth" });
}

async function refreshAccount() {
  const current = ++refreshId;
  byId("account-error").textContent = "";
  try {
    const data = await (await request("/api/account/dashboard")).json();
    if (current !== refreshId) return;
    dockingEnabled = data.docking_enabled;
    selectedResult = null;
    byId("account-result").hidden = true;
    const overTarget = Math.max(0, data.storage_bytes - data.storage_target_bytes);
    byId("storage-usage").textContent = `${formatMegabytes(data.storage_bytes)} used · ${formatMegabytes(data.storage_target_remaining_bytes)} estimated remaining to the ${formatMegabytes(data.storage_target_bytes)} target${overTarget ? ` · ${formatMegabytes(overTarget)} over target` : ""}`;

    const files = byId("account-files");
    const docking = byId("account-docking");
    const comparisons = byId("account-comparisons");
    files.replaceChildren();
    docking.replaceChildren();
    comparisons.replaceChildren();

    for (const target of data.targets) {
      for (const kind of ["receptor", "ligand"]) {
        const format = target[`${kind}_format`];
        fileRow(files, `${target.name} — ${kind}.${format}`, "Custom target input", async () => {
          const response = await request(`/api/account/targets/${encodeURIComponent(target.id)}/${kind}`);
          download(await response.blob(), `${target.id}-${kind}.${format}`);
        }, deleteAction("targets", target.id, "Delete target", `Delete ${target.name} and both its inputs? This cannot be undone.`));
      }
    }
    for (const project of data.projects) {
      if (project.has_compounds) {
        fileRow(files, project.name, "Saved project compounds (JSON export)", async () => {
          const projectData = await (await request(`/api/account/projects/${encodeURIComponent(project.id)}/compounds`)).json();
          jsonFile(projectData.compounds, `project-${project.id}-compounds.json`);
        }, deleteAction("project-compounds", project.id, "Clear compounds", `Clear the saved compounds in ${project.name}? This cannot be undone.`));
      }
      if (project.id !== "default" && !project.id.startsWith("benchmark-")) {
        fileRow(files, project.name, "Project", null, deleteAction("projects", project.id, "Delete project", `Delete ${project.name} and its saved compounds? This cannot be undone.`));
      }
    }
    for (const task of data.fep_tasks) {
      const removable = ["completed", "failed"].includes(task.status);
      fileRow(
        files, `${task.name} — ${task.created_at} UTC`,
        `FEP ${task.kind} · ${task.status}`, null,
        removable ? deleteAction("fep-tasks", task.id, "Delete", "Delete this FEP task and its files? This cannot be undone.") : null,
      );
    }
    for (const job of data.docking_jobs) {
      const url = `/api/account/docking-jobs/${encodeURIComponent(job.id)}`;
      const row = document.createElement("tr");
      cell(row, job.name);
      cell(row, job.project_name || "Unknown project");
      cell(row, job.status);
      cell(row, job.score == null ? "—" : job.score.toFixed(3));
      cell(row, job.created_at);
      const actions = cell(row, "");
      actions.appendChild(button("View", async () => showDocking(await (await request(url)).json())));
      if (["completed", "failed"].includes(job.status)) {
        const remove = deleteAction("docking-jobs", job.id, "Delete", `Delete the ${job.name} docking job and its files? This cannot be undone.`);
        actions.appendChild(button(remove.label, remove.action));
      }
      docking.appendChild(row);
      if (job.status === "completed") {
        const label = `${job.name} — ${job.project_name || "Unknown project"} — ${job.created_at} UTC`;
        fileRow(files, label, "Docking result (JSON export)", async () => {
          jsonFile(await (await request(url)).json(), `docking-${job.id}.json`);
        });
        if (job.has_pose) {
          fileRow(files, label, "Docked pose (SDF)", async () => {
            const detail = await (await request(url)).json();
            if (!detail.result?.pose_sdf) throw new Error("The docked pose is no longer available.");
            download(new Blob([detail.result.pose_sdf], { type: "chemical/x-mdl-sdfile" }), `pose-${job.id}.sdf`);
          });
        }
      }
    }
    for (const comparison of data.comparisons) {
      const url = `/api/account/comparisons/${encodeURIComponent(comparison.id)}`;
      const row = document.createElement("tr");
      cell(row, comparison.created_at);
      cell(row, comparison.target);
      cell(row, String(comparison.compound_count));
      const actions = cell(row, "");
      actions.appendChild(button("View", async () => showComparison(await (await request(url)).json(), comparison.id)));
      const remove = deleteAction("comparisons", comparison.id, "Delete", "Delete this comparison? This cannot be undone.");
      actions.appendChild(button(remove.label, remove.action));
      comparisons.appendChild(row);
      fileRow(files, `Comparison ${comparison.created_at}`, "Comparison result (JSON export)", async () => {
        jsonFile(await (await request(url)).json(), `comparison-${comparison.id}.json`);
      });
    }
    byId("files-status").textContent = files.childElementCount ? `${files.childElementCount} available item(s).` : "No saved inputs or results yet.";
    byId("docking-history-status").textContent = data.docking_jobs.length ? `${data.docking_jobs.length} docking job(s).` : "No docking jobs yet.";
    byId("comparison-history-status").textContent = data.comparisons.length ? `${data.comparisons.length} saved comparison(s).` : "No saved comparisons yet.";
  } catch (error) {
    if (current === refreshId) {
      byId("account-error").textContent = `Could not load account data: ${error.message}`;
      for (const id of ["storage-usage", "files-status", "docking-history-status", "comparison-history-status"]) {
        byId(id).textContent = "Could not load. Use Refresh to try again.";
      }
    }
  }
}

byId("refresh-account").addEventListener("click", refreshAccount);
byId("account-result-download").addEventListener("click", () => {
  if (selectedResult) jsonFile(selectedResult, selectedFilename);
});
const savedLayout = localStorage.getItem("mdk-layout-prototype") || "tabs";
const savedTheme = localStorage.getItem("mdk-theme") || "scientific";
byId("appearance-layout").value = savedLayout;
byId("appearance-theme").value = savedTheme;
document.body.dataset.theme = savedTheme;
document.body.dataset.layoutPrototype = savedLayout;
byId("save-appearance").addEventListener("click", () => {
  localStorage.setItem("mdk-layout-prototype", byId("appearance-layout").value);
  localStorage.setItem("mdk-theme", byId("appearance-theme").value);
  document.body.dataset.theme = byId("appearance-theme").value;
  document.body.dataset.layoutPrototype = byId("appearance-layout").value;
  byId("appearance-status").textContent = "Saved for this browser. Return to the workspace to apply it.";
});
refreshAccount();
