/* 가짜 카카오 지도 SDK (2026-12-16) - 서버 계산(⚡ 이 사건만 지금 계산 전용)에서만 씀.
   앱은 시작할 때 카카오 지도 SDK가 불러와져야 지도를 만들고 물건 목록을 읽음. 서버(GitHub 실행 환경)에서 카카오 연결이 시간 초과로 막히면 계산을 시작조차 못 해서,
   계산에 필요 없는 지도 그리기 부분만 흉내 낸 껍데기로 대신함(계산·거리·좌표는 앱 자체 코드와 저장된 좌표를 쓰고 카카오 값은 쓰지 않음).
   주소→좌표·좌표→행정구역 조회는 항상 '결과 없음'으로 응답 - 좌표가 이미 저장된 물건만 계산하고 새로 찾지 않음. 주 1회 전체 계산은 진짜 SDK를 씀 */
(function () {
  function LatLng(lat, lng) { this._lat = +lat; this._lng = +lng; }
  LatLng.prototype.getLat = function () { return this._lat; };
  LatLng.prototype.getLng = function () { return this._lng; };
  LatLng.prototype.equals = function (o) { return !!o && o._lat === this._lat && o._lng === this._lng; };
  LatLng.prototype.toString = function () { return '(' + this._lat + ', ' + this._lng + ')'; };
  function Bounds(c, d) { this._c = c; this._d = d || 0.05; }
  Bounds.prototype.getSouthWest = function () { return new LatLng(this._c.getLat() - this._d, this._c.getLng() - this._d); };
  Bounds.prototype.getNorthEast = function () { return new LatLng(this._c.getLat() + this._d, this._c.getLng() + this._d); };
  Bounds.prototype.contain = function () { return true; };
  Bounds.prototype.extend = function () {};
  Bounds.prototype.isEmpty = function () { return false; };
  var noop = function () {};
  // 알 수 없는 메서드는 아무 일도 안 하는 함수로 응답(지도에 그리는 기능 전반)
  function loose(obj) { return new Proxy(obj, { get: function (t, k) { if (k in t) return t[k]; if (typeof k === 'symbol' || k === 'then') return undefined; return noop; } }); }
  function Map(el, opt) { this._el = el; this._c = (opt && opt.center) || new LatLng(37.5665, 126.978); this._lv = (opt && opt.level) || 7; return loose(this); }
  Map.prototype.getCenter = function () { return this._c; };
  Map.prototype.setCenter = function (c) { this._c = c; };
  Map.prototype.panTo = function (c) { this._c = c; };
  Map.prototype.getLevel = function () { return this._lv; };
  Map.prototype.setLevel = function (l) { this._lv = l; };
  Map.prototype.getBounds = function () { return new Bounds(this._c, 0.02 * Math.pow(2, Math.max(0, this._lv - 5))); };
  function Overlay(opt) { this._o = opt || {}; return loose(this); }
  Overlay.prototype.getPosition = function () { return this._o.position; };
  Overlay.prototype.getContent = function () { return this._o.content; };
  Overlay.prototype.getMap = function () { return this._o.map || null; };
  function Shape(opt) { this._o = opt || {}; return loose(this); }
  var cb0 = function (a, cb) { try { cb([], 'ZERO_RESULT'); } catch (e) {} };
  var kakao = { maps: loose({
    load: function (cb) { cb(); },
    LatLng: LatLng, LatLngBounds: Bounds, Map: Map, Marker: Overlay, CustomOverlay: Overlay, InfoWindow: Overlay, Circle: Shape, Polygon: Shape, Polyline: Shape, Rectangle: Shape,
    Point: function (x, y) { this.x = x; this.y = y; }, Size: function (w, h) { this.width = w; this.height = h; },
    event: { addListener: noop, removeListener: noop, trigger: noop, preventMap: noop },
    ControlPosition: { TOPRIGHT: 1, RIGHT: 2, BOTTOMRIGHT: 3, LEFT: 4, TOPLEFT: 5 }, MapTypeId: { ROADMAP: 1, SKYVIEW: 2, HYBRID: 3 },
    services: {
      Status: { OK: 'OK', ZERO_RESULT: 'ZERO_RESULT', ERROR: 'ERROR' }, SortBy: { ACCURACY: 'accuracy', DISTANCE: 'distance' },
      Geocoder: function () { this.addressSearch = cb0; this.coord2RegionCode = function (lng, lat, cb) { try { cb([], 'ERROR'); } catch (e) {} }; this.coord2Address = function (lng, lat, cb) { try { cb([], 'ERROR'); } catch (e) {} }; },
      Places: function () { this.keywordSearch = cb0; this.categorySearch = cb0; }
    }
  }) };
  window.kakao = kakao;
  window.__kakaoStub = true;
})();
