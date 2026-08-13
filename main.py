import json
import math
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from PyQt5.QtCore import QObject, QThread, Qt, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QFont
from PyQt5.QtCore import QUrl
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "PyQt-OSM-Distance-App/1.0 (educational desktop app)"


@dataclass(frozen=True)
class Place:
    name: str
    latitude: float
    longitude: float


class NominatimClient:
    """Small, rate-limited Nominatim client with an in-memory cache."""

    def __init__(self):
        self._cache = {}
        self._lock = threading.Lock()
        self._last_request = 0.0

    def search(self, query):
        key = query.strip().casefold()
        if key in self._cache:
            return self._cache[key]

        # The public Nominatim service permits at most one request per second.
        with self._lock:
            wait = 1.0 - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)

            params = urllib.parse.urlencode(
                {
                    "q": query,
                    "format": "jsonv2",
                    "limit": 5,
                    "accept-language": "ko",
                }
            )
            request = urllib.request.Request(
                f"{NOMINATIM_URL}?{params}",
                headers={"User-Agent": USER_AGENT},
            )
            try:
                with urllib.request.urlopen(request, timeout=12) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            finally:
                self._last_request = time.monotonic()

        places = [
            Place(item["display_name"], float(item["lat"]), float(item["lon"]))
            for item in payload
        ]
        self._cache[key] = places
        return places


class SearchWorker(QObject):
    succeeded = pyqtSignal(str, object)
    failed = pyqtSignal(str, str)
    finished = pyqtSignal()

    def __init__(self, client, field_name, query):
        super().__init__()
        self.client = client
        self.field_name = field_name
        self.query = query

    def run(self):
        try:
            self.succeeded.emit(self.field_name, self.client.search(self.query))
        except urllib.error.HTTPError as exc:
            self.failed.emit(self.field_name, f"서버 응답 오류 ({exc.code})")
        except urllib.error.URLError:
            self.failed.emit(self.field_name, "인터넷 연결을 확인해 주세요.")
        except Exception as exc:
            self.failed.emit(self.field_name, f"장소를 조회하지 못했습니다: {exc}")
        finally:
            self.finished.emit()


class LocationRow(QWidget):
    search_requested = pyqtSignal(str)

    def __init__(self, title, placeholder):
        super().__init__()
        self.selected_place = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        label = QLabel(title)
        label.setObjectName("fieldLabel")
        layout.addWidget(label)

        input_layout = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText(placeholder)
        self.input.setClearButtonEnabled(True)
        self.button = QPushButton("조회")
        self.button.setFixedWidth(82)
        input_layout.addWidget(self.input)
        input_layout.addWidget(self.button)
        layout.addLayout(input_layout)

        self.results = QComboBox()
        self.results.setVisible(False)
        self.results.setToolTip("검색 결과 중 정확한 장소를 선택하세요.")
        layout.addWidget(self.results)

        self.status = QLabel("장소를 입력한 뒤 조회해 주세요.")
        self.status.setObjectName("hint")
        layout.addWidget(self.status)

        self.button.clicked.connect(self._request_search)
        self.input.returnPressed.connect(self._request_search)
        self.input.textEdited.connect(self._invalidate)
        self.results.currentIndexChanged.connect(self._select_result)

    def _request_search(self):
        query = self.input.text().strip()
        if not query:
            self.status.setText("장소명을 입력해 주세요.")
            return
        self.search_requested.emit(query)

    def _invalidate(self):
        self.selected_place = None
        self.results.setVisible(False)
        self.status.setText("입력 내용이 바뀌었습니다. 다시 조회해 주세요.")

    def show_results(self, places):
        self.results.blockSignals(True)
        self.results.clear()
        for place in places:
            self.results.addItem(place.name, place)
        self.results.blockSignals(False)
        self.results.setVisible(True)
        self.results.setCurrentIndex(0)
        self._select_result(0)

    def _select_result(self, index):
        self.selected_place = self.results.itemData(index) if index >= 0 else None
        if self.selected_place:
            self.status.setText("✓ 실제 장소가 확인되었습니다.")

    def set_busy(self, busy):
        self.button.setDisabled(busy)
        self.input.setDisabled(busy)
        if busy:
            self.status.setText("OpenStreetMap에서 조회 중…")


class DistanceWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.client = NominatimClient()
        self._threads = set()
        self._map_url = None

        self.setWindowTitle("OpenStreetMap 거리 측정")
        self.setMinimumSize(610, 590)

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(34, 28, 34, 24)
        outer.setSpacing(18)

        title = QLabel("두 장소 사이 거리")
        title.setObjectName("title")
        subtitle = QLabel("OpenStreetMap에서 장소를 확인하고 두 좌표 사이의 직선거리를 계산합니다.")
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        outer.addWidget(title)
        outer.addWidget(subtitle)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(22, 22, 22, 22)
        card_layout.setSpacing(18)
        self.start_row = LocationRow("출발지", "예: 서울역")
        self.end_row = LocationRow("도착지", "예: 부산역")
        card_layout.addWidget(self.start_row)
        card_layout.addWidget(self.end_row)
        outer.addWidget(card)

        self.calculate_button = QPushButton("거리 계산")
        self.calculate_button.setObjectName("primaryButton")
        self.calculate_button.setMinimumHeight(46)
        outer.addWidget(self.calculate_button)

        result_card = QFrame()
        result_card.setObjectName("resultCard")
        result_layout = QVBoxLayout(result_card)
        result_layout.setAlignment(Qt.AlignCenter)
        result_layout.setSpacing(5)
        result_label = QLabel("총거리")
        result_label.setObjectName("resultLabel")
        self.distance_label = QLabel("— km")
        self.distance_label.setObjectName("distance")
        self.map_link = QLabel('<a href="#">지도에서 보기</a>')
        self.map_link.setObjectName("mapLink")
        self.map_link.setAlignment(Qt.AlignCenter)
        self.map_link.setVisible(False)
        result_layout.addWidget(result_label, alignment=Qt.AlignCenter)
        result_layout.addWidget(self.distance_label, alignment=Qt.AlignCenter)
        result_layout.addWidget(self.map_link, alignment=Qt.AlignCenter)
        outer.addWidget(result_card)

        attribution = QLabel(
            '장소 데이터 © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap 기여자</a> · '
            '<a href="https://operations.osmfoundation.org/policies/nominatim/">Nominatim 사용 정책</a>'
        )
        attribution.setOpenExternalLinks(True)
        attribution.setAlignment(Qt.AlignCenter)
        attribution.setObjectName("attribution")
        outer.addWidget(attribution)

        self.start_row.search_requested.connect(lambda q: self.search("start", q))
        self.end_row.search_requested.connect(lambda q: self.search("end", q))
        self.calculate_button.clicked.connect(self.calculate)
        self.map_link.linkActivated.connect(self.open_map)
        self._apply_style()

    def search(self, field_name, query):
        row = self.start_row if field_name == "start" else self.end_row
        row.set_busy(True)
        thread = QThread(self)
        worker = SearchWorker(self.client, field_name, query)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(self._search_succeeded)
        worker.failed.connect(self._search_failed)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda: self._threads.discard(thread))
        self._threads.add(thread)
        thread.start()

    def _search_succeeded(self, field_name, places):
        row = self.start_row if field_name == "start" else self.end_row
        row.set_busy(False)
        if places:
            row.show_results(places)
        else:
            row.selected_place = None
            row.results.setVisible(False)
            row.status.setText("검색 결과가 없습니다. 더 구체적으로 입력해 주세요.")

    def _search_failed(self, field_name, message):
        row = self.start_row if field_name == "start" else self.end_row
        row.set_busy(False)
        row.status.setText(message)

    @staticmethod
    def haversine_km(first, second):
        radius = 6371.0088
        lat1, lon1, lat2, lon2 = map(
            math.radians,
            [first.latitude, first.longitude, second.latitude, second.longitude],
        )
        dlat, dlon = lat2 - lat1, lon2 - lon1
        value = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))

    def calculate(self):
        start, end = self.start_row.selected_place, self.end_row.selected_place
        if not start or not end:
            QMessageBox.information(self, "장소 확인 필요", "출발지와 도착지를 모두 조회하고 검색 결과를 선택해 주세요.")
            return

        distance = self.haversine_km(start, end)
        self.distance_label.setText(f"{distance:,.2f} km")
        route = f"{start.latitude},{start.longitude};{end.latitude},{end.longitude}"
        self._map_url = "https://www.openstreetmap.org/directions?" + urllib.parse.urlencode(
            {"engine": "fossgis_osrm_car", "route": route}
        )
        self.map_link.setVisible(True)

    def open_map(self):
        if self._map_url:
            QDesktopServices.openUrl(QUrl(self._map_url))

    def _apply_style(self):
        self.setStyleSheet(
            """
            QMainWindow { background: #f4f7f6; }
            QLabel { color: #25332f; }
            QLabel#title { font-size: 25px; font-weight: 700; }
            QLabel#subtitle { color: #60706b; font-size: 13px; }
            QFrame#card { background: white; border: 1px solid #dce5e1; border-radius: 12px; }
            QLabel#fieldLabel { font-size: 14px; font-weight: 600; }
            QLabel#hint { color: #71807b; font-size: 11px; }
            QLineEdit, QComboBox { min-height: 36px; border: 1px solid #cbd8d3; border-radius: 7px; padding: 0 10px; background: white; }
            QLineEdit:focus, QComboBox:focus { border: 1px solid #16835d; }
            QPushButton { min-height: 36px; border: none; border-radius: 7px; background: #dfeae6; color: #174b3a; font-weight: 600; }
            QPushButton:hover { background: #d2e2dc; }
            QPushButton:disabled { color: #8a9994; background: #edf1f0; }
            QPushButton#primaryButton { background: #13795b; color: white; font-size: 15px; }
            QPushButton#primaryButton:hover { background: #0f684d; }
            QFrame#resultCard { background: #e9f5f0; border-radius: 12px; min-height: 112px; }
            QLabel#resultLabel { color: #60706b; font-size: 12px; }
            QLabel#distance { color: #105b45; font-size: 29px; font-weight: 700; }
            QLabel#mapLink { font-size: 13px; }
            QLabel#attribution { color: #798681; font-size: 10px; }
            """
        )


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont("Malgun Gothic", 10))
    window = DistanceWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
