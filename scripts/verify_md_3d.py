#!/usr/bin/env python3
"""Generate an independent interactive 3D viewer for an isolated-molecule MD trajectory."""

from __future__ import annotations

import argparse
import html
import json
import webbrowser
from pathlib import Path

from ase.io import read
from rdkit import Chem

from ase_md_workflows import MDConfig, molecule_from_smiles, run_md


def mol_with_positions(template: Chem.Mol, positions) -> Chem.Mol:
    mol = Chem.Mol(template)
    conformer = mol.GetConformer()
    for atom_index, position in enumerate(positions):
        conformer.SetAtomPosition(atom_index, position)
    return mol


def sdf_frames(smiles: str, steps: int, sample_interval: int, seed: int, output_dir: Path) -> list[str]:
    molecule = molecule_from_smiles(smiles, seed=seed)
    result = run_md(
        molecule,
        output_dir,
        MDConfig(
            steps=steps,
            temperature_k=300.0,
            sample_interval=sample_interval,
            seed=seed,
        ),
    )
    trajectory = read(str(result.trajectory), ":")
    frames = []
    template = molecule_from_smiles(smiles, seed=seed)
    for frame_index, frame in enumerate(trajectory):
        mol = mol_with_positions(template, frame.positions)
        mol.SetProp("_Name", f"Frame {frame_index}")
        mol.SetProp("FRAME", str(frame_index))
        frames.append(Chem.MolToMolBlock(mol) + "\n$$$$\n")
    return frames


def html_report(frames: list[str], title: str) -> str:
    encoded_frames = json.dumps(frames)
    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>{html.escape(title)}</title>
  <script src="https://cdn.jsdelivr.net/npm/3dmol@2.5.2/build/3Dmol-min.js"></script>
  <style>
    body {{ margin: 0; font-family: sans-serif; background: #eef3f4; }}
    #viewer {{ width: 100%; height: 520px; }}
    .controls {{ display: flex; gap: 12px; align-items: center; padding: 12px; }}
    select, input, button {{ font: inherit; }}
  </style>
</head>
<body>
  <div id="viewer"></div>
  <div class="controls">
    <button id="previous">Previous</button>
    <button id="play">Play</button>
    <button id="pause">Pause</button>
    <button id="next">Next</button>
    <input id="frame" type="range" min="0" max="{max(0, len(frames) - 1)}" value="0">
    <label>Style
      <select id="style">
        <option value="stick">Stick</option>
        <option value="sphere">Sphere</option>
        <option value="line">Line</option>
        <option value="cross">Cross</option>
        <option value="ballStick">Ball and Stick</option>
      </select>
    </label>
    <span id="status">Frame 0 of {max(0, len(frames) - 1)}</span>
  </div>
  <script>
    const frames = {encoded_frames};
    let index = 0;
    let timer = null;
    const viewer = $3Dmol.createViewer(document.getElementById("viewer"), {{
      backgroundColor: "#eef3f4"
    }});

    function frameStyle() {{
      const style = document.getElementById("style").value;
      if (style === "sphere") return {{ sphere: {{ scale: 0.28, colorscheme: "cyanCarbon" }} }};
      if (style === "line") return {{ line: {{ colorscheme: "cyanCarbon", linewidth: 1 }} }};
      if (style === "cross") return {{ cross: {{ scale: 0.8, linewidth: 1, colorscheme: "cyanCarbon" }} }};
      if (style === "ballStick") return {{
        stick: {{ radius: 0.12, colorscheme: "cyanCarbon" }},
        sphere: {{ scale: 0.25, colorscheme: "cyanCarbon" }}
      }};
      return {{ stick: {{ radius: 0.16, colorscheme: "cyanCarbon" }} }};
    }}

    function render() {{
      if (!frames[index]) return;
      viewer.removeAllModels();
      viewer.addModel(frames[index], "sdf");
      viewer.setStyle({{}}, frameStyle());
      viewer.zoomTo();
      viewer.render();
      document.getElementById("frame").value = String(index);
      const state = timer ? " - Playing" : "";
      document.getElementById("status").textContent =
        `Frame ${{index}} of ${{frames.length - 1}}${{state}}`;
    }}

    document.getElementById("frame").addEventListener("input", event => {{
      if (timer) {{
        clearInterval(timer);
        timer = null;
      }}
      index = Number(event.target.value);
      render();
    }});
    document.getElementById("style").addEventListener("change", render);
    document.getElementById("previous").addEventListener("click", () => {{
      if (timer) {{
        clearInterval(timer);
        timer = null;
      }}
      index = Math.max(0, index - 1);
      render();
    }});
    document.getElementById("next").addEventListener("click", () => {{
      if (timer) {{
        clearInterval(timer);
        timer = null;
      }}
      index = Math.min(frames.length - 1, index + 1);
      render();
    }});
    document.getElementById("play").addEventListener("click", () => {{
      if (timer) return;
      timer = setInterval(() => {{
        index = index >= frames.length - 1 ? 0 : index + 1;
        render();
      }}, 500);
      render();
    }});
    document.getElementById("pause").addEventListener("click", () => {{
      if (timer) clearInterval(timer);
      timer = null;
    }});
    render();
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smiles", default="CCO")
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--sample-interval", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmarks/md-3d-verify"),
    )
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    frames = sdf_frames(
        args.smiles,
        args.steps,
        args.sample_interval,
        args.seed,
        args.output / "ase-run",
    )
    html_path = args.output / "trajectory-viewer.html"
    html_path.write_text(
        html_report(frames, f"ASE-MD 3D verification: {args.smiles}"),
        encoding="utf-8",
    )
    print(json.dumps({
        "frame_count": len(frames),
        "html": str(html_path.resolve()),
    }, sort_keys=True))
    if args.open:
        webbrowser.open(html_path.resolve().as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
