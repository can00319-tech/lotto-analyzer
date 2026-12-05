"""Streamlit AppTest 기반 스모크 테스트.

실행:  python3 test_app.py
임시 데이터 폴더에서 실제 앱 app.py를 실행해 주요 화면과 기능을 검증합니다.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
APP = str(HERE / "app.py")

failures: list[str] = []

_APP_CACHE: dict = {}


def unit_app():
    """계산 함수·조합 생성기 단위 테스트용 app 모듈.

    실제 앱을 임시 데이터 폴더에서 불러와 데이터 파일을 건드리지 않는다.
    (Streamlit 실행 문맥이 없어 경고가 몇 줄 나오지만 계산은 그대로 동작한다.)
    """
    if "mod" in _APP_CACHE:
        return _APP_CACHE["mod"]
    import importlib

    tmp = Path(tempfile.mkdtemp(prefix="lotto-unit-"))
    (tmp / "data").mkdir()
    shutil.copy(HERE / "data" / "seed_draws.json", tmp / "data" / "seed_draws.json")
    keys = ("LOTTO_DATA_DIR", "LOTTO_NO_AUTOSYNC")
    old = {k: os.environ.get(k) for k in keys}
    os.environ["LOTTO_DATA_DIR"] = str(tmp / "data")
    os.environ["LOTTO_NO_AUTOSYNC"] = "1"
    try:
        mod = importlib.import_module("app")
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    _APP_CACHE["mod"] = mod
    return mod


def _draws_profile(app):
    draws = app.seed_draws()
    return draws, app.build_profile(app.build_frame(draws))


def test_section_rules():
    app = unit_app()
    assert app.section_counts([1, 10, 11, 20, 41]) == [2, 2, 0, 0, 1]
    assert app.section_counts([45]) == [0, 0, 0, 0, 1]
    assert app.section_index(40) == 3 and app.section_index(41) == 4
    assert app.max_section_count([1, 2, 3, 12, 22, 32]) == 3
    assert app.max_section_count([]) == 0
    # 1~6만 고르면 4개 구간이 빈다
    assert app.missing_section_count([1, 2, 3, 4, 5, 6]) == 4
    assert app.missing_section_count([1, 11, 21, 31, 41, 45]) == 0
    assert app.missing_section_count([1, 2, 21, 22, 41, 45]) == 2


def test_same_tail_rule():
    app = unit_app()
    assert app.max_same_tail([3, 13, 23, 24, 35, 45]) == 3
    assert app.max_same_tail([1, 2, 3, 4, 5, 6]) == 1
    # 끝수 0이 4개
    assert app.max_same_tail([10, 20, 30, 40, 5, 15]) == 4
    assert app.max_same_tail([]) == 0


def test_carryover_and_neighbor_rules():
    app = unit_app()
    prev = [6, 12, 16, 20, 32, 41]
    nums = [6, 11, 13, 17, 33, 45]
    assert app.carryover_numbers(nums, prev) == [6]
    assert app.carryover_count(nums, prev) == 1
    # 11·13은 12의 ±1, 17은 16+1, 33은 32+1
    assert app.neighbor_numbers(nums, prev) == [11, 13, 17, 33]
    assert app.neighbor_count(nums, prev) == 4
    # 이웃수는 이월수를 빼고 센다 (5·7은 6의 ±1)
    assert app.neighbor_numbers([5, 7], prev) == [5, 7]
    assert app.neighbor_count([6], prev) == 0
    # 44의 +1인 45는 이웃수이고, 1의 -1(0)은 범위 밖
    assert app.neighbor_numbers([2, 45], [1, 44]) == [2, 45]
    assert app.neighbor_numbers([1, 45], [1, 44]) == [45]
    assert app.carryover_count(nums, []) == 0
    assert app.neighbor_count(nums, []) == 0


def test_ac_value():
    app = unit_app()
    # 등차수열은 차이가 5종류뿐 → AC 0
    assert app.ac_value([1, 2, 3, 4, 5, 6]) == 0
    assert app.ac_value([5, 10, 15, 20, 25, 30]) == 0
    assert app.ac_value([1, 2, 3, 7, 8, 9]) == 2
    # 1253회 당첨번호 6·12·16·20·32·41
    assert app.ac_value([6, 12, 16, 20, 32, 41]) == 9
    # 차이 15종류가 모두 다르면 10
    assert app.ac_value([1, 2, 4, 8, 16, 32]) == 10
    assert app.ac_value([7]) == 0


def test_generate_combos_applies_new_rules():
    app = unit_app()
    draws, profile = _draws_profile(app)
    prev = draws[-1]["numbers"]
    combos, attempts, fails = app.generate_combos(
        count=10, fixed=[], excluded=[], odd_range=(0, 6), low_range=(0, 6),
        sum_range=(21, 255), max_consec=6, past_wins=set(), saved_sets=set(),
        profile=profile, exclude_past=False, exclude_saved=False,
        section_max=3, missing_max=2, tail_max=2,
        carry_range=(0, 2), neighbor_range=(0, 3), ac_range=(7, 10),
        prev_numbers=prev, rng=random.Random(20261205))
    assert len(combos) == 10, (attempts, fails)
    for c in combos:
        assert len(c) == 6 and len(set(c)) == 6 and c == sorted(c)
        assert app.max_section_count(c) <= 3
        assert app.missing_section_count(c) <= 2
        assert app.max_same_tail(c) <= 2
        assert 0 <= app.carryover_count(c, prev) <= 2
        assert 0 <= app.neighbor_count(c, prev) <= 3
        assert 7 <= app.ac_value(c) <= 10
    assert sum(fails.values()) > 0          # 탈락 사유가 집계된다
    assert len({tuple(c) for c in combos}) == 10


def test_generate_combos_defaults_are_backward_compatible():
    """새 규칙 인자를 생략해도 예전과 같이 동작(제한 없음)."""
    app = unit_app()
    draws, profile = _draws_profile(app)
    combos, attempts, _ = app.generate_combos(
        count=3, fixed=[7], excluded=[], odd_range=(2, 4), low_range=(2, 4),
        sum_range=(100, 175), max_consec=2, past_wins=set(), saved_sets=set(),
        profile=profile, rng=random.Random(7))
    assert len(combos) == 3, attempts
    assert all(7 in c for c in combos)


def test_generate_combos_rejects_impossible_fixed():
    app = unit_app()
    draws, profile = _draws_profile(app)
    prev = draws[-1]["numbers"]
    base = dict(count=1, excluded=[], odd_range=(0, 6), low_range=(0, 6),
                sum_range=(21, 255), max_consec=6, past_wins=set(),
                saved_sets=set(), profile=profile)
    try:
        app.generate_combos(fixed=[1, 2, 3, 4], section_max=3, **base)
    except ValueError as exc:
        assert "한 구간" in str(exc)
    else:
        raise AssertionError("고정수가 한 구간에 4개인데 오류가 나지 않았습니다")
    try:
        app.generate_combos(fixed=prev[:3], carry_range=(0, 1), prev_numbers=prev, **base)
    except ValueError as exc:
        assert "이월수" in str(exc)
    else:
        raise AssertionError("고정수 이월수가 최대보다 많은데 오류가 나지 않았습니다")


def test_filter_summary_handles_old_records():
    app = unit_app()
    assert app.filter_summary({}) == ""
    assert app.filter_summary(None) == ""
    assert app.filter_summary({"고정수": [7], "총합구간": [110, 170]}) == ""
    text = app.filter_summary({"구간최대": 3, "멸구간최대": 2, "끝수최대": 2,
                              "이월수": [0, 2], "이웃수": [0, 3], "AC값": [7, 10]})
    assert "구간≤3" in text and "AC 7~10" in text


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ✅ " if cond else "  ❌ ") + name + ("" if cond else f"  → {detail}"))
    if not cond:
        failures.append(name)


def sections_of(nums) -> list[int]:
    counts = [0] * 5
    for n in nums:
        counts[4 if n >= 41 else (n - 1) // 10] += 1
    return counts


def ac_of(nums) -> int:
    vals = sorted(nums)
    diffs = {vals[j] - vals[i] for i in range(len(vals)) for j in range(i + 1, len(vals))}
    return len(diffs) - (len(vals) - 1)


def make_env() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="lotto-test-"))
    (tmp / "data").mkdir()
    shutil.copy(HERE / "data" / "seed_draws.json", tmp / "data" / "seed_draws.json")
    os.environ["LOTTO_DATA_DIR"] = str(tmp / "data")
    os.environ["LOTTO_NO_AUTOSYNC"] = "1"   # 테스트는 네트워크에 의존하지 않는다
    return tmp


def new_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=90)
    at.run()
    return at


class FakeResp:
    """구글 시트 웹 앱 응답 대역(요청은 실제로 나가지 않는다)."""

    def __init__(self, payload: dict, status: int = 200) -> None:
        self._payload = payload
        self.status_code = status

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict:
        return self._payload


def seed_latest_round() -> int:
    """내장 시드의 마지막 회차(시드를 갱신해도 테스트가 따라가도록)."""
    payload = json.loads((HERE / "data" / "seed_draws.json").read_text(encoding="utf-8"))
    records = payload if isinstance(payload, list) else payload.get("draws") or []
    return max((r["drwNo"] for r in records), default=0)


def element_text(at: AppTest) -> str:
    """화면에 뜬 문구를 종류를 가리지 않고 한 문자열로 모은다."""
    parts = []
    for kind in ("caption", "markdown", "warning", "info", "success", "error", "text"):
        try:
            for el in at.get(kind):
                parts.append(str(getattr(el, "value", "") or ""))
        except Exception:
            continue
    return " ".join(parts)


def gsheet_test() -> None:
    """구글 시트 모드: 저장·조회·캐시·장애 대응을 가짜 웹 앱으로 검증."""
    import requests as _requests

    store = {"records": []}
    calls = {"get": 0, "post": 0}

    def fake_get(url, params=None, timeout=None, allow_redirects=True):
        calls["get"] += 1
        if (params or {}).get("token") != "test-token":
            return FakeResp({"ok": False, "error": "unauthorized"})
        return FakeResp({"ok": True, "count": len(store["records"]),
                          "records": json.loads(json.dumps(store["records"]))})

    def fake_post(url, json=None, timeout=None, allow_redirects=True):
        calls["post"] += 1
        body = json or {}
        if body.get("token") != "test-token":
            return FakeResp({"ok": False, "error": "unauthorized"})
        store["records"] = body.get("records") or []
        return FakeResp({"ok": True, "count": len(store["records"])})

    def fail_get(url, params=None, timeout=None, allow_redirects=True):
        calls["get"] += 1
        raise RuntimeError("network down")

    os.environ["GSHEET_WEBAPP_URL"] = "https://script.google.com/macros/s/test/exec"
    os.environ["GSHEET_TOKEN"] = "test-token"
    old_get, old_post = _requests.get, _requests.post
    _requests.get, _requests.post = fake_get, fake_post
    try:
        at = new_app()
        check("시트 모드 예외 없음", not at.exception, str(at.exception))
        text = element_text(at)
        check("'구글 시트 연동 중' 표시", "구글 시트 연동 중" in text, text[:160])

        at.button(key="gen_btn").click().run()
        check("시트 저장(POST) 1회", calls["post"] == 1, str(calls))
        check("시트에 5행 기록", len(store["records"]) == 5, f"{len(store['records'])}행")
        rec = store["records"][0] if store["records"] else {}
        check("행이 6개 열 형식", set(rec) == {"created_at", "target_round", "mode",
                                             "numbers", "score", "filters"}, str(sorted(rec)))
        check("행 번호 6개", len(rec.get("numbers") or []) == 6, str(rec.get("numbers")))

        gets = calls["get"]
        at.slider(key="sum_range").set_value((120, 180)).run()
        check("위젯 조작 시 캐시 사용(GET 호출 없음)", calls["get"] == gets,
              f"{gets} → {calls['get']}")

        at2 = new_app()
        metrics = {m.label: m.value for m in at2.metric}
        check("새 세션에서 시트 기록 5건 읽기", metrics.get("전체 기록") == "5건", str(metrics))

        _requests.get = fail_get
        at3 = new_app()
        check("연결 실패에도 앱 실행", not at3.exception, str(at3.exception))
        check("연결 실패 안내 표시", "연결에 문제가 있습니다" in element_text(at3),
              element_text(at3)[:200])
    finally:
        _requests.get, _requests.post = old_get, old_post
        os.environ.pop("GSHEET_WEBAPP_URL", None)
        os.environ.pop("GSHEET_TOKEN", None)


def main() -> int:
    env = make_env()
    data_dir = env / "data"
    print("임시 데이터 폴더:", data_dir)

    # 1) 첫 실행 – 시드에서 캐시 생성
    print("\n[1] 초기 로드")
    at = new_app()
    check("예외 없음", not at.exception, str(at.exception))
    cache = data_dir / "draws.json"
    check("캐시 파일 생성", cache.exists())
    draws = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else []
    check("회차 수 1,200 이상", len(draws) >= 1200, f"{len(draws)}회차")
    expected_latest = seed_latest_round()
    check(f"최신 회차 {expected_latest:,}",
          bool(draws) and draws[-1]["drwNo"] == expected_latest,
          str(draws[-1]["drwNo"] if draws else None))
    labels = [m.label for m in at.metric]
    check("최신 회차 지표 표시", "최신 회차" in labels, str(labels))
    check("탭 4개", len(at.tabs) == 4, str([t.label for t in at.tabs] if at.tabs else []))

    # 2) 통계 탭
    print("\n[2] 통계 화면")
    check("차트 4개 이상", len(at.get("vega_lite_chart")) >= 4,
          str(len(at.get("vega_lite_chart"))))
    check("데이터프레임 2개 이상", len(at.dataframe) >= 2, str(len(at.dataframe)))
    hot_df = at.dataframe[0].value
    check("핫 번호 10행", len(hot_df) == 10, str(len(hot_df)))
    check("콜드 번호 10행", len(at.dataframe[1].value) == 10, str(len(at.dataframe[1].value)))

    # 슬라이더 변경 후 재실행
    at.slider(key="hotcold_window").set_value(100).run()
    check("최근 N회 변경 후 예외 없음", not at.exception, str(at.exception))

    # 3) 조건 조합기
    print("\n[3] 조합 생성")
    at.multiselect[0].set_value([7]).run() if at.multiselect else None
    check("고정수 선택 후 예외 없음", not at.exception, str(at.exception))
    at.slider(key="sum_range").set_value((110, 170)).run()
    at.button(key="gen_btn").click().run()
    check("생성 후 예외 없음", not at.exception, str(at.exception))
    hist_path = data_dir / "history.json"
    check("기록 파일 생성", hist_path.exists())
    hist = json.loads(hist_path.read_text(encoding="utf-8"))["records"] if hist_path.exists() else []
    check("5개 저장", len(hist) == 5, f"{len(hist)}건")
    if hist:
        rec = hist[0]
        nums = rec["numbers"]
        check("고정수 7 포함", 7 in nums, str(nums))
        check("홀수 2~4개", 2 <= sum(n % 2 for n in nums) <= 4, str(nums))
        check("저번호 2~4개", 2 <= sum(n <= 22 for n in nums) <= 4, str(nums))
        check("총합 110~170", 110 <= sum(nums) <= 170, str(sum(nums)))
        check("번호 6개·중복 없음", len(set(nums)) == 6, str(nums))
    check("성공 메시지", any("저장했습니다" in str(s.value) for s in at.success),
          str([s.value for s in at.success]))

    # 두 번째 생성 – 기존 기록과 중복 없이
    at.button(key="gen_btn").click().run()
    hist2 = json.loads(hist_path.read_text(encoding="utf-8"))["records"] if hist_path.exists() else []
    sets = [tuple(sorted(r["numbers"])) for r in hist2]
    check("10건 누적", len(hist2) == 10, f"{len(hist2)}건")
    check("기록 간 중복 없음", len(set(sets)) == len(sets), str(sets))
    check("새 규칙 6종이 기록에 저장",
          bool(hist2) and {"구간최대", "멸구간최대", "끝수최대", "이월수", "이웃수", "AC값"}
          <= set(hist2[0].get("filters") or {}), str(hist2[0].get("filters") if hist2 else None))

    # 3-2) 추가 분석 규칙 슬라이더 → 실제 생성 결과에 적용되는지
    print("\n[3-2] 추가 분석 규칙")
    at.slider(key="section_max").set_value(2).run()
    at.slider(key="missing_max").set_value(3).run()
    at.slider(key="tail_max").set_value(2).run()
    at.slider(key="carry_range").set_value((0, 6)).run()
    at.slider(key="neighbor_range").set_value((0, 6)).run()
    at.slider(key="ac_range").set_value((6, 10)).run()
    check("새 규칙 슬라이더 조작 후 예외 없음", not at.exception, str(at.exception))
    at.button(key="gen_btn").click().run()
    check("새 규칙으로 생성 후 예외 없음", not at.exception, str(at.exception))
    hist3 = json.loads(hist_path.read_text(encoding="utf-8"))["records"] if hist_path.exists() else []
    newest = hist3[-5:]
    check("15건 누적", len(hist3) == 15, f"{len(hist3)}건")
    check("생성 조합 한 구간 2개 이하",
          all(max(sections_of(r["numbers"])) <= 2 for r in newest),
          str([sections_of(r["numbers"]) for r in newest]))
    check("생성 조합 같은 끝수 2개 이하",
          all(max(sum(1 for n in r["numbers"] if n % 10 == t)
                  for t in {n % 10 for n in r["numbers"]}) <= 2 for r in newest),
          str([r["numbers"] for r in newest]))
    check("생성 조합 AC 6~10",
          all(6 <= ac_of(r["numbers"]) <= 10 for r in newest),
          str([ac_of(r["numbers"]) for r in newest]))
    check("생성 조합 이월수·이웃수 0~6 (기본 범위)",
          all(0 <= r["filters"]["이월수"][0] <= r["filters"]["이월수"][1] <= 6 for r in newest),
          str([r["filters"].get("이월수") for r in newest]))
    check("화면에 적용 규칙 문구 표시", "적용 규칙" in element_text(at), element_text(at)[:120])

    # 4) 추첨기
    print("\n[4] 비너스 추첨기")
    at2 = new_app()
    if "venus_order" not in at2.session_state:
        check("자동 추첨 결과 존재", False, "session_state에 venus_order 없음")
    else:
        order = at2.session_state["venus_order"]
        check("추첨 번호 6개", len(order) == 6 and len(set(order)) == 6, str(order))
    at2.button(key="ven_btn").click().run()
    check("재추첨 예외 없음", not at2.exception, str(at2.exception))
    order2 = at2.session_state["venus_order"]
    check("재추첨 값 갱신", len(order2) == 6, str(order2))
    at2.button(key="ven_save").click().run()
    hist3 = json.loads(hist_path.read_text(encoding="utf-8"))["records"]
    check("추첨 결과 저장", any(r["mode"] == "비너스 추첨기" for r in hist3), str(len(hist3)))

    # 5) 기록 화면 / CSV
    print("\n[5] 기록 화면")
    check("다운로드 버튼 존재", len(at2.get("download_button")) >= 1,
          str(len(at2.get("download_button"))))
    csv_url = at2.get("download_button")[0].proto.url if at2.get("download_button") else ""
    check("CSV 다운로드 링크 생성", csv_url.endswith(".csv"), csv_url)
    check("기록 표 표시", any(len(d.value) >= 1 for d in at2.dataframe if hasattr(d.value, "__len__")))

    # 6) 기록 삭제
    at2.checkbox(key="log_del_confirm").check().run()
    before = len(json.loads(hist_path.read_text(encoding="utf-8"))["records"])
    at2.button(key="log_del_btn").click().run()
    after = len(json.loads(hist_path.read_text(encoding="utf-8"))["records"])
    check("기록 1건 삭제", after == before - 1, f"{before} → {after}")

    # 7) 손상된 캐시 복구
    print("\n[6] 예외 복구")
    cache.write_text("{ broken json", encoding="utf-8")
    at3 = new_app()
    check("손상 캐시에서도 실행", not at3.exception, str(at3.exception))
    check("시드로 자동 복구", len(at3.dataframe) >= 2)

    # 7) 오래된 캐시 + 새 시드 — 새 버전 배포 직후(Streamlit Cloud) 상황
    print("\n[7] 오래된 캐시 + 새 시드")
    cache.write_text(json.dumps(draws[:-1], ensure_ascii=False), encoding="utf-8")
    at4 = new_app()
    check("오래된 캐시에서도 예외 없음", not at4.exception, str(at4.exception))
    merged = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else []
    check("시드 최신 회차로 자동 반영", bool(merged) and merged[-1]["drwNo"] == expected_latest,
          str(merged[-1]["drwNo"] if merged else None))
    check("회차 수도 시드와 같음", len(merged) == len(draws), f"{len(merged)} vs {len(draws)}")

    # 8) 구글 시트 모드 (웹 앱 호출은 가짜로 대체)
    print("\n[8] 구글 시트 모드")
    gsheet_test()

    print("\n" + ("=" * 46))
    if failures:
        print(f"실패 {len(failures)}건: " + ", ".join(failures))
        return 1
    print("모든 스모크 테스트 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
