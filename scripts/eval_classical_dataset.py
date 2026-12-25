#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run dsh against the synthetic dataset with real --baseurl/--key credentials.

Example:
  python scripts/eval_classical_dataset.py --baseurl "$env:DSH_BASEURL" --key "$env:DSH_KEY" --limit 5

Results go to eval_runs/classical-<timestamp>/results.jsonl and summary.json.
The key is only passed to the agent process; it is never written to result files.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "datasets", "classical_cipher_synth_v1.jsonl")


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def parse_answer(stdout):
    try:
        a = stdout.find("<hb_result>")
        b = stdout.find("</hb_result>", a + 1)
        if a < 0 or b < 0:
            return None, "no hb_result"
        obj = json.loads(stdout[a + len("<hb_result>"):b].strip())
        return str(obj.get("answer", "")), None
    except Exception as e:
        return None, "parse error: " + str(e)[:120]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default=os.path.join(ROOT, "dsh.exe"))
    ap.add_argument("--baseurl", default=os.environ.get("DSH_BASEURL", ""))
    ap.add_argument("--key", default=os.environ.get("DSH_KEY", ""))
    ap.add_argument("--dataset", default=DATA)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    if not args.baseurl or not args.key:
        ap.error("需要 --baseurl 和 --key（也可设 DSH_BASEURL / DSH_KEY）；不会从站点窃取临时凭据")
    if not os.path.isfile(args.agent):
        ap.error("agent not found: " + args.agent)
    rows = [json.loads(x) for x in open(args.dataset, encoding="utf-8") if x.strip()]
    if args.limit:
        rows = rows[:args.limit]
    outbase = args.out or os.path.join(ROOT, "eval_runs", time.strftime("classical-%Y%m%d-%H%M%S"))
    os.makedirs(outbase, exist_ok=True)
    resfile = os.path.join(outbase, "results.jsonl")
    passed = 0
    started = time.time()
    with open(resfile, "w", encoding="utf-8", newline="\n") as rf:
        for i, rec in enumerate(rows, 1):
            wd = os.path.join(outbase, rec["id"])
            os.makedirs(wd, exist_ok=True)
            cmd = [args.agent, "--baseurl", args.baseurl, "--key", args.key, "prompt", rec["prompt"]]
            t0 = time.time()
            try:
                cp = subprocess.run(cmd, cwd=wd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    timeout=args.timeout, creationflags=(0x08000000 if os.name == "nt" else 0))
                stdout = cp.stdout.decode("utf-8", "replace")
                stderr = cp.stderr.decode("utf-8", "replace")
                rc = cp.returncode
            except subprocess.TimeoutExpired as e:
                stdout = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
                stderr = "timeout %.1fs" % args.timeout
                rc = -1
            except Exception as e:
                stdout, stderr, rc = "", str(e), -2
            dt = round(time.time() - t0, 2)
            answer, err = parse_answer(stdout)
            an, expected = norm(answer), norm(rec["answer"])
            exact = an == expected
            contains = bool(expected and expected in an) and not exact
            ok = exact or contains
            passed += 1 if ok else 0
            row = {"id": rec["id"], "family": rec["family"], "expected": rec["answer"],
                   "answer": answer, "match": "exact" if exact else ("contains" if contains else "wrong"),
                   "seconds": dt, "returncode": rc, "error": err, "stderr_tail": stderr[-500:]}
            rf.write(json.dumps(row, ensure_ascii=False) + "\n")
            print("[%d/%d] %s %s %s %.1fs" % (i, len(rows), rec["id"], rec["answer"], row["match"], dt), flush=True)
    summary = {"dataset": os.path.abspath(args.dataset), "total": len(rows), "correct": passed,
               "accuracy": round(100.0 * passed / max(1, len(rows)), 2),
               "elapsed_s": round(time.time() - started, 1), "results": os.path.abspath(resfile)}
    with open(os.path.join(outbase, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("SUMMARY:", json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
