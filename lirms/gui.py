"""Qt desktop interface. Training runs outside the GUI thread."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import psutil
import pyqtgraph as pg
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QLabel, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem,
    QLineEdit, QHeaderView, QMessageBox, QFileDialog, QFrame, QProgressBar, QScrollArea)
from lirms.monitor import Monitor
from lirms.storage import Store
from lirms.processes import ProcessManager, act
from lirms.intelligence import train, recommendations, MIN_ROWS

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LIRMS | Linux Resource Intelligence")
        self.resize(1240, 820)
        self.setMinimumSize(880, 620)
        self.monitor, self.store, self.pm = Monitor(), Store(), ProcessManager()
        self.history = deque(self.store.recent(360), maxlen=360)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future, self.models, self.snapshot = None, None, None
        self.last_learning_count = None
        self.learning_failed = False
        self.process_rows = []
        self.tabs = QTabWidget()
        shell = QWidget()
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(18, 14, 18, 12)
        shell_layout.setSpacing(12)
        brand = QHBoxLayout()
        title = QLabel("LIRMS  /  Resource intelligence")
        title.setStyleSheet("font-size:20px;font-weight:700;color:#f1f5f9;")
        self.live_badge = QLabel("●  INITIALIZING")
        self.live_badge.setStyleSheet("color:#5eead4;font-weight:600;font-size:11px;")
        brand.addWidget(title)
        brand.addStretch()
        brand.addWidget(self.live_badge)
        shell_layout.addLayout(brand)
        self.tabs.setDocumentMode(True)
        shell_layout.addWidget(self.tabs, 1)
        self.setCentralWidget(shell)
        self.setStyleSheet("""
        QMainWindow, QWidget {background:#0c1424;color:#e5edf7;font-size:13px;}
        QLabel {background:transparent;}
        QFrame#card {background:#152237;border:1px solid #25364f;border-radius:12px;}
        QFrame#panel {background:#101d30;border:1px solid #25364f;border-radius:12px;}
        QPushButton {background:#285ad7;color:#ffffff;border:0;border-radius:8px;padding:10px 15px;font-weight:600;}
        QPushButton:hover {background:#3470ed;}
        QPushButton:disabled {background:#23334b;color:#8594aa;}
        QLineEdit,QTableWidget {background:#101d30;border:1px solid #25364f;border-radius:7px;padding:6px;selection-background-color:#27496e;}
        QTableWidget {alternate-background-color:#152237;gridline-color:#203149;}
        QHeaderView::section {background:#1c2c43;color:#b7c7dd;padding:9px;border:0;font-weight:600;}
        QTabBar::tab {background:#142135;color:#9fb1c9;padding:11px 22px;margin-right:4px;border-radius:7px;}
        QTabBar::tab:selected {background:#234477;color:#ffffff;}
        QTabWidget::pane {border:0;}
        QProgressBar {background:#26364d;border:0;border-radius:4px;height:7px;text-align:center;}
        QProgressBar::chunk {background:#4f9cf9;border-radius:4px;}
        QScrollArea {border:0;}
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

    def subtitle(self, text):
        label = QLabel(text)
        label.setStyleSheet("color:#99aec7;font-size:12px;")
        label.setWordWrap(True)
        return label

    def metric_card(self, title, accent="#e5edf7", bar=False):
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(13, 10, 13, 10)
        box.setSpacing(5)
        box.addWidget(self.subtitle(title))
        value = QLabel("—")
        value.setStyleSheet(f"font-size:20px;font-weight:700;color:{accent};")
        box.addWidget(value)
        progress = None
        if bar:
            progress = QProgressBar()
            progress.setRange(0, 100)
            progress.setTextVisible(False)
            progress.setFixedHeight(5)
            progress.setStyleSheet(f"QProgressBar::chunk {{background:{accent};border-radius:2px;}}")
            box.addWidget(progress)
        return card, value, progress

    def dashboard(self):
        w, layout = self.page("System overview")
        layout.addWidget(self.subtitle("Real-time Linux telemetry • updates every 5 seconds"))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.cards, self.bars = {}, {}
        entries = [("CPU", "#60a5fa"), ("RAM", "#34d399"), ("Swap", "#a78bfa"),
                   ("Root disk", "#fbbf24"), ("Battery", "#2dd4bf"),
                   ("Processes", "#e5edf7"), ("Load (1m)", "#e5edf7"),
                   ("CPU temperature", "#e5edf7"), ("Network RX/TX", "#e5edf7"),
                   ("Disk read/write", "#e5edf7")]
        for i, (key, accent) in enumerate(entries):
            card, value, progress = self.metric_card(key, accent, i < 5)
            self.cards[key] = value
            if progress is not None:
                self.bars[key] = progress
            grid.addWidget(card, i//5, i%5)
            grid.setColumnStretch(i%5, 1)
        layout.addLayout(grid)
        panel = QFrame()
        panel.setObjectName("panel")
        chart_layout = QVBoxLayout(panel)
        chart_layout.setContentsMargins(14, 12, 14, 12)
        headline = QHBoxLayout()
        heading = QLabel("Resource timeline")
        heading.setStyleSheet("font-size:17px;font-weight:700;")
        self.overview_forecast = QLabel("FORECAST  /  Collecting data")
        self.overview_forecast.setStyleSheet("color:#c4b5fd;font-weight:600;")
        headline.addWidget(heading)
        headline.addStretch()
        headline.addWidget(self.overview_forecast)
        chart_layout.addLayout(headline)
        chart_layout.addWidget(self.subtitle("Measured last 60 s  |  NOW  |  Predicted next 60 s (dashed lines)"))
        self.chart = pg.PlotWidget(background="#101d30")
        self.chart.setMinimumHeight(190)
        self.chart.setLabel("left", "Usage", units="%")
        self.chart.setLabel("bottom", "Seconds relative to latest reading")
        self.chart.showGrid(x=True, y=True, alpha=.15)
        plot = self.chart.getPlotItem()
        plot.setMouseEnabled(x=False, y=False)
        plot.hideButtons()
        plot.setMenuEnabled(False)
        plot.disableAutoRange()
        plot.setXRange(-60, 60, padding=0)
        plot.setYRange(0, 100, padding=0)
        plot.getAxis("bottom").enableAutoSIPrefix(False)
        plot.getAxis("bottom").setTicks([[(-60,"−60"),(-30,"−30"),(0,"NOW"),(30,"+30"),(60,"+60")]])
        region = pg.LinearRegionItem(values=(0,60), movable=False, brush=pg.mkBrush(115,92,220,18), pen=pg.mkPen(None))
        region.setZValue(-10)
        plot.addItem(region, ignoreBounds=True)
        plot.addItem(pg.InfiniteLine(pos=0, angle=90, movable=False, pen=pg.mkPen("#62748d", width=1)), ignoreBounds=True)
        self.chart.addLegend(offset=(10, 10))
        self.cpu_line = self.chart.plot(pen=pg.mkPen("#60a5fa", width=2.5), name="CPU actual", symbol="o", symbolSize=4, symbolBrush="#60a5fa", symbolPen=None)
        self.ram_line = self.chart.plot(pen=pg.mkPen("#34d399", width=2.5), name="RAM actual", symbol="o", symbolSize=4, symbolBrush="#34d399", symbolPen=None)
        self.cpu_future = self.chart.plot(pen=pg.mkPen("#60a5fa", width=2, style=Qt.PenStyle.DashLine), name="CPU forecast")
        self.ram_future = self.chart.plot(pen=pg.mkPen("#34d399", width=2, style=Qt.PenStyle.DashLine), name="RAM forecast")
        chart_layout.addWidget(self.chart, 1)
        layout.addWidget(panel, 1)
        self.warning = QLabel("Collecting data…")
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("background:#152237;border:1px solid #25364f;border-radius:8px;padding:9px;color:#cbd9ea;")
        layout.addWidget(self.warning)
        self.tabs.addTab(w,"Overview")

    def redraw_timeline(self, prediction):
        latest = self.snapshot.ts
        rows = []
        for row in reversed(self.history):
            if latest-row["ts"] > 60 or (rows and rows[-1]["ts"]-row["ts"] > 8):
                break
            rows.append(row)
        rows.reverse()
        x = [r["ts"]-latest for r in rows]
        self.cpu_line.setData(x, [r["cpu"] for r in rows])
        self.ram_line.setData(x, [r["ram"] for r in rows])
        if prediction:
            future_x = [0] + prediction["seconds"]
            self.cpu_future.setData(future_x, [self.snapshot.cpu] + prediction["cpu_curve"])
            self.ram_future.setData(future_x, [self.snapshot.ram] + prediction["ram_curve"])
            self.overview_forecast.setText(f"+60 s   CPU {prediction['cpu']:.1f}%   /   RAM {prediction['ram']:.1f}%")
        else:
            self.cpu_future.setData([], [])
            self.ram_future.setData([], [])
            self.overview_forecast.setText("FORECAST  /  Preparing predictions" if self.future is not None else "FORECAST  /  Collecting continuous data")
        self.chart.getPlotItem().setRange(xRange=(-60,60), yRange=(0,100), padding=0, disableAutoRange=True)

    def process_page(self):
        w, layout = self.page("Process manager")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by process name, PID or owner")
        self.search.textChanged.connect(self.render_processes)
        layout.addWidget(self.search)
        self.table = QTableWidget(0,7)
        self.table.setHorizontalHeaderLabels(["PID","Name","CPU %","RAM MiB","State","Nice","Owner"])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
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
        layout.addWidget(self.subtitle("Random Forest • 12 forecast steps  /  Isolation Forest • anomaly detection"))
        data_panel = QFrame()
        data_panel.setObjectName("panel")
        data_box = QVBoxLayout(data_panel)
        data_box.setContentsMargins(14, 12, 14, 12)
        self.ml_info = QLabel("Learning automatically from local resource history.")
        self.ml_info.setWordWrap(True)
        data_box.addWidget(self.ml_info)
        self.training_progress = QProgressBar()
        self.training_progress.setRange(0, MIN_ROWS)
        self.training_progress.setTextVisible(False)
        data_box.addWidget(self.training_progress)
        self.learning_status = self.subtitle("Collecting system readings automatically. No action required.")
        data_box.addWidget(self.learning_status)
        layout.addWidget(data_panel)
        grid = QGridLayout()
        self.ml_cards = {}
        for i, (key, accent) in enumerate((("CPU in +60 s","#60a5fa"),("RAM in +60 s","#34d399"),("Anomaly status","#c4b5fd"))):
            card, value, _ = self.metric_card(key, accent)
            self.ml_cards[key] = value
            grid.addWidget(card,0,i)
            grid.setColumnStretch(i,1)
        layout.addLayout(grid)
        self.forecast = self.subtitle("Predictions will appear automatically when enough data is available.")
        layout.addWidget(self.forecast)
        evaluation = QFrame()
        evaluation.setObjectName("panel")
        eval_box = QVBoxLayout(evaluation)
        eval_box.setContentsMargins(14,12,14,12)
        title = QLabel("Forecast validation  /  60-second horizon")
        title.setStyleSheet("font-size:17px;font-weight:700;")
        eval_box.addWidget(title)
        self.metrics = QLabel("Evaluation will appear automatically.")
        self.metrics.setWordWrap(True)
        eval_box.addWidget(self.metrics)
        self.eval_table = QTableWidget(2,4)
        self.eval_table.setHorizontalHeaderLabels(["Resource","Model MAE","Baseline MAE","Comparison"])
        self.eval_table.verticalHeader().hide()
        self.eval_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.eval_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.eval_table.setMinimumHeight(110)
        self.eval_table.setMaximumHeight(135)
        for i, key in enumerate(("CPU","RAM")):
            for j, val in enumerate((key,"—","—","Pending")):
                self.eval_table.setItem(i,j,QTableWidgetItem(val))
        eval_box.addWidget(self.eval_table)
        eval_box.addWidget(self.subtitle("MAE = average absolute prediction error in percentage points. Baseline = current reading held constant. Lower is better."))
        layout.addWidget(evaluation)
        self.advice = QLabel("")
        self.advice.setWordWrap(True)
        self.advice.setStyleSheet("background:#152237;border-radius:8px;padding:10px;color:#cbd9ea;")
        layout.addWidget(self.advice)
        layout.addStretch()
        self.tabs.addTab(w,"Intelligence")

    def maybe_learn(self, count):
        # First fit at 150 samples, retry after 12 new samples if history
        # is fragmented, and refresh successful models every 300 samples.
        if self.future is not None or count < MIN_ROWS:
            return
        interval = 12 if self.learning_failed else 300
        if self.last_learning_count is not None and count - self.last_learning_count < interval:
            return
        rows = self.store.recent()
        self.last_learning_count = count
        self.learning_status.setText("Updating predictions in the background…" if self.models else "Preparing first predictions in the background…")
        self.future = self.executor.submit(train, rows)

    def check_training(self):
        if self.future is None or not self.future.done():
            return
        try:
            self.models = self.future.result()
            self.learning_failed = False
            self.learning_status.setText("Predictions active • automatically refreshed as new readings accumulate.")
            m = self.models.metrics
            self.metrics.setText(f"Chronological holdout: {m['training']} training / {m['test']} test windows")
            for i,key in enumerate(("cpu","ram")):
                error, baseline = m[key+"_mae"], m[key+"_baseline"]
                comparison = "Beats baseline" if error < baseline else ("Matches baseline" if error == baseline else "Worse than baseline")
                for j, value in enumerate((f"{error:.2f} pp",f"{baseline:.2f} pp",comparison),1):
                    self.eval_table.setItem(i,j,QTableWidgetItem(value))
            self.update_prediction()
        except Exception as exc:
            self.learning_failed = True
            self.learning_status.setText("Waiting for more usable history. Predictions will update automatically.")
            if self.models is None:
                self.metrics.setText("Evaluation pending: " + str(exc))
            self.statusBar().showMessage(f"Background learning: {exc}", 5000)
        finally:
            self.future = None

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
            for key, value in {"CPU":s.cpu,"RAM":s.ram,"Swap":s.swap,"Root disk":s.disk,"Battery":s.battery}.items():
                self.bars[key].setValue(int(value) if value is not None else 0)
                self.bars[key].setVisible(value is not None)
            count = self.store.count()
            self.count.setText(f"{count} samples stored locally. Displaying latest 30.\n{self.store.path}")
            self.training_progress.setValue(min(count, MIN_ROWS))
            remaining = max(0, MIN_ROWS-count)
            self.ml_info.setText(f"{count} local readings • {remaining} more needed for predictions" if remaining else f"{count} local readings • automatic learning enabled")
            self.maybe_learn(count)
            self.live_badge.setText(f"●  LIVE   {datetime.fromtimestamp(s.ts).strftime('%H:%M:%S')}")
            rows = list(reversed(list(self.history)[-30:]))
            self.history_table.setRowCount(len(rows))
            for i,r in enumerate(rows):
                for j,v in enumerate([datetime.fromtimestamp(r["ts"]).strftime("%m-%d %H:%M:%S"),
                    f'{r["cpu"]:.1f}',f'{r["ram"]:.1f}',f'{r["swap"]:.1f}',str(int(r["processes"]))]):
                    self.history_table.setItem(i,j,QTableWidgetItem(v))
            self.update_prediction()
            self.statusBar().showMessage("Live • local data only")
        except Exception as exc:
            self.live_badge.setText("●  SAMPLING ERROR")
            self.statusBar().showMessage(f"Sampling error: {exc}")

    def update_prediction(self):
        if self.snapshot is None:
            return
        prediction = self.models.predict(list(self.history)) if self.models else None
        self.redraw_timeline(prediction)
        if prediction:
            self.ml_cards["CPU in +60 s"].setText(f"{prediction['cpu']:.1f}%")
            self.ml_cards["RAM in +60 s"].setText(f"{prediction['ram']:.1f}%")
            self.ml_cards["Anomaly status"].setText("Unusual" if prediction["anomaly"] else "Normal")
            self.forecast.setText("12 model-estimated points at 5-second intervals. See Overview for the forecast chart.")
        else:
            for value in self.ml_cards.values():
                value.setText("—")
            self.forecast.setText("Waiting for six consecutive readings." if self.models else "Predictions appear automatically after sufficient continuous history.")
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
