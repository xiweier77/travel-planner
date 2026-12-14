from types import SimpleNamespace
import pytest
from course.cost import counts,peak,Ledger,CostStop,summary

def test_cost(tmp_path):
    path=tmp_path/'bill.jsonl'
    item=counts(SimpleNamespace(prompt_tokens=300000,completion_tokens=10000,prompt_cache_hit_tokens=200000))
    assert peak(item)==pytest.approx(.288)
    l=Ledger(path,2.3)
    l.check()
    l.record(item)
    with pytest.raises(CostStop):
        Ledger(path,2.3).check()
    l.record(None)
    assert summary(path)["unknown_calls"]==1
    assert summary(path)["low_period_estimate"]==pytest.approx(.144)
    with pytest.raises(ValueError):
        Ledger(path,float('nan'))

def test_missing_detail():
    item=counts(SimpleNamespace(prompt_tokens=500,completion_tokens=10))
    assert item["cache_miss"]==500 and not item["cache_known"]
