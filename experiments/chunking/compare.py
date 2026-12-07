"""Compare runs recorded in results/runs.csv.

Usage (from repo root):
  .venv/bin/python experiments/chunking/compare.py                     # latest run, all metrics
  .venv/bin/python experiments/chunking/compare.py --across "MRR@10 hard" --mode hybrid   # one metric, run by run
"""
import argparse
from pathlib import Path

import pandas as pd

LOG = Path(__file__).parent / "results" / "runs.csv"
METRICS = ["hit@1", "hit@5", "hit@10", "MRR@10", "MRR@10 easy", "MRR@10 hard", "chunks"]

ap = argparse.ArgumentParser()
ap.add_argument("--run", help="run_id to show (default: latest)")
ap.add_argument("--across", metavar="METRIC", help="pivot METRIC: rows = model|config, columns = run_id")
ap.add_argument("--mode", choices=["dense", "hybrid"], help="filter to one retrieval mode")
args = ap.parse_args()

df = pd.read_csv(LOG)
if args.mode:
    df = df[df["mode"] == args.mode]

if args.across:
    if df["eval_sha"].nunique() > 1:
        print("! runs use different eval sets (eval_sha):", ", ".join(df["eval_sha"].unique()), "\n")
    piv = df.pivot_table(index=["model", "config", "mode"], columns="run_id", values=args.across)
    print(piv.sort_values(piv.columns[-1], ascending=False).round(3).to_markdown())
else:
    run = args.run or df["run_id"].iloc[-1]
    sub = df[df["run_id"] == run].sort_values("MRR@10", ascending=False)
    print(f"run {run}  (eval {sub['eval_sha'].iloc[0]})\n")
    print(sub[["model", "config", "mode", *METRICS]].round(3).to_markdown(index=False))
