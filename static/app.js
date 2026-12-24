"use strict";

const byId = (id) => document.getElementById(id);
let exampleCompounds = [];
let lastResult = null;
let lastDockingResult = null;
let currentProjectId = null;
let selectedJobId = null;
let selectedJobState = null;
let projectDirty = false;
let historyLoading = null;
let batchHistoryJobs = [];
let workspaceEnabled = false;
let currentTargetId = "3sxr";
let targetCatalog = [];
let accountAuthenticated = false;
let quotaRequestId = 0;
let mdRuns = [];
let selectedMdRunId = null;
let mdViewer = null;
let mdFrames = [];
let mdFrameIndex = 0;
let mdPlaying = null;
let mdRenderMode = "svg";
let mdRenderStyle = "stick";
let mdFrameRenderToken = 0;
let mdFrameSdfs = [];

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Check the submitted data.");
  }
  return data;
}

async function refreshDailyQuota() {
  if (!accountAuthenticated) return;
  const requestId = ++quotaRequestId;
  const status = byId("account-job-quota");
  status.hidden = false;
  try {
    const quota = await requestJson("/api/account/job-quota");
    if (requestId === quotaRequestId) {
      status.textContent = `${quota.used} / ${quota.limit} daily docking jobs used. Resets at midnight UTC.`;
    }
  } catch (error) {
    if (requestId === quotaRequestId) status.textContent = `Could not load daily job quota: ${error.message}`;
  }
}

function markProjectDirty() {
  if (currentProjectId) {
    projectDirty = true;
    byId("project-status").textContent = "Unsaved compound changes.";
  }
}

function resetExample() {
  byId("compounds").value = exampleCompounds.map((c) => `${c.name}\t${c.smiles}`).join("\n");
  byId("similarity").checked = true;
  byId("results-section").hidden = true;
  byId("run-status").textContent = "Ready to analyze the example set.";
  lastResult = null;
  markProjectDirty();
}

async function loadTargetExamples() {
  if (projectDirty && !confirm("Replace unsaved compound changes?")) return;
  if (currentTargetId.startsWith("custom-")) {
    byId("run-status").textContent = "Custom targets have no example compounds. Enter or import your compounds.";
    return;
  }
  if (currentTargetId === "3sxr") {
    resetExample();
    return;
  }
  try {
    setProjectBusy(true);
    const data = await requestJson(`/api/targets/${currentTargetId}/example-compounds`);
    byId("compounds").value = data.compounds.map((c) => `${c.name}\t${c.smiles}`).join("\n");
    markProjectDirty();
    byId("run-status").textContent = `Loaded ${data.compounds.length} compounds from ${data.source}. Save them to the project.`;
  } catch (error) {
    byId("run-status").textContent = `Could not load target examples: ${error.message}`;
  } finally {
    setProjectBusy(false);
  }
}

function readCompounds(allowEmpty = false) {
  const lines = byId("compounds").value.split(/\r?\n/).filter((line) => line.trim());
  if (!allowEmpty && !lines.length) throw new Error("Enter at least one compound.");
  return lines.map((line, index) => {
    let separator = line.indexOf("\t");
    if (separator < 0) separator = line.indexOf(",");
    if (separator < 0) throw new Error(`Line ${index + 1} needs a name and SMILES separated by a tab or comma.`);
    return { name: line.slice(0, separator).trim(), smiles: line.slice(separator + 1).trim() };
  });
}

function parseCsvRow(line) {
  const fields = [];
  let value = "";
  let quoted = false;
  let closed = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') { value += '"'; i++; }
      else if (ch === '"') { quoted = false; closed = true; }
      else value += ch;
    } else if (ch === ",") {
      fields.push(value.trim()); value = ""; closed = false;
    } else if (ch === '"' && !value.trim() && !closed) {
      value = ""; quoted = true;
    } else if (closed && !/\s/.test(ch)) {
      throw new Error("Invalid CSV quoting.");
    } else {
      value += ch;
    }
  }
  if (quoted) throw new Error("Unclosed CSV quote. Multiline fields are not supported.");
  fields.push(value.trim());
  if (fields.length !== 2) throw new Error("Each CSV row must have exactly two columns; quote fields containing commas.");
  return fields;
}

async function importCompounds(event) {
  const file = event.target.files[0];
  if (!file) return;
  try {
    const text = (await file.text()).replace(/^\uFEFF/, "");
    const lines = text.split(/\r?\n/).filter((line) => line.trim());
    const rows = lines.map((line) => line.includes("\t")
      ? line.split("\t").map((part) => part.trim())
      : parseCsvRow(line));
    if (rows[0]?.length === 2 && rows[0][0].toLowerCase() === "name" && rows[0][1].toLowerCase() === "smiles") rows.shift();
    if (!rows.length) throw new Error("Import at least one compound.");
    if (rows.some((row) => row.length !== 2 || !row[0] || !row[1])) throw new Error("Each row needs a name and a SMILES.");
    byId("compounds").value = rows.map(([name, smiles]) => `${name}\t${smiles}`).join("\n");
    markProjectDirty();
    byId("run-status").textContent = `Imported ${rows.length} compounds. Save them to the project.`;
  } catch (error) {
    byId("run-status").textContent = `Import failed: ${error.message}`;
  } finally {
    event.target.value = "";
  }
}

function cell(row, value, className = "") {
  const td = document.createElement("td");
  td.textContent = value;
  if (className) td.className = className;
  row.appendChild(td);
  return td;
}

async function loadBenchmarkCases() {
  try {
    const cases = await requestJson("/api/benchmark-cases");
    const body = byId("benchmark-cases");
    body.replaceChildren();
    for (const item of cases) {
      const row = document.createElement("tr");
      cell(row, item.category);
      cell(row, item.name);
      const structureCell = cell(row, "");
      const structure = document.createElement("a");
      structure.href = item.structure_url;
      structure.target = "_blank";
      structure.rel = "noopener noreferrer";
      structure.textContent = item.pdb;
      structureCell.appendChild(structure);
      const sourceCell = cell(row, "");
      for (const [label, url] of [["Dataset", item.dataset_url], ["Actives", item.active_compounds_url], ["Decoys", item.decoys_url]]) {
        const link = document.createElement("a");
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = label;
        sourceCell.appendChild(link);
      }
      const state = cell(row, "Not validated ");
      const open = document.createElement("button");
      open.type = "button";
      open.className = "text-button";
      open.textContent = "Open project";
      open.disabled = !workspaceEnabled;
      open.addEventListener("click", () => {
        byId("project-select").value = `benchmark-${item.id}`;
        byId("project-select").dispatchEvent(new Event("change"));
      });
      state.appendChild(open);
      body.appendChild(row);
    }
    byId("benchmark-status").textContent = `${cases.length} target projects · no validated benchmark results yet.`;
  } catch (error) {
    byId("benchmark-status").textContent = `Could not load benchmark cases: ${error.message}`;
  }
}

function showResults(data) {
  const body = byId("results");
  body.replaceChildren();
  for (const result of data.results) {
    const row = document.createElement("tr");
    const compound = document.createElement("td");
    const image = document.createElement("img");
    image.src = `data:image/svg+xml;base64,${result.structure_svg_base64}`;
    image.alt = `2D structure of ${result.name}`;
    image.className = "molecule-image";
    const name = document.createElement("strong");
    name.textContent = result.name;
    compound.append(image, name);
    compound.className = "compound-cell";
    row.appendChild(compound);
    cell(row, result.molecular_weight.toFixed(2));
    cell(row, result.logp.toFixed(2));
    cell(row, result.tpsa.toFixed(2));
    cell(row, `${result.hbd} / ${result.hba}`);
    cell(row, `${result.passes_lipinski ? "Pass" : "Flag"} · ${result.lipinski_violations}`, result.passes_lipinski ? "pass" : "flag");
    cell(row, result.similarity_to_first === undefined ? "—" : result.similarity_to_first.toFixed(3));
    body.appendChild(row);
  }
  showComparisonDetails(byId("comparison-details"), data);
  byId("results-section").hidden = false;
}

async function runAnalysis() {
  const button = byId("run");
  try {
    const compounds = readCompounds();
    button.disabled = true;
    byId("results-section").hidden = true;
    lastResult = null;
    byId("run-status").textContent = byId("include-admet").checked ? "Calculating descriptors and ADMET predictions…" : "Calculating descriptors…";
    const response = await fetch("/api/analysis", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ compounds, similarity: byId("similarity").checked, include_admet: byId("include-admet").checked, target_id: currentTargetId }),
    });
    const data = await response.json();
    if (!response.ok) {
      const detail = typeof data.detail === "string" ? data.detail : "Check the input names and SMILES.";
      throw new Error(detail);
    }
    lastResult = data;
    showResults(data);
    byId("run-status").textContent = `Completed · ${data.results.length} compound${data.results.length === 1 ? "" : "s"} analyzed.`;
  } catch (error) {
    byId("run-status").textContent = `Unable to run analysis: ${error.message}`;
  } finally {
    button.disabled = false;
  }
}

function downloadResult() {
  if (!lastResult) return;
  downloadJson(lastResult, "molecular-investigation.json");
}

function downloadJson(data, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function showDockingPose(pose, jobId, projectId, targetId) {
  const status = byId("pose-status");
  status.hidden = false;
  status.textContent = "Loading predicted pose…";
  try {
    if (!window.$3Dmol) throw new Error("3D viewer library could not be loaded.");
    const response = await fetch(`/api/docking/jobs/${jobId}/receptor`);
    if (!response.ok) throw new Error("Reference structure could not be loaded.");
    const receptor = await response.text();
    if (jobId !== selectedJobId || projectId !== currentProjectId) return;
    byId("pose-viewer").replaceChildren();
    const viewer = $3Dmol.createViewer(byId("pose-viewer"), { backgroundColor: "#f0f5f6" });
    const target = targetCatalog.find((item) => item.id === targetId);
    const receptorFormat = target?.receptor_format || "pdb";
    viewer.addModel(receptor, receptorFormat);
    viewer.addModel(pose, "sdf");
    viewer.setStyle({}, {});
    const protein = receptorFormat === "mol2" ? { model: 0 }
      : targetId === "3sxr" ? { model: 0, chain: "A", hetflag: false } : { model: 0, hetflag: false };
    viewer.setStyle(protein, receptorFormat === "mol2" ? { stick: { color: "lightgrey" } } : { cartoon: { color: "spectrum" } });
    viewer.setStyle({ model: 1 }, { stick: { colorscheme: "orangeCarbon", radius: 0.22 } });
    viewer.zoomTo(protein);
    viewer.render();
    status.hidden = true;
  } catch (error) {
    if (jobId === selectedJobId && projectId === currentProjectId) {
      status.textContent = `${error.message} The score and downloadable pose are still available.`;
    }
  }
}

function setProjectBusy(busy) {
  for (const id of ["compounds", "compound-file", "load-example"]) {
    byId(id).disabled = busy;
  }
  for (const id of ["project-select", "new-project", "new-target", "create-project", "custom-name", "custom-preparation", "custom-receptor", "custom-ligand", "create-target"]) {
    byId(id).disabled = busy || !workspaceEnabled;
  }
  byId("custom-chain").disabled = busy || !workspaceEnabled || byId("custom-preparation").value === "prepared";
  for (const id of ["save-compounds", "dock", "run-md"]) {
    byId(id).disabled = busy || !workspaceEnabled || !currentProjectId;
  }
}

function setLocation(jobId = null) {
  const hash = new URLSearchParams({ project: currentProjectId });
  if (jobId) hash.set("job", jobId);
  history.replaceState(null, "", `#${hash}`);
}

async function loadProjects(selectedId) {
  const projects = await requestJson("/api/projects");
  const select = byId("project-select");
  select.replaceChildren();
  for (const project of projects) {
    const option = document.createElement("option");
    option.value = project.id;
    option.textContent = project.name;
    select.appendChild(option);
  }
  select.value = projects.some((project) => project.id === selectedId) ? selectedId : "default";
  return select.value;
}

async function loadProject(projectId, jobId = null) {
  setProjectBusy(true);
  try {
    const project = await requestJson(`/api/projects/${projectId}`);
    currentProjectId = project.id;
    currentTargetId = project.target_id;
    byId("project-select").value = project.id;
    updateTarget();
    const compounds = project.compounds === null ? exampleCompounds : project.compounds;
    byId("compounds").value = compounds.map((c) => `${c.name}\t${c.smiles}`).join("\n");
    projectDirty = false;
    selectedJobId = jobId;
    selectedJobState = null;
    lastDockingResult = null;
    lastResult = null;
    byId("results-section").hidden = true;
    byId("docking-result").hidden = true;
    byId("docking-status").textContent = "";
    byId("submission-status").textContent = "";
    byId("project-status").textContent = `Project "${project.name}" loaded.`;
    setLocation(jobId);
    await refreshHistory();
    await refreshMdRuns();
  } finally {
    setProjectBusy(false);
  }
}

async function createProject() {
  try {
    if (projectDirty && !confirm("Discard unsaved compound changes?")) return;
    const name = byId("new-project").value.trim();
    if (!name) throw new Error("Enter a project name.");
    setProjectBusy(true);
    const project = await requestJson("/api/projects", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, target_id: byId("new-target").value }),
    });
    await loadProjects(project.id);
    await loadProject(project.id);
    byId("new-project").value = "";
  } catch (error) {
    byId("project-status").textContent = `Could not create project: ${error.message}`;
  } finally {
    setProjectBusy(false);
  }
}

async function loadTargets(selectedId = null) {
  targetCatalog = await requestJson("/api/targets");
  const select = byId("new-target");
  const previous = selectedId || select.value;
  select.replaceChildren();
  for (const target of targetCatalog) {
    const option = document.createElement("option");
    option.value = target.id;
    option.textContent = target.kind === "custom" ? `${target.name} (custom)` : `${target.name} (${target.pdb})`;
    select.appendChild(option);
  }
  if (targetCatalog.some((target) => target.id === previous)) select.value = previous;
}

async function createTarget() {
  try {
    const name = byId("custom-name").value.trim();
    const preparation = byId("custom-preparation").value;
    const receptor = byId("custom-receptor").files[0];
    const ligand = byId("custom-ligand").files[0];
    if (!name || !receptor || !ligand) throw new Error("Enter a target name and choose both files.");
    const receptorFormat = receptor.name.split(".").pop().toLowerCase();
    const ligandExtension = ligand.name.split(".").pop().toLowerCase();
    const ligandFormat = ligandExtension === "sd" ? "sdf" : ligandExtension;
    if ((preparation === "automatic" && receptorFormat !== "pdb") || (preparation === "prepared" && receptorFormat !== "mol2")) {
      throw new Error("Use PDB for automatic preparation or MOL2 for a prepared receptor.");
    }
    if (!["sdf", "mol2"].includes(ligandFormat)) throw new Error("The reference ligand must be SDF or MOL2.");
    setProjectBusy(true);
    const target = await requestJson("/api/targets/custom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name, preparation, receptor_format: receptorFormat, ligand_format: ligandFormat,
        receptor: await receptor.text(), ligand: await ligand.text(),
        chain: preparation === "automatic" ? byId("custom-chain").value || null : null,
      }),
    });
    await loadTargets(target.id);
    byId("project-status").textContent = `Target "${target.name}" added. Enter a project name and select Create project.`;
  } catch (error) {
    byId("project-status").textContent = `Could not add target: ${error.message}`;
  } finally {
    setProjectBusy(false);
  }
}

async function saveCompounds() {
  try {
    const compounds = readCompounds(true);
    setProjectBusy(true);
    await requestJson(`/api/projects/${currentProjectId}/compounds`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ compounds }),
    });
    projectDirty = false;
    byId("project-status").textContent = "Compounds saved to this project.";
  } catch (error) {
    byId("project-status").textContent = `Could not save compounds: ${error.message}`;
  } finally {
    setProjectBusy(false);
  }
}

function renderMetadata(id, entries) {
  const container = byId(id);
  container.replaceChildren();
  for (const [label, value] of entries) {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value === undefined || value === null || value === "" ? "Not recorded" : String(value);
    row.append(term, description);
    container.appendChild(row);
  }
}

function renderDockingDetails(job) {
  const result = job.result;
  const settings = result.settings || {};
  const versions = Object.entries(result.versions || {});
  const hashes = Object.entries(result.input_sha256 || {});
  renderMetadata("docking-metadata", [
    ["Target", result.target],
    ["Reference ligand", result.reference_ligand],
    ["Receptor preparation", settings.receptor_preparation],
    ["Protocol", settings.protocol],
    ["Docking runs", settings.docking_runs],
    ["Cavity radius (Å)", settings.cavity_radius_angstrom],
  ]);
  const provenance = [
    ["Job ID", job.id],
    ["Created (UTC)", job.created_at],
    ...Object.entries(settings).map(([key, value]) => [`Setting: ${key.replaceAll("_", " ")}`, value]),
    ...(versions.length ? versions.map(([key, value]) => [`Version: ${key}`, value]) : [["Software versions", null]]),
    ...(hashes.length ? hashes.map(([key, value]) => [`SHA-256: ${key.replaceAll("_", " ")}`, value]) : [["Input hashes", null]]),
  ];
  if (result.redocking) provenance.push(["Redocking method", result.redocking.method], ["Redocking limitation", result.redocking.limitations]);
  renderMetadata("docking-provenance", provenance);
  const limitations = byId("docking-limitations");
  limitations.replaceChildren();
  for (const limitation of result.limitations?.length ? result.limitations : ["Not recorded"]) {
    const item = document.createElement("li");
    item.textContent = limitation;
    limitations.appendChild(item);
  }
  const warnings = result.warnings || [];
  byId("docking-warnings").hidden = warnings.length === 0;
  const warningList = byId("docking-warning-list");
  warningList.replaceChildren();
  for (const warning of warnings) {
    const item = document.createElement("li");
    item.textContent = warning;
    warningList.appendChild(item);
  }
}

async function showJob(jobId) {
  const projectId = currentProjectId;
  selectedJobId = jobId;
  selectedJobState = null;
  setLocation(jobId);
  byId("docking-result").hidden = true;
  lastDockingResult = null;
  try {
    const job = await requestJson(`/api/docking/jobs/${jobId}`);
    if (projectId !== currentProjectId || jobId !== selectedJobId) return;
    if (job.project_id !== projectId) throw new Error("This job belongs to another project.");
    selectedJobState = job.status;
    byId("docking-status").textContent = `Job ${job.id}: ${job.status}${job.status === "queued" ? " · ensure the docking worker is running" : ""}${job.error ? ` · ${job.error}` : ""}`;
    if (job.status === "completed") {
      lastDockingResult = job;
      byId("docking-summary").textContent = `${job.result.name} · rDock score ${job.result.score.toFixed(3)}`;
      if (job.result.redocking) {
        byId("docking-summary").textContent += ` · reference-pose heavy-atom RMSD ${job.result.redocking.heavy_atom_rmsd_angstrom.toFixed(2)} Å (not blind)`;
      }
      renderDockingDetails(job);
      byId("docking-result").hidden = false;
      await showDockingPose(job.result.pose_sdf, jobId, projectId, job.target_id);
    }
  } catch (error) {
    if (projectId === currentProjectId && jobId === selectedJobId) {
      byId("docking-status").textContent = `Could not load job ${jobId}: ${error.message}`;
    }
  }
}

function filteredBatchJobs() {
  const search = byId("job-search").value.trim().toLowerCase();
  const status = byId("job-status-filter").value;
  const sort = byId("job-sort").value;
  let jobs = batchHistoryJobs.filter((job) => {
    const matchesSearch = !search
      || job.name.toLowerCase().includes(search)
      || (job.batch_id || "").toLowerCase().includes(search)
      || (job.smiles || "").toLowerCase().includes(search);
    const matchesStatus = status === "all" || job.status === status;
    return matchesSearch && matchesStatus;
  });
  jobs = [...jobs].sort((left, right) => {
    if (sort === "created-asc") return String(left.created_at).localeCompare(String(right.created_at));
    if (sort === "created-desc") return String(right.created_at).localeCompare(String(left.created_at));
    if (sort === "name-asc") return left.name.localeCompare(right.name);
    if (sort === "score-asc") return (left.score ?? Infinity) - (right.score ?? Infinity);
    if (sort === "score-desc") return (right.score ?? -Infinity) - (left.score ?? -Infinity);
    if (sort === "status") return left.status.localeCompare(right.status);
    return 0;
  });
  return jobs;
}

function renderBatchHistory() {
  const jobs = filteredBatchJobs();
  const body = byId("job-history");
  body.replaceChildren();
  for (const job of jobs) {
    const row = document.createElement("tr");
    cell(row, job.name);
    cell(row, job.status);
    cell(row, job.score === null ? "—" : job.score.toFixed(3));
    cell(row, "Not requested");
    cell(row, job.created_at);
    cell(row, job.has_pose ? "Available" : "—");
    const action = document.createElement("button");
    action.className = "text-button";
    action.type = "button";
    action.textContent = "View";
    action.setAttribute("aria-label", `View job for ${job.name} (${job.status})`);
    action.addEventListener("click", () => showJob(job.id));
    const actionCell = document.createElement("td");
    actionCell.appendChild(action);
    row.appendChild(actionCell);
    body.appendChild(row);
  }
  byId("history-status").textContent = jobs.length
    ? `${jobs.length} of ${batchHistoryJobs.length} job(s) shown.`
    : "No docking jobs match the filters.";
  byId("export-batch-csv").disabled = jobs.length === 0;
  byId("export-batch-json").disabled = jobs.length === 0;
  return jobs;
}

async function refreshMdRuns() {
  if (!currentProjectId) return;
  try {
    mdRuns = await requestJson(`/api/projects/${currentProjectId}/md/runs`);
    const body = byId("md-history");
    body.replaceChildren();
    for (const run of mdRuns) {
      const row = document.createElement("tr");
      cell(row, run.name);
      cell(row, run.status);
      cell(row, run.result?.trajectory_frames ?? "—");
      cell(row, run.config?.steps ?? "—");
      cell(row, run.created_at);
      const action = document.createElement("button");
      action.className = "text-button";
      action.type = "button";
      action.textContent = "View";
      action.addEventListener("click", () => showMdRun(run.id));
      const actionCell = document.createElement("td");
      actionCell.appendChild(action);
      row.appendChild(actionCell);
      body.appendChild(row);
    }
    byId("md-history-status").textContent = mdRuns.length
      ? `${mdRuns.length} MD run(s).`
      : "No MD runs in this project yet.";
  } catch (error) {
    byId("md-history-status").textContent = `Could not load MD runs: ${error.message}`;
  }
}

function drawEnergyChart(csvText) {
  const canvas = byId("md-energy-chart");
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  const lines = csvText.trim().split(/\r?\n/);
  if (lines.length < 2) return;
  const headers = lines.shift().split(",");
  const rows = lines.map((line) => line.split(",").map(Number));
  const xIndex = headers.indexOf("time_fs");
  const yIndex = headers.indexOf("potential_energy_ev");
  if (xIndex < 0 || yIndex < 0) return;
  const xs = rows.map((row) => row[xIndex]);
  const ys = rows.map((row) => row[yIndex]);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const padding = 35;
  context.strokeStyle = "#258e84";
  context.lineWidth = 2;
  context.beginPath();
  rows.forEach((row, index) => {
    const x = padding + (maxX === minX ? 0 : (row[xIndex] - minX) / (maxX - minX)) * (canvas.width - 2 * padding);
    const y = canvas.height - padding - (maxY === minY ? 0.5 : (row[yIndex] - minY) / (maxY - minY)) * (canvas.height - 2 * padding);
    if (index === 0) context.moveTo(x, y);
    else context.lineTo(x, y);
  });
  context.stroke();
  context.fillStyle = "#536d74";
  context.font = "12px DM Sans";
  context.fillText("Potential energy (eV)", padding, 20);
  context.fillText("Time (fs)", canvas.width - 90, canvas.height - 10);
}

async function showMdRun(runId) {
  selectedMdRunId = runId;
  byId("md-result").hidden = true;
  try {
    const run = await requestJson(`/api/md/runs/${runId}`);
    if (run.status !== "completed") {
      byId("md-viewer-status").textContent =
        run.status === "failed" ? `MD failed: ${run.error}` : `MD status: ${run.status}`;
      return;
    }
    byId("md-summary").textContent =
      `${run.name} · ${run.result.trajectory_frames} trajectory frame(s) · ${run.config.steps} steps`;
    renderMetadata("md-provenance", [
      ["Run ID", run.id],
      ["Created (UTC)", run.created_at],
      ...Object.entries(run.config).map(([key, value]) => [`Setting: ${key}`, value]),
      ...Object.entries(run.result.output_sha256 || {}).map(([key, value]) => [`SHA-256: ${key}`, value]),
    ]);
    const limitations = byId("md-limitations");
    limitations.replaceChildren();
    for (const limitation of run.result.limitations || []) {
      const item = document.createElement("li");
      item.textContent = limitation;
      limitations.appendChild(item);
    }
    byId("md-result").hidden = false;
    mdFrames = [];
    byId("md-viewer").replaceChildren();
    byId("md-playback-status").textContent = "Trajectory not loaded";
    byId("md-frame-status").textContent = "Frame 0";
    byId("load-md-trajectory").onclick = () => loadMdTrajectory(runId);
    byId("download-md-trajectory").onclick = () => {
      window.location.href = `/api/md/runs/${runId}/trajectory`;
    };
    byId("download-md-final").onclick = () => {
      window.location.href = `/api/md/runs/${runId}/final`;
    };
    byId("download-md-energies").onclick = () => {
      window.location.href = `/api/md/runs/${runId}/energies`;
    };
    byId("download-md-json").onclick = () => downloadJson(run, `md-${runId}.json`);
  } catch (error) {
    byId("md-viewer-status").textContent = error.message;
  }
}

async function showMdFrame(runId, frameIndex) {
  const renderToken = ++mdFrameRenderToken;
  mdFrameIndex = frameIndex;
  byId("md-frame").value = String(frameIndex);
  byId("md-frame-status").textContent =
    `Frame ${frameIndex} of ${Math.max(0, mdFrames.length - 1)}`;
  if (mdRenderMode === "3d") {
    await showMdFrame3D(runId, frameIndex, renderToken);
  } else {
    await showMdFrameSvg(runId, frameIndex);
  }
}

async function showMdFrame3D(runId, frameIndex, renderToken) {
  try {
    if (!window.$3Dmol) {
      await showMdFrameSvg(runId, frameIndex);
      return;
    }
    let sdf = mdFrameSdfs[frameIndex];
    if (!sdf) {
      const response = await fetch(`/api/md/runs/${runId}/frame/${frameIndex}/sdf`);
      if (!response.ok) throw new Error("The 3D trajectory frame could not be loaded.");
      sdf = await response.text();
      mdFrameSdfs[frameIndex] = sdf;
    }
    if (renderToken !== mdFrameRenderToken) return;
    if (!mdViewer) {
      mdViewer = $3Dmol.createViewer(byId("md-viewer"), {
        backgroundColor: "#f0f5f6",
      });
    }
    mdViewer.removeAllModels();
    mdViewer.addModel(sdf, "sdf");
    if (mdRenderStyle === "sphere") {
      mdViewer.setStyle({}, { sphere: { scale: 0.28, colorscheme: "cyanCarbon" } });
    } else if (mdRenderStyle === "line") {
      mdViewer.setStyle({}, { line: { colorscheme: "cyanCarbon", linewidth: 1 } });
    } else if (mdRenderStyle === "cross") {
      mdViewer.setStyle({}, { cross: { scale: 0.8, linewidth: 1, colorscheme: "cyanCarbon" } });
    } else if (mdRenderStyle === "ball-stick") {
      mdViewer.setStyle({}, {
        stick: { radius: 0.12, colorscheme: "cyanCarbon" },
        sphere: { scale: 0.25, colorscheme: "cyanCarbon" },
      });
    } else {
      mdViewer.setStyle({}, { stick: { colorscheme: "cyanCarbon", radius: 0.16 } });
    }
    mdViewer.zoomTo();
    mdViewer.resize();
    mdViewer.render();
    byId("md-fallback").style.display = "none";
    byId("md-viewer").style.display = "block";
  } catch (error) {
    await showMdFrameSvg(runId, frameIndex);
  }
}

async function showMdFrameSvg(runId, frameIndex) {
  try {
    const response = await fetch(`/api/md/runs/${runId}/frame/${frameIndex}/svg`);
    if (!response.ok) throw new Error("The trajectory frame could not be rendered.");
    byId("md-fallback").innerHTML = await response.text();
    byId("md-fallback").style.display = "grid";
    byId("md-viewer").style.display = "none";
  } catch (error) {
    byId("md-playback-status").textContent =
      `Trajectory frame unavailable: ${error.message}`;
  }
}

async function loadMdTrajectory(runId) {
  try {
    byId("md-playback-status").textContent = "Loading trajectory…";
    const [trajectoryResponse, energiesResponse] = await Promise.all([
      fetch(`/api/md/runs/${runId}/trajectory`),
      fetch(`/api/md/runs/${runId}/energies`),
    ]);
    if (!trajectoryResponse.ok || !energiesResponse.ok) {
      throw new Error("MD trajectory or energy artifacts could not be loaded.");
    }
    mdFrameSdfs = [];
    const trajectory = await trajectoryResponse.text();
    const energies = await energiesResponse.text();
    mdFrames = trajectory.split(/\n\$\$\$\$/).filter((frame) => frame.trim());
    if (!mdFrames.length) throw new Error("The trajectory contains no readable frames.");
    const range = byId("md-frame");
    range.min = "0";
    range.max = String(Math.max(0, mdFrames.length - 1));
    range.value = "0";
    mdFrameIndex = 0;
    byId("md-frame-status").textContent = `Frame 0 of ${mdFrames.length - 1}`;
    byId("md-viewer").replaceChildren();
    if (window.$3Dmol) {
      mdViewer = $3Dmol.createViewer(byId("md-viewer"), { backgroundColor: "#f0f5f6" });
      mdViewer.removeAllModels();
    }
    await showMdFrame(selectedMdRunId, 0);
    byId("md-playback-status").textContent =
      `Ready · ${mdFrames.length} trajectory frame(s)`;
    drawEnergyChart(energies);
  } catch (error) {
    byId("md-playback-status").textContent =
      `Trajectory viewer unavailable: ${error.message}`;
  }
}

async function runMD() {
  try {
    if (!currentProjectId) throw new Error("Select a project first.");
    const compounds = readCompounds();
    const compound = compounds[0];
    setProjectBusy(true);
    byId("md-status").textContent = "Submitting isolated-molecule MD…";
    const run = await requestJson(`/api/projects/${currentProjectId}/md/runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        compound,
        steps: Number(byId("md-steps").value),
        timestep_fs: Number(byId("md-timestep").value),
        temperature_k: Number(byId("md-temperature").value),
        friction_per_fs: Number(byId("md-friction").value),
        sample_interval: Number(byId("md-sample-interval").value),
        seed: Number(byId("md-seed").value),
      }),
    });
    byId("md-status").textContent = `Queued MD run ${run.id}.`;
    await refreshMdRuns();
  } catch (error) {
    byId("md-status").textContent = `MD unavailable: ${error.message}`;
  } finally {
    setProjectBusy(false);
  }
}

function downloadText(text, filename, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function csvValue(value) {
  const text = value === null || value === undefined ? "" : String(value);
  return `"${text.replaceAll('"', '""')}"`;
}

async function refreshHistory() {
  if (!currentProjectId || historyLoading === currentProjectId) return;
  const projectId = currentProjectId;
  historyLoading = projectId;
  try {
    const historyJobs = await requestJson(`/api/projects/${projectId}/jobs`);
    if (projectId !== currentProjectId) return;
    batchHistoryJobs = historyJobs;
    renderBatchHistory();
    const selected = historyJobs.find((job) => job.id === selectedJobId);
    if (selected && selected.status !== selectedJobState) await showJob(selected.id);
    else if (selectedJobId && !selected && selectedJobState === null) await showJob(selectedJobId);
  } catch (error) {
    if (projectId === currentProjectId) byId("history-status").textContent = `Could not load job history: ${error.message}`;
  } finally {
    if (historyLoading === projectId) historyLoading = null;
  }
}

async function runDocking() {
  try {
    const compounds = readCompounds();
    setProjectBusy(true);
    byId("submission-status").textContent = "Submitting docking jobs…";
    const submitted = await requestJson(`/api/projects/${currentProjectId}/docking/jobs`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ compounds }),
    });
    projectDirty = false;
    byId("project-status").textContent = "Compounds saved to this project.";
    byId("submission-status").textContent = `Queued ${submitted.job_ids.length} job(s).`;
    selectedJobId = submitted.job_ids[0];
    selectedJobState = null;
    setLocation(selectedJobId);
    await refreshHistory();
  } catch (error) {
    byId("submission-status").textContent = `Docking unavailable: ${error.message}`;
  } finally {
    setProjectBusy(false);
    refreshDailyQuota();
  }
}

function updateTarget() {
  const target = targetCatalog.find((item) => item.id === currentTargetId);
  if (!target) throw new Error("The project target is unavailable.");
  byId("target-title").textContent = target.kind === "custom" ? target.name : `${target.name} / ${target.pdb}`;
  byId("target-reference").textContent = target.kind === "custom" ? "User-provided structure" : `${currentTargetId === "3sxr" ? "RCSB PDB" : "DUD-E / RCSB PDB"} · ${target.pdb}`;
  byId("target-ligand").textContent = target.kind === "custom" ? "User-provided reference ligand" : currentTargetId === "3sxr" ? "Dasatinib · 1N1" : currentTargetId === "aa2ar" ? "RCSB 3EML · ZMA" : "DUD-E crystal ligand";
  byId("target-source").hidden = target.kind === "custom";
  if (target.structure_url) byId("target-source").href = target.structure_url;
  if (byId("reference-details").open) initViewer(currentTargetId);
}

async function initViewer(targetId) {
  const status = byId("viewer-status");
  status.hidden = false;
  status.textContent = "Loading 3D reference structure…";
  byId("viewer").replaceChildren();
  try {
    if (!window.$3Dmol) throw new Error("3D viewer library could not be loaded.");
    const url = targetId === "3sxr" ? "/static/3sxr.pdb" : `/api/targets/${targetId}/input/receptor`;
    const response = await fetch(url);
    if (!response.ok) throw new Error("Reference structure could not be loaded.");
    const receptor = await response.text();
    const target = targetCatalog.find((item) => item.id === targetId);
    const receptorFormat = target?.receptor_format || "pdb";
    let ligand = null;
    if (targetId !== "3sxr") {
      const reference = await fetch(`/api/targets/${targetId}/input/ligand`);
      if (!reference.ok) throw new Error("Reference ligand could not be loaded.");
      ligand = await reference.text();
    }
    if (targetId !== currentTargetId) return;
    const viewer = $3Dmol.createViewer(byId("viewer"), { backgroundColor: "#f0f5f6" });
    viewer.addModel(receptor, receptorFormat);
    if (ligand) viewer.addModel(ligand, target?.ligand_format || (targetId === "aa2ar" ? "sdf" : "mol2"));
    viewer.setStyle({}, {});
    const protein = receptorFormat === "mol2" ? { model: 0 }
      : target?.chain ? { model: 0, chain: target.chain, hetflag: false } : { model: 0, hetflag: false };
    viewer.setStyle(protein, receptorFormat === "mol2" ? { stick: { color: "lightgrey" } } : { cartoon: { color: "spectrum" } });
    viewer.setStyle(targetId === "3sxr" ? { resn: "1N1" } : { model: 1 }, { stick: { colorscheme: "orangeCarbon", radius: 0.22 } });
    viewer.zoomTo(protein);
    viewer.render();
    status.hidden = true;
  } catch (error) {
    if (targetId === currentTargetId) status.textContent = `${error.message} You can still run the compound comparison.`;
  }
}

async function initialize() {
  byId("run").disabled = true;
  try {
    await loadTargets();
  } catch (error) {
    byId("project-status").textContent = `Could not load targets: ${error.message}`;
  }
  try {
    const response = await fetch("/api/example");
    if (!response.ok) throw new Error("Could not load the example.");
    exampleCompounds = (await response.json()).compounds;
    resetExample();
    byId("run").disabled = false;
  } catch (error) {
    byId("run-status").textContent = `${error.message} Reload the page to retry.`;
  }
  try {
    const response = await fetch("/api/docking");
    if (!response.ok) throw new Error("Could not check docking availability.");
    const availability = await response.json();
    workspaceEnabled = availability.enabled;
    byId("docking-availability").textContent = availability.enabled
      ? "Docking enabled · separate worker required"
      : "Disabled · see README for local setup";
    if (availability.enabled) {
      const hash = new URLSearchParams(location.hash.slice(1));
      const previousJob = hash.get("job");
      let projectId = hash.get("project");
      if (!projectId && previousJob && /^[0-9a-f]{32}$/.test(previousJob)) {
        const job = await requestJson(`/api/docking/jobs/${previousJob}`);
        projectId = job.project_id;
      }
      const selected = await loadProjects(projectId || "default");
      await loadProject(selected, previousJob && /^[0-9a-f]{32}$/.test(previousJob) ? previousJob : null);
      byId("refresh-jobs").disabled = false;
      setInterval(() => {
        if (!document.hidden) {
          refreshHistory();
          refreshMdRuns();
        }
      }, 3000);
    } else {
      byId("project-status").textContent = "Enable local docking to use saved projects and job history.";
    }
  } catch (error) {
    byId("docking-availability").textContent = error.message;
    byId("project-status").textContent = `Could not load workspace: ${error.message}`;
  }
  try {
    const mdResponse = await fetch("/api/md");
    if (!mdResponse.ok) throw new Error("Could not check MD availability.");
    const mdAvailability = await mdResponse.json();
    byId("md-availability").textContent = mdAvailability.enabled
      ? "MD enabled · isolated-molecule vacuum simulation"
      : mdAvailability.available
        ? "MD disabled · enable local jobs"
        : "Disabled · install the ase-md-workflows package";
    byId("run-md").disabled = !mdAvailability.enabled;
    byId("refresh-md").disabled = !mdAvailability.enabled;
  } catch (error) {
    byId("md-availability").textContent = error.message;
  }
  if (!currentProjectId && targetCatalog.length) updateTarget();
  loadBenchmarkCases();
}

byId("load-example").addEventListener("click", loadTargetExamples);
byId("run").addEventListener("click", runAnalysis);
byId("download").addEventListener("click", downloadResult);
byId("dock").addEventListener("click", runDocking);
byId("run-md").addEventListener("click", runMD);
byId("refresh-md").addEventListener("click", refreshMdRuns);
byId("load-md-trajectory").addEventListener("click", () => {
  if (selectedMdRunId) loadMdTrajectory(selectedMdRunId);
});
byId("md-play").addEventListener("click", () => {
  if (!mdFrames.length) return;
  if (mdPlaying) clearInterval(mdPlaying);
  byId("md-playback-status").textContent = `Playing · frame ${mdFrameIndex} of ${mdFrames.length - 1}`;
  const advance = () => {
    mdFrameIndex = mdFrameIndex >= mdFrames.length - 1 ? 0 : mdFrameIndex + 1;
    byId("md-frame").value = String(mdFrameIndex);
    byId("md-frame-status").textContent =
      `Frame ${mdFrameIndex} of ${mdFrames.length - 1}`;
    byId("md-playback-status").textContent = `Playing · frame ${mdFrameIndex} of ${mdFrames.length - 1}`;
    showMdFrame(selectedMdRunId, mdFrameIndex);
  };
  mdPlaying = setInterval(() => {
    advance();
  }, 500);
});
byId("md-pause").addEventListener("click", () => {
  if (mdPlaying) clearInterval(mdPlaying);
  mdPlaying = null;
  byId("md-playback-status").textContent =
    `Paused · frame ${mdFrameIndex} of ${Math.max(0, mdFrames.length - 1)}`;
});
byId("md-frame").addEventListener("input", (event) => {
  if (mdPlaying) {
    clearInterval(mdPlaying);
    mdPlaying = null;
  }
  mdFrameIndex = Number(event.target.value);
  byId("md-frame-status").textContent = `Frame ${mdFrameIndex} of ${Math.max(0, mdFrames.length - 1)}`;
  showMdFrame(selectedMdRunId, mdFrameIndex);
});
byId("md-render-mode").addEventListener("change", (event) => {
  mdRenderMode = event.target.value;
  if (selectedMdRunId) showMdFrame(selectedMdRunId, mdFrameIndex);
});
byId("md-render-style").addEventListener("change", (event) => {
  mdRenderStyle = event.target.value;
  if (selectedMdRunId && mdRenderMode === "3d") showMdFrame(selectedMdRunId, mdFrameIndex);
});
byId("compounds").addEventListener("input", markProjectDirty);
byId("compound-file").addEventListener("change", importCompounds);
byId("save-compounds").addEventListener("click", saveCompounds);
byId("create-project").addEventListener("click", createProject);
byId("create-target").addEventListener("click", createTarget);
byId("custom-preparation").addEventListener("change", () => {
  byId("custom-chain").disabled = byId("custom-preparation").value === "prepared";
});
byId("refresh-jobs").addEventListener("click", () => {
  refreshHistory();
  refreshDailyQuota();
});
byId("reference-details").addEventListener("toggle", () => {
  if (byId("reference-details").open) initViewer(currentTargetId);
});
byId("project-select").addEventListener("change", async (event) => {
  const previous = currentProjectId;
  const next = event.target.value;
  if (projectDirty && !confirm("Discard unsaved compound changes?")) {
    event.target.value = previous;
    return;
  }
  try {
    await loadProject(next);
  } catch (error) {
    event.target.value = previous;
    byId("project-status").textContent = `Could not load project: ${error.message}`;
  }
});
window.addEventListener("beforeunload", (event) => {
  if (projectDirty) {
    event.preventDefault();
    event.returnValue = "";
  }
});
byId("download-docking").addEventListener("click", () => {
  if (lastDockingResult) downloadJson(lastDockingResult, "experimental-docking.json");
});
for (const id of ["job-search", "job-status-filter", "job-sort"]) {
  byId(id).addEventListener(id === "job-search" ? "input" : "change", renderBatchHistory);
}
for (const button of document.querySelectorAll(".table-sort")) {
  button.addEventListener("click", () => {
    const sort = button.dataset.sort;
    const select = byId("job-sort");
    if (sort === "name") select.value = "name-asc";
    if (sort === "score") select.value = "score-asc";
    if (sort === "created") select.value = "created-desc";
    if (sort === "status") select.value = "status";
    renderBatchHistory();
  });
}
byId("export-batch-csv").addEventListener("click", () => {
  const jobs = filteredBatchJobs();
  const headers = ["name", "smiles", "status", "score", "created_at", "batch_id", "target_id", "has_pose", "admet_status"];
  const rows = jobs.map((job) => headers
    .map((header) => csvValue(header === "admet_status" ? "Not requested" : job[header]))
    .join(","));
  const csv = [headers.map(csvValue).join(","), ...rows].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "docking-batch-results.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
byId("export-batch-json").addEventListener("click", () => {
  const jobs = filteredBatchJobs().map((job) => ({
    ...job,
    admet_status: "Not requested",
  }));
  downloadJson({
    research_only: true,
    limitation: "Docking scores and optional ADMET predictions are not measured activity.",
    jobs,
  }, "docking-batch-results.json");
});
initialize();
requestJson("/api/admet").then((status) => {
  byId("include-admet").disabled = !status.enabled;
  byId("admet-availability").textContent = status.enabled
    ? `ADMET-AI is available for up to ${status.max_compounds} compounds. One prediction runs at a time.`
    : status.reason;
}).catch((error) => {
  byId("admet-availability").textContent = `Could not check ADMET availability: ${error.message}`;
});
fetch("/api/auth/session").then((response) => {
  if (response.ok) return response.json();
  if (response.status !== 404) throw new Error("Could not check the account session.");
  return null;
}).then((session) => {
  if (session?.authenticated) {
    accountAuthenticated = true;
    byId("account-name").textContent = session.name;
    byId("account-controls").hidden = false;
    refreshDailyQuota();
    setInterval(() => { if (!document.hidden) refreshDailyQuota(); }, 60000);
  }
}).catch((error) => {
  byId("project-status").textContent = error.message;
});
