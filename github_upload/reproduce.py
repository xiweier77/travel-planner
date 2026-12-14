from course.analyze import build
from pathlib import Path
import csv,statistics,tempfile
p=Path("results")
import hashlib
for line in Path("SHA256SUMS").read_text().splitlines():
    digest,name=line.split("  ",1)
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest,name
rows=list(csv.DictReader((p/"comparison.csv").open()))
assert [a["split"] for a in rows]==["easy","medium","human","overall"]
for a in rows:
    gap=round(float(a["full_reported_pct"])-float(a["single_measured_pct"]),1)
    assert gap==float(a["gap_pp"])
    print(a["split"],"reported difference (pp)",gap)
for key in ("single_measured_pct","full_reported_pct"):
    assert round(statistics.mean(float(row[key]) for row in rows[:3]),1)==float(rows[-1][key])
print("Source and data manifest verified. Table 1 uses team-reported results.")
p=p/"pilot"
with tempfile.TemporaryDirectory() as tmp:
    build(p,Path(tmp),True)
    for name in ("results.md","summary.csv","paired.csv","failures.csv"):
        assert (p/name).read_text(encoding="utf8")== (Path(tmp)/name).read_text(encoding="utf8")
print("Aggregate arithmetic and pilot tables checked.")

import json
w=json.loads((p/'wuhan.json').read_text(encoding='utf8'))
assert [v['finish'] for v in w['multi']]==['tool_calls']*4+['length','stop']
assert [v['finish'] for v in w['no_handoff']]==['tool_calls']*5+['length']
train,lunch,visit=w['day1_excerpt']
assert visit['position'] in lunch['position'] and visit['type']=='attraction' and lunch['type']=='lunch'
assert (visit['start_time'],visit['end_time'])==('13:13','14:25')
rows=list(csv.DictReader((p/'truncation.csv').open()))
assert sum(int(v['truncations']) for v in rows)==5 and sum(v['final_finish']=='length' for v in rows)==3
print('Wuhan case and truncation counts checked.')

a=list(csv.DictReader((p/"attempts.csv").open()))
for mode,passes,seconds in [("single",3,26.87),("multi",2,35.34),("no_handoff",1,32.25)]:
    subset=[r for r in a if r["mode"]==mode]
    assert len(subset)==3 and sum(int(r["passed"]) for r in subset)==passes
    assert round(statistics.mean(float(r["seconds"]) for r in subset),2)==seconds
print("Pilot successes and mean seconds verified.")
