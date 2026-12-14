"""Check role inputs and usage against private records. Never copy prompts to results."""
import argparse,csv,json
from lab.common import ROOT,RUNS,read_json
def audit(study):
    root=RUNS/"study"/study
    rows=[]
    modes={"single":["single"],"multi":["logistics","activities","planner"],"no_handoff":["logistics","activities","planner"]}
    for p in sorted(root.glob("*/run.json")):
        r=read_json(p)
        if not (p.parent/"evaluation_summary.json").exists():continue
        mode=r['mode']
        uid=r["task_ids"][0]
        d=p.parent/uid
        task=read_json(d/'task.json')
        assert set(task)=={"uid","request"} and task["uid"]==uid
        roles={}
        calls=0
        total_input=total_output=0
        with (d/"trace.jsonl").open(encoding="utf8") as f:
            for line in f:
                event=json.loads(line)
                if event["event"]=="model_response":
                    calls+=1
                    total_input+=event['input_tokens']
                    total_output+=event['output_tokens']
                if event["event"]!="model_request" or event["step"]!=0:continue
                agent=event["agent"]
                obj=json.loads(event["messages"][1]["content"])
                assert obj['task']==task
                fields={'task'}
                if agent=='activities' and mode=='multi':
                    fields.add('logistics')
                    assert obj["logistics"]["agent"]=="logistics"
                if agent in ('planner','single'):fields.add('output_schema')
                if agent=='planner':
                    fields.add('handoffs')
                    assert [x['agent'] for x in obj['handoffs']]==['logistics','activities']
                assert set(obj)==fields,(uid,mode,agent)
                roles[agent]=True
        metrics=read_json(d/"metrics.json")
        assert (total_input,total_output)==(metrics['input_tokens'],metrics['output_tokens'])
        seq=modes[mode]
        assert list(roles)==seq[:len(roles)]
        if metrics['status']=='completed':assert list(roles)==seq
        rows.append(dict(uid=uid,split=r["split"],repeat=r["repeat"],mode=mode,
              roles_reached=len(roles),roles_expected=len(seq),responses=calls,inputs_checked=True))
    if not rows:raise ValueError("No scored attempts found")
    out=ROOT/'results'/study
    out.mkdir(exist_ok=True,parents=True)
    with (out/'role_audit.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("Role contexts and token sums checked:",len(rows))
    return rows
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument('study',choices=['pilot','repeat'])
    audit(p.parse_args().study)
