# LIRMS: design and semester demonstration

## Architecture
Linux kernel counters → psutil monitor → five-second snapshots → SQLite → Qt dashboard.
Historical snapshots → lagged features → Random Forest regression / Isolation Forest → advisory decision engine.
Process manager → explicit confirmation → identity and ownership validation → Linux process signals / nice.

## OS concepts
- Process state, PID, CPU time, real/effective UID, SIGTERM/SIGSTOP/SIGCONT.
- Scheduling priorities through nice: raising nice lowers scheduling priority (not a custom kernel scheduler).
- Virtual memory, swap, root filesystem utilization and I/O counters.
- Concurrency: Qt timer event loop and a separate training worker.
- Permissions and isolation: no root, protected PIDs, no automatic destructive actions.

## ML methodology
A snapshot is recorded every nominal five seconds. Six consecutive observations are converted into last-value, mean, standard deviation and change features. Forecast labels are CPU and RAM at each of the next twelve five-second samples (~60 seconds); irregular time windows are excluded. Training uses a chronological split with a gap to prevent overlapping windows from leaking into evaluation. The latest held-out segment is compared to a persistence baseline (current CPU/RAM). MAE is percentage points, not accuracy. Isolation Forest is unsupervised and flags rare system patterns; its 5% contamination is a modeling assumption, not a measured false-positive rate. Collect diverse real usage before interpreting the model. Models are trained automatically once sufficient usable history exists, refreshed after 300 additional readings, and not serialized.

## Live demonstration
1. Launch as a normal Ubuntu desktop user. Show monitoring and sensor availability.
2. Open a disposable text editor with no unsaved work or a terminal running sleep 300. Filter by process name, demonstrate lower priority, suspend/resume and terminate with permission prompts.
3. Let the application collect at least 150 continuous samples while doing varied normal tasks. Prefer a longer session.
4. Wait for automatic background learning to complete. Explain forecast and anomaly output, compare MAE to baseline.
5. Export CSV and inspect timestamp, CPU, memory and I/O fields.
6. Run pytest; record actual results and screenshots on Ubuntu. Do not claim synthetic test metrics as real benchmark results.

## Acceptance checklist
- Dashboard refreshes and history survives restart.
- Process actions are confirmed and restricted to eligible current-user processes.
- Missing temperature or battery readings are labeled unavailable.
- Training rejects inadequate/discontinuous data, and GUI stays responsive during fitting.
- Forecasts are within percentage bounds; evaluation compares the baseline.
- Data remains on-device. Export is user initiated.

## Limitations
No kernel modifications, no automatic termination, no power profile changes, no malware detection. Disk monitoring covers the root filesystem; I/O counters are machine-wide. Forecasts may be worse than the baseline. System temperature sensor support varies. SQLite history grows over time; remove or archive local history manually after closing the application. Test the GUI and permission behavior on the target Ubuntu desktop before submission.
