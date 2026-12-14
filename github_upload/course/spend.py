"""Summarize non-sensitive costs by mode and split. No network calls."""
import argparse, csv, json
from pathlib import Path
from lab.common import RUNS,ROOT
from course.cost import peak

def build(study):
    root=RUNS/'study'/study
    out=ROOT/'results'/study
    groups={}
    for line in (root/'billing.jsonl').read_text(encoding='utf8').splitlines():
        event=json.loads(line)
        k=event['attempt']
        row=groups.setdefault(k,dict(attempt=k,calls=0,input_tokens=0,output_tokens=0,hit=0,miss=0,unknown=0,missing_cache=0))
        u=event['usage']
        if u is None:
            row['unknown']+=1
            continue
        row['calls']+=1
        row['input_tokens']+=u['input_tokens']
        row['output_tokens']+=u['output_tokens']
        row['hit']+=u['cache_hit']
        row['miss']+=u['cache_miss']
        row['missing_cache']+=int(not u['cache_known'])
    if not groups:
        raise ValueError('No calls in ledger')
    def computed(r):
        high=peak(dict(cache_hit=r['hit'],cache_miss=r['miss'],output_tokens=r['output_tokens']))
        return dict(r,hit_rate=round(r['hit']/max(1,r['input_tokens']),6),offpeak_yuan=round(high/2,7),peak_yuan=round(high,7))
    total={n:sum(r[n] for r in groups.values()) for n in next(iter(groups.values())) if n!='attempt'}
    entries=[computed(r) for r in groups.values()]
    entries.append(computed(dict(attempt='ALL',**total)))
    out.mkdir(exist_ok=True,parents=True)
    with (out/'cost_scenarios.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=entries[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(entries)
    print(entries[-1])
    return entries
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('study',choices=['pilot','repeat'])
    build(p.parse_args().study)
