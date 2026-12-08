"""Single place for the app's shared visual values (colours, spacing, sizes)."""
from PySide6.QtGui import QColor

# Box colours on the image
BODY_COLOR = QColor("#2f80ed")       # blue: body box
FACE_COLOR = QColor("#f2994a")       # orange: face box
SELECTED_COLOR = QColor("#27ae60")   # green: selected person
INCOMPLETE_COLOR = QColor("#eb5757") # red: person missing attributes
BOX_WIDTH = 2                        # cosmetic pen width in screen px
HANDLE_PX = 8                        # grab distance for resizing, screen px

# Status text colours
OK_TEXT = "#27ae60"
WARN_TEXT = "#eb5757"
MUTED_TEXT = "#828282"

# Layout spacing (multiples of 4)
SPACE_S = 4
SPACE_M = 8
SPACE_L = 16
SIDE_PANEL_WIDTH = 340
