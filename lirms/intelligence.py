"""Time-aware local forecasting and unsupervised anomaly detection."""
from dataclasses import dataclass
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.metrics import mean_absolute_error

LAG = 6
HORIZON = 12
MIN_ROWS = 150
FEATURES = ("cpu", "ram", "swap", "disk", "processes", "load",
            "rx_kbps", "tx_kbps", "read_kbps", "write_kbps")

def vector(row):
    return np.array([float(row[f]) for f in FEATURES], dtype=float)

def continuous(rows):
    return all(2 <= b["ts"] - a["ts"] <= 8 for a,b in zip(rows, rows[1:]))

def feature(window):
    arr = np.stack([vector(r) for r in window])
    return np.concatenate((arr[-1], arr.mean(axis=0), arr.std(axis=0), arr[-1]-arr[0]))

def dataset(rows):
    x, y, baseline, index = [], [], [], []
    for i in range(LAG-1, len(rows)-HORIZON):
        segment = rows[i-LAG+1:i+HORIZON+1]
        if not continuous(segment):
            continue
        x.append(feature(rows[i-LAG+1:i+1]))
        y.append([rows[i+step][key] for step in range(1, HORIZON+1)
                  for key in ("cpu", "ram")])
        baseline.append([rows[i]["cpu"], rows[i]["ram"]])
        index.append(i)
    return np.array(x), np.array(y), np.array(baseline), np.array(index)

@dataclass
class Models:
    regressor: object
    detector: object
    metrics: dict

    def predict(self, rows):
        if len(rows) < LAG or not continuous(rows[-LAG:]):
            return None
        f = feature(rows[-LAG:]).reshape(1, -1)
        curve = np.clip(self.regressor.predict(f)[0], 0, 100).reshape(HORIZON, 2)
        cpu, ram = curve[-1]
        abnormal = self.detector.predict(f)[0] == -1
        score = float(self.detector.decision_function(f)[0])
        return dict(cpu=float(cpu), ram=float(ram), anomaly=bool(abnormal), score=score,
                    seconds=list(range(5, HORIZON*5+1, 5)),
                    cpu_curve=curve[:,0].tolist(), ram_curve=curve[:,1].tolist())

def train(rows):
    if len(rows) < MIN_ROWS:
        raise ValueError(f"Collect at least {MIN_ROWS} samples first.")
    x, y, base, idx = dataset(rows)
    if len(idx) < 80:
        raise ValueError("Not enough continuous samples. Keep the app running.")
    # Hold out the newest segment; purge overlapping input/target windows.
    split = int(len(idx)*0.8)
    cutoff = idx[split] - LAG + 1
    mask = idx[:split] + HORIZON < cutoff
    train_idx = np.flatnonzero(mask)
    if len(train_idx) < 40:
        raise ValueError("Not enough independent training windows.")
    model = RandomForestRegressor(n_estimators=100, max_depth=10,
                                  min_samples_leaf=2, random_state=42, n_jobs=1)
    model.fit(x[train_idx], y[train_idx])
    pred = model.predict(x[split:])
    metrics = {
        "training": len(train_idx), "test": len(idx)-split,
        "cpu_mae": float(mean_absolute_error(y[split:,-2], pred[:,-2])),
        "ram_mae": float(mean_absolute_error(y[split:,-1], pred[:,-1])),
        "cpu_baseline": float(mean_absolute_error(y[split:,-2], base[split:,0])),
        "ram_baseline": float(mean_absolute_error(y[split:,-1], base[split:,1])),
    }
    detector = IsolationForest(n_estimators=100, contamination=0.05, random_state=42, n_jobs=1)
    detector.fit(x[train_idx])
    return Models(model, detector, metrics)

def recommendations(snapshot, prediction=None):
    messages = []
    if snapshot.cpu >= 85:
        messages.append("High CPU: inspect the highest-CPU processes.")
    if snapshot.ram >= 85:
        messages.append("High RAM: review memory-heavy applications.")
    if snapshot.swap >= 50:
        messages.append("Swap use is elevated; inspect memory pressure.")
    if snapshot.disk >= 85:
        messages.append("Root filesystem is nearly full; review large files manually.")
    if snapshot.temp is not None and snapshot.temp >= 85:
        messages.append("CPU temperature is high; reduce load and check cooling.")
    if snapshot.battery is not None and snapshot.battery <= 20:
        messages.append("Battery is low; consider connecting power.")
    if prediction:
        if max(prediction.get("cpu_curve", [prediction["cpu"]])) >= 85 or max(prediction.get("ram_curve", [prediction["ram"]])) >= 85:
            messages.append("ML forecasts high resource usage within the next minute.")
        if prediction["anomaly"]:
            messages.append("ML detected an unusual system pattern; investigate before acting.")
    return messages or ["No configured resource warning at this time."]
