"""Qt desktop interface. Training runs outside the GUI thread."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import psutil
import pyqtgraph as pg
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QLabel, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem,
    QLineEdit, QHeaderView, QMessageBox, QFileDialog, QFrame)
from lirms.monitor import Monitor
from lirms.storage import Store
from lirms.processes import ProcessManager, act
from lirms.intelligence import train, recommendations

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LIRMS | Linux Resource Intelligence")
        self.resize(1150, 760)
        self.monitor, self.store, self.pm = Monitor(), Store(), ProcessManager()
        self.history = deque(self.store.recent(360), maxlen=360)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future, self.models, self.snapshot = None, None, None
        self.process_rows = []
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.setStyleSheet("""
        QMainWindow,QWidget {background:#111827;color:#e5e7eb;font-size:14px;}
        QFrame#card {background:#1f2937;border:1px solid #374151;border-radius:10px;}
        QPushButton {background:#2563eb;color:white;border:0;border-radius:6px;padding:9px 14px;}
        QPushButton:disabled {background:#374151;color:#9ca3af;}
        QLineEdit,QTableWidget {background:#172033;border:1px solid #374151;padding:5px;}
        QHeaderView::section {background:#263347;color:#e5e7eb;padding:7px;border:0;}
        QTabBar::tab {background:#1f2937;padding:12px 22px;}
        QTabBar::tab:selected {background:#2563eb;}
        """)
        self.dashboard()
        self.process_page()
        self.intelligence_page()
        self.history_page()
        self.sample_timer = QTimer(self)
        self.sample_timer.timeout.connect(self.sample)
        self.sample_timer.start(5000)
        self.process_timer = QTimer(self)
        self.process_timer.timeout.connect(self.refresh_processes)
        self.process_timer.start(3000)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.check_training)
        self.poll.start(300)
        self.refresh_processes()
        self.sample()

    def page(self, title):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(20,20,20,20)
        layout.setSpacing(12)
        label = QLabel(title)
        label.setStyleSheet("font-size:24px;font-weight:700;")
        layout.addWidget(label)
        return w, layout

    def dashboard(self):
        w, layout = self.page("System overview")
        grid = QGridLayout()
        self.cards = {}
        for i, key in enumerate(("CPU", "RAM", "Swap", "Root disk", "Processes", "Load (1m)",
                                 "CPU temperature", "Battery", "Network RX/TX", "Disk read/write")):
            card = QFrame()
            card.setObjectName("card")
            box = QVBoxLayout(card)
            box.addWidget(QLabel(key))
            value = QLabel("—")
            value.setStyleSheet("font-size:22px;font-weight:bold;")
            box.addWidget(value)
            self.cards[key] = value
            grid.addWidget(card, i//5, i%5)
        layout.addLayout(grid)
        self.chart = pg.PlotWidget(background="#172033")
        self.chart.setYRange(0,100)
        self.chart.setLabel("left","Usage (%)")
        self.chart.setLabel("bottom","Recent samples (5 s nominal)")
        self.chart.addLegend()
        self.chart.showGrid(x=True,y=True,alpha=.2)
        self.cpu_line = self.chart.plot(pen=pg.mkPen("#60a5fa",width=2),name="CPU")
        self.ram_line = self.chart.plot(pen=pg.mkPen("#34d399",width=2),name="RAM")
        layout.addWidget(self.chart,1)
        self.warning = QLabel("Collecting data…")
        self.warning.setWordWrap(True)
        layout.addWidget(self.warning)
        self.tabs.addTab(w,"Overview")

    def process_page(self):
        w, layout = self.page("Process manager")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by process name, PID or owner")
        self.search.textChanged.connect(self.render_processes)
        layout.addWidget(self.search)
        self.table = QTableWidget(0,7)
        self.table.setHorizontalHeaderLabels(["PID","Name","CPU %","RAM MiB","State","Nice","Owner"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table,1)
        buttons = QHBoxLayout()
        for title, action in (("Terminate","terminate"),("Suspend","suspend"),("Resume","resume"),
                              ("Lower priority (+5 nice)","lower_priority")):
            b = QPushButton(title)
            b.clicked.connect(lambda checked=False, a=action: self.process_action(a))
            buttons.addWidget(b)
        layout.addLayout(buttons)
        layout.addWidget(QLabel("CPU per process can exceed 100% on multicore systems. Actions require confirmation."))
        self.tabs.addTab(w,"Processes")

    def refresh_processes(self):
        try:
            self.process_rows = self.pm.list()
            self.render_processes()
        except (psutil.Error, OSError) as exc:
            self.statusBar().showMessage(str(exc))

    def render_processes(self, *_):
        selected = self.table.currentRow()
        old = self.table.item(selected,0) if selected >= 0 else None
        identity = old.data(Qt.ItemDataRole.UserRole) if old else None
        query = self.search.text().casefold()
        rows = [r for r in self.process_rows if query in f'{r["pid"]} {r["name"]} {r["user"]}'.casefold()]
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        self.table.clearSelection()
        self.table.setCurrentCell(-1,-1)
        for i,r in enumerate(rows):
            values = [r["pid"],r["name"],f'{r["cpu"]:.1f}',f'{r["ram"]:.1f}',r["status"],r["nice"],r["user"]]
            for j,value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if j==0:
                    item.setData(Qt.ItemDataRole.UserRole,(r["pid"],r["created"]))
                self.table.setItem(i,j,item)
            if identity == (r["pid"],r["created"]):
                self.table.selectRow(i)
        self.table.setUpdatesEnabled(True)

    def process_action(self, action):
        items = self.table.selectedItems()
        if not items:
            QMessageBox.information(self,"Select process","Select a process first.")
            return
        row = items[0].row()
        pid, created = self.table.item(row,0).data(Qt.ItemDataRole.UserRole)
        name = self.table.item(row,1).text()
        reply = QMessageBox.question(self,"Confirm process action",
            f"{action.replace('_',' ').title()} {name} (PID {pid})? This may disrupt applications or unsaved work.",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            act(pid,created,action)
            self.statusBar().showMessage(f"Requested {action} for PID {pid}",5000)
            self.refresh_processes()
        except (psutil.Error, OSError, ValueError) as exc:
            QMessageBox.warning(self,"Action refused",str(exc))

    def intelligence_page(self):
        w, layout = self.page("Machine learning intelligence")
        self.ml_info = QLabel("Collect at least 150 samples; train with normal and busy workloads.")
        self.ml_info.setWordWrap(True)
        layout.addWidget(self.ml_info)
        self.train_button = QPushButton("Train models from local history")
        self.train_button.clicked.connect(self.start_training)
        layout.addWidget(self.train_button)
        self.forecast = QLabel("Forecast unavailable — train models first.")
        self.forecast.setStyleSheet("font-size:20px;font-weight:700;")
        self.forecast.setWordWrap(True)
        layout.addWidget(self.forecast)
        self.metrics = QLabel("No evaluation yet.")
        self.metrics.setWordWrap(True)
        layout.addWidget(self.metrics)
        self.advice = QLabel("")
        self.advice.setWordWrap(True)
        layout.addWidget(self.advice)
        layout.addStretch()
        self.tabs.addTab(w,"Intelligence")

    def start_training(self):
        if self.future is not None:
            return
        rows = self.store.recent()
        self.train_button.setEnabled(False)
        self.metrics.setText("Training Random Forest and Isolation Forest…")
        self.future = self.executor.submit(train,rows)

    def check_training(self):
        if self.future is None or not self.future.done():
            return
        try:
            self.models = self.future.result()
            m = self.models.metrics
            self.metrics.setText(f"Chronological holdout: {m['training']} training / {m['test']} test windows\n"
                f"CPU MAE: {m['cpu_mae']:.2f} percentage points (baseline {m['cpu_baseline']:.2f})\n"
                f"RAM MAE: {m['ram_mae']:.2f} percentage points (baseline {m['ram_baseline']:.2f})\n"
                "Lower MAE is better. Anomaly flags are not diagnoses.")
            self.update_prediction()
        except Exception as exc:
            self.metrics.setText(f"Training failed: {exc}")
        finally:
            self.future = None
            self.train_button.setEnabled(True)

    def history_page(self):
        w, layout = self.page("Local telemetry history")
        self.count = QLabel("")
        layout.addWidget(self.count)
        b = QPushButton("Export history as CSV")
        b.clicked.connect(self.export)
        layout.addWidget(b)
        self.history_table = QTableWidget(0,5)
        self.history_table.setHorizontalHeaderLabels(["Time","CPU %","RAM %","Swap %","Processes"])
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.history_table,1)
        self.tabs.addTab(w,"History")

    def export(self):
        path,_ = QFileDialog.getSaveFileName(self,"Export local history","lirms_history.csv","CSV (*.csv)")
        if path:
            try:
                self.store.export(path)
                self.statusBar().showMessage("CSV exported",5000)
            except OSError as exc:
                QMessageBox.warning(self,"Export failed",str(exc))

    def sample(self):
        try:
            s = self.monitor.sample()
            self.store.add(s)
            self.snapshot = s
            self.history.append(s.values())
            vals = {"CPU":f"{s.cpu:.1f}%","RAM":f"{s.ram:.1f}%","Swap":f"{s.swap:.1f}%",
                    "Root disk":f"{s.disk:.1f}%","Processes":str(s.processes),"Load (1m)":f"{s.load:.2f}",
                    "CPU temperature":f"{s.temp:.1f} °C" if s.temp is not None else "Unavailable",
                    "Battery":f"{s.battery:.0f}%" if s.battery is not None else "Unavailable",
                    "Network RX/TX":f"{s.rx_kbps:.0f} / {s.tx_kbps:.0f} KiB/s",
                    "Disk read/write":f"{s.read_kbps:.0f} / {s.write_kbps:.0f} KiB/s"}
            for key,value in vals.items():
                self.cards[key].setText(value)
            self.cpu_line.setData([r["cpu"] for r in self.history])
            self.ram_line.setData([r["ram"] for r in self.history])
            count = self.store.count()
            self.count.setText(f"{count} samples stored locally. Displaying latest 30.\n{self.store.path}")
            self.ml_info.setText(f"{count} local samples. Minimum 150; collect varied workloads for better training.")
            rows = list(reversed(list(self.history)[-30:]))
            self.history_table.setRowCount(len(rows))
            for i,r in enumerate(rows):
                for j,v in enumerate([datetime.fromtimestamp(r["ts"]).strftime("%m-%d %H:%M:%S"),
                    f'{r["cpu"]:.1f}',f'{r["ram"]:.1f}',f'{r["swap"]:.1f}',str(int(r["processes"]))]):
                    self.history_table.setItem(i,j,QTableWidgetItem(v))
            self.update_prediction()
            self.statusBar().showMessage("Live • local data only")
        except Exception as exc:
            self.statusBar().showMessage(f"Sampling error: {exc}")

    def update_prediction(self):
        if self.snapshot is None:
            return
        prediction = self.models.predict(list(self.history)) if self.models else None
        if prediction:
            self.forecast.setText(f"60-second forecast: CPU {prediction['cpu']:.1f}%  |  RAM {prediction['ram']:.1f}%\n"
                f"Anomaly: {'Unusual' if prediction['anomaly'] else 'Normal'}")
        elif self.models:
            self.forecast.setText("Waiting for six consecutive samples.")
        messages = recommendations(self.snapshot,prediction)
        self.warning.setText("\n".join(messages))
        self.advice.setText("\n".join(messages))

    def closeEvent(self, event):
        self.sample_timer.stop()
        self.process_timer.stop()
        self.poll.stop()
        self.executor.shutdown(wait=False,cancel_futures=True)
        self.store.close()
        super().closeEvent(event)
