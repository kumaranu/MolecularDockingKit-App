"use strict";

function showComparisonDetails(container, result) {
  container.replaceChildren();
  for (const compound of result.results) {
    if (!compound.chemdiscovery_descriptors && !compound.admet_predictions) continue;
    const details = document.createElement("details");
    details.className = "disclosure";
    const summary = document.createElement("summary");
    summary.textContent = `${compound.name}: additional properties`;
    details.appendChild(summary);
    if (compound.chemdiscovery_descriptors) {
      const descriptors = compound.chemdiscovery_descriptors;
      const text = document.createElement("p");
      text.className = "target-intro";
      text.textContent = `ChemDiscoveryML / RDKit: formula ${descriptors.molecular_formula}; heavy atoms ${descriptors.heavy_atoms}; rings ${descriptors.ring_count} (${descriptors.aromatic_rings} aromatic, ${descriptors.saturated_rings} saturated); fraction Csp3 ${descriptors.fraction_csp3.toFixed(3)}; Bertz complexity ${descriptors.bertz_complexity.toFixed(2)}.`;
      details.appendChild(text);
    }
    if (compound.admet_predictions && result.admet?.endpoints) {
      const note = document.createElement("p");
      note.className = "target-intro";
      note.textContent = `ADMET-AI ${result.admet.version}: research estimates only, not measured properties, clinical conclusions, or target-specific binding predictions. Classification outputs are model scores; check endpoint sources for definitions and applicability.`;
      details.appendChild(note);
      const tableWrap = document.createElement("div");
      tableWrap.className = "table-wrap";
      const table = document.createElement("table");
      const head = document.createElement("thead");
      const header = document.createElement("tr");
      for (const title of ["Endpoint", "Prediction", "Units", "Species", "Type"]) {
        const th = document.createElement("th");
        th.textContent = title;
        header.appendChild(th);
      }
      head.appendChild(header);
      table.appendChild(head);
      const body = document.createElement("tbody");
      for (const endpoint of result.admet.endpoints) {
        const row = document.createElement("tr");
        const label = document.createElement("td");
        if (endpoint.url?.startsWith("https://")) {
          const link = document.createElement("a");
          link.href = endpoint.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = `${endpoint.name} (${endpoint.category})`;
          label.appendChild(link);
        } else {
          label.textContent = `${endpoint.name} (${endpoint.category})`;
        }
        row.appendChild(label);
        for (const value of [
          compound.admet_predictions[endpoint.id].toPrecision(4),
          endpoint.units || "—", endpoint.species || "—", endpoint.task_type,
        ]) {
          const td = document.createElement("td");
          td.textContent = value;
          row.appendChild(td);
        }
        body.appendChild(row);
      }
      table.appendChild(body);
      tableWrap.appendChild(table);
      details.appendChild(tableWrap);
    }
    container.appendChild(details);
  }
}
