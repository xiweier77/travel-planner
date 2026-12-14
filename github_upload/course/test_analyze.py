from course.analyze import build,read,write,FIELDS
from lab.common import write_json
import tempfile,csv
from pathlib import Path

def test_regenerate():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        dest=root/"out"
        modes=["single","multi","no_handoff"]
        write_json(root/"manifest.json",dict(tasks={"medium":["x1"]},modes=modes,repeats=1))
        for i,mode in enumerate(modes):
            path=root/mode
            write_json(path/"run.json",dict(measured=True,repeat=1,mode=mode,split="medium",task_ids=["x1"]))
            write_json(path/"x1"/"metrics.json",dict(latency_seconds=12,model_calls=4,tool_calls=2,input_tokens=5,output_tokens=5))
            write_json(path/"x1"/"evaluation.json",dict(all_pass=i==1,schema_pass=True,commonsense_pass=True,logical_pass=i==1))
            build(root,dest)
            if i<2: assert len((dest/"summary.csv").read_text().splitlines())==1
        build(dest,root/"csv",True)
        assert (dest/"summary.csv").read_bytes()==(root/"csv"/"summary.csv").read_bytes()
        assert "medium,single,multi,1,0,1,0,-100" in (dest/"paired.csv").read_text()
