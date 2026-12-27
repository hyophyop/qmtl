# 호가·체결 판단과 만료 시 상태 복구

[두 SDK의 예제](../contracts/strategy_authoring.md)에서 호가의 판단과 체결 직후 판단을 구분할 수 있다. [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/event_rules.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/event_rules.rs)의 `reactions`는 새 체결이면 반영한 재고를 읽고, 호가이면 직전 호가의 확인으로 매수를 결정한다. 호가가 만료되면 확인을 잊고 과거 체결 여부는 남긴다. 적용 규칙은 [전략 IR](../architecture/sdk.md)에 있다.

## 한 상태만 바꿔 보기

두 예제에서 `reset_on_expiry("cold", "armed")` 또는 `reset_on_expiry(["cold", "armed"])`를 `cold`만 남도록 바꾼다. 원래 설정과 수정한 설정을 각각 내보내고 다른 SDK에서 읽어 같은 자료에 제출한다. 만료 시 초기화하는 항목이 다르면 그래프가 달라진다. 같은 요청 키로 교체할 수 없다.

| 행 | 사건 | 판본 | 원래 설정에서 확인할 것 |
| --- | --- | --- | --- |
| 1–2 | 호가 41·42 | 1·2 | 두 번째 호가에서 O8 매수 2랏을 요청한다. |
| 3–6 | 부분 체결·중복·이전 타이머·취소 확인 | 3 | 재고 1을 읽고 C9를 요청한다. 중복이나 타이머 41은 상태를 쓰지 않는다. 미결 1랏은 확인에서 풀린다. |
| 7–8 | 110ms까지 시계 진행·타이머 42 재수신 | 4 | `armed=false`, `cold=true`로 복원한다. `filled=true`를 보존한다. |
| 9–10 | 110·120ms 호가 | 5·6 | 10행에서 O10 매수 2랏을 요청한다. `cold`만 초기화하면 9행으로 앞당겨진다. |
| 11–13 | 만료·부분 체결·취소 확인 | 7·8·8 | C11 요청 뒤 예약은 2→1→0랏이다. 현재 호가가 없어도 체결 분기에서 재고 2를 읽는다. |

[독립 계산](https://github.com/hyophyop/qmtl/blob/next/tests/test_reactions_contract.py)과 모든 행의 판단·상태·재고·예약·명령을 대조했다. 같은 110ms에 9행을 먼저 받으면 7행의 만료는 발생하지 않는다. 다음 호가가 111ms로 늦어지면 110ms 만료가 앞에 한 번 들어간다. 초기화 목록을 생략하면 만료 직후 판본은 3이다.

## 중단과 재개

[설치판 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/reaction_checks.py)은 언어를 바꿔 읽기·편집·평가하고 기록 모사의 2행 또는 7행을 확정한 뒤 DAG Manager를 중단한다. 양방향 4회 모두 복구한 접수증과 앞부분이 유지됐다. 13행과 모의 명령 4건이 평가와 같았고 다시 재개해도 바뀌지 않았다. 잘못된 선언 8종을 각 언어에서 거부하고 원본을 보존했다.

별도 시험은 등록 연산을 10행에서 처음 호출하고 응답 전에 중단했다. 대기 요청은 직전 상태 판본 5와 10행에 묶였다. 재개 뒤 한 번만 확정했다. 연산의 입력·결과와 호출 키는 공개 행에서, 대기 중인 상태 판본은 요청 저널에서 대조했다.

## 편집과 재생 비용

[원자료 요약](https://github.com/hyophyop/qmtl/tree/next/verification/m20-reactions)은 macOS 26.5.2 arm64, Python 3.11.18과 Rust release에서 얻었다. 상태가 3개인 예제와 32개인 대조군을 각각 읽고 초기화 대상을 `cold`로 바꿔 내보낸다. 입력과 출력 합계는 회당 4,668B, 구현별 38,240,256B다. 바이트 대조와 로그 쓰기·플러시를 포함한다. 변경 전후 실행 순서를 바꾼 4블록에서 각 64회 준비 후 2,048회씩 확인했다.

| SDK | p50 / p95 / p99 (µs) | MAX (µs) | Σ (ms) |
| --- | --- | --- | --- |
| Python | 489.333 / 532.875 / 619.208 → 363.959 / 409.917 / 509.083 | 3,005.417 → 2,038.875 | 4,040.293 → 3,022.575 |
| Rust | 61.125 / 64.459 / 71.500 → 49.917 / 53.958 / 67.500 | 225.709 → 148.667 | 499.095 → 412.075 |

Python은 갱신 목록 전체를 한 번에 확인한다. Rust는 정렬한 상태 이름에서 소유권을 확인하며 편집과 무관한 식은 재검사하지 않는다. 첫 변경본(7af4d1f8)에서 Rust p99가 70.375→79.125µs로 증가했다. 표는 이름 검사 시 불필요한 복사까지 제거한 두 번째 비교다. 호스트 부하와 최댓값은 달라질 수 있다.

기존 96개 호가를 M19와 M20의 증분 커널에 1,024쌍 보낸 결과 모든 응답이 같았다. 요청 13,985B와 응답 44,321B가 같고 p50은 2.391→2.364ms, p99는 3.384→3.197ms였다. 위 13행은 M20 기준·증분 실행 2,048쌍에서 일치했다. 요청 1,966→1,968B, 응답 6,414B, p50 340.625→340.667µs, p99 511.750→509.875µs였다. 두 비교 모두 7쌍 준비 후 순서를 교대했다. 인코딩·개행·로컬 프로세스 왕복·응답 검산과 로그 플러시를 포함한다. 설치·기동, 게이트웨이, 실제 시세·주문과 실전 기한은 이 측정 범위에서 제외했다.

## 재현

[빌드 환경](../contracts/first_run.md)과 두 판본의 Git 이력이 필요하다. 기존 호가 비교에는 M19(f8c2a5ec)에서 별도 빌드한 커널 경로를 마지막 명령의 `--reactions` 대신 `--before 경로`로 지정하고 `--pairs 1024`를 사용한다.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python:$PWD"
  cabal build exe:qmtl-kernel
  export QMTL_KERNEL
  QMTL_KERNEL=$(cabal list-bin exe:qmtl-kernel)
  uv run --locked python -m pytest -q tests/test_reactions_contract.py tests/runtime/test_reactions.py
  (cd rust/qmtl-sdk && cargo test --locked --test event_rules && cargo test --locked --doc)
  bash scripts/check_install.sh
  bash scripts/compare_event_edits.sh 6694b54638f4ff5991b789bc07a042419df7942e 5cec243814578c2f1f7d10dd7332ec63e4e707ae reactions
  uv run --locked python -m scripts.composition_probe "$QMTL_KERNEL" --reactions --pairs 2048
)
```
