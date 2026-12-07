"""Run chunking_experiments.ipynb locally (no Jupyter needed): executes the code cells in order.

Usage (from repo root):  .venv/bin/python experiments/chunking/run_local.py
Pages come from data/pages_en.jsonl; fetched markdown and the embedding cache go to data/ (gitignored);
results go to experiments/chunking/results/.
"""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
nb = json.load(open("chunking_experiments.ipynb", encoding="utf-8"))
g = {"__name__": "__main__"}
for i, cell in enumerate(c for c in nb["cells"] if c["cell_type"] == "code"):
    src = "".join(cell["source"])
    src = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("!"))  # skip !pip
    print(f"\n===== cell {i} =====", flush=True)
    exec(compile(src, f"cell{i}", "exec"), g)
sys.stdout.flush()
