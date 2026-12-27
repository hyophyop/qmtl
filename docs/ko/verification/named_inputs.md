# 이름으로 입력 연결하기

[전략 작성 예제](../contracts/strategy_authoring.md)에서 호가의 차이와 완료 봉 폭, 재고와 주문 수량을 [여섯 내장 연산](../architecture/sdk.md)으로 계산한다. [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/composition.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/composition/named.rs)의 `named`는 매수호가를 먼저 전달한다. `lhs`에 매도호가, `rhs`에 매수호가를 연결했으므로 첫 스프레드는 9−4=5틱이다.

## 선언과 첫 차이

[독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/named_inputs.json)의 8개 식에 이름으로 값을 대입한다. 연결을 나열하는 순서를 바꾸어도 완성된 조건과 30봉 전략의 540바이트가 [직접 조합](composition.md)과 일치한다. `day1@7`의 첫 41번 호가는 30봉 폭 12틱과 재고 1랏에 1랏을 더한 조건을 만족한다.

| 변경 | 첫 판단 | 같은 요청 키 |
| --- | --- | --- |
| 입력을 역순으로 나열 | 매수 의도 | 원래 접수증 |
| 피연산자의 역할 교환 | −5틱이어서 비움 | `request_conflict` |
| `count=60` | 폭 13틱이어서 비움 | `request_conflict` |
| `gap@7` | 필수 봉 결측으로 미준비 | 별도 키로 조회 |

[설치판 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/composition_checks.py)은 두 언어의 파일을 바꾸어 읽고 원래 요청을 다시 제출한다. 두 방향에서 원래 접수증이 유지됐다. 각 방향에서 두 언어가 두 변경을 제출한 8건 모두 거부됐다. 두 번째 41번은 결측 여부와 관계없이 중복이다. 연속 확인 예제는 첫 판단 뒤 중단하고 재개해도 판본이 1·1·2·3·4·5이고 42·45번에서 매수 의도를 냈다. 모의 명령은 신규 1건과 취소 요청 1건이다. [등록한 계산](operations.md)에 뺄셈 결과를 연결한 파일도 양쪽에서 일치했다.

Python은 잘못된 선언 17건의 원인과 위치를 비교한다. Rust는 입력 개수와 단위를 컴파일 시험에서, 중복과 오타·창 길이·저장 파일의 미지원 판본을 실행 시험에서 확인한다. 이미 사전으로 바꿔 사라진 중복 키는 감지할 수 없다. 외부 자료는 쌍으로 전달한다.

## 작성과 내보내기 비용

[두 비교 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m21-named)은 macOS 26.5.2 arm64에서 Python 3.11.18과 Rust release로 수집했다. 한 회에 30·60봉 두 전략을 작성하고 내보내 독립 기대 바이트와 비교한다. 네 블록에서 변경 전후 순서를 교대해 각 64회 준비 후 2,048회씩 기록했다. 길이 입력 4B와 출력 1,080B, 구현별 8,192회 합계 8,880,128B는 같았다. 계측, 로그 쓰기와 플러시를 포함한다. 설치·빌드·통신과 전략 실행은 제외했다.

| SDK | p50 / p95 / p99 (µs) | MAX (µs) | Σ (ms) |
| --- | --- | --- | --- |
| Python 1 | 139.458 / 149.917 / 224.000 → 94.542 / 101.292 / 136.542 | 398.250 → 4,358.125 | 1,157.998 → 790.169 |
| Python 2 | 140.250 / 152.959 / 759.416 → 96.209 / 103.292 / 324.792 | 38,961.875 → 23,496.375 | 1,663.983 → 981.154 |
| Rust 1 | 15.000 / 16.584 / 21.375 → 11.708 / 12.833 / 15.542 | 82.834 → 65.708 | 125.244 → 98.099 |
| Rust 2 | 15.125 / 21.708 / 47.292 → 11.875 / 13.625 / 37.333 | 2,429.958 → 4,648.709 | 146.441 → 117.306 |

Python은 식의 깊이와 크기를 한 번에 세고 입력 사전을 복사하지 않는다. Rust는 완성한 식을 선언에 옮긴다. 두 비교에서 p99와 누적 시간이 줄었다. 첫 비교의 Python과 재검사의 Rust 최댓값은 늘었다. 재검사 중에는 전체 검사와 설치판 빌드가 겹쳤다. 실시간 경로의 기한은 판정하지 않는다.

## 재현

두 판본의 Git 이력과 [개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 사용한다.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python:$PWD"
  cabal build exe:qmtl-kernel
  export QMTL_KERNEL
  QMTL_KERNEL=$(cabal list-bin exe:qmtl-kernel)
  uv run --locked python -m pytest -q tests/test_named_inputs_contract.py tests/runtime/test_named_inputs.py
  (cd rust/qmtl-sdk && cargo test --locked --test named_inputs && cargo test --locked --doc)
  bash scripts/check_install.sh
  bash scripts/compare_event_edits.sh 2d86a1440f85a435dc72ecd86de4e03d8e220a52 445039277d136cf73a8ed80b7f62035ff3a5b5b1 named
)
```
