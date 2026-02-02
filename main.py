import sys
import os
from PIL import Image, ExifTags
from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QLineEdit,
    QFileDialog, QMessageBox, QVBoxLayout, QHBoxLayout,
    QGridLayout, QGroupBox
)
from PyQt6.QtCore import Qt

# Domyślne foldery
DEFAULT_INPUT = os.path.join(os.getcwd(), "input")
DEFAULT_OUTPUT = os.path.join(os.getcwd(), "output")
os.makedirs(DEFAULT_INPUT, exist_ok=True)
os.makedirs(DEFAULT_OUTPUT, exist_ok=True)

def crop_images(input_folder, output_folder, left_crop, right_crop, top_crop, bottom_crop):
    if not os.path.exists(input_folder):
        QMessageBox.critical(None, "Błąd", f"Folder wejściowy '{input_folder}' nie istnieje.")
        return

    os.makedirs(output_folder, exist_ok=True)

    files = [f for f in os.listdir(input_folder) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]

    if not files:
        QMessageBox.information(None, "Informacja", f"Brak plików .jpg/.png w folderze '{input_folder}'.")
        return

    for filename in files:
        try:
            print(f"Przycinanie zdjęcia: {filename}")
            input_path = os.path.join(input_folder, filename)

            with Image.open(input_path) as img:
                for orientation in ExifTags.TAGS.keys():
                    if ExifTags.TAGS[orientation] == 'Orientation':
                        break

                exif = img._getexif()
                if exif:
                    orientation_value = exif.get(orientation)
                    if orientation_value == 3:
                        img = img.rotate(180, expand=True)
                    elif orientation_value == 6:
                        img = img.rotate(270, expand=True)
                    elif orientation_value == 8:
                        img = img.rotate(90, expand=True)

                width, height = img.size
                new_left = left_crop
                new_right = width - right_crop
                new_top = top_crop
                new_bottom = height - bottom_crop

                if new_right <= new_left or new_bottom <= new_top:
                    raise ValueError("Zbyt duże wartości przycięcia względem rozmiaru obrazu.")

                cropped_img = img.crop((new_left, new_top, new_right, new_bottom))
                output_path = os.path.join(output_folder, filename)
                cropped_img.save(output_path)

        except Exception as e:
            print(f"Błąd przetwarzania '{filename}': {e}")

    QMessageBox.information(None, "Sukces", "Przycinanie zakończone pomyślnie!")

class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Przycinanie zdjęć")
        self.resize(600, 420)

        main = QVBoxLayout(self)

        gb_paths = QGroupBox("Foldery")
        l_paths = QVBoxLayout()

        self.input_dir = QLineEdit(DEFAULT_INPUT)
        self.output_dir = QLineEdit(DEFAULT_OUTPUT)

        l_paths.addLayout(self._browse_row("Folder źródłowy:", self.input_dir))
        l_paths.addLayout(self._browse_row("Folder docelowy:", self.output_dir))

        gb_paths.setLayout(l_paths)
        main.addWidget(gb_paths)

        gb_crop = QGroupBox("Przycinanie (w pikselach)")
        grid = QGridLayout()

        self.top = QLineEdit("0")
        self.left = QLineEdit("0")
        self.right = QLineEdit("0")
        self.bottom = QLineEdit("0")

        for e in (self.top, self.left, self.right, self.bottom):
            e.setFixedWidth(60)
            e.setAlignment(Qt.AlignmentFlag.AlignCenter)

        grid.addWidget(self.top, 0, 1)
        grid.addWidget(self.left, 1, 0)
        grid.addWidget(QLabel("OBRAZ"), 1, 1, alignment=Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.right, 1, 2)
        grid.addWidget(self.bottom, 2, 1)

        gb_crop.setLayout(grid)
        main.addWidget(gb_crop)

        btn = QPushButton("Przytnij")
        btn.setStyleSheet("background-color: lightgreen; font-weight: bold")
        btn.clicked.connect(self.start_cropping)
        main.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def _browse_row(self, label, field):
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        row.addWidget(field)
        btn = QPushButton("Wybierz")
        btn.clicked.connect(lambda: field.setText(QFileDialog.getExistingDirectory(self)))
        row.addWidget(btn)
        return row

    def start_cropping(self):
        try:
            crop_images(
                self.input_dir.text(),
                self.output_dir.text(),
                int(self.left.text()),
                int(self.right.text()),
                int(self.top.text()),
                int(self.bottom.text())
            )
        except Exception as e:
            QMessageBox.critical(self, "Błąd", str(e))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
