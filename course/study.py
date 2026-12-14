"""Create a deterministic study schedule, manage opt-in API calls, and resume scored runs."""
from pathlib import Path
from collections import Counter
import argparse, asyncio, hashlib, json, os, sys
from lab.common import DATA, ROOT, RUNS, read_json, write_json

MODES = ["single", "multi", "no_handoff"]
SPLITS = ["easy", "medium", "human"]
SIZES = {"pilot":1, "repeat":30}
SEED = "CSC5051-seq-v1"
def make_manifest(study):
    n = SIZES[study]
    tasks = {}
    for split in SPLITS:
        public = read_json(DATA / "public" / (split+".json"))
        ids = [item["uid"] for item in public]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate UID")
        # Exclude earlier development requests. A pilot must not enter the main comparison.
        pool = sorted(ids[30:], key=lambda uid: hashlib.sha256((SEED+":"+uid).encode()).hexdigest())
        tasks[split] = pool[:1] if study=="pilot" else pool[1:n+1]
        assert len(tasks[split])==n
    return dict(tasks=tasks, modes=MODES, repeats=3 if study=="repeat" else 1,
                study=study,seed=SEED,excluded_first=30)

def schedule(manifest):
    for rep in range(1,manifest["repeats"]+1):
        for j in range(len(manifest["tasks"]["easy"])):
            for index, split in enumerate(SPLITS):
                shift = (j + index + rep - 1) % len(MODES)
                for mode in MODES[shift:] + MODES[:shift]:
                    yield rep,split,manifest["tasks"][split][j],mode

def snapshot():
    files=sorted((ROOT/"lab").glob("*.py"))+[ROOT/"course"/"study.py",ROOT/"course"/"cost.py",ROOT/"uv.lock",ROOT/"benchmark.lock.json"]
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}

def freeze(study):
    target=ROOT/"design"/(study+".json")
    m=make_manifest(study)
    if target.exists() and read_json(target)!=m:
        raise SystemExit("Frozen UID list differs from local tasks. Check benchmark version.")
    if not target.exists():
        write_json(target,m)
    return m

async def execute(opts,m):
    from lab.config import Settings
    from lab.cli import run_task
    from lab.agent import DeepSeekModel
    from lab.benchmark import select_tasks
    from lab.evaluate import score_run
    import subprocess
    from types import SimpleNamespace
    settings=Settings.from_env()
    if settings.base_url.rstrip("/")!="https://api.deepseek.com":
        raise SystemExit("This runner permits only the official DeepSeek HTTPS endpoint.")
    if not os.getenv("DEEPSEEK_API_KEY","").strip():
        raise SystemExit("Missing personal key. No model calls were made.")
    if opts.peak_cap is None or opts.output_limit>8192 or opts.model!="deepseek-flash":
        raise SystemExit("Specify --peak-cap CNY. This runner supports Flash up to 8192 output tokens.")
    from course.cost import Ledger
    settings.model=opts.model
    settings.max_output_tokens=opts.output_limit
    settings.max_total_tokens=opts.total_limit
    root=RUNS/"study"/opts.study
    config={"manifest":m,"settings":settings.public_dict(),"hashes":snapshot(),"transport":"mcp"}
    state=root/"protocol.json"
    if state.exists() and read_json(state)!=config:
        raise SystemExit("Configuration changed. Do not mix different protocols in one run directory.")
    write_json(state,config)
    write_json(root/"manifest.json",m)
    lock=root/"busy.lock"
    if lock.exists():
        raise SystemExit("Study lock present. Check for active processes before clearing a stale lock.")
    lock.touch(exist_ok=False)
    model=None
    try:
        ledger=Ledger(root/"billing.jsonl",opts.peak_cap)
        count=0
        for rep,split,uid,mode in schedule(m):
            d=root/f"r{rep}-{split}-{uid}-{mode}"
            if (d/uid/"metrics.json").exists():
                metrics=read_json(d/uid/"metrics.json")
                failures=set(metrics.get("root_error_types",[]))|{metrics.get("error_type")}
                if metrics["status"]!="completed" and not failures.intersection({"BudgetExceeded","InvalidPlan"}):
                    raise SystemExit(f"Review infrastructure interruption in {d.name}. Retain logs before retrying.")
            if (d/"evaluation_summary.json").exists():
                if not read_json(d/"evaluation_summary.json")["evaluation_valid"]:
                    raise SystemExit(f"Scorer error in {d.name}. Review before proceeding.")
                continue
            if (d/uid/"metrics.json").exists():
                if not score_run(d)["evaluation_valid"]:
                    raise SystemExit("Scorer exception")
                continue
            if d.exists():
                raise SystemExit(f"Interrupted attempt {d.name}. Inspect manually. No automatic paid retry.")
            if count>=opts.max_new:
                break
            if opts.balance_guard:
                available=balance()
                print(f"Available CNY {available:.2f}",flush=True)
                if available<3.50 or (root/"pause").exists():
                    print("Paused before next task. Check balance and pause flag.",flush=True)
                    break
            if model is None:
                model=DeepSeekModel(settings)
            # Leave extra room for a whole itinerary, in addition to the per-call guard.
            if opts.study=="repeat" and ledger.cap-ledger.cost<6.25:
                print("Safe batch boundary. Review the cost ledger before raising the cumulative limit.")
                break
            ledger.check()
            ledger.attempt=d.name
            model.ledger=ledger
            task=select_tasks(split,uid=uid)[0]
            print("Starting",d.name,flush=True)
            write_json(d/"run.json",dict(split=split,subset="explicit_uid",task_ids=[uid],mode=mode,
                 repeat=rep,transport="mcp",settings=settings.public_dict(),benchmark=read_json(DATA/"manifest.json"),measured=True))
            row=await run_task(task,SimpleNamespace(transport="mcp",mode=mode),model,settings,d)
            count+=1
            write_json(d/"metrics_summary.json",dict(tasks=1,completed=int(row["status"]=="completed"),runs=[row],
                **{k:row[k] for k in ("input_tokens","output_tokens","model_calls","tool_calls","grounding_queries")}))
            if not score_run(d)["evaluation_valid"]:
                raise SystemExit("Scorer error. Stopped.")
            from course.analyze import build
            build(root,ROOT/"results"/opts.study)
            errors=set(row.get("root_error_types",[]))|{row.get("error_type")}
            if row["status"]!="completed" and not (errors & {"BudgetExceeded","InvalidPlan"}):
                raise SystemExit(f"Infrastructure or model error in {d.name}. Stopping for review.")
    finally:
        lock.unlink(missing_ok=True)
        if model:
            await model.close()
        subprocess.run([sys.executable,"-m","course.analyze",str(root),"--out",str(ROOT/"results"/opts.study)],check=True)

def balance():
    import httpx
    from lab.config import api_key
    import math,time
    for trial in range(3):
        try:
            resp=httpx.get("https://api.deepseek.com/user/balance",headers={"Authorization":"Bearer "+api_key()},timeout=15)
            resp.raise_for_status()
            data=resp.json()
            if not data["is_available"]:return 0
            amount=float(next(x["total_balance"] for x in data["balance_infos"] if x["currency"]=="CNY"))
            if math.isfinite(amount):return amount
        except (httpx.HTTPError,KeyError,StopIteration,ValueError):
            time.sleep(3)
    raise SystemExit("Unable to verify account balance. Stopped before the next task.")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("study",choices=SIZES)
    p.add_argument("--paid",action="store_true",help="Start paid DeepSeek requests. Default is preview only.")
    p.add_argument("--max-new",type=int,default=1,help="Maximum new single-task attempts, not a monetary limit.")
    p.add_argument("--peak-cap",type=float,help="Cumulative CNY guard for this design, using peak rates")
    p.add_argument("--balance-guard", action="store_true", help="Check available CNY before each paid attempt")
    p.add_argument("--model",default="deepseek-flash")
    p.add_argument("--output-limit",type=int,default=None)
    p.add_argument("--total-limit",type=int,default=800000,help="Observed token stop threshold, not a billing cap.")
    o=p.parse_args()
    if o.output_limit is None:
        o.output_limit=8192 if o.study=="repeat" else 4096
    if min(o.max_new,o.output_limit,o.total_limit)<1:
        p.error("Limits must be positive")
    m=freeze(o.study)
    print(o.study,dict(Counter(mode for _,_,_,mode in schedule(m))),"Paid:",o.paid,flush=True)
    if o.paid:
        asyncio.run(execute(o,m))
if __name__=="__main__":
    main()
