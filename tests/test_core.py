import csv
import os
import pytest
from lirms.monitor import Monitor, Snapshot
from lirms.storage import Store
from lirms.intelligence import train, dataset, recommendations
from lirms.processes import eligible

def make_rows(n=230):
    # Synthetic fixture ONLY for testing the pipeline, not real-world accuracy.
    return [Snapshot(1000+5*i, 20+i%50, 40+i%15, 0, 50, 120+i%5,
                     1.0, None, None, 2, 3, 4, 5).values() for i in range(n)]

def test_monitor():
    s = Monitor().sample()
    assert 0 <= s.cpu <= 100 and 0 <= s.ram <= 100

def test_storage(tmp_path):
    store = Store(tmp_path/"test.sqlite")
    s = Snapshot(**make_rows(1)[0])
    store.add(s)
    assert store.count() == 1
    assert store.recent()[0]["cpu"] == s.cpu
    target = tmp_path/"output.csv"
    store.export(target)
    with target.open() as f:
        assert len(list(csv.DictReader(f))) == 1
    store.close()

def test_train_predict():
    rows = make_rows()
    model = train(rows)
    prediction = model.predict(rows)
    assert 0 <= prediction["cpu"] <= 100
    assert 0 <= prediction["ram"] <= 100
    assert model.metrics["test"] > 0

def test_gap():
    rows = make_rows(50)
    rows[25]["ts"] += 1000
    x, y, base, idx = dataset(rows)
    assert len(idx) < 50-17

def test_short_data():
    with pytest.raises(ValueError):
        train(make_rows(20))

def test_recommendation():
    row = make_rows(1)[0]
    row["cpu"] = 99
    assert any("High CPU" in s for s in recommendations(Snapshot(**row)))

def test_self_protected():
    with pytest.raises(PermissionError):
        eligible(os.getpid(), 0)

def test_multihorizon_forecast():
    rows = make_rows()
    x, y, baseline, idx = dataset(rows)
    assert y.shape[1] == 24
    assert y[0,0] == rows[idx[0]+1]["cpu"]
    assert y[0,-1] == rows[idx[0]+12]["ram"]
    model = train(rows)
    forecast = model.predict(rows)
    assert forecast["seconds"] == list(range(5, 61, 5))
    for key in ("cpu", "ram"):
        assert len(forecast[key+"_curve"]) == 12
        assert all(0 <= p <= 100 for p in forecast[key+"_curve"])
        assert forecast[key+"_curve"][-1] == forecast[key]
    rows[-1]["ts"] += 100
    assert model.predict(rows) is None
