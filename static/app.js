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
let mepRuns = [];
let selectedMepRunId = null;
let mepFrames = [];
let mepFrameIndex = 0;
let mepPlaying = null;
let mepViewer = null;
let mepFrameRenderToken = 0;
let mepFrameCache = [];
let mepSelectedRunStatus = null;
let mepEnergyCsv = "";
let mepSelectedResult = null;
let calculatorEnabled = false;
let calculatorRuns = [];
let selectedCalculatorRunId = null;
let fepEnabled = false;
let fepTasks = [];
let selectedFepPlanId = null;
let mdViewer = null;
let mdFrames = [];
let mdFrameIndex = 0;
let mdPlaying = null;
let mdRenderMode = "svg";
let mdRenderStyle = "stick";
let mdFrameRenderToken = 0;
let mdFrameSdfs = [];
let mdEnergyRows = [];
let mdTimeUnit = "fs";
let mdEnergyUnit = "eV";
let mdShiftEnergyMin = false;
let mdSelectedAtomIndices = [];
let mdMeasurementType = "distance";
let mdBallScale = 0.25;
let mdStickRadius = 0.12;
let mdEnergyCsv = "";
let mdMeasurementValues = [];
let mdAtomClickFlag = false;
let mdShowAtomLabels = false;
let mdMeasurementSeries = [];
let mdMeasurementSeriesCounter = 0;

const layoutPrototypeNames = {
  tabs: "Workflow tabs",
  "left-tabs": "Tabs on left",
  single: "One page",
};

let prototypeCards = [];
let prototypeOriginalCards = [];
let activePrototypeTab = "overview";

function cardWorkflow(card) {
  const heading = card.querySelector("h2")?.textContent || "";
  if (/Choose a target/i.test(heading)) return "overview";
  if (/Add compounds|Submit docking|Docking jobs/i.test(heading)) return "docking";
  if (/Small-molecule dynamics|Molecular dynamics runs/i.test(heading)) return "md";
  if (/calculator/i.test(heading)) return "calculator";
  if (/free energy|FEP/i.test(heading)) return "fep";
  if (/transition-state|minimum-energy|MEP/i.test(heading)) return "mep";
  return "overview";
}

function setPrototypeUrl(layout) {
  const url = new URL(location.href);
  url.searchParams.set("layout", layout);
  history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
  localStorage.setItem("mdk-layout-prototype", layout);
}

function setPrototypeTheme(theme) {
  const allowed = new Set([
    "scientific", "arctic", "midnight", "graphite", "evergreen", "warm",
    "cobalt", "aurora", "spectral", "terminal", "bauhaus", "ink", "studio",
  ]);
  if (!allowed.has(theme)) theme = "scientific";
  document.body.dataset.theme = theme;
  const select = byId("theme-select");
  if (select) select.value = theme;
  localStorage.setItem("mdk-theme", theme);
  const url = new URL(location.href);
  if (theme === "scientific") url.searchParams.delete("theme");
  else url.searchParams.set("theme", theme);
  history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
}

function clearPrototypeNavigation() {
  document.querySelectorAll(".layout-tabbar").forEach((node) => node.remove());
  const primary = document.querySelector("main .primary");
  if (!primary) return;
  for (const card of prototypeOriginalCards) {
    card.hidden = false;
    primary.appendChild(card);
  }
}

function applyLayoutPrototype(layout) {
  if (layout.startsWith("tabs:")) {
    activePrototypeTab = layout.split(":")[1] || "overview";
    layout = "tabs";
  }
  if (layout.startsWith("left-tabs:")) {
    activePrototypeTab = layout.split(":")[1] || "overview";
    layout = "left-tabs";
  }
  if (!layoutPrototypeNames[layout]) layout = "tabs";
  document.body.dataset.layoutPrototype = layout;
  clearPrototypeNavigation();

  const primary = document.querySelector("main .primary");
  if (!primary) return;
  for (const button of document.querySelectorAll("[data-layout]")) {
    const selected = button.dataset.layout === layout;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-checked", selected ? "true" : "false");
  }

  if (layout === "tabs" || layout === "left-tabs") {
    const tabs = ["overview", "docking", "md", "calculator", "mep", "fep"];
    const labels = {
      overview: "Overview",
      docking: "Docking",
      md: "MD",
      calculator: "Calculator",
      mep: "NEB / MEP",
      fep: "FEP",
    };
    const tabbar = document.createElement("nav");
    tabbar.className = layout === "left-tabs" ? "layout-tabbar layout-tabbar-left" : "layout-tabbar";
    tabbar.setAttribute("aria-label", "Workflow tabs");
    for (const tab of tabs) {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.tab = tab;
      button.textContent = labels[tab];
      button.addEventListener("click", () => {
        activePrototypeTab = tab;
        applyLayoutPrototype(layout);
      });
      tabbar.appendChild(button);
    }
    primary.before(tabbar);
    for (const card of prototypeCards) {
      card.hidden = cardWorkflow(card) !== activePrototypeTab;
    }
    for (const button of tabbar.querySelectorAll("[data-tab]")) {
      button.classList.toggle("active", button.dataset.tab === activePrototypeTab);
    }
  }

  if (layout === "single") {
    const preferredHeading = [
      "Choose a target",
      "Add compounds",
      "Submit docking",
      "Docking jobs",
      "Small-molecule dynamics",
      "Molecular dynamics runs",
      "ASE single-point calculators",
      "Relative binding free energy",
      "ASE transition-state and minimum-energy paths",
    ];
    const findCard = (heading) => prototypeCards.find((card) =>
      card.querySelector("h2")?.textContent === heading
    );
    for (const heading of preferredHeading) {
      const card = findCard(heading);
      if (card) primary.appendChild(card);
    }
  }

  setPrototypeUrl(layout);
}

function setupLayoutPrototypes() {
  prototypeCards = Array.from(document.querySelectorAll("main .primary > article"));
  prototypeOriginalCards = [...prototypeCards];
  const urlLayout = new URL(location.href).searchParams.get("layout");
  const savedLayout = localStorage.getItem("mdk-layout-prototype");
  const initialLayout = layoutPrototypeNames[urlLayout] ? urlLayout : (layoutPrototypeNames[savedLayout] ? savedLayout : "tabs");

  const urlTheme = new URL(location.href).searchParams.get("theme");
  const savedTheme = localStorage.getItem("mdk-theme");
  setPrototypeTheme(urlTheme || savedTheme || "scientific");

  const tabLayout = initialLayout.startsWith("tabs:") ? "tabs" : initialLayout;
  applyLayoutPrototype(tabLayout);

  document.querySelectorAll("[data-layout]").forEach((button) => {
    button.addEventListener("click", () => {
      activePrototypeTab = "overview";
      applyLayoutPrototype(button.dataset.layout);
    });
  });
  byId("theme-select")?.addEventListener("change", (event) => {
    setPrototypeTheme(event.target.value);
  });
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    if (typeof data.detail === "string") throw new Error(data.detail);
    if (Array.isArray(data.detail)) {
      throw new Error(data.detail.map((item) =>
        typeof item.msg === "string" ? item.msg : "Invalid submitted data."
      ).join(" "));
    }
    throw new Error("Check the submitted data.");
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
  for (const id of ["save-compounds", "dock", "run-md", "run-calculator"]) {
    byId(id).disabled = busy || !workspaceEnabled || !currentProjectId;
  }
  byId("fep-plan").disabled = busy || !fepEnabled || !workspaceEnabled || !currentProjectId;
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
    await refreshMepRuns();
    await refreshCalculatorRuns();
    selectedFepPlanId = null;
    byId("fep-reviewed").checked = false;
    await refreshFepTasks();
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

function renderFepPlan() {
  const plan = fepTasks.find((task) => task.id === selectedFepPlanId && task.kind === "plan");
  const details = byId("fep-plan-details");
  details.hidden = !plan || plan.status !== "completed";
  if (details.hidden) return;
  const transformations = plan.result.transformations;
  const select = byId("fep-leg");
  const previous = select.value;
  select.replaceChildren();
  for (const [index, name] of transformations.entries()) {
    const option = document.createElement("option");
    option.value = String(index);
    const leg = fepTasks.find((task) =>
      task.kind === "leg" && task.plan_id === plan.id && task.leg_index === index &&
      task.status !== "failed");
    option.textContent = `${name}${leg ? ` · ${leg.status}` : ""}`;
    select.appendChild(option);
  }
  if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  byId("fep-selected-plan").textContent = `Plan: ${plan.name}`;
  byId("fep-network-download").href = `/api/fep/tasks/${plan.id}/artifact/network`;
  byId("fep-plan-manifest").href = `/api/fep/tasks/${plan.id}/artifact/manifest`;
  const index = Number(select.value);
  byId("fep-transformation-download").href = `/api/fep/plans/${plan.id}/transformations/${index}`;
  const legs = fepTasks.filter((task) => task.kind === "leg" && task.plan_id === plan.id);
  const current = legs.find((task) => task.leg_index === index && task.status !== "failed");
  const completed = new Set(legs.filter((task) => task.status === "completed").map((task) => task.leg_index));
  const reportPending = fepTasks.some((task) =>
    task.kind === "gather" && task.plan_id === plan.id && ["queued", "running"].includes(task.status));
  byId("fep-run-leg").disabled = !fepEnabled || !byId("fep-reviewed").checked || !!current;
  byId("fep-gather").disabled = !fepEnabled || completed.size !== transformations.length || reportPending;
  byId("fep-plan-status").textContent =
    `${completed.size} of ${transformations.length} legs completed. Inspect all diagnostics and convergence; completion is not validation.`;
}

async function refreshFepTasks() {
  if (!currentProjectId) return;
  const projectId = currentProjectId;
  try {
    const tasks = await requestJson(`/api/projects/${projectId}/fep/tasks`);
    if (projectId !== currentProjectId) return;
    fepTasks = tasks;
    const body = byId("fep-history");
    body.replaceChildren();
    for (const task of fepTasks) {
      const row = document.createElement("tr");
      for (const value of [
        task.name,
        task.kind === "leg" ? `Leg ${task.leg_index + 1}` : task.kind,
        task.status,
        task.error || task.result?.transformation || "",
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      }
      const actions = document.createElement("td");
      if (task.kind === "plan" && task.status === "completed") {
        const select = document.createElement("button");
        select.className = "text-button";
        select.type = "button";
        select.textContent = "Select";
        select.addEventListener("click", () => {
          selectedFepPlanId = task.id;
          byId("fep-reviewed").checked = false;
          renderFepPlan();
        });
        actions.appendChild(select);
      }
      if (task.status === "completed" && task.kind !== "plan") {
        const download = document.createElement("a");
        download.href = `/api/fep/tasks/${task.id}/artifact/result`;
        download.textContent = "Download result";
        actions.appendChild(download);
        if (task.kind === "leg") {
          const provenance = document.createElement("a");
          provenance.href = `/api/fep/tasks/${task.id}/artifact/manifest`;
          provenance.textContent = " Provenance";
          actions.appendChild(provenance);
        }
      }
      if (["completed", "failed"].includes(task.status)) {
        const remove = document.createElement("button");
        remove.className = "text-button";
        remove.type = "button";
        remove.textContent = "Delete";
        remove.addEventListener("click", async () => {
          if (!confirm("Permanently delete this FEP task and its files?")) return;
          try {
            const response = await fetch(`/api/fep/tasks/${task.id}`, { method: "DELETE" });
            if (!response.ok) {
              const error = await response.json();
              throw new Error(error.detail || "Could not delete the task.");
            }
            if (selectedFepPlanId === task.id) selectedFepPlanId = null;
            await refreshFepTasks();
          } catch (error) {
            byId("fep-status").textContent = error.message;
          }
        });
        actions.appendChild(remove);
      }
      row.appendChild(actions);
      body.appendChild(row);
    }
    renderFepPlan();
  } catch (error) {
    if (projectId === currentProjectId) byId("fep-status").textContent = `Could not load FEP tasks: ${error.message}`;
  }
}

async function planFep() {
  try {
    if (!currentProjectId) throw new Error("Select a project first.");
    const protein = byId("fep-protein").files[0];
    const ligands = byId("fep-ligands").files[0];
    if (!protein || !ligands) throw new Error("Select both a protein PDB and a ligand SDF.");
    if (protein.size + ligands.size > 5000000) throw new Error("Combined FEP inputs exceed 5 MB.");
    const projectId = currentProjectId;
    byId("fep-plan").disabled = true;
    const result = await requestJson(`/api/projects/${projectId}/fep/plans`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: byId("fep-name").value, protein: await protein.text(), ligands: await ligands.text(),
        repeats: Number(byId("fep-repeats").value),
      }),
    });
    if (projectId === currentProjectId) {
      byId("fep-status").textContent = `Plan ${result.id} queued.`;
      await refreshFepTasks();
    }
    await refreshDailyQuota();
  } catch (error) {
    byId("fep-status").textContent = `Could not queue FEP plan: ${error.message}`;
  } finally {
    byId("fep-plan").disabled = !fepEnabled || !workspaceEnabled || !currentProjectId;
  }
}

async function submitFepStage(stage) {
  if (!selectedFepPlanId) return;
  const planId = selectedFepPlanId;
  try {
    const options = { method: "POST" };
    if (stage === "legs") {
      options.headers = { "Content-Type": "application/json" };
      options.body = JSON.stringify({ index: Number(byId("fep-leg").value), reviewed: byId("fep-reviewed").checked });
    }
    const result = await requestJson(`/api/fep/plans/${planId}/${stage}`, options);
    byId("fep-status").textContent = `FEP task ${result.id} queued.`;
    byId("fep-reviewed").checked = false;
    await refreshFepTasks();
    await refreshDailyQuota();
  } catch (error) {
    byId("fep-status").textContent = `Could not queue FEP task: ${error.message}`;
  }
}

function applyCalculatorSchema(engineId) {
  const engines = [
    ...(window.calculatorAvailability?.engines || []),
    ...(window.calculatorExperimentalEnabled
      ? window.calculatorAvailability?.experimental_engines || []
      : []),
  ];
  const engine = engines.find((item) => item.id === engineId);
  const schema = engine?.schema;
  if (!schema) return;
  const executable = byId("calculator-executable");
  executable.closest("label").hidden = Boolean(window.calculatorAvailability?.hosted_calculators);
  if (window.calculatorAvailability?.hosted_calculators) {
    executable.value = "server-managed";
    byId("calculator-nprocs").max = "1";
    byId("calculator-nprocs").value = "1";
  }
  const method = byId("calculator-method");
  const basis = byId("calculator-basis");
  method.replaceChildren();
  basis.replaceChildren();
  for (const value of schema.methods) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value;
    method.appendChild(option);
  }
  for (const value of schema.bases) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value;
    basis.appendChild(option);
  }
  byId("calculator-charge").closest("label").hidden = schema.show_charge === false;
  byId("calculator-multiplicity").closest("label").hidden = schema.show_multiplicity === false;
  byId("calculator-nprocs").closest("label").hidden = schema.show_nprocs === false;
  const fields = byId("calculator-option-fields");
  fields.replaceChildren();
  for (const field of schema.options || []) {
    const label = document.createElement("label");
    label.textContent = field.label;
    let input;
    if (field.type === "select") {
      input = document.createElement("select");
      for (const choice of field.choices || []) {
        const option = document.createElement("option");
        option.value = choice;
        option.textContent = choice;
        input.appendChild(option);
      }
      if (field.default !== undefined) input.value = String(field.default);
    } else if (field.type === "boolean") {
      input = document.createElement("input");
      input.type = "checkbox";
      input.checked = Boolean(field.default);
    } else {
      input = document.createElement("input");
      input.type = field.type === "number" ? "number" : "text";
      if (field.type === "path") input.placeholder = "/worker-accessible/path";
      if (field.default !== undefined) input.value = String(field.default);
    }
    input.dataset.optionKey = field.key;
    input.dataset.optionType = field.type;
    label.appendChild(input);
    fields.appendChild(label);
  }
  const modelEngines = new Set([
    "mace_off", "mace_mp", "uma", "matgl", "mattersim", "orb", "nequip",
    "deepmd", "aimnet2", "aceff", "mlip", "lightaimd",
  ]);
  byId("calculator-model-label").hidden = !modelEngines.has(engineId);
}

async function refreshCalculatorRuns() {
  if (!currentProjectId) return;
  try {
    calculatorRuns = await requestJson(`/api/projects/${currentProjectId}/calculator/runs`);
    const body = byId("calculator-history");
    body.replaceChildren();
    for (const run of calculatorRuns) {
      const row = document.createElement("tr");
      cell(row, run.name);
      cell(row, run.config?.engine || "—");
      cell(row, run.status);
      cell(row, run.result?.energy_ev ?? "—");
      cell(row, run.created_at);
      const action = document.createElement("button");
      action.className = "text-button";
      action.type = "button";
      action.textContent = "View";
      action.addEventListener("click", () => showCalculatorRun(run.id));
      const actionCell = document.createElement("td");
      actionCell.appendChild(action);
      row.appendChild(actionCell);
      body.appendChild(row);
    }
    byId("calculator-history-status").textContent = calculatorRuns.length
      ? `${calculatorRuns.length} calculator run(s).`
      : "No calculator runs in this project yet.";
  } catch (error) {
    byId("calculator-history-status").textContent = `Could not load calculator runs: ${error.message}`;
  }
}

async function showCalculatorRun(runId) {
  selectedCalculatorRunId = runId;
  try {
    const run = await requestJson(`/api/calculator/runs/${runId}`);
    byId("calculator-result").hidden = run.status !== "completed";
    if (run.status !== "completed") {
      byId("calculator-status").textContent =
        run.status === "failed" ? `Calculator run failed: ${run.error}` : `Calculator status: ${run.status}`;
      return;
    }
    byId("calculator-status").textContent = "Calculator run completed.";
    byId("calculator-summary").textContent =
      `${run.name} · ${run.result.engine} · ${run.result.energy_ev.toFixed(6)} eV`;
    byId("calculator-details").textContent = JSON.stringify(run.result, null, 2);
    byId("download-calculator-result").href = `/api/calculator/runs/${runId}/result`;
    const limitations = byId("calculator-limitations");
    limitations.replaceChildren();
    for (const limitation of run.result.limitations || []) {
      const item = document.createElement("li");
      item.textContent = limitation;
      limitations.appendChild(item);
    }
  } catch (error) {
    byId("calculator-status").textContent = error.message;
  }
}

async function runCalculator() {
  try {
    if (!currentProjectId) throw new Error("Select a project first.");
    const engineId = byId("calculator-engine").value;
    const modelEngines = new Set([
      "mace_off", "mace_mp", "uma", "matgl", "mattersim", "orb", "nequip",
      "deepmd", "aimnet2", "aceff", "mlip", "lightaimd",
    ]);
    if (modelEngines.has(engineId) && !byId("calculator-model").files[0]) {
      throw new Error("Upload a trusted model/checkpoint for this engine.");
    }
    const options = {};
    for (const input of byId("calculator-option-fields").querySelectorAll("[data-option-key]")) {
      const key = input.dataset.optionKey;
      if (input.dataset.optionType === "boolean") options[key] = input.checked;
      else if (input.dataset.optionType === "number") options[key] = input.value === "" ? null : Number(input.value);
      else if (input.value !== "") options[key] = input.value;
    }
    let model_b64 = null;
    let model_filename = null;
    const model = byId("calculator-model").files[0];
    if (model) {
      const bytes = new Uint8Array(await model.arrayBuffer());
      let binary = "";
      for (let index = 0; index < bytes.length; index += 8192) {
        binary += String.fromCharCode(...bytes.subarray(index, index + 8192));
      }
      model_b64 = btoa(binary);
      model_filename = model.name;
    }
    const result = await requestJson(`/api/projects/${currentProjectId}/calculator/runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: byId("calculator-name").value,
        geometry_xyz: byId("calculator-geometry").value,
        engine: engineId,
        executable: byId("calculator-executable").value || "python",
        method: byId("calculator-method").value,
        basis: byId("calculator-basis").value,
        charge: Number(byId("calculator-charge").value),
        multiplicity: Number(byId("calculator-multiplicity").value),
        nprocs: Number(byId("calculator-nprocs").value),
        model_b64,
        model_filename,
        options,
      }),
    });
    byId("calculator-status").textContent = `Queued calculator run ${result.id}.`;
    await refreshCalculatorRuns();
    await refreshDailyQuota();
  } catch (error) {
    byId("calculator-status").textContent = `Calculator unavailable: ${error.message}`;
  }
}

async function refreshMepRuns() {
  if (!currentProjectId) return;
  try {
    mepRuns = await requestJson(`/api/projects/${currentProjectId}/mep/runs`);
    const body = byId("mep-history");
    body.replaceChildren();
    for (const run of mepRuns) {
      const row = document.createElement("tr");
      cell(row, run.name);
      cell(row, run.status);
      cell(row, run.config?.images ?? "—");
      cell(row, run.result?.highest_image ?? "—");
      cell(row, run.created_at);
      const action = document.createElement("button");
      action.className = "text-button";
      action.type = "button";
      action.textContent = "View";
      action.addEventListener("click", () => showMepRun(run.id));
      const actionCell = document.createElement("td");
      actionCell.appendChild(action);
      row.appendChild(actionCell);
      body.appendChild(row);
    }
    byId("mep-history-status").textContent = mepRuns.length
      ? `${mepRuns.length} MEP run(s).`
      : "No MEP runs in this project yet.";
    if (selectedMepRunId) {
      const selected = mepRuns.find((run) => run.id === selectedMepRunId);
      if (selected && selected.status === "completed" && mepSelectedRunStatus !== "completed") {
        mepSelectedRunStatus = "completed";
        showMepRun(selectedMepRunId);
      } else if (selected && selected.status === "failed" && mepSelectedRunStatus !== "failed") {
        mepSelectedRunStatus = "failed";
        showMepRun(selectedMepRunId);
      }
    }
  } catch (error) {
    byId("mep-history-status").textContent = `Could not load MEP runs: ${error.message}`;
  }
}

async function showMepRun(runId) {
  selectedMepRunId = runId;
  byId("mep-result").hidden = true;
  byId("mep-error").hidden = true;
  try {
    const run = await requestJson(`/api/mep/runs/${runId}`);
    if (run.status !== "completed") {
      mepSelectedRunStatus = run.status;
      byId("mep-history-status").textContent =
        run.status === "failed" ? `MEP failed: ${run.error}` : `MEP status: ${run.status}`;
      byId("mep-error").hidden = false;
      byId("mep-error-log").textContent = run.error
        ? `${run.error}\n\nOpen the error log for worker traceback and partial NEB diagnostics.`
        : "Loading error log…";
      byId("mep-error").hidden = false;
      byId("mep-error-log").textContent = "Loading error log…";
      byId("download-mep-error").onclick = () => {
        window.location.href = `/api/mep/runs/${runId}/error-log`;
      };
      try {
        const errorResponse = await fetch(`/api/mep/runs/${runId}/error-log`);
        if (errorResponse.ok) {
          byId("mep-error-log").textContent = await errorResponse.text();
        } else {
          byId("mep-error-log").textContent = run.error || "No error log is available.";
        }
      } catch (error) {
        byId("mep-error-log").textContent = run.error || error.message;
      }
      return;
    }
    mepSelectedRunStatus = "completed";
    byId("mep-error").hidden = true;
    byId("mep-summary").textContent =
      `${run.name} · ${run.result.path_frames} path image(s) · highest image ${run.result.highest_image}`;
    renderMetadata("mep-provenance", [
      ["Run ID", run.id],
      ["Created (UTC)", run.created_at],
      ...Object.entries(run.config).map(([key, value]) => [`Setting: ${key}`, value]),
      ...Object.entries(run.result.output_sha256 || {}).map(([key, value]) => [`SHA-256: ${key}`, value]),
    ]);
    const limitations = byId("mep-limitations");
    limitations.replaceChildren();
    for (const limitation of run.result.limitations || []) {
      const item = document.createElement("li");
      item.textContent = limitation;
      limitations.appendChild(item);
    }
    byId("mep-result").hidden = false;
    mepFrames = [];
    byId("mep-viewer").replaceChildren();
    byId("mep-playback-status").textContent = "MEP path not loaded";
    byId("mep-frame-status").textContent = "Image 0";
    byId("load-mep-path").onclick = () => loadMepPath(runId);
    await loadMepPath(runId);
  } catch (error) {
    byId("mep-history-status").textContent = error.message;
  }
}

function splitXyzFrames(text) {
  const lines = text.trim().split(/\r?\n/);
  const frames = [];
  let index = 0;
  while (index < lines.length) {
    if (!lines[index].trim()) {
      index++;
      continue;
    }
    const atomCount = Number(lines[index].trim());
    if (!Number.isInteger(atomCount)) break;
    const end = index + atomCount + 2;
    frames.push(lines.slice(index, end).join("\n"));
    index = end;
  }
  return frames;
}

async function loadMepPath(runId) {
  try {
    byId("mep-playback-status").textContent = "Loading MEP path…";
    const [pathResponse, energiesResponse, runResponse] = await Promise.all([
      fetch(`/api/mep/runs/${runId}/path`),
      fetch(`/api/mep/runs/${runId}/energies`),
      fetch(`/api/mep/runs/${runId}`),
    ]);
    if (!pathResponse.ok || !energiesResponse.ok || !runResponse.ok) {
      throw new Error("MEP path, energy profile, or metadata could not be loaded.");
    }
    const pathText = await pathResponse.text();
    const energiesText = await energiesResponse.text();
    const run = await runResponse.json();
    mepFrames = splitXyzFrames(pathText);
    if (!mepFrames.length) throw new Error("The MEP path contains no readable frames.");
    mepEnergyCsv = energiesText;
    mepSelectedResult = run.result;
    byId("download-mep-energies").href = `/api/mep/runs/${runId}/energies`;
    byId("download-mep-analysis").href = `/api/mep/runs/${runId}/analysis`;
    renderMepAnalysis(run.result);
    mepFrameCache = [];
    const range = byId("mep-frame");
    range.min = "0";
    range.max = String(mepFrames.length - 1);
    range.value = "0";
    mepFrameIndex = 0;
    byId("mep-frame-status").textContent = `Image 0 of ${mepFrames.length - 1}`;
    mepViewer = null;
    byId("mep-viewer").replaceChildren();
    await showMepFrame(runId, 0);
    drawMepEnergyChart(energiesText, run.result);
    drawMepConvergenceChart(run.result);
    byId("mep-playback-status").textContent =
      `Ready · ${mepFrames.length} path image(s)`;
  } catch (error) {
    byId("mep-playback-status").textContent =
      `MEP path unavailable: ${error.message}`;
  }
}

async function showMepFrame(runId, frameIndex) {
  const renderToken = ++mepFrameRenderToken;
  mepFrameIndex = frameIndex;
  byId("mep-frame").value = String(frameIndex);
  byId("mep-frame-status").textContent =
    `Image ${frameIndex} of ${Math.max(0, mepFrames.length - 1)}`;
  try {
    if (!window.$3Dmol) throw new Error("3D viewer library could not be loaded.");
    let xyz = mepFrameCache[frameIndex];
    if (!xyz) {
      const response = await fetch(`/api/mep/runs/${runId}/frame/${frameIndex}/xyz`);
      if (!response.ok) throw new Error("The MEP frame could not be loaded.");
      xyz = await response.text();
      mepFrameCache[frameIndex] = xyz;
    }
    if (renderToken !== mepFrameRenderToken) return;
    if (!mepViewer) {
      mepViewer = $3Dmol.createViewer(byId("mep-viewer"), {
        backgroundColor: "#f0f5f6",
      });
    }
    mepViewer.removeAllModels();
    mepViewer.addModel(xyz, "xyz");
    mepViewer.setStyle({}, {
      stick: { radius: 0.18, colorscheme: "cyanCarbon" },
      sphere: { scale: 0.42, colorscheme: "cyanCarbon" },
    });
    const model = mepViewer.getModel();
    const atoms = model ? model.selectedAtoms({}) : [];
    for (let first = 0; first < atoms.length; first++) {
      for (let second = first + 1; second < atoms.length; second++) {
        const a = atoms[first];
        const b = atoms[second];
        const distance = Math.sqrt(
          (a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2,
        );
        if (distance <= 1.9) {
          mepViewer.addLine({
            dashed: false,
            color: "#6d7e84",
            start: { x: a.x, y: a.y, z: a.z },
            end: { x: b.x, y: b.y, z: b.z },
          });
        }
      }
    }
    mepViewer.zoomTo();
    mepViewer.zoom(2.5);
    mepViewer.render();
    byId("mep-fallback").style.display = "none";
    byId("mep-viewer").style.display = "block";
  } catch (error) {
    byId("mep-fallback").textContent = error.message;
    byId("mep-fallback").style.display = "grid";
    byId("mep-viewer").style.display = "none";
  }
  if (byId("mep-energy-chart")) drawMepEnergyCursor();
}

function parseCsvRows(csvText) {
  const lines = csvText.trim().split(/\r?\n/);
  if (lines.length < 2) return [];
  const headers = lines.shift().split(",");
  return lines.map((line) => {
    const values = line.split(",");
    return Object.fromEntries(headers.map((header, index) => [header, Number(values[index])]));
  });
}

let mepEnergyRows = [];

const MEV_PER_EV_TO_KCAL = 23.060547;

function mepEnergyValue(ev) {
  return byId("mep-energy-unit").value === "kcal/mol"
    ? ev * MEV_PER_EV_TO_KCAL
    : ev;
}

function mepEnergyUnitLabel() {
  return byId("mep-energy-unit").value;
}

function renderMepAnalysis(result) {
  const analysis = result?.analysis || {};
  const unit = mepEnergyUnitLabel();
  const convert = (ev) => unit === "kcal/mol" ? ev * MEV_PER_EV_TO_KCAL : ev;
  const cards = [
    ["Forward barrier", `${convert(analysis.forward_barrier_ev || 0).toFixed(3)} ${unit}`],
    ["Reverse barrier", `${convert(analysis.reverse_barrier_ev || 0).toFixed(3)} ${unit}`],
    ["Reactant → product", `${convert(analysis.product_relative_ev || 0).toFixed(3)} ${unit}`],
    ["Highest-stage residual", `${(analysis.highest_stage_residual_ev_per_a || 0).toFixed(4)} eV/Å`],
  ];
  const summary = byId("mep-analysis-summary");
  summary.replaceChildren();
  for (const [label, value] of cards) {
    const card = document.createElement("div");
    card.className = "mep-analysis-card";
    const labelNode = document.createElement("span");
    labelNode.textContent = label;
    const valueNode = document.createElement("strong");
    valueNode.textContent = value;
    card.append(labelNode, valueNode);
    summary.appendChild(card);
  }

  const body = byId("mep-image-analysis");
  body.replaceChildren();
  for (const row of mepEnergyRows) {
    const tr = document.createElement("tr");
    const image = document.createElement("td");
    image.textContent = String(row.image);
    const energy = document.createElement("td");
    energy.textContent = `${convert(row.relative_to_reactant_eV).toFixed(3)} ${unit}`;
    const highest = document.createElement("td");
    highest.textContent = row.image === result?.highest_image ? "Yes" : "";
    tr.append(image, energy, highest);
    body.appendChild(tr);
  }
}

function drawMepEnergyChart(csvText, result) {
  mepEnergyRows = parseCsvRows(csvText);
  drawMepEnergyCursor();
  const canvas = byId("mep-energy-chart");
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!mepEnergyRows.length) return;
  const xs = mepEnergyRows.map((row) => row.image);
  const ys = mepEnergyRows.map((row) => mepEnergyValue(row.relative_to_reactant_eV));
  const minX = 0;
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const padding = { left: 72, right: 28, top: 28, bottom: 52 };
  const plotWidth = canvas.width - padding.left - padding.right;
  const plotHeight = canvas.height - padding.top - padding.bottom;
  const xAt = (value) => padding.left + (maxX === minX ? 0 : (value - minX) / (maxX - minX)) * plotWidth;
  const yAt = (value) => padding.top + (1 - (maxY === minY ? 0.5 : (value - minY) / (maxY - minY))) * plotHeight;
  context.fillStyle = "#f9fbfb";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.strokeStyle = "#dce6e7";
  context.fillStyle = "#60777d";
  context.font = "11px DM Sans";
  for (let tick = 0; tick <= 5; tick++) {
    const xValue = minX + (maxX - minX) * tick / 5;
    const x = xAt(xValue);
    context.beginPath(); context.moveTo(x, padding.top); context.lineTo(x, canvas.height - padding.bottom); context.stroke();
    context.textAlign = "center"; context.fillText(String(Math.round(xValue)), x, canvas.height - padding.bottom + 20);
    const yValue = minY + (maxY - minY) * tick / 5;
    const y = yAt(yValue);
    context.beginPath(); context.moveTo(padding.left, y); context.lineTo(canvas.width - padding.right, y); context.stroke();
    context.textAlign = "right"; context.fillText(yValue.toFixed(3), padding.left - 8, y + 4);
  }
  context.strokeStyle = "#3f5e66";
  context.beginPath(); context.moveTo(padding.left, padding.top); context.lineTo(padding.left, canvas.height - padding.bottom); context.lineTo(canvas.width - padding.right, canvas.height - padding.bottom); context.stroke();
  context.strokeStyle = "#258e84";
  context.lineWidth = 2;
  context.beginPath();
  ys.forEach((value, index) => {
    const x = xAt(xs[index]);
    const y = yAt(value);
    if (index === 0) context.moveTo(x, y); else context.lineTo(x, y);
  });
  context.stroke();
  if (result?.highest_image !== undefined) {
    const highest = result.highest_image;
    const x = xAt(highest);
    const y = yAt(ys[highest] ?? maxY);
    context.fillStyle = "#c75b45";
    context.beginPath(); context.arc(x, y, 5, 0, 2 * Math.PI); context.fill();
    context.font = "11px DM Sans"; context.textAlign = "left";
    context.fillText(`Highest image ${highest}`, x + 7, y - 7);
  }
  context.fillStyle = "#536d74"; context.font = "12px DM Sans"; context.textAlign = "center";
  context.fillText(`Relative energy (${mepEnergyUnitLabel()})`, padding.left + plotWidth / 2, 18);
  context.fillText("Path image", padding.left + plotWidth / 2, canvas.height - 12);
}

function drawMepEnergyCursor() {
  const canvas = byId("mep-energy-chart");
  if (!canvas || !mepEnergyRows.length) return;
  drawMepEnergyChartFrame(mepEnergyRows, mepFrameIndex);
}

function drawMepEnergyChartFrame(rows, frameIndex) {
  const canvas = byId("mep-energy-chart");
  const context = canvas.getContext("2d");
  if (!rows.length) return;
  const padding = { left: 72, right: 28, top: 28, bottom: 52 };
  const plotWidth = canvas.width - padding.left - padding.right;
  const plotHeight = canvas.height - padding.top - padding.bottom;
  const xs = rows.map((row) => row.image);
  const ys = rows.map((row) => mepEnergyValue(row.relative_to_reactant_eV));
  const minX = 0;
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const xAt = (value) => padding.left + (maxX === minX ? 0 : (value - minX) / (maxX - minX)) * plotWidth;
  const yAt = (value) => padding.top + (1 - (maxY === minY ? 0.5 : (value - minY) / (maxY - minY))) * plotHeight;
  const index = Math.max(0, Math.min(rows.length - 1, frameIndex));
  const cursorX = xAt(rows[index].image);
  context.save(); context.setLineDash([5, 4]); context.strokeStyle = "#7768ae"; context.beginPath();
  context.moveTo(cursorX, padding.top); context.lineTo(cursorX, canvas.height - padding.bottom); context.stroke(); context.restore();
  context.fillStyle = "#7768ae"; context.beginPath(); context.arc(cursorX, yAt(ys[index]), 4, 0, 2 * Math.PI); context.fill();
}

function drawMepConvergenceChart(result) {
  const canvas = byId("mep-convergence-chart");
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  const stages = result?.stages || [];
  if (!stages.length) return;
  const padding = { left: 72, right: 28, top: 28, bottom: 52 };
  const plotWidth = canvas.width - padding.left - padding.right;
  const plotHeight = canvas.height - padding.top - padding.bottom;
  const values = stages.map((stage) => stage.residual_ev_per_a);
  const maxY = Math.max(...values, 0.001);
  const yAt = (value) => padding.top + (1 - value / maxY) * plotHeight;
  context.fillStyle = "#60777d"; context.font = "11px DM Sans";
  stages.forEach((stage, index) => {
    const width = plotWidth / stages.length;
    const x = padding.left + width * index + width * 0.15;
    const barWidth = width * 0.7;
    const y = yAt(stage.residual_ev_per_a);
    context.fillStyle = stage.converged ? "#258e84" : "#c75b45";
    context.fillRect(x, y, barWidth, canvas.height - padding.bottom - y);
    context.fillStyle = "#60777d"; context.textAlign = "center";
    context.fillText(stage.stage.toUpperCase(), x + barWidth / 2, canvas.height - padding.bottom + 20);
  });
  context.fillStyle = "#536d74"; context.font = "12px DM Sans"; context.textAlign = "center";
  context.fillText("Maximum NEB force residual (eV/Å)", canvas.width / 2, 18);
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
  mdEnergyRows = rows;
  const timeScale = mdTimeUnit === "ps" ? 0.001 : 1;
  const energyScale = mdEnergyUnit === "kcal/mol" ? 23.06035 : mdEnergyUnit === "kJ/mol" ? 96.485 : 1;
  let xs = rows.map((row) => row[xIndex] * timeScale);
  let ys = rows.map((row) => row[yIndex] * energyScale);
  const yOffset = mdShiftEnergyMin ? Math.min(...ys) : 0;
  ys = ys.map((value) => value - yOffset);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const padding = { left: 72, right: 28, top: 28, bottom: 52 };
  const plotWidth = canvas.width - padding.left - padding.right;
  const plotHeight = canvas.height - padding.top - padding.bottom;
  const xAt = (value) => padding.left + (maxX === minX ? 0 : (value - minX) / (maxX - minX)) * plotWidth;
  const yAt = (value) => padding.top + (1 - (maxY === minY ? 0.5 : (value - minY) / (maxY - minY))) * plotHeight;

  context.fillStyle = "#f9fbfb";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.strokeStyle = "#dce6e7";
  context.fillStyle = "#60777d";
  context.lineWidth = 1;
  context.font = "11px DM Sans";
  context.textAlign = "center";
  for (let tick = 0; tick <= 5; tick++) {
    const xValue = minX + (maxX - minX) * tick / 5;
    const x = xAt(xValue);
    context.beginPath();
    context.moveTo(x, padding.top);
    context.lineTo(x, canvas.height - padding.bottom);
    context.stroke();
    context.fillText(xValue.toFixed(mdTimeUnit === "ps" ? 2 : 1), x, canvas.height - padding.bottom + 20);
  }
  context.textAlign = "right";
  for (let tick = 0; tick <= 5; tick++) {
    const yValue = minY + (maxY - minY) * tick / 5;
    const y = yAt(yValue);
    context.beginPath();
    context.moveTo(padding.left, y);
    context.lineTo(canvas.width - padding.right, y);
    context.stroke();
    context.fillText(yValue.toFixed(3), padding.left - 8, y + 4);
  }

  context.strokeStyle = "#3f5e66";
  context.lineWidth = 1.2;
  context.beginPath();
  context.moveTo(padding.left, padding.top);
  context.lineTo(padding.left, canvas.height - padding.bottom);
  context.lineTo(canvas.width - padding.right, canvas.height - padding.bottom);
  context.stroke();

  context.strokeStyle = "#258e84";
  context.lineWidth = 2;
  context.beginPath();
  ys.forEach((value, index) => {
    const x = xAt(xs[index]);
    const y = yAt(value);
    if (index === 0) context.moveTo(x, y);
    else context.lineTo(x, y);
  });
  context.stroke();

  const frameCount = Math.max(1, mdFrames.length - 1);
  const rowIndex = mdEnergyRows.length
    ? Math.max(0, Math.min(mdEnergyRows.length - 1, Math.round(mdFrameIndex / frameCount * (mdEnergyRows.length - 1))))
    : 0;
  if (mdEnergyRows[rowIndex]) {
    const cursorX = xAt(xs[rowIndex]);
    const cursorY = yAt(ys[rowIndex]);
    context.save();
    context.setLineDash([5, 4]);
    context.strokeStyle = "#c75b45";
    context.lineWidth = 1.5;
    context.beginPath();
    context.moveTo(cursorX, padding.top);
    context.lineTo(cursorX, canvas.height - padding.bottom);
    context.stroke();
    context.restore();
    context.fillStyle = "#c75b45";
    context.beginPath();
    context.arc(cursorX, cursorY, 4, 0, 2 * Math.PI);
    context.fill();
  }

  context.fillStyle = "#536d74";
  context.font = "12px DM Sans";
  context.textAlign = "center";
  context.fillText(`Potential energy (${mdEnergyUnit}${mdShiftEnergyMin ? ", shifted to 0" : ""})`, padding.left + plotWidth / 2, 18);
  context.save();
  context.translate(16, padding.top + plotHeight / 2);
  context.rotate(-Math.PI / 2);
  context.fillText(`Potential energy (${mdEnergyUnit})`, 0, 0);
  context.restore();
  context.fillText(`Time (${mdTimeUnit})`, padding.left + plotWidth / 2, canvas.height - 12);
}

function drawEnergyCursor() {
  if (mdEnergyCsv) drawEnergyChart(mdEnergyCsv);
  drawMeasurementChart();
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
    mdRenderMode = "3d";
    mdRenderStyle = "ball-stick";
    byId("md-render-mode").value = "3d";
    byId("md-render-style").value = "ball-stick";
    byId("md-viewer").replaceChildren();
    byId("md-playback-status").textContent = "Trajectory not loaded";
    byId("md-frame-status").textContent = "Frame 0";
    await loadMdTrajectory(runId);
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
  drawEnergyCursor();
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
      mdViewer.setStyle({}, { sphere: { scale: mdBallScale, colorscheme: "cyanCarbon" } });
    } else if (mdRenderStyle === "line") {
      mdViewer.setStyle({}, { line: { colorscheme: "cyanCarbon", linewidth: 1 } });
    } else if (mdRenderStyle === "cross") {
      mdViewer.setStyle({}, { cross: { scale: 0.8, linewidth: 1, colorscheme: "cyanCarbon" } });
    } else if (mdRenderStyle === "ball-stick") {
      mdViewer.setStyle({}, {
        stick: { radius: mdStickRadius, colorscheme: "cyanCarbon" },
        sphere: { scale: mdBallScale, colorscheme: "cyanCarbon" },
      });
    } else {
      mdViewer.setStyle({}, { stick: { colorscheme: "cyanCarbon", radius: 0.16 } });
    }
    mdViewer.resize();
    mdViewer.zoomTo();
    mdViewer.zoom(2.5);
    mdViewer.setClickable({}, true, (atom) => {
      if (!atom) return;
      const atomIndex = Number.isInteger(atom.index)
        ? atom.index
        : Number.isInteger(atom.serial)
          ? atom.serial - 1
          : null;
      if (!Number.isInteger(atomIndex)) return;
      mdAtomClickFlag = true;
      const needed = mdMeasurementType === "distance" ? 2 : mdMeasurementType === "angle" ? 3 : 4;
      if (mdSelectedAtomIndices.length >= needed) mdSelectedAtomIndices = [];
      if (!mdSelectedAtomIndices.includes(atomIndex)) mdSelectedAtomIndices.push(atomIndex);
      applyMdMeasurements();
    });
    applyMdMeasurements();
    mdViewer.render();
    byId("md-fallback").style.display = "none";
    byId("md-viewer").style.display = "block";
  } catch (error) {
    await showMdFrameSvg(runId, frameIndex);
  }
}

function mdAtomPosition(model, atomIndex) {
  const atoms = model.selectedAtoms({}) || [];
  const atom = atoms.find((item) =>
    item.index === atomIndex ||
    item.serial === atomIndex ||
    item.serial === atomIndex + 1
  );
  return atom ? { x: atom.x, y: atom.y, z: atom.z } : null;
}

function mdAtomDetails(model, atomIndex) {
  const atoms = model.selectedAtoms({}) || [];
  return atoms.find((item) =>
    item.index === atomIndex ||
    item.serial === atomIndex ||
    item.serial === atomIndex + 1
  ) || null;
}

function mdDistance(a, b) {
  return Math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2);
}

function mdAngle(a, b, c) {
  const ba = { x: a.x - b.x, y: a.y - b.y, z: a.z - b.z };
  const bc = { x: c.x - b.x, y: c.y - b.y, z: c.z - b.z };
  const dot = ba.x * bc.x + ba.y * bc.y + ba.z * bc.z;
  const norm = Math.sqrt(ba.x ** 2 + ba.y ** 2 + ba.z ** 2) * Math.sqrt(bc.x ** 2 + bc.y ** 2 + bc.z ** 2);
  return Math.acos(Math.max(-1, Math.min(1, dot / norm))) * 180 / Math.PI;
}

function mdDihedral(a, b, c, d) {
  const ab = { x: b.x - a.x, y: b.y - a.y, z: b.z - a.z };
  const bc = { x: c.x - b.x, y: c.y - b.y, z: c.z - b.z };
  const cd = { x: d.x - c.x, y: d.y - c.y, z: d.z - c.z };
  const cross = (u, v) => ({
    x: u.y * v.z - u.z * v.y,
    y: u.z * v.x - u.x * v.z,
    z: u.x * v.y - u.y * v.x,
  });
  const dot = (u, v) => u.x * v.x + u.y * v.y + u.z * v.z;
  const norm = (u) => Math.sqrt(u.x ** 2 + u.y ** 2 + u.z ** 2);
  const n1 = cross(ab, bc);
  const n2 = cross(bc, cd);
  const normalBc = {
    x: bc.x / norm(bc),
    y: bc.y / norm(bc),
    z: bc.z / norm(bc),
  };
  const m1 = cross(n1, normalBc);
  const x = dot(n1, n2);
  const y = dot(m1, n2);
  return Math.atan2(y, x) * 180 / Math.PI;
}

function mdParseSdfPositions(sdf) {
  const lines = sdf.trim().split(/\r?\n/);
  const countsLine = lines.find((line, index) => index >= 3 && /\b(V2000|V3000)\b/.test(line));
  if (!countsLine) return [];
  if (countsLine.includes("V2000")) {
    const countsIndex = lines.indexOf(countsLine);
    const atomCount = Number(lines[countsIndex].slice(0, 3).trim());
    const positions = [];
    for (let index = 0; index < atomCount; index++) {
      const fields = lines[countsIndex + 1 + index].trim().split(/\s+/);
      if (fields.length >= 3) {
        positions.push({
          x: Number(fields[0]),
          y: Number(fields[1]),
          z: Number(fields[2]),
        });
      }
    }
    return positions;
  }
  return [];
}

function mdMeasurementLabel(type, indices) {
  const atomNames = indices.map((index) => {
    const model = mdViewer?.getModel();
    const atom = model ? mdAtomDetails(model, index) : null;
    const element = atom?.elem || "Atom";
    return `${element}${index + 1}`;
  });
  if (type === "distance") return `${atomNames[0]}–${atomNames[1]} distance`;
  if (type === "angle") return `${atomNames.join("–")} angle`;
  return `${atomNames.join("–")} dihedral`;
}

function mdMeasurementUnit(type) {
  return type === "distance" ? "Å" : "deg";
}

function mdSeriesValues(series) {
  return mdFrames.map((frame) => {
    const positions = mdParseSdfPositions(frame);
    return mdMeasurementValueForPositions(positions, series.type, series.indices);
  }).filter((value) => value !== null);
}

function addMdMeasurementSeries(announce = true) {
  const needed = mdMeasurementType === "distance" ? 2 : mdMeasurementType === "angle" ? 3 : 4;
  if (mdSelectedAtomIndices.length !== needed) {
    byId("md-measurement-status").textContent =
      `Complete the ${mdMeasurementType} selection before adding it`;
    return;
  }
  const indices = [...mdSelectedAtomIndices];
  const key = `${mdMeasurementType}:${indices.join("-")}`;
  if (mdMeasurementSeries.some((series) => series.key === key)) {
    drawMeasurementChart();
    return;
  }
  const palette = ["#c75b45", "#258e84", "#7768ae", "#cf8c30", "#4f7cac", "#aa5574"];
  const series = {
    key,
    type: mdMeasurementType,
    indices,
    label: mdMeasurementLabel(mdMeasurementType, indices),
    unit: mdMeasurementUnit(mdMeasurementType),
    color: palette[mdMeasurementSeriesCounter % palette.length],
  };
  mdMeasurementSeriesCounter++;
  mdMeasurementSeries.push(series);
  drawMeasurementChart();
  if (announce) {
    byId("md-measurement-status").textContent =
      `${series.label} added to plot`;
  }
}

function mdMeasurementValueForPositions(positions, type = mdMeasurementType, indices = mdSelectedAtomIndices) {
  const needed = type === "distance" ? 2 : type === "angle" ? 3 : 4;
  if (positions.length < needed) return null;
  const selected = indices.map((index) => positions[index]).filter(Boolean);
  if (selected.length !== needed) return null;
  if (needed === 2) return mdDistance(selected[0], selected[1]);
  if (needed === 3) return mdAngle(selected[0], selected[1], selected[2]);
  return mdDihedral(selected[0], selected[1], selected[2], selected[3]);
}

function drawMeasurementChart() {
  const canvas = byId("md-measurement-chart");
  if (!canvas) return;
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!mdMeasurementSeries.length) {
    context.fillStyle = "#60777d";
    context.font = "12px DM Sans";
    context.textAlign = "center";
    context.fillText("Select atoms to plot a trajectory measurement", canvas.width / 2, canvas.height / 2);
    mdMeasurementValues = [];
    return;
  }

  const prepared = mdMeasurementSeries.map((series) => ({
    ...series,
    values: mdSeriesValues(series),
  })).filter((series) => series.values.length);
  if (!prepared.length) return;
  const timeScale = mdTimeUnit === "ps" ? 0.001 : 1;
  const xs = prepared[0].values.map((_, index) => {
    const energyRow = mdEnergyRows[index];
    return energyRow ? energyRow[0] * timeScale : index * timeScale;
  });
  const minX = 0;
  const maxX = Math.max(...xs);
  const allValues = prepared.flatMap((series) => series.values);
  const minY = Math.min(...allValues);
  const maxY = Math.max(...allValues);
  const padding = { left: 72, right: 28, top: 28, bottom: 52 };
  const plotWidth = canvas.width - padding.left - padding.right;
  const plotHeight = canvas.height - padding.top - padding.bottom;
  const xAt = (value) => padding.left + (maxX === minX ? 0 : (value - minX) / (maxX - minX)) * plotWidth;
  const yAt = (value) => padding.top + (1 - (maxY === minY ? 0.5 : (value - minY) / (maxY - minY))) * plotHeight;

  context.fillStyle = "#f9fbfb";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.strokeStyle = "#dce6e7";
  context.fillStyle = "#60777d";
  context.lineWidth = 1;
  context.font = "11px DM Sans";
  context.textAlign = "center";
  for (let tick = 0; tick <= 5; tick++) {
    const xValue = minX + (maxX - minX) * tick / 5;
    const x = xAt(xValue);
    context.beginPath();
    context.moveTo(x, padding.top);
    context.lineTo(x, canvas.height - padding.bottom);
    context.stroke();
    context.fillText(xValue.toFixed(mdTimeUnit === "ps" ? 2 : 1), x, canvas.height - padding.bottom + 20);
  }
  context.textAlign = "right";
  for (let tick = 0; tick <= 5; tick++) {
    const yValue = minY + (maxY - minY) * tick / 5;
    const y = yAt(yValue);
    context.beginPath();
    context.moveTo(padding.left, y);
    context.lineTo(canvas.width - padding.right, y);
    context.stroke();
    context.fillText(yValue.toFixed(2), padding.left - 8, y + 4);
  }

  context.strokeStyle = "#3f5e66";
  context.lineWidth = 1.2;
  context.beginPath();
  context.moveTo(padding.left, padding.top);
  context.lineTo(padding.left, canvas.height - padding.bottom);
  context.lineTo(canvas.width - padding.right, canvas.height - padding.bottom);
  context.stroke();

  prepared.forEach((series) => {
    context.strokeStyle = series.color;
    context.lineWidth = 2;
    context.beginPath();
    series.values.forEach((value, index) => {
      const x = xAt(xs[index]);
      const y = yAt(value);
      if (index === 0) context.moveTo(x, y);
      else context.lineTo(x, y);
    });
    context.stroke();
  });

  const cursorIndex = Math.max(0, Math.min(mdFrameIndex, xs.length - 1));
  const cursorX = xAt(xs[cursorIndex]);
  context.save();
  context.setLineDash([5, 4]);
  context.strokeStyle = "#258e84";
  context.beginPath();
  context.moveTo(cursorX, padding.top);
  context.lineTo(cursorX, canvas.height - padding.bottom);
  context.stroke();
  context.restore();
  prepared.forEach((series) => {
    if (!series.values[cursorIndex]) return;
    context.fillStyle = series.color;
    context.beginPath();
    context.arc(cursorX, yAt(series.values[cursorIndex]), 3.5, 0, 2 * Math.PI);
    context.fill();
  });

  const legendX = canvas.width - padding.right - 240;
  prepared.forEach((series, index) => {
    const y = padding.top + 16 + index * 18;
    context.strokeStyle = series.color;
    context.lineWidth = 3;
    context.beginPath();
    context.moveTo(legendX, y);
    context.lineTo(legendX + 18, y);
    context.stroke();
    context.fillStyle = "#536d74";
    context.font = "11px DM Sans";
    context.textAlign = "left";
    context.fillText(`${series.label} (${series.unit})`, legendX + 24, y + 4);
  });

  context.fillStyle = "#536d74";
  context.font = "12px DM Sans";
  context.textAlign = "center";
  context.fillText("Measurement values (mixed units)", padding.left + plotWidth / 2, 18);
  context.fillText(`Time (${mdTimeUnit})`, padding.left + plotWidth / 2, canvas.height - 12);
}

function applyMdMeasurements() {
  if (!mdViewer) return;
  if (typeof mdViewer.removeAllShapes === "function") mdViewer.removeAllShapes();
  if (typeof mdViewer.removeAllLabels === "function") mdViewer.removeAllLabels();
  const model = mdViewer.getModel();
  if (!model) {
    byId("md-measurement-status").textContent =
      mdMeasurementType === "distance" ? "Select 2 atoms" : mdMeasurementType === "angle" ? "Select 3 atoms" : "Select 4 atoms";
    return;
  }
  const positions = mdSelectedAtomIndices.map((index) => mdAtomPosition(model, index)).filter(Boolean);
  for (const position of positions) {
    mdViewer.addSphere({
      center: position,
      radius: Math.max(mdBallScale * 1.25, 0.28),
      color: "#ffb000",
      alpha: 0.95,
    });
  }
  if (mdShowAtomLabels) {
    model.selectedAtoms({}).forEach((atom) => {
      const atomIndex = Number.isInteger(atom.index)
        ? atom.index
        : Number.isInteger(atom.serial)
          ? atom.serial - 1
          : null;
      if (atomIndex === null) return;
      const position = { x: atom.x, y: atom.y, z: atom.z };
      const element = atom.elem || "X";
      mdViewer.addLabel(`${element}${atomIndex + 1}`, {
        position,
        fontColor: "#172a30",
        backgroundColor: "#ffffff",
        fontSize: 11,
        borderThickness: 0,
        inFront: true,
      });
    });
  }
  for (let index = 0; index < positions.length - 1; index++) {
    mdViewer.addLine({
      dashed: true,
      color: "#c75b45",
      start: positions[index],
      end: positions[index + 1],
    });
  }
  const needed = mdMeasurementType === "distance" ? 2 : mdMeasurementType === "angle" ? 3 : 4;
  if (positions.length === needed) {
    let value;
    let label;
    if (needed === 2) {
      value = mdDistance(positions[0], positions[1]);
      label = `${value.toFixed(3)} Å`;
    } else if (needed === 3) {
      value = mdAngle(positions[0], positions[1], positions[2]);
      label = `${value.toFixed(2)}°`;
    } else {
      value = mdDihedral(positions[0], positions[1], positions[2], positions[3]);
      label = `${value.toFixed(2)}°`;
    }
    const center = positions[Math.floor(positions.length / 2)];
    mdViewer.addLabel(label, {
      position: center,
      fontColor: "#7b2f24",
      backgroundColor: "#fff4ef",
      fontSize: 12,
      borderThickness: 1,
      borderColor: "#c75b45",
    });
    byId("md-measurement-status").textContent =
      `${mdMeasurementType[0].toUpperCase() + mdMeasurementType.slice(1)}: ${label}`;
    addMdMeasurementSeries(false);
  } else {
    byId("md-measurement-status").textContent =
      `${positions.length}/${needed} atoms selected`;
  }
  mdViewer.render();
  drawMeasurementChart();
}

async function clearMdMeasurements() {
  if (!mdSelectedAtomIndices.length) {
    mdMeasurementValues = [];
    drawMeasurementChart();
    return;
  }
  mdSelectedAtomIndices = [];
  mdMeasurementValues = [];
  if (typeof mdViewer?.removeAllShapes === "function") mdViewer.removeAllShapes();
  if (typeof mdViewer?.removeAllLabels === "function") mdViewer.removeAllLabels();
  byId("md-measurement-status").textContent =
    mdMeasurementType === "distance" ? "Select 2 atoms" : mdMeasurementType === "angle" ? "Select 3 atoms" : "Select 4 atoms";
  drawMeasurementChart();
  if (selectedMdRunId && mdRenderMode === "3d") {
    await showMdFrame(selectedMdRunId, mdFrameIndex);
  } else if (mdViewer) {
    mdViewer.render();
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
    mdEnergyCsv = energies;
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
    drawMeasurementChart();
  } catch (error) {
    byId("md-playback-status").textContent =
      `Trajectory viewer unavailable: ${error.message}`;
  }
}

async function runMEP() {
  try {
    byId("mep-status").textContent = "Validating NEB / CI-NEB inputs…";
    if (!currentProjectId) throw new Error("Select a project first.");
    const reactant = byId("mep-reactant").value;
    const product = byId("mep-product").value;
    if (!reactant.trim() || !product.trim()) throw new Error("Both reactant and product XYZ are required.");
    const fmaxInput = byId("mep-fmax");
    const fmax = Number(fmaxInput.value);
    if (!Number.isFinite(fmax) || fmax <= 0) {
      fmaxInput.value = "0.05";
      throw new Error("Fmax must be greater than zero. It was reset to 0.05 eV/Angstrom.");
    }
    const calculator = byId("mep-calculator").value;
    let model_b64 = null;
    if (calculator === "mace") {
      const file = byId("mep-model").files[0];
      if (file) {
        const bytes = await file.arrayBuffer();
        model_b64 = btoa(String.fromCharCode(...new Uint8Array(bytes)));
      }
    }
    let numericalModelB64 = null;
    let numericalModelFilename = null;
    if (!["emt", "mace", "xtb"].includes(calculator)) {
      const model = byId("mep-numerical-model").files[0];
      if (model) {
        const bytes = new Uint8Array(await model.arrayBuffer());
        let binary = "";
        for (let index = 0; index < bytes.length; index += 8192) {
          binary += String.fromCharCode(...bytes.subarray(index, index + 8192));
        }
        numericalModelB64 = btoa(binary);
        numericalModelFilename = model.name;
      }
    }
    let calculatorOptions = {};
    if (!["emt", "mace", "xtb"].includes(calculator)) {
      try {
        calculatorOptions = JSON.parse(byId("mep-calculator-options").value || "{}");
        if (Array.isArray(calculatorOptions) || typeof calculatorOptions !== "object") {
          throw new Error("Options must be a JSON object.");
        }
      } catch (error) {
        throw new Error(`NEB calculator options JSON is invalid: ${error.message}`);
      }
    }
    setProjectBusy(true);
    byId("mep-status").textContent = "Submitting NEB / CI-NEB run…";
    const run = await requestJson(`/api/projects/${currentProjectId}/mep/runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: byId("mep-name").value,
        reactant_xyz: reactant,
        product_xyz: product,
        images: Number(byId("mep-images").value),
        fmax,
        steps: Number(byId("mep-steps").value),
        spring: Number(byId("mep-spring").value),
        interpolation: byId("mep-interpolation").value,
        climb: byId("mep-climb").checked,
        calculator,
        xtb_method: byId("mep-xtb-method").value,
        model_b64: calculator === "mace" ? model_b64 : numericalModelB64,
        model_filename: numericalModelFilename,
        model_filename: numericalModelFilename,
        calculator_executable: byId("mep-calculator-executable").value,
        calculator_method: byId("mep-calculator-method").value,
        calculator_basis: byId("mep-calculator-basis").value,
        calculator_charge: 0,
        calculator_multiplicity: 1,
        calculator_nprocs: 1,
        calculator_options: calculatorOptions,
      }),
    });
    byId("mep-status").textContent = `Queued MEP run ${run.id}.`;
    await refreshMepRuns();
  } catch (error) {
    byId("mep-status").textContent = `MEP unavailable: ${error.message}`;
  } finally {
    setProjectBusy(false);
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
          refreshMepRuns();
          refreshCalculatorRuns();
          refreshFepTasks();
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
  try {
    const mepResponse = await fetch("/api/mep");
    if (!mepResponse.ok) throw new Error("Could not check TS/MEP availability.");
    const mepAvailability = await mepResponse.json();
    if (mepAvailability.hosted_calculators) {
      const select = byId("mep-calculator");
      for (const option of [...select.options]) {
        if (option.value !== "emt" && !(option.value === "xtb" && mepAvailability.xtb_available)) {
          option.remove();
        }
      }
    }
    byId("mep-availability").textContent = mepAvailability.enabled
      ? mepAvailability.hosted_calculators
        ? `ASE NEB/CI-NEB enabled · EMT · xTB ${mepAvailability.xtb_available ? "available" : "not installed"}`
        : `ASE NEB/CI-NEB enabled · MACE ${mepAvailability.default_mace_model_available ? "default model available" : mepAvailability.mace_available ? "available; no default model" : "not installed"} · xTB ${mepAvailability.xtb_available ? "available" : "not installed"}`
      : mepAvailability.available
        ? "TS/MEP disabled · enable local jobs"
        : "Disabled · install the ase-ts-mep-workflows package";
    byId("run-mep").disabled = !mepAvailability.enabled;
    byId("refresh-mep").disabled = !mepAvailability.enabled;
  } catch (error) {
    byId("mep-availability").textContent = error.message;
  }
  try {
    const calculatorAvailability = await requestJson("/api/calculators");
    window.calculatorAvailability = calculatorAvailability;
    const engineSelect = byId("calculator-engine");
    const renderCalculatorEngines = () => {
      engineSelect.replaceChildren();
      for (const engine of calculatorAvailability.engines) {
        const option = document.createElement("option");
        option.value = engine.id;
        option.textContent = engine.name;
        engineSelect.appendChild(option);
      }
      if (window.calculatorExperimentalEnabled) {
        const separator = document.createElement("option");
        separator.disabled = true;
        separator.textContent = "— Experimental —";
        engineSelect.appendChild(separator);
        for (const engine of calculatorAvailability.experimental_engines || []) {
          const option = document.createElement("option");
          option.value = engine.id;
          option.textContent = `${engine.name} (unverified)`;
          engineSelect.appendChild(option);
        }
      }
      applyCalculatorSchema(engineSelect.value);
    };
    window.calculatorExperimentalEnabled = false;
    renderCalculatorEngines();
    const experimentalArea = byId("calculator-experimental");
    const experimentalCheck = byId("calculator-experimental-enabled");
    if (calculatorAvailability.experimental_enabled) {
      experimentalArea.hidden = false;
      byId("calculator-experimental-status").textContent =
        `${(calculatorAvailability.experimental_engines || []).length} unverified engine(s) available in the experimental area.`;
      experimentalCheck.checked = false;
      experimentalCheck.addEventListener("change", () => {
        window.calculatorExperimentalEnabled = experimentalCheck.checked;
        renderCalculatorEngines();
        byId("calculator-experimental-status").textContent = experimentalCheck.checked
          ? "Experimental engines added. Verify packages, executables, licenses and models before use."
          : "Experimental engines hidden.";
      });
    } else {
      experimentalArea.hidden = true;
    }
    calculatorEnabled = calculatorAvailability.enabled;
    byId("calculator-availability").textContent = calculatorEnabled
      ? "Single-point calculators enabled · external engines remain separate"
      : calculatorAvailability.available
        ? "Calculator disabled · enable local jobs"
        : "Disabled · install the ase-calculator-workflows package";
    byId("run-calculator").disabled = !calculatorEnabled;
    byId("refresh-calculator").disabled = !calculatorEnabled;
  } catch (error) {
    byId("calculator-availability").textContent = error.message;
  }
  try {
    const availability = await requestJson("/api/fep");
    fepEnabled = availability.enabled;
    byId("fep-availability").textContent = fepEnabled
      ? "FEP enabled · separate worker and timeout required"
      : "FEP disabled · configure OpenFE, the FEP package, opt-in and worker timeout";
    byId("fep-plan").disabled = !fepEnabled || !workspaceEnabled || !currentProjectId;
    renderFepPlan();
  } catch (error) {
    byId("fep-availability").textContent = error.message;
  }
  if (!currentProjectId && targetCatalog.length) updateTarget();
  loadBenchmarkCases();
}

byId("load-example").addEventListener("click", loadTargetExamples);
byId("run").addEventListener("click", runAnalysis);
byId("download").addEventListener("click", downloadResult);
byId("dock").addEventListener("click", runDocking);
byId("fep-plan").addEventListener("click", planFep);
byId("fep-refresh").addEventListener("click", refreshFepTasks);
byId("fep-leg").addEventListener("change", () => {
  byId("fep-reviewed").checked = false;
  renderFepPlan();
});
byId("fep-reviewed").addEventListener("change", renderFepPlan);
byId("fep-run-leg").addEventListener("click", () => submitFepStage("legs"));
byId("fep-gather").addEventListener("click", () => submitFepStage("gather"));
byId("run-mep").addEventListener("click", runMEP);
byId("refresh-mep").addEventListener("click", refreshMepRuns);
byId("run-calculator").addEventListener("click", runCalculator);
byId("refresh-calculator").addEventListener("click", refreshCalculatorRuns);
byId("calculator-engine").addEventListener("change", (event) => {
  applyCalculatorSchema(event.target.value);
});
byId("mep-calculator").addEventListener("change", (event) => {
  const value = event.target.value;
  byId("mep-model-label").hidden = value !== "mace";
  byId("mep-xtb-method-label").hidden = value !== "xtb";
  const numerical = !["emt", "mace", "xtb"].includes(value);
  byId("mep-numerical-fields").hidden = !numerical;
  byId("mep-numerical-method").hidden = !numerical;
  byId("mep-numerical-basis").hidden = !numerical;
  byId("mep-numerical-options").hidden = !numerical;
  byId("mep-numerical-model-label").hidden = !numerical;
});
byId("run-md").addEventListener("click", runMD);
byId("refresh-md").addEventListener("click", refreshMdRuns);
byId("mep-play").addEventListener("click", () => {
  if (!mepFrames.length) return;
  if (mepPlaying) clearInterval(mepPlaying);
  byId("mep-playback-status").textContent = `Playing · image ${mepFrameIndex}`;
  mepPlaying = setInterval(() => {
    mepFrameIndex = mepFrameIndex >= mepFrames.length - 1 ? 0 : mepFrameIndex + 1;
    byId("mep-frame").value = String(mepFrameIndex);
    byId("mep-frame-status").textContent =
      `Image ${mepFrameIndex} of ${mepFrames.length - 1}`;
    byId("mep-playback-status").textContent =
      `Playing · image ${mepFrameIndex}`;
    showMepFrame(selectedMepRunId, mepFrameIndex);
  }, 700);
});
byId("mep-pause").addEventListener("click", () => {
  if (mepPlaying) clearInterval(mepPlaying);
  mepPlaying = null;
  byId("mep-playback-status").textContent =
    `Paused · image ${mepFrameIndex}`;
});
byId("mep-frame").addEventListener("input", (event) => {
  if (mepPlaying) {
    clearInterval(mepPlaying);
    mepPlaying = null;
  }
  mepFrameIndex = Number(event.target.value);
  byId("mep-frame-status").textContent =
    `Image ${mepFrameIndex} of ${Math.max(0, mepFrames.length - 1)}`;
  showMepFrame(selectedMepRunId, mepFrameIndex);
});
byId("mep-energy-unit").addEventListener("change", () => {
  if (mepEnergyCsv) drawMepEnergyChart(mepEnergyCsv, mepSelectedResult);
  if (mepSelectedResult) renderMepAnalysis(mepSelectedResult);
});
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
byId("md-ball-scale").addEventListener("input", (event) => {
  mdBallScale = Number(event.target.value);
  if (selectedMdRunId && mdRenderMode === "3d") showMdFrame(selectedMdRunId, mdFrameIndex);
});
byId("md-stick-radius").addEventListener("input", (event) => {
  mdStickRadius = Number(event.target.value);
  if (selectedMdRunId && mdRenderMode === "3d") showMdFrame(selectedMdRunId, mdFrameIndex);
});
byId("md-time-unit").addEventListener("change", (event) => {
  mdTimeUnit = event.target.value;
  drawEnergyCursor();
});
byId("md-energy-unit").addEventListener("change", (event) => {
  mdEnergyUnit = event.target.value;
  drawEnergyCursor();
});
byId("md-shift-energy").addEventListener("change", (event) => {
  mdShiftEnergyMin = event.target.checked;
  drawEnergyCursor();
});
byId("md-measurement-type").addEventListener("change", (event) => {
  mdMeasurementType = event.target.value;
  mdMeasurementValues = [];
  clearMdMeasurements();
  byId("md-measurement-status").textContent =
    mdMeasurementType === "distance" ? "Select 2 atoms" : mdMeasurementType === "angle" ? "Select 3 atoms" : "Select 4 atoms";
  if (mdViewer) mdViewer.render();
});
byId("md-clear-measurement").addEventListener("click", () => {
  clearMdMeasurements();
});
byId("md-show-atom-labels").addEventListener("change", (event) => {
  mdShowAtomLabels = event.target.checked;
  if (selectedMdRunId && mdRenderMode === "3d") showMdFrame(selectedMdRunId, mdFrameIndex);
});
byId("md-add-measurement-series").addEventListener("click", () => {
  addMdMeasurementSeries(true);
});
byId("md-clear-measurement-series").addEventListener("click", () => {
  mdMeasurementSeries = [];
  mdMeasurementSeriesCounter = 0;
  drawMeasurementChart();
});

document.addEventListener("pointerdown", (event) => {
  const viewerElement = byId("md-viewer");
  if (viewerElement && viewerElement.contains(event.target)) return;
  if (event.target.closest(
    ".md-measurement-controls, .md-chart-controls, .md-render-controls, .md-playback"
  )) return;
  if (mdSelectedAtomIndices.length) clearMdMeasurements();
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
setupLayoutPrototypes();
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
