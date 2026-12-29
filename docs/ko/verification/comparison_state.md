# 두 실행이 다른 상태를 처음 기록한 행 찾기

두 전략이 서로 다른 초기값으로 시작해도 첫 번째 판단에서 같은 값을 쓸 수 있다. [#2241](https://github.com/hyophyop/qmtl/issues/2241)의 `late`가 그 예다. 15행 중 첫 9행의 상태가 같다. 10행에서 두 전략 모두 판본 4에 이르지만 `previous`는 왼쪽이 참, 오른쪽이 거짓이다. 첫 행에서 갈라졌다고 가정하면 그 사이에 두 전략이 같았던 구간을 놓친다.

## 비교 결과 읽기

[두 실행 열기](trace_comparison.md)에서 같은 세션의 `paper` 실행을 준비한 뒤 Python은 `left.compare(right)`, Rust는 `left.compare(&right)?`를 호출한다. 먼저 `status`와 `aligned`로 같은 사건을 읽은 범위를 확인하고 `first.private`를 읽는다. [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/comparison_state.json)의 평가는 왼쪽, 모사는 오른쪽이다. 좌우를 바꾸면 값만 서로 바뀐다.

| 사례 | 정렬 행 수 | 첫 상태 차이 | 그 행에서 읽을 값 |
| --- | ---: | ---: | --- |
| `slot` | 15 | 1 | 두 쪽 모두 판본 1이다. 오른쪽에만 `armed`가 있다. |
| `seeds` | 16 | 1 | 앞에 시계 이동을 넣었다. 판본 0에서 서로 다른 선언을 읽는다. |
| `none` | 15 | 1 | 상태 없는 오른쪽은 `null`이다. |
| `units` | 13 | 1 | 양쪽 `clip`은 2랏이지만 `trail`은 각각 0틱과 1틱이다. |
| `late` | 15 | 10 | 먼저 같아졌다가 같은 판본에서 서로 다른 값을 쓴다. |
| `window` | 96 | — | 정렬한 전 구간에서 관측한 차이가 없다. |

`first.private`만으로 판단, 명령, 체결 시점을 알 수 없다. 각 판단과 명령의 차이는 `first.decision`과 `first.command`에서 따로 본다. 원래 관측을 확인하려면 [각 실행의 행](run_rows.md)을 연다.

## 어느 쪽에서 무엇을 확인했나

- **이력을 가진 서비스**는 각 접수증에서 시작해 [기록 비교 계약](../contracts/strategy_authoring.md#recorded-comparison)을 적용한다. 첫 행에서 차이를 찾았어도 15행의 판본 1,000을 허용하지 않는다. 이전에는 이력 7개를 모두 받아들였다. 이제 완료 결과와 중간 구간에서 모두 거절한다. 같은 실행을 두 번 지정하거나 입력이 다를 때도 잘못된 마지막 행을 숨기지 않는다.
- **첫 차이만 받은 SDK**는 행이 보여 주는 사실을 확인한다. 예를 들어 초기값이 다른 두 전략이 먼저 같은 상태가 된 뒤 2행에서 처음 달라졌다고 하자. 양쪽이 판본 1에 그대로 머문 채 다른 값을 보였다면 성립할 수 없는 기록이다. 이 반례는 불리언 하나를 보존하거나 쓰는 모든 경로를 다섯 행까지 열거해 찾았다. 초기값 네 조합에서 서로 다른 상태 쌍 후보 1,960개를 대조했다. 같은 값을 다시 쓰는 갱신도 허용했다.
- `invalid_response`를 받으면 해당 차이를 사용하지 않는다. 같은 실행으로 다시 비교할 수 있다. 보고되지 않은 행의 실제 값, 갱신이 일어난 이유와 전략의 계산이 정확한지는 요약만으로 판정할 수 없다.

[보관한 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m44-comparison-state)의 `replay-*`에서 이전 판본은 각 경로에서 모순 32건 중 20건을 받아들였다. 새 두 판본과 설치판은 32건을 모두 거절하고 원본 24건을 그대로 돌려줬다. Python·Rust 동기·비동기 네 경로에 같은 16개 수정을 정방향과 역방향으로 한 번씩 보냈다. 각 경로에서 먼저 실행 12개를 연 뒤 56회 비교했다. 읽기 전용 서버에서 추가 조회·다시 제출·재개·철회·주문이 없었다. 상태 확인을 포함해 요청과 응답 본문은 공통 원본에서 7,239B와 336,824B, 별도 설치판에서 7,239B와 335,582B였다.

`sweep-*`는 삭제, 자료형과 수치 경계를 포함한 Python 이력 8,225건과 응답 1,130건의 순서별 판정을 대조한다. 각각 7,577건과 1,085건은 거절했다. 나머지에는 같은 값이나 가능한 다른 값도 있다. 처음 구현한 판본과 중복 검사를 줄인 판본의 판정은 모두 같았다.

## 검사 비용

같은 관측을 두 판본에 번갈아 주고 앞의 12쌍은 제외했다. 실행 ID 확인과 정렬 행 수를 임시 파일에 쓰고 비우는 비용을 포함했다. 두 실행을 열고 원본과 예상 응답을 대조하는 과정은 시간에서 제외했다. 공유 Mac의 arm64, Darwin 25.5.0, Python 3.11.18과 Rust release로 실행했다. 각 입력을 시작할 때 1분 부하 평균은 9.34–12.62였다.

- **Python 전체 비교**는 해석된 양쪽 이력 읽기, 비교, 게이트웨이와 SDK의 응답 검사를 2,048쌍씩 실행했다. 저장소와 네트워크는 제외했다. **Python 응답 검사**는 같은 응답을 받은 SDK 부분만 2,048쌍씩 실행했다.
- **Rust 왕복**은 응답을 고정한 로컬 읽기 전용 서버와 동기 SDK에서 384쌍씩 측정했다. Python의 두 구간과 작업량이 다르다.
- 요청 본문은 117B다. 같은 사례에서 두 언어의 응답 본문 크기도 같았다. Python에서 따로 확인한 헤더 포함 왕복은 표 순서대로 1,993·1,670·1,981·1,309B다. 실시간 수신이나 거래소 지연은 측정하지 않았다.

표는 **Python 전체 비교**다. 중앙값은 `initial`과 `checked`에서 각기 이전 판본과 짝지은 값이다. p99와 합계는 정리한 판본의 네 회차 범위다. 합계는 2,048회에 걸린 시간을 더했다.

| 사례 | 응답 본문(B) | 이전 → 첫 구현 중앙값(ms) | 이전 → 정리 후 중앙값(ms) | 정리 후 p99(ms) | 정리 후 합계(ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| slot | 1525 | 0.1284 → 0.1424 | 0.1296 → 0.1196 | 0.1845–0.2343 | 246.24–260.38 |
| units | 1202 | 0.1496 → 0.1795 | 0.1510 → 0.1343 | 0.2119–0.2323 | 278.57–301.31 |
| late | 1513 | 0.1272 → 0.1401 | 0.1282 → 0.1233 | 0.1955–0.2273 | 256.01–267.22 |
| window | 842 | 0.6967 → 0.7603 | 0.6894 → 0.5586 | 0.6958–0.7474 | 1155.16–1193.62 |

첫 구현에서는 상태를 두 번 검사했다. 같은 단위와 판본 검사를 한 번만 적용하고 두 행이 같으면 필드를 따로 복사하지 않았다. 입력 넷과 시작 순서·신규 빌드를 조합한 16회에서 이전 판본보다 중앙값이 3.5–19.3%, 합계가 1.1–19.1% 줄었다. p99는 15회 줄고 `late` 한 회에서 0.1985→0.1995ms로 늘었다. `fresh`의 `units` 최댓값은 0.512→18.707ms로 늘었다. 이 환경에서 최장 지연의 원인을 분리하지 않았다.

96행의 전체 비교 중앙값은 네 회차에서 18.9–19.3% 줄었다. 반면 차이가 없다는 **응답 검사**는 두 선언도 대조하면서 중앙값이 약 1.4–1.5µs 늘었다. Rust 왕복은 16회 중 중앙값 5회, p99 9회, 합계 8회에서 줄었다. 한 회차의 96행 최댓값은 0.561→8.887ms였다. 왕복 지연 개선이나 기한 충족을 보장할 근거는 없다.

## 같은 입력으로 재현하기

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비하고 저장소 최상위에서 실행한다. 세 커밋에 각 SDK를 고정한다. `previous`에는 동일한 구동 코드를 복사하고 라이브러리는 유지한다. `previous`의 런타임으로 공통 원본을 만든다. 새로 만든 임시 경로 아래에 빌드와 판정·시간이 남는다. `-r`은 먼저 실행할 판본을 바꾼 회차, `fresh`는 새로 빌드한 회차다. 시간은 호스트에 따라 달라진다.

```sh
set -eu
previous=3d29e09d0f942bbef2d7e8bd1187cbf62fca281e
initial=4e016feb8343d3c4c4cbf4242b2f1b44badb8440
checked=6056bc0ce5fb57a28068e31a2667dfe1a8b1c5c3
git diff --exit-code "$previous" "$initial^" -- python rust
tmp=$(mktemp -d)
printf '%s\n' "$tmp"
for rev in "$previous" "$initial" "$checked"
do
  mkdir "$tmp/$rev"
  git archive "$rev" | tar -xf - -C "$tmp/$rev"
done
(
  cd "$tmp/$previous"
  cabal build exe:qmtl-kernel
  uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
  uv venv --python 3.11 "$tmp/runtime"
  uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
)
cd "$tmp/$checked"
for rev in "$previous" "$initial" "$checked"
do
  sdk="$tmp/$rev/rust/qmtl-sdk"
  cp scripts/comparison_state_cost.rs "$sdk/examples/"
  if [ "$rev" = "$previous" ]; then
    cp rust/qmtl-sdk/checks/world.rs rust/qmtl-sdk/checks/comparison_state.rs "$sdk/checks/"
  fi
  cargo build --locked --release --manifest-path "$sdk/Cargo.toml" \
    --target-dir "$tmp/build-$rev" --example comparison_state_cost --example verify_world
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/comparison_state_replay.py \
    "$tmp/runtime/bin" "$tmp/build-$rev/release/examples/verify_world" >"$tmp/replay-$rev.jsonl"
  cat "$tmp/replay-$rev.jsonl"
done
cmp "$tmp/replay-$initial.jsonl" "$tmp/replay-$checked.jsonl"
for rev in "$initial" "$checked"
do
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/comparison_state_sweep.py \
    "$tmp/runtime/bin" >"$tmp/sweep-$rev.jsonl"
  for order in forward reverse
  do
    if [ "$order" = reverse ] && [ "$rev" = "$initial" ]; then continue; fi
    set --
    if [ "$order" = reverse ]; then set -- --reverse; fi
    PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/comparison_state_probe.py \
      "$tmp/runtime/bin" "$tmp/$previous/python" \
      "$tmp/build-$previous/release/examples/comparison_state_cost" \
      "$tmp/build-$rev/release/examples/comparison_state_cost" \
      --groups 384 --replays 2048 "$@" >"$tmp/time-$rev-$order.jsonl"
  done
done
cmp "$tmp/sweep-$initial.jsonl" "$tmp/sweep-$checked.jsonl"
wc -l "$tmp"/*.jsonl
```

현재 체크아웃의 설치판은 `bash scripts/check_install.sh`의 `comparison_state` 네 줄에서 확인한다. 저장한 결과만 확인하려면 `uv run --locked python -m pytest -q tests/test_comparison_state_contract.py tests/runtime/test_state_difference.py tests/scripts/test_comparison_state_evidence.py`를 실행한다.
