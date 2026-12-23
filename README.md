# LIRMS — Linux Intelligent Resource Management System

Operating Systems semester project, COMSATS University Islamabad, Abbottabad Campus.

A local Linux desktop resource monitor with process management, SQLite history, Random Forest CPU/RAM forecasting and Isolation Forest anomaly detection. No cloud service or external API is required.

## Setup (Ubuntu desktop, Python 3.10+)
```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip git libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0
git clone https://github.com/zebsoftware/OS.git
cd OS
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m lirms
```
Run without sudo. The app only controls eligible processes owned by the current user. Confirm every process action. Some sensors may be unavailable depending on hardware.

## Machine learning
Live snapshots are stored locally every five seconds. Collect at least 150 continuous samples (around 12.5 minutes; more diverse data is better). Learning starts automatically in a background worker when sufficient usable history is available. Random Forest forecasts CPU/RAM at five-second steps through the next 60 seconds; Isolation Forest identifies unusual system-level observations, not malware. Models are held in memory, rebuilt automatically after restart using stored history, and refreshed after 300 additional readings. No training button is required. The chronological evaluation reports mean absolute error and a persistence baseline; no accuracy is promised. Alerts are advisory, never automatic process termination.

## Tests
```bash
python -m pytest -q
```

## Project team
Anwar Zeb, Anees Ur Rehman, Afzal Siraj.

## Privacy and limitations
Telemetry is local, not committed or uploaded. Models need representative data from the actual computer. This is an educational userspace tool, not a kernel scheduler replacement. See docs/PROJECT.md for design and demo instructions.
