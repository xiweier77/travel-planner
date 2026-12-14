from course.study import schedule, make_manifest, MODES, SPLITS, ROOT, read_json
def test_schedule():
    pilot=make_manifest('pilot')
    for study,n in [('pilot',9),('repeat',810)]:
        d=make_manifest(study)
        assert read_json(ROOT/'design'/(study+'.json'))==d
        jobs=list(schedule(d))
        assert len(jobs)==len(set(jobs))==n
        for s in SPLITS:
            if study!='pilot':
                assert not set(d['tasks'][s])&set(pilot['tasks'][s])
            for uid in d['tasks'][s]:
                assert {mode for rep,split,key,mode in jobs if key==uid and split==s}==set(MODES)
