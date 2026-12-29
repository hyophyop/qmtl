# 실행 결과의 모든 행과 전용 상태 대조

[M43 · #2239](https://github.com/hyophyop/qmtl/issues/2239)에서 [평가와 모사 결과](../contracts/strategy_authoring.md#observed-run-rows)의 뒤쪽 수량을 음수로 바꿨다. 첫 판단과 [명령 기록](run_commands.md)은 그대로였다. 이전 Python과 Rust는 세 경우를 모두 받아들였다. 수정 후에는 명령이 없는 95행에서도 `invalid_response`를 돌려주고 원래 접수증으로 다시 읽을 수 있었다.

## 어디에서 달라졌나

[독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_rows.json)는 가격을 틱, 수량을 로트로 기록한다. 행 번호는 1부터 센다. 표의 명령은 그 행에서 나온 명령이다.

| 기록 | 길이 | 확인한 행 | 들어온 호가 | 매수 대상 · 가격 × 수량 | 명령 |
| --- | ---: | ---: | --- | --- | --- |
| amount | 13 | 10 | X 44 | X · 4 × 2 | O10 |
| pair | 10 | 8 | Y 503 | X · 5 × 1 | O10 |
| window | 96 | 95 | X 135 | X · 4 × 1 | 없음 |

- `amount`는 4행의 중복 체결에서 판본 3을 유지한다. 같은 판본에서 직전 가격만 바꾸거나 10행에서 수량을 가격으로 바꾸면 거절한다.
- `pair`는 Y의 호가로 X를 판단한다. 이 전략에는 전용 상태가 없다. 사건과 주문의 시장이 다르다는 이유로 거절하지 않는다.
- `window`는 닫힌 봉 512개와 호가 96개를 쓴다. 봉의 나이가 62,000ms인 95행은 판단하고 62,001ms인 96행은 판본 95를 유지한다. 마지막 행도 단위를 확인한다.

## 거절과 다시 읽기

[검증 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m43-run-rows)의 `restored-*`는 실제 로컬 실행 6개의 응답을 복사해 한 곳씩 바꾼 결과다. 프로젝트를 닫고 읽기 전용 시험 서버에서 응답했다. Python·Rust 동기·비동기 **각 경로**에서 84회 조회했다. 상태 확인을 포함한 요청·응답 본문은 각각 4,719B와 1,762,299B였다.

| 30가지 변경 × 두 동작 | 수락 | invalid_input | invalid_response |
| --- | ---: | ---: | ---: |
| 이전 Python | 54 | 2 | 4 |
| 이전 Rust | 54 | 0 | 6 |
| 수정한 두 SDK 각각 | 0 | 0 | 60 |

Python은 응답에 들어온 실수형 로트 `1.0`을 두 번 입력 오류로 분류했다. 응답을 읽다가 발견한 잘못된 자료는 응답 오류로 처리하되, 서버가 정상 응답으로 알린 입력 오류는 유지했다. 첫 Rust 구현에서 전용 상태가 없는 비교 쪽의 `null`을 거부하던 문제도 고쳤다.

`installed.jsonl`의 설치판은 경로마다 조회 150회다. 원래 실행 6개를 다시 열고, 빈 구간 6개와 중간 구간 6개, 첫 판단의 상세 항목이 없는 이전 요약 6개를 읽었다. 완료·중간·이전 형식에서 모순 108건을 거절했다. 다시 열 때와 완료 대기 중에도 합계 12건을 거절한 뒤 6개 모두 원본을 읽었다. 상태 확인을 포함한 본문은 8,415B와 3,232,542B였다. 조회 중 재접수·재개·주문은 없었다.

## 검증 비용과 전송량

macOS arm64(Darwin 25.5.0), Python 3.11.18, Rust release에서 같은 로컬 응답을 짝지어 비교했다. 각 구간에서 예열 12쌍을 제외하고 순서를 번갈아 바꿨다. 실행 ID 확인과 임시 파일에 로그를 쓰고 비우는 비용을 포함했다.

- **Python 검증**은 해석한 응답을 고정한 4,096쌍이다. **Python 왕복**은 같은 로컬 모사 환경에 접속한 192쌍이다. **Rust**는 응답을 고정한 읽기 전용 서버에 동기 조회한 384쌍이다. Python 왕복과 Rust의 서버 작업량이 다르다.
- `amount`는 모사 명령 4개, `pair`와 `window`는 가상 명령 3개와 1개다. `review`는 별도 심사 경로의 6행 대조군이다. 매번 요청 본문은 56B, 응답은 순서대로 10,703·8,103·67,915·11,422B였다. 이전과 같았다. Python의 HTTP 헤더 포함 왕복은 연결 한 번에 11,110·8,509·68,322·11,829B였다.
- `initial`은 첫 구현, `checked`와 `repeat`는 정리한 구현이다. 각 파일은 같은 회차의 이전 판과 대조한다. `-r`은 첫 순서를 바꾼 회차다. 표는 재측정 1·2회 중 긴 입력을 양쪽에 싣고 두 번째 회차의 나머지 입력을 함께 보인다. 누적 시간은 각 구간의 표본 합계다.

| 경로 | 입력 | p50 ms | p99 ms | 누적 ms |
| --- | --- | ---: | ---: | ---: |
| Python 검증 · 1 | window | 0.0693 → 0.3002 | 1.4519 → 9.3544 | 751.36 → 3081.41 |
| Python 검증 · 2 | amount | 0.0601 → 0.0970 | 0.2826 → 0.4342 | 299.64 → 488.44 |
| Python 검증 · 2 | pair | 0.0423 → 0.0610 | 0.1362 → 0.1715 | 195.25 → 285.88 |
| Python 검증 · 2 | window | 0.0680 → 0.2960 | 0.2520 → 0.7495 | 321.54 → 1338.68 |
| Python 검증 · 2 | review | 0.0416 → 0.0413 | 0.1255 → 0.1264 | 184.35 → 185.87 |
| Python 왕복 · 1 | window | 15.4215 → 15.2718 | 111.4732 → 100.1194 | 4213.98 → 4065.00 |
| Python 왕복 · 2 | amount | 4.5357 → 4.8554 | 13.1433 → 13.8832 | 972.53 → 1000.18 |
| Python 왕복 · 2 | pair | 3.2579 → 3.1965 | 11.7493 → 11.7298 | 733.35 → 746.28 |
| Python 왕복 · 2 | window | 8.3882 → 8.5169 | 18.5714 → 16.9812 | 1762.27 → 1793.08 |
| Python 왕복 · 2 | review | 3.8273 → 3.7754 | 7.9842 → 7.6171 | 791.58 → 786.70 |
| Rust · 1 | window | 2.0275 → 2.0320 | 3.7959 → 4.2870 | 827.77 → 848.50 |
| Rust · 2 | amount | 0.6224 → 0.6222 | 2.0104 → 1.4708 | 260.76 → 251.38 |
| Rust · 2 | pair | 0.6118 → 0.6109 | 1.4138 → 1.5860 | 251.74 → 252.96 |
| Rust · 2 | window | 1.8256 → 1.8810 | 4.6577 → 2.8447 | 733.51 → 736.16 |
| Rust · 2 | review | 0.7468 → 0.7631 | 3.1003 → 1.9922 | 312.78 → 309.76 |

Python에서 행마다 판단 사본을 만들던 작업을 없애고 필드 검사를 공유했다. 상태의 이름과 단위를 확인하는 규칙도 복구 검사와 함께 쓴다. 두 구현에 42개 형태의 행에서 필드의 누락·추가·경계값을 포함해 12,430건을 넣었다. 정상 원본과 형식이 허용하는 변경을 포함한 648건을 수락했고 판정 순서까지 같았다(`sweep-*`). 모든 입력에 대한 증명은 아니다.

96행 검증 중앙값이 이전 0.0683ms에서 첫 구현 0.4235ms로 늘었다. 정리한 네 회차는 0.2960–0.3033ms였다. 첫 구현보다 약 28–30% 줄었지만 여전히 이전보다 비싸다. 1분 부하 평균은 측정 시작 시 15.1–89.2였다. 이 구간의 검증 p99는 네 회차에서 모두 늘어 최고 32.2601ms였다. Python 왕복과 Rust의 p99와 합계는 증감이 섞였다. 장비를 전용으로 쓰지 않았고 회차 간 차이를 모두 코드에 돌릴 수 없다.

검사 범위는 한 응답에 포함된 행의 형식과 상태 이력이다. 전략의 계산을 다시 실행하거나, 체결·거래소 지연·실시간 기한을 검증하지 않았다. 두 실행을 비교해 첫 차이만 표시하는 경로는 [#2241](https://github.com/hyophyop/qmtl/issues/2241)에서 따로 다룬다.

## 재현

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비하고 전체 Git 이력이 있는 체크아웃에서 실행한다. `bash scripts/check_install.sh`의 `run_rows` 네 줄과 `uv run --locked python -m pytest -q tests/scripts/test_run_row_evidence.py`로 설치판과 보관 자료를 확인한다. 아래 명령은 같은 이전 서버와 별도 SDK 세 벌을 사용한다. 출력한 임시 디렉터리에 측정값이 남는다. `checked` 회차를 한 번 더 실행하면 재측정할 수 있다.

```bash
set -eu
previous=c9de871237d5fe887999f338b13acb0c73fa840e
initial=58bf6347abdc0631d14c5a26600a1101615d3eb6
checked=99e6eb2667e53c4c992128826b9698424150865e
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
  cp scripts/run_command_cost.rs "$sdk/examples/"
  cargo build --release --locked --manifest-path "$sdk/Cargo.toml" \
    --target-dir "$tmp/build-$rev" --example run_command_cost --example verify_world
done
for rev in "$previous" "$checked"
do
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/run_row_replay.py \
    "$tmp/runtime/bin" --reader "$tmp/build-$rev/release/examples/verify_world" \
    >"$tmp/replay-$rev.jsonl"
  cat "$tmp/replay-$rev.jsonl"
done
for rev in "$initial" "$checked"
do
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/run_row_replay.py \
    "$tmp/runtime/bin" --sweep >"$tmp/sweep-$rev.jsonl"
done
cmp "$tmp/sweep-$initial.jsonl" "$tmp/sweep-$checked.jsonl"
cat "$tmp/sweep-$checked.jsonl"
for rev in "$initial" "$checked"
do
  for order in forward reverse
  do
    if [ "$order" = reverse ] && [ "$rev" = "$initial" ]; then continue; fi
    set --
    if [ "$order" = reverse ]; then set -- --reverse; fi
    (
      cd "$tmp/$rev"
      export PYTHONPATH="$PWD/python"
      uv run --locked python -m scripts.run_progress_probe --tools "$tmp/runtime/bin" \
        --before "$tmp/$previous/python/qmtl" --rows --groups 192 --replays 4096 "$@" \
        >"$tmp/python-$rev-$order.jsonl"
      uv run --locked python -m scripts.run_command_probe "$tmp/runtime/bin" \
        "$tmp/build-$previous/release/examples/run_command_cost" \
        "$tmp/build-$rev/release/examples/run_command_cost" --rows --groups 384 "$@" \
        >"$tmp/rust-$rev-$order.jsonl"
    )
  done
done
wc -l "$tmp"/*.jsonl
```
