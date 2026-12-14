"""Private call ledger. Uses conservative peak prices, not an account balance."""
from datetime import datetime,timezone
from pathlib import Path
import json,os,math
from lab.common import RUNS
# CNY per million tokens, Flash tariff. Update if provider changes prices.
def counts(usage):
    if usage is None:
        raise ValueError("Missing API usage")
    prompt,output=int(usage.prompt_tokens),int(usage.completion_tokens)
    hit=getattr(usage,"prompt_cache_hit_tokens",None)
    if hit is None:
        hit=getattr(getattr(usage,"prompt_tokens_details",None),"cached_tokens",None)
    cached=int(hit or 0)
    if not 0<=cached<=prompt or output<0:
        raise ValueError("Invalid usage")
    return dict(input_tokens=prompt,output_tokens=output,cache_hit=cached,cache_miss=prompt-cached,cache_known=hit is not None)

def peak(row):
    return (row["cache_hit"]*.04+row["cache_miss"]*2+row["output_tokens"]*8)/1e6

class CostStop(RuntimeError):
    pass

class Ledger:
    # Upper estimate for one unknown response with 1M context and <=4096 output.
    reserve=2.20
    def __init__(self,path,cap):
        if not math.isfinite(cap) or cap<=0:
            raise ValueError("Set a positive cumulative call budget")
        self.path=Path(path)
        self.path.parent.mkdir(exist_ok=True,parents=True)
        self.cap=cap
        self.cost=0
        self.attempt="unknown"
        if self.path.exists():
            for line in self.path.read_text('utf8').splitlines():
                self.cost+=json.loads(line)["estimate"]
    def check(self):
        if self.cost+self.reserve>self.cap:
            raise CostStop("Estimated spend limit reached. Inspect private call ledger.")
    def record(self,row):
        cost=peak(row) if row else self.reserve
        data=dict(attempt=self.attempt,utc=datetime.now(timezone.utc).isoformat(),estimate=cost,usage=row)
        with self.path.open("a",encoding="utf8") as f:
            f.write(json.dumps(data)+"\n")
            f.flush()
            os.fsync(f.fileno())
        self.cost+=cost

def summary(path):
    rows=[json.loads(x) for x in path.read_text("utf8").splitlines()]
    u=[r["usage"] for r in rows if r["usage"]]
    total={k:sum(x[k] for x in u) for k in ["input_tokens","output_tokens","cache_hit","cache_miss"]}
    high=sum(peak(x) for x in u)
    return {**total,"calls":len(u),"unknown_calls":len(rows)-len(u),"missing_cache_fields":sum(not x["cache_known"] for x in u),
        "low_period_estimate":round(high/2,6),"peak_period_estimate":round(high,6),
        "guard_total_with_unknowns":round(sum(r["estimate"] for r in rows),6)}
if __name__=="__main__":
    for path in (RUNS/"study").glob("*/billing.jsonl"):
        print(path.parent.name,summary(path))
