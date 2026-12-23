"""Process inspection and guarded Linux process actions."""
import os
import psutil

class ProcessManager:
    def __init__(self):
        self.previous = {}

    def list(self):
        result = []
        current = {}
        for p in psutil.process_iter():
            try:
                with p.oneshot():
                    created = p.create_time()
                    key = (p.pid, created)
                    old = self.previous.get(key)
                    if old is not None:
                        cpu = old.cpu_percent(None)
                        current[key] = old
                    else:
                        p.cpu_percent(None)
                        cpu = 0.0
                        current[key] = p
                    result.append(dict(pid=p.pid, created=created, name=p.name(),
                                       cpu=cpu, ram=p.memory_info().rss/1024**2,
                                       status=p.status(), nice=p.nice(), user=p.username()))
            except (psutil.Error, OSError):
                continue
        self.previous = current
        return sorted(result, key=lambda r: r["cpu"], reverse=True)

def eligible(pid, created):
    if os.geteuid() == 0:
        raise PermissionError("Do not run process controls as root.")
    protected = {0, 1, os.getpid()}
    protected.update(p.pid for p in psutil.Process().parents())
    if pid in protected:
        raise PermissionError("Protected system or application process.")
    p = psutil.Process(pid)
    if abs(p.create_time() - created) > 0.001:
        raise ProcessLookupError("Process identity changed; refresh the list.")
    uids = p.uids()
    if uids.real != os.getuid() or uids.effective != os.getuid():
        raise PermissionError("Only processes owned by your user are eligible.")
    return p

def act(pid, created, action):
    if action not in {"terminate", "suspend", "resume", "lower_priority"}:
        raise ValueError("Unknown action.")
    p = eligible(pid, created)
    if action == "terminate":
        p.terminate()
    elif action == "suspend":
        p.suspend()
    elif action == "resume":
        p.resume()
    else:
        p.nice(min(19, p.nice() + 5))
