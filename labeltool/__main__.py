import sys

from PySide6.QtWidgets import QApplication

from .start_window import StartWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Person Labeling Tool")
    w = StartWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
