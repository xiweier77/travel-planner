"""Publish redacted per-attempt rows and recompute paired tables without private traces."""
import argparse,csv,json,re,statistics,itertools
from pathlib import Path
read=lambda f:json.loads(f.read_text(encoding='utf8'))
FIELDS='split uid repeat mode status passed failure seconds input_tokens output_tokens model_calls tool_calls cache_hit cache_known_calls served_model'.split()
def write(out,name,fields,rows):
    with (out/name).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fields,lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
def raw_rows(root):
    for p in sorted(root.glob("*/run.json")):
        rec=read(p)
        if rec.get("measured") is not True:
            raise ValueError("Unexpected non-measured batch")
        for uid in rec["task_ids"]:
            path=p.parent/uid
            if not (path/"evaluation.json").exists(): continue
            e=read(path/"evaluation.json")
            m=read(path/"metrics.json")
            served=set()
            hit=known=0
            if (path/"trace.jsonl").exists():
                with (path/"trace.jsonl").open(encoding="utf8") as f:
                    for line in f:
                        event=json.loads(line)
                        if event.get("event")=="model_response":
                            hit+=int(event.get("cache_hit",0))
                            known+=int(event.get("cache_known",False))
                        if event.get("served_model"):served.add(event["served_model"])
            if e.get("evaluator_exception"):
                status,fail="invalid","scorer"
            elif e.get("evaluation_status")=="missing_plan":
                errors=set(m.get("root_error_types",[]))|{m.get("error_type")}
                status="valid" if errors & {"BudgetExceeded","InvalidPlan"} else "invalid"
                fail="missing_plan" if status=="valid" else "infrastructure"
            else:
                status="valid"
                fail=next((name for name in ["schema","commonsense","logical"] if not e.get(name+"_pass")), "other")
            yield dict(split=rec["split"],uid=uid,repeat=rec["repeat"],mode=rec["mode"],status=status,
                   passed=int(bool(e["all_pass"])),failure="none" if e["all_pass"] else fail,seconds=round(m["latency_seconds"],4),
                   cache_hit=hit,cache_known_calls=known,served_model="+".join(sorted(served)) or "unknown",**{k:m[k] for k in FIELDS[8:12]})
def build(root,out,from_csv=False):
    manifest=read(root/"manifest.json")
    modes=manifest["modes"]
    if modes!=["single","multi","no_handoff"]:raise ValueError("Unsupported design")
    expected={(s,u,i) for s,ids in manifest["tasks"].items() for u in ids for i in range(1,manifest["repeats"]+1)}
    if from_csv:
        with (root/"attempts.csv").open(encoding="utf8",newline="") as f:rows=list(csv.DictReader(f))
    else: rows=list(raw_rows(root))
    table={}
    for r in rows:
        if set(r)!=set(FIELDS) or not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:+-]*",str(v)) for v in r.values()):
            raise ValueError("Unsafe or unexpected public field")
        r["repeat"]=int(r["repeat"])
        r["passed"]=int(r["passed"])
        key=(r["split"],r["uid"],r["repeat"])
        mode=r["mode"]
        if key not in expected or mode not in modes or mode in table.get(key,{}) or r["passed"] not in (0,1):
            raise ValueError("Duplicate, unmatched or invalid attempt")
        table.setdefault(key,{})[mode]=r
    complete=[k for k in sorted(expected) if all(table.get(k,{}).get(m,{}).get("status")=="valid" for m in modes)]
    invalid=sum(r["status"]!="valid" for r in rows)
    lines=["# Itinerary comparison","",f"{len(rows)}/{len(expected)*len(modes)} attempts recorded. {invalid} invalid attempts. {len(complete)}/{len(expected)} matched blocks complete.",
           "Only complete three-way blocks are summarized. Missing plans from planner failures count as failures. Infrastructure or scorer errors invalidate a block.",
           "Results are provisional until every block is complete." if len(complete)<len(expected) else "All scheduled blocks are present.","",
           "| Split | Mode | Passed | Mean seconds | Mean tokens |","|---|---|---:|---:|---:|"]
    out.mkdir(parents=True,exist_ok=True)
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf8",newline="\n")
    write(out,"attempts.csv",FIELDS,rows)
    sums,pairs,fails=[],[],[]
    for split in list(manifest["tasks"])+["overall"]:
        keys=[k for k in complete if split=="overall" or k[0]==split]
        if not keys:continue
        n=len(keys)
        for mode in modes:
            group=[table[k][mode] for k in keys]
            ok=sum(r["passed"] for r in group)
            cost={f:round(statistics.mean(float(r[f]) for r in group),4) for f in FIELDS[7:12]}
            sums.append(dict(split=split,mode=mode,n=n,passed=ok,pass_rate=round(ok/n,6),**cost))
            lines.append(f"| {split} | {mode} | {ok}/{n} | {cost['seconds']:.2f} | {cost['input_tokens']+cost['output_tokens']:.1f} |")
            for why in sorted({r["failure"] for r in group}-{"none"}):
                fails.append(dict(split=split,mode=mode,reason=why,count=sum(r["failure"]==why for r in group)))
        for a,b in itertools.combinations(modes,2):
            diff=[table[k][a]["passed"]-table[k][b]["passed"] for k in keys]
            pairs.append(dict(split=split,mode_a=a,mode_b=b,n=n,wins_a=diff.count(1),wins_b=diff.count(-1),
                     ties=diff.count(0),delta_a_minus_b_pp=round(100*sum(diff)/n,4)))
    write(out,"summary.csv",["split","mode","n","passed","pass_rate"]+FIELDS[7:12],sums)
    write(out,"paired.csv","split mode_a mode_b n wins_a wins_b ties delta_a_minus_b_pp".split(),pairs)
    write(out,"failures.csv","split mode reason count".split(),fails)
    (out/"results.md").write_text("\n".join(lines)+"\n",encoding="utf8",newline="\n")
    print(lines[2])
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--from-csv",action="store_true")
    o=p.parse_args()
    build(o.root,o.out,o.from_csv)
