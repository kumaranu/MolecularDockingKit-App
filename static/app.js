"use strict";

const byId = (id) => document.getElementById(id);
let exampleCompounds = [];
let lastResult = null;

function resetExample() {
  byId("compounds").value = exampleCompounds.map((c) => `${c.name}\t${c.smiles}`).join("\n");
  byId("similarity").checked = true;
  byId("results-section").hidden = true;
  byId("run-status").textContent = "Ready to analyze the example set.";
  lastResult = null;
}

function readCompounds() {
  const lines = byId("compounds").value.split(/\r?\n/).filter((line) => line.trim());
  if (!lines.length || lines.length > 8) throw new Error("Enter between 1 and 8 compounds.");
  return lines.map((line, index) => {
    let separator = line.indexOf("\t");
    if (separator < 0) separator = line.indexOf(",");
    if (separator < 0) throw new Error(`Line ${index + 1} needs a name and SMILES separated by a tab or comma.`);
    return { name: line.slice(0, separator).trim(), smiles: line.slice(separator + 1).trim() };
  });
}

function cell(row, value, className = "") {
  const td = document.createElement("td");
  td.textContent = value;
  if (className) td.className = className;
  row.appendChild(td);
  return td;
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
  byId("results-section").hidden = false;
}

async function runAnalysis() {
  const button = byId("run");
  try {
    const compounds = readCompounds();
    button.disabled = true;
    byId("results-section").hidden = true;
    lastResult = null;
    byId("run-status").textContent = "Calculating descriptors…";
    const response = await fetch("/api/analysis", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ compounds, similarity: byId("similarity").checked }),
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
  const url = URL.createObjectURL(new Blob([JSON.stringify(lastResult, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "molecular-investigation.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function initViewer() {
  const status = byId("viewer-status");
  try {
    if (!window.$3Dmol) throw new Error("3D viewer library could not be loaded.");
    const response = await fetch("/static/3sxr.pdb");
    if (!response.ok) throw new Error("Reference structure could not be loaded.");
    const pdb = await response.text();
    const viewer = $3Dmol.createViewer(byId("viewer"), { backgroundColor: "#f0f5f6" });
    viewer.addModel(pdb, "pdb");
    viewer.setStyle({}, {});
    viewer.setStyle({ hetflag: false }, { cartoon: { color: "spectrum" } });
    viewer.setStyle({ resn: "1N1" }, { stick: { colorscheme: "orangeCarbon", radius: 0.22 } });
    viewer.zoomTo({ hetflag: false });
    viewer.render();
    status.hidden = true;
  } catch (error) {
    status.textContent = `${error.message} You can still run the compound comparison.`;
  }
}

async function initialize() {
  byId("run").disabled = true;
  try {
    const response = await fetch("/api/example");
    if (!response.ok) throw new Error("Could not load the example.");
    exampleCompounds = (await response.json()).compounds;
    resetExample();
    byId("run").disabled = false;
  } catch (error) {
    byId("run-status").textContent = `${error.message} Reload the page to retry.`;
  }
  initViewer();
}

byId("load-example").addEventListener("click", resetExample);
byId("run").addEventListener("click", runAnalysis);
byId("download").addEventListener("click", downloadResult);
initialize();
