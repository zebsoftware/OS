"""Collect real system counters from Linux via psutil."""
import time
from dataclasses import asdict, dataclass
import psutil

@dataclass(frozen=True)
class Snapshot:
    ts: float
    cpu: float
    ram: float
    swap: float
    disk: float
    processes: int
    load: float
    temp: float | None
    battery: float | None
    rx_kbps: float
    tx_kbps: float
    read_kbps: float
    write_kbps: float

    def values(self):
        return asdict(self)

class Monitor:
    def __init__(self):
        psutil.cpu_percent(None)
        self.previous = None
        self.previous_time = None

    def sample(self):
        now = time.time()
        monotonic = time.monotonic()
        net = psutil.net_io_counters()
        disk = psutil.disk_io_counters()
        counters = (net.bytes_recv if net else 0, net.bytes_sent if net else 0,
                    disk.read_bytes if disk else 0, disk.write_bytes if disk else 0)
        rates = [0.0] * 4
        if self.previous is not None:
            elapsed = max(monotonic - self.previous_time, 0.001)
            rates = [max(0, a-b)/elapsed/1024 for a,b in zip(counters, self.previous)]
        self.previous, self.previous_time = counters, monotonic
        temp = None
        try:
            sensors = psutil.sensors_temperatures()
            values = [s.current for name, group in sensors.items()
                      if name in ("coretemp", "k10temp", "cpu_thermal", "zenpower")
                      for s in group if s.current is not None]
            temp = max(values) if values else None
        except (AttributeError, OSError, psutil.Error):
            pass
        battery = None
        try:
            b = psutil.sensors_battery()
            battery = b.percent if b else None
        except (AttributeError, OSError, psutil.Error):
            pass
        return Snapshot(now, psutil.cpu_percent(None), psutil.virtual_memory().percent,
                        psutil.swap_memory().percent, psutil.disk_usage("/").percent,
                        len(psutil.pids()), psutil.getloadavg()[0], temp, battery, *rates)
