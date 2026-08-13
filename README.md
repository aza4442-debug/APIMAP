# OpenStreetMap 거리 측정 앱

PyQt5 GUI에서 출발지와 도착지를 Nominatim으로 조회한 뒤, 선택한 두 좌표 사이의 직선거리(대권거리)를 계산합니다. **지도에서 보기**를 누르면 두 지점이 설정된 OpenStreetMap 길찾기 화면이 기본 브라우저에서 열립니다.

## 실행

```powershell
python -m pip install -r requirements.txt
python main.py
```

브라우저용 로컬 사이트는 다음처럼 실행합니다.

```powershell
python web_app.py
```

브라우저에서 http://127.0.0.1:8000 으로 접속합니다.

## 사용 방법

1. 출발지를 입력하고 `조회`를 누릅니다.
2. 검색 결과 목록에서 정확한 장소를 선택합니다.
3. 도착지도 같은 방식으로 선택합니다.
4. `거리 계산`을 누릅니다.
5. 필요하면 `지도에서 보기` 링크를 누릅니다.

## 거리와 API 안내

- 앱에 표시되는 거리는 지구 곡률을 반영한 두 좌표 사이의 **직선거리**입니다. 도로 주행거리는 지도에서 보기 화면의 경로 결과를 확인하세요.
- 공개 Nominatim 서버 정책에 맞춰 자동완성을 사용하지 않고, 요청을 초당 1회 이하로 제한하며, 같은 검색어는 실행 중 메모리에 캐시합니다.
- 공개 서버는 소규모·사용자 직접 검색 용도입니다. 상용 또는 다사용자 서비스라면 자체 Nominatim 서버나 제공업체를 사용하세요.
- API 주소와 식별용 User-Agent는 `main.py` 상단의 `NOMINATIM_URL`, `USER_AGENT`에서 변경할 수 있습니다.
- 사용 정책: https://operations.osmfoundation.org/policies/nominatim/
