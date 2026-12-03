import sys
import os
import json
import math
import base64
from io import BytesIO
from PIL import Image, ExifTags
from PyQt6.QtWidgets import QApplication, QMainWindow, QFileDialog
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtCore import QObject, pyqtSlot, QUrl

# Domyślne foldery
DEFAULT_INPUT = os.path.join(os.getcwd(), "input")
DEFAULT_OUTPUT = os.path.join(os.getcwd(), "output")
os.makedirs(DEFAULT_INPUT, exist_ok=True)
os.makedirs(DEFAULT_OUTPUT, exist_ok=True)


def load_oriented_image(image_path):
    """Wczytuje obraz i poprawia jego orientację na podstawie tagów EXIF."""
    img = Image.open(image_path)
    orientation_key = None
    for key, val in ExifTags.TAGS.items():
        if val == 'Orientation':
            orientation_key = key
            break

    if orientation_key and hasattr(img, '_getexif'):
        exif = img._getexif()
        if exif:
            orientation_value = exif.get(orientation_key)
            if orientation_value == 3:
                img = img.rotate(180, expand=True)
            elif orientation_value == 6:
                img = img.rotate(270, expand=True)
            elif orientation_value == 8:
                img = img.rotate(90, expand=True)
    return img


def process_single_image(img, left_crop, right_crop, top_crop, bottom_crop, angle_deg):
    """
    Przycina i prostuje (obraca) obraz.
    Dodatni kąt angle_deg oznacza obrót zdjęcia zgodnie z ruchem wskazówek zegara
    (czyli wyrównanie zawartości do obróconej ramki), a następnie wycięcie obszaru
    (left_crop, top_crop, width - right_crop, height - bottom_crop).
    """
    width, height = img.size
    new_left = left_crop
    new_right = width - right_crop
    new_top = top_crop
    new_bottom = height - bottom_crop

    if new_right <= new_left or new_bottom <= new_top:
        raise ValueError("Zbyt duże wartości przycięcia względem rozmiaru obrazu.")

    crop_w = new_right - new_left
    crop_h = new_bottom - new_top

    if abs(angle_deg) < 1e-4:
        return img.crop((new_left, new_top, new_right, new_bottom))

    # Środek wybranej ramki przycięcia w układzie oryginalnego obrazu
    cx = new_left + crop_w / 2.0
    cy = new_top + crop_h / 2.0

    # Obrót przeciwny do przechylenia ramki prostuje obraz względem ramki.
    # W PIL Image.rotate(theta) obraca przeciwnie do wskazówek zegara (CCW) dla dodatniego theta.
    # Gdy ramka w UI jest obrócona o +angle_deg (CW), chcemy obrócić obraz o -angle_deg (CCW -> czyli o +angle_deg CW? Nie:
    # jeśli horyzont na zdjęciu opada w prawo o +5 deg, użytkownik obraca ramkę o +5 deg CW, aby dopasować ją do horyzontu.
    # Aby wyprostować horyzont do poziomu, obraz należy obrócić o -5 deg CW = +5 deg CCW!).
    theta_ccw = angle_deg
    rad = math.radians(theta_ccw)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    # Wypełnienie tła w razie wyjścia narożników poza obrys
    fill_color = (0, 0, 0, 0) if img.mode == "RGBA" else (0, 0, 0)
    rotated = img.rotate(theta_ccw, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=fill_color)

    # Przeliczenie współrzędnych środka (cx, cy) na układ po obrocie z expand=True
    orig_cx = width / 2.0
    orig_cy = height / 2.0
    rot_w, rot_h = rotated.size
    rot_cx = rot_w / 2.0
    rot_cy = rot_h / 2.0

    dx = cx - orig_cx
    dy = cy - orig_cy

    # Obrót wektora (dx, dy) w układzie ekranowym (Y w dół) o kąt CCW = theta_ccw:
    # x' = dx * cos(theta) + dy * sin(theta)
    # y' = -dx * sin(theta) + dy * cos(theta)
    new_cx = rot_cx + dx * cos_a + dy * sin_a
    new_cy = rot_cy - dx * sin_a + dy * cos_a

    final_left = int(round(new_cx - crop_w / 2.0))
    final_top = int(round(new_cy - crop_h / 2.0))
    final_right = final_left + int(round(crop_w))
    final_bottom = final_top + int(round(crop_h))

    return rotated.crop((final_left, final_top, final_right, final_bottom))


class Backend(QObject):
    def __init__(self, parent_window):
        super().__init__()
        self.window = parent_window

    @pyqtSlot(result=str)
    def get_initial_state(self):
        return json.dumps({
            "input_dir": DEFAULT_INPUT,
            "output_dir": DEFAULT_OUTPUT,
            "preview": self._get_first_image_data(DEFAULT_INPUT)
        })

    @pyqtSlot(str, result=str)
    def select_folder(self, current_path):
        start_dir = current_path if os.path.exists(current_path) else os.getcwd()
        folder = QFileDialog.getExistingDirectory(self.window, "Wybierz folder", start_dir)
        return folder if folder else current_path

    @pyqtSlot(str, result=str)
    def get_preview(self, input_folder):
        return json.dumps(self._get_first_image_data(input_folder))

    def _get_first_image_data(self, input_folder):
        if not input_folder or not os.path.exists(input_folder):
            return {"status": "error", "message": "Podany folder źródłowy nie istnieje."}

        try:
            files = sorted([
                f for f in os.listdir(input_folder)
                if f.lower().endswith(('.png', '.jpg', '.jpeg'))
            ])
        except Exception as e:
            return {"status": "error", "message": f"Błąd odczytu katalogu: {e}"}

        if not files:
            return {"status": "empty", "message": "Brak plików .jpg / .png w wybranym katalogu."}

        first_file = files[0]
        full_path = os.path.join(input_folder, first_file)

        try:
            with load_oriented_image(full_path) as img:
                orig_w, orig_h = img.size
                preview_img = img.convert("RGBA") if img.mode in ("RGBA", "P") else img.convert("RGB")
                buf = BytesIO()
                img_format = "PNG" if preview_img.mode == "RGBA" else "JPEG"
                preview_img.save(buf, format=img_format, quality=85)
                b64_data = base64.b64encode(buf.getvalue()).decode("utf-8")
                mime = "image/png" if img_format == "PNG" else "image/jpeg"

                return {
                    "status": "ok",
                    "filename": first_file,
                    "total_files": len(files),
                    "width": orig_w,
                    "height": orig_h,
                    "data_url": f"data:{mime};base64,{b64_data}"
                }
        except Exception as e:
            return {"status": "error", "message": f"Nie udało się wczytać podglądu ({first_file}): {e}"}

    @pyqtSlot(str, str, int, int, int, int, float, result=str)
    def crop_images(self, input_folder, output_folder, left_crop, right_crop, top_crop, bottom_crop, angle_deg):
        if not os.path.exists(input_folder):
            return json.dumps({
                "status": "error",
                "title": "Błąd",
                "message": f"Folder wejściowy '{input_folder}' nie istnieje."
            })

        if any(v < 0 for v in (left_crop, right_crop, top_crop, bottom_crop)):
            return json.dumps({
                "status": "error",
                "title": "Błąd",
                "message": "Wartości przycięcia nie mogą być ujemne."
            })

        os.makedirs(output_folder, exist_ok=True)
        files = [f for f in os.listdir(input_folder) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]

        if not files:
            return json.dumps({
                "status": "info",
                "title": "Informacja",
                "message": f"Brak plików .jpg/.png w folderze '{input_folder}'."
            })

        processed = 0
        errors = []

        for filename in files:
            try:
                print(f"Przycinanie zdjęcia: {filename} (kąt: {angle_deg}°)")
                input_path = os.path.join(input_folder, filename)

                with load_oriented_image(input_path) as img:
                    result_img = process_single_image(
                        img, left_crop, right_crop, top_crop, bottom_crop, angle_deg
                    )
                    output_path = os.path.join(output_folder, filename)
                    result_img.save(output_path)
                    processed += 1

            except Exception as e:
                err_msg = f"{filename}: {e}"
                print(f"Błąd przetwarzania '{filename}': {e}")
                errors.append(err_msg)

        if errors and processed == 0:
            return json.dumps({
                "status": "error",
                "title": "Błąd przetwarzania",
                "message": "Nie udało się przyciąć żadnego pliku.\n" + "\n".join(errors[:5])
            })
        elif errors:
            return json.dumps({
                "status": "warning",
                "title": "Zakończono z ostrzeżeniami",
                "message": f"Przycięto {processed} z {len(files)} zdjęć.\nBłędy:\n" + "\n".join(errors[:5])
            })

        return json.dumps({
            "status": "success",
            "title": "Sukces",
            "message": f"Przycinanie zakończone pomyślnie! Przetworzono plików: {processed}."
        })


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Przycinanie zdjęć — Edytor Wsadowy")

        self.webview = QWebEngineView(self)
        self.setCentralWidget(self.webview)

        self.channel = QWebChannel(self.webview.page())
        self.backend = Backend(self)
        self.channel.registerObject("backend", self.backend)
        self.webview.page().setWebChannel(self.channel)

        base_dir = os.path.dirname(os.path.abspath(__file__))
        html_path = os.path.join(base_dir, "ui", "index.html")
        self.webview.setUrl(QUrl.fromLocalFile(html_path))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    w.showMaximized()
    sys.exit(app.exec())
