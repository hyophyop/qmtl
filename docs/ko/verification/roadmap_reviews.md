# 로드맵 조회 비용과 미해결 리뷰 복구

[재개 명령](progress.md)의 `unresolved`는 **상태를 읽은 시점**의 미해결 리뷰 목록이다. [통합 이력](roadmap_history.md)과 함께 읽는다. 리뷰가 남은 PR은 마일스톤이 닫혀 있어도 확인한다.

## 확인할 위치

[독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_reviews.json)에서 PR 101에 남은 리뷰 두 건 중 첫 번째는 첫 댓글로 연결된다. 두 번째는 링크를 확인하는 사이 해결됐다. 처음 확인한 두 건을 순서대로 표시하고 두 번째에는 원래 PR 주소를 남긴다. 이때 `unlinked`는 1이다. PR 102의 네 건 중 하나는 다른 PR을 가리키고 두 건은 내용을 읽을 수 없어 `unlinked`는 3이다. 같은 주소가 반복돼도 미해결 수에 포함한다.

- 상태 조회에서 이슈·PR·리뷰·마일스톤 목록에 다음 페이지가 남으면 보고서를 내지 않는다. 목록이 잘렸다는 안내가 있으면 해당 목록의 나머지 페이지도 `gh api`로 확인한다.
- 접근 권한과 연결을 확인한다. 한도에 걸리면 `gh api graphql -f query='query{rateLimit{remaining resetAt}}'`로 남은 포인트와 초기화 시점을 확인한다. 복구 후 재개 명령을 다시 실행한다. 그동안 `uv run --locked python -m scripts.roadmap_status --design-only`로 로컬 설계만 확인할 수 있다.
- 미해결 리뷰가 있으면 댓글 링크를 최대 100개씩 조회한다. 읽기에 실패하면 추가 요청을 멈춘다. 이미 확인한 링크를 유지하고 나머지는 해당 PR로 안내한다. 링크만으로 최초 상태를 바꾸지 않는다. 다음 실행은 새 상태로 시작한다.

## GitHub에서 읽은 범위

2026년 12월 29일 UTC에 42단계, 이슈 92건의 상태를 비교했다. 첫 두 요청에 있는 리뷰 16건은 모두 해결된 상태였다. 댓글 대신 리뷰 ID를 읽는 부분과 조회 비용 정보를 빼고 나머지 상태가 모두 일치했다. 두 요청 모두 이슈별 최근 댓글을 포함한다. 평소에는 세 번째 요청을 생략한다. 여기서는 링크를 대조하려고 같은 ID 16개로 별도 조회했다.

| 요청 | GitHub 포인트 | 질의 B | 요청 JSON B | 응답 B | 경과 ms |
| --- | --- | --- | --- | --- | --- |
| 매 리뷰의 첫 댓글 포함 | 891 | 2,501 | 2,543 | 298,428 | 2,582.278 |
| 리뷰 ID와 해결 여부 | 51 | 2,468 | 2,510 | 297,306 | 2,182.611 |
| 링크 대조용 추가 요청 | 1 | 223 | 651 | 2,965 | 662.523 |

비용은 요청마다 읽은 `rateLimit.cost`다. 각 요청에서 `gh api graphql --input -`의 시작부터 표준 출력 수신까지 한 번 측정했다. 요청은 표준 입력, 응답은 표준 출력의 바이트 수다. 전송 구간의 압축·헤더·인증 비용을 바이트 수에 포함하지 않았다. 비용 필드를 뺀 두 상태 질의는 각각 2,456B와 2,423B다. 처리 시간의 일반적인 개선이나 네트워크 전송량은 판단하지 않는다. 실제 미해결 항목이 있으면 추가 대기와 응답이 생긴다.

Git 이력 없는 압축본과 새 Python 환경에서 `gh` 응답을 재생했다. 최초 응답의 16건을 로컬에서만 미해결로 바꿨다. 이후 응답에서 모두 해결됐거나 연결이 끊긴 경우 모두 원래 PR 주소 16건을 유지했다. 미해결 상태로 복원한 상세 응답을 역순으로 받자 첫 댓글 16건이 이전 질의의 주소와 일치했다. 최초 조회 한도를 재현한 경우 종료 코드 1, 표준 출력 0B였고 로컬 설계 확인에는 요청이 없었다.

## 로컬 처리 시간

[비교 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m42-roadmap-reviews)의 `transactions.json`에 세 구현과 요청별 크기·지문을 남겼다. A는 변경 전, B는 미해결 리뷰만 조회하는 첫 구현, C는 상태를 한 번 해석하고 미완료 표시가 없는 이슈에서 정규식 검사를 생략하는 구현이다. 닫힌 이슈에서도 남은 항목을 확인한다. 이슈 본문과 인증 정보는 저장소에 넣지 않았다.

macOS 26.5.2 arm64, Python 3.11.18에서 다른 검사가 실행 중이었다. 각 질의의 응답을 고정하고 JSON 해석, 단계별 상태 판정, 텍스트와 JSON 생성, 임시 로그에 쓰기와 버퍼 비우기까지 쟀다. GitHub 대기·Git 이력·로컬 설계 검사는 제외했다. 각 회차의 첫 실행 순서를 표에 표시했다. 12회 준비 후 순서와 역순을 번갈아 1,024회씩 비교했다. 매번 텍스트 8,677B와 JSON 46,672B가 바이트까지 일치했다.

| A → C | p50 ms | p95 ms | p99 ms | max ms | Σ ms |
| --- | --- | --- | --- | --- | --- |
| A, B, C | 2.505 → 2.105 | 3.484 → 2.986 | 6.074 → 5.544 | 8.838 → 8.441 | 2,739.326 → 2,305.909 |
| C, B, A | 2.482 → 2.065 | 2.824 → 2.412 | 4.833 → 4.386 | 12.941 → 6.609 | 2,646.074 → 2,206.508 |

`timings.jsonl`에는 두 회차씩 진행한 예비 비교도 있다. 각 256회인 `snapshot`에서는 상태 해석을 분리한 뒤 중앙값이 0.071·0.082ms 늘었다. 미완료 표시를 먼저 검사한 `marker`의 중앙값은 줄었으나 p99는 6.786→7.501ms, 6.204→11.065ms로 늘었다. 위 표의 `validated`에서는 두 회차의 p99가 모두 줄었다. 부하가 달라질 때의 상한을 보장하지 않는다. 원자료의 단위는 ns이고 `current`는 각 비교 당시의 후보 구현이다.

## 검산

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비한 뒤 루트에서 실행한다. GitHub에 접속하지 않고 독립 사례를 검사하고 보존한 시간 표본으로 중앙값, 최근접 순위 p95·p99, 최대와 합계를 ms로 계산한다.

```sh
(
  set -eu
  export UV_PYTHON=3.11
  uv run --locked python -m pytest -q -p no:cacheprovider -W error \
    tests/scripts/test_roadmap_status.py tests/scripts/test_roadmap_history.py \
    tests/scripts/test_roadmap_reviews.py
  uv run --locked python - <<'PY'
from pathlib import Path
from statistics import median
import json, math

root = Path("verification/m42-roadmap-reviews")
a, b, links = json.loads((root / "transactions.json").read_text())["requests"]
print("points", a["cost"], b["cost"], links["cost"])
print("response difference", a["response_stdout"] - b["response_stdout"])
trials = [json.loads(line) for line in (root / "timings.jsonl").read_text().splitlines()]
assert len(trials) == 6 and len({row["sha256"] for row in trials}) == 1
for row in trials:
    for key, values in row["samples_ns"].items():
        n = len(values)
        assert row["pairs"] == n and min(values) > 0
        times = sorted(values)
        p95, p99 = (times[math.ceil(n * q) - 1] for q in (.95, .99))
        metrics = (median(times), p95, p99, max(times), sum(times))
        print(row["trial"], row["reverse"], key, *(round(t / 1e6, 3) for t in metrics))
PY
)
```
