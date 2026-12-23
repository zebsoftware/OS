import os
import sys

def main():
    if not sys.platform.startswith("linux"):
        raise SystemExit("LIRMS requires Linux.")
    if os.geteuid() == 0:
        raise SystemExit("Run LIRMS as your normal user, not root.")
    from PySide6.QtWidgets import QApplication
    from lirms.gui import MainWindow
    app = QApplication(sys.argv)
    app.setApplicationName("LIRMS")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
