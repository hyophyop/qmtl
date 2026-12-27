# 완료 봉·두 시장·외부 신호 전략 편집

[전략을 작성](../contracts/strategy_authoring.md)한 뒤 상대 언어에서 조건이나 출력만 바꾸고 같은 월드로 보낸다. [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/event_rules.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/event_rules.rs)의 `goal`과 `pair`는 템플릿을 펼친 공개 식과 같다. `with_condition`은 가장 바깥 선택의 조건을 교체하고 필요한 포트를 다시 구한다. 원래 선언은 그대로 남는다. 형식과 유효기간 규칙은 [전략 IR](../architecture/sdk.md)에서 관리한다.

## 처음 달라진 판단

[독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/event_rules.json)과 대조했다. 행 번호는 1부터 센다. 모사 명령을 실제 체결이나 승인으로 계산하지 않았다.

| 선언 | 그대로 읽었을 때 | 한 항목을 바꿨을 때 |
| --- | --- | --- |
| 완료 봉 A | 미확정 보류, 목표 8, 중복 무시, 정정 목표 0, 목표 8 | `threshold` 9→10은 2행부터 0이다. 거짓 가지 0→1은 정정인 4행에서 처음 다르다. |
| 두 시장 M | 차이는 미준비, 1, 2, 1, 미준비 순서다. 3행에서만 X에 4틱 1랏을 요청한다. | 조건 2→3, 수신 유효기간 100→50ms, 동시각 순서 교환은 각각 3행 명령을 없앤다. 가격만 1틱 높이면 3행에 5틱이 된다. |
| 관측식 `netEdge` | 신호 전과 정확히 만료된 10ms에 보류한다. 3·5행의 비교값은 4·5틱이다. | 신호와 0 중 최댓값을 최솟값으로 바꾸면 5·6틱이 된다. 유일한 신규 요청 `O8`이 5행에서 3행으로 옮겨 간다. |

- A에 매수 호가와 보유 1랏을 먼저 주면 목표 8에 신규 7랏, 정정에 취소 요청 `C9`가 나온다. 취소 확인 전에는 7랏 예약이 유지된다. 호가 심사 정책은 목표 수량을 `review.policy`에서 거부한다.
- M의 가격을 유지하거나 입력이 만료되면 앞의 주문이 남는다. Y의 기존 주문·체결과 공동 한도를 따로 확인했다. 첫 4행의 심사는 `candidate`, 만료된 5행까지 포함하면 `evaluation_failed`다. 두 심사 모두 발행은 0건이다.
- 기존 식은 입력 이름과 단위, 연산 트리, 판본을 보존한다. 뺄셈의 입력을 정상·역순·동일 원천으로 바꾸면 각각 5·−5·0틱이다. 정수 중간값이 범위를 벗어나면 그 단계에서 거부한다.

## 설치판과 복구

두 SDK에서 만든 선언은 의미가 같으면 같은 키로 원래 접수증을 돌려준다. 다른 의미를 같은 키로 보내면 `request_conflict`다. A·M의 조건을 양방향으로 바꾼 4건과 잘못된 선언 14종을 언어별로 확인했다. 읽기 거부 28건은 파일을 그대로 두었다. 별도 기능 협상에 실패하면 새 선언을 전송하지 않는다.

양방향으로 A 2행, M 3행, 등록 식 3행에서 DAG Manager를 종료했다. 재기동 후 상대 언어에서 원래 실행을 조회해 재개한 **6건** 모두 접수증과 앞부분이 보존됐다. 재개를 반복해도 최종 행과 명령은 변하지 않았다. 각 평가에서 계산한 가상 명령과 기록 모사의 결과가 일치했다. 실제 거래소 전송은 없었다.

## 작성 비용과 실행 요청

macOS 26.5.2 arm64, Python 3.11.18, Rust 1.100.1 release, GHC 9.14.1에서 실행했다. [첫 구현](https://github.com/hyophyop/qmtl/commit/3cf17545cc13c75e0155890efd60c969d3180b52)과 [중복 변환을 줄인 구현](https://github.com/hyophyop/qmtl/commit/9a52dd7826def5f55a14e7ee188403aef90e4cac)의 [측정 요약](https://github.com/hyophyop/qmtl/tree/next/verification/m19-events)을 보존했다.

세 선언을 매번 읽고 출력·등록 식을 편집해 내보낸다. 변경 전후의 실행 순서를 바꾼 네 블록에서 각 64회 준비 뒤 2,048회씩 비교했다. 한 번에 입력과 출력 합계 2,306바이트, 구현별 누적 18,890,752바이트다. 결과 바이트 대조와 계측 로그 쓰기·플러시를 포함한다. 설치·프로세스 기동과 네트워크를 제외했다.

| SDK | p50 / p95 / p99 (µs) | 최댓값 (µs) | 누적 (ms) |
| --- | --- | --- | --- |
| Python | 177.459 / 194.791 / 243.125 → 155.958 / 174.625 / 238.958 | 4,845.875 → 7,716.459 | 1,503.857 → 1,323.952 |
| Rust | 47.250 / 55.125 / 62.291 → 34.250 / 43.709 / 55.292 | 693.083 → 4,831.292 | 396.196 → 299.296 |

두 언어 모두 누적 비용은 줄었으나 최댓값은 증가했다. 원본과 접수 근거는 보전하고 실행기에는 동일하다고 검산된 템플릿만 짧게 보낸다. 수신 측은 다시 읽어 확정 계획과 대조한다.

[실행 요청 비교](https://github.com/hyophyop/qmtl/blob/next/scripts/event_probe.py)는 실행기 요청 해석부터 계획 대조, 증분 재생, 전체 응답 일치 검사와 측정 로그 플러시까지다. 4쌍 준비 후 순서를 바꾼 2,048쌍을 선언별로 비교했다. 요청 크기는 고정 주체·실행 ID를 쓴 JSON 본문이다. 커널 왕복 2회의 요청과 응답에는 개행도 포함한다. SDK의 사전 검사, HTTP, 권한 조회, 서비스 저널과 외부 발행은 제외했다.

| 5행 | 실행 요청 (B) | 커널 요청 / 응답 (B) | p50 / p95 / p99 (µs) | 누적 (ms) |
| --- | --- | --- | --- | --- |
| A | 1,275 → 1,212 | 999 / 2,189 → 936 / 2,189 | 251.2 / 361.2 / 463.1 → 241.8 / 342.8 / 435.6 | 549.650 → 525.111 |
| M | 1,649 → 1,383 | 1,373 / 2,909 → 1,107 / 2,909 | 279.3 / 384.6 / 430.8 → 259.6 / 361.7 / 411.8 | 603.351 → 563.453 |

별도 1,024쌍에서 A의 p99는 450.7→455.0µs였다. 편집한 A·M과 등록 식 2종은 두 경로의 본문이 같다. 편집한 M에서 같은 본문의 p99도 513.6→525.2µs로 달라졌다. 이 차이로 상위 지연 개선이나 실전 기한 충족을 판정하지 않는다.

## 재현

[빌드 환경](../contracts/first_run.md)과 두 커밋을 포함한 Git 이력이 필요하다. 마지막 두 명령은 추가 비교용이다. 소요 시간은 호스트 부하에 따라 달라진다.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python:$PWD"
  cabal build exe:qmtl-kernel
  export QMTL_KERNEL
  QMTL_KERNEL=$(cabal list-bin exe:qmtl-kernel)
  uv run --locked python -m pytest -q tests/test_event_rules_contract.py tests/runtime/test_event_rules.py
  (cd rust/qmtl-sdk && cargo test --locked --test event_rules && cargo test --locked --doc)
  bash scripts/check_install.sh
  bash scripts/compare_event_edits.sh 3cf17545cc13c75e0155890efd60c969d3180b52 9a52dd7826def5f55a14e7ee188403aef90e4cac
  uv run --locked python -m scripts.event_probe --pairs 2048
)
```
