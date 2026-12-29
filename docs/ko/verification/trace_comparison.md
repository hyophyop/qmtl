# 같은 입력에서 두 실행의 최초 차이 확인

두 전략의 초기값이 다르면 [첫 상태 차이와 판본](comparison_state.md)에서 비교할 수 있는 범위를 확인한다.

[기록 비교](../contracts/strategy_authoring.md)에 필요한 값은 같은 세션의 두 실행이다. [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/compare_recordings.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/compare_recordings.rs) 예제는 프로젝트와 두 요청 ID를 받아 현재 읽을 수 있는 구간을 조회한다. `left.compare(right)`의 `first`를 확인하고, 행 번호에서 1을 뺀 위치를 두 `trace()["rows"]`에서 찾아 상세 근거를 읽는다.

## 관측한 범위

[열 가지 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/trace_comparison.json) 중 주요 결과다. 표의 ‘—’는 정렬한 앞부분에서 그 차이가 없다는 뜻이다.

| 두 실행 | 정렬 행 수 | 첫 판단 차이 | 첫 전용 상태 차이 | 첫 명령 차이 |
| --- | ---: | ---: | ---: | ---: |
| 60봉과 30봉 | 6 | 1 | — | 1 |
| 원래 선언과 `armed` 추가 | 15 | — | 1 | — |
| `previous`에 3틱 조건 추가 | 15 | 11 | 10 | — |
| 상태 두 곳과 매수 출력 편집 | 15 | 2 | 1 | 2 |
| 최신 완료 봉 요구와 이전 봉 허용 | 11 | 1 | 1 | 2 |
| 만료 100ms와 102ms | 6 | — | — | — |

- 창을 줄이면 41번 호가에서 빈 전체 집합이 4틱 1랏으로 바뀌고 가상 명령 O8이 생긴다. 같은 전략을 평가와 모사에서 비교하면 명령 본문은 같아도 양쪽 표시는 각각 `hypothetical`과 `simulated`다. 체결이나 성과를 뜻하지 않는다.
- 만료가 달라진 경우는 `misaligned`다. 7행의 왼쪽은 시각 110의 자동 타이머이고 오른쪽은 111의 호가다. 그 뒤의 행을 맞춰 보지 않는다. `day1`과 `gap`은 입력이 달라 비교한 행이 0개다.
- [설치판 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/trace_comparison_checks.py)에서 동기·비동기 네 경로의 조회 48건을 확인했다. 첫 판단 직후 중단한 모사는 반복 조회와 서비스 재시작 뒤에도 1행이었다. 다른 언어로 재개한 뒤 원래 접수증과 15행을 확인했다. 권한 철회 중에는 읽기를 거절하고 다시 허용한 뒤 새 판본으로 비교했다. 같은 실행은 한 번만 읽는다. 서로 다른 실행은 각자 확인한 앞부분을 비교하며 동시 스냅샷은 보장하지 않는다.

## 비교 비용과 재현

[기록](https://github.com/hyophyop/qmtl/tree/next/verification/m26-trace-comparison)에서 A는 게이트웨이가 두 기록을 읽어 비교하고, B는 기록을 가진 DAG 서비스가 비교한다. 각 판본에서 동일한 입력과 실행으로 전체 기록을 두 번 조회해 클라이언트가 계산하는 경우와 `compare` 한 번을 짝지었다. 매회 양쪽 근거 전체가 일치하는지 검사했다.

| 입력 | SDK→게이트웨이 왕복 HTTP 합계, 전체 조회 → 비교 | 게이트웨이→DAG 비교 왕복 HTTP 합계, A → B |
| --- | ---: | ---: |
| 상태 편집 15행 | 25,681 → 1,944B | 23,413 → 3,676B |
| 512봉 이력과 같은 판단 96행 | 136,588 → 1,262B | 134,314 → 2,731B |

두 구간 각각 2연결에서 1연결로 줄었다. 크기는 별도 계측한 헤더와 본문으로, 내부 구간은 읽기 전용 접수 원장에서 게이트웨이 코드를 다시 실행해 확인했다. 권한 서비스, TCP 헤더와 시작 비용은 이 바이트 수에서 제외했다.

| 쌍 · 행 | A 전체 조회 | A 비교 | B 전체 조회 | B 비교 |
| --- | ---: | ---: | ---: | ---: |
| 256 · 15 | 6.784 / 7.924 / 8.602 | 4.794 / 5.511 / 6.661 | 7.155 / 10.404 / 18.474 | 4.234 / 6.786 / 10.854 |
| 256 · 96 | 16.061 / 19.392 / 24.860 | 11.580 / 14.720 / 22.035 | 16.322 / 19.797 / 23.626 | 8.555 / 10.149 / 11.777 |
| 512 · 15 | 6.908 / 8.010 / 9.011 | 4.824 / 5.590 / 6.386 | 6.863 / 8.368 / 10.819 | 4.050 / 4.876 / 5.922 |
| 512 · 96 | 16.119 / 20.064 / 28.499 | 11.709 / 14.883 / 19.017 | 16.513 / 19.719 / 27.608 | 8.736 / 10.856 / 13.625 |

p50 / p95 / p99 단위는 ms다. 각 경로 세 번 준비 후 순서를 번갈아 바꾸고 SDK 호출부터 대조·요약 로그 쓰기와 버퍼 비우기까지 쟀다. B에서 두 입력과 두 회차 모두 전체 조회보다 p99와 합계가 줄었다. A와 B의 비교 호출끼리 보면 256쌍·15행에서 p99가 6.661→10.854ms로 늘었다. 512쌍·96행 최대는 A에서 27.101ms, B에서 21.672ms였다. 판본 간에는 실행 시간이 다르고 로컬 CI와 겹쳤다. 외부 실측과 실제 주문을 생략했다. 전략 처리 기한은 판정하지 않았다.

macOS arm64, Python 3.11.18과 [로컬 서비스 준비](services.md)를 사용했다. 같은 커널을 쓰는 두 판본에서 다음과 같이 재현한다.

```sh
root=$(mktemp -d)
git worktree add --detach "$root/a" 31d63b562ed01d0102d1ce490c69c96072f03803
git worktree add --detach "$root/b" 3be07f044b4befb582a1f1f59a8cbb2bbeb216c2
for tree in a b
do
  (cd "$root/$tree" && cabal build exe:qmtl-kernel)
done
for run in a-256 b-256 b-512 a-512
do
  (cd "$root/${run%-*}" &&
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/python:$PWD" \
    uv run --locked python -m scripts.trace_comparison_probe --pairs "${run#*-}")
done
```
