# 평가와 모사의 행별 명령 대조

[행과 목록의 계약](../contracts/strategy_authoring.md)과 [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_commands.json)를 함께 확인한다. 예를 들어 수량 전략의 2행이 `O8`로 X를 4틱에 2로트 주문하는데 목록의 가격만 5틱인 응답이 있었다. 이전에는 개수와 첫 판단이 맞아 이 응답을 읽을 수 있었다. 이제 두 SDK가 세션 경계에서 `invalid_response`로 거절한다.

## 무엇을 대조했나

- `amount`의 13행 중 2·3·10·11행에서 신규·취소·신규·취소가 나왔다. `pair`의 10행 중 2·4·8행에서 신규·정정·신규가 나왔다. 정정과 취소의 대상은 거듭 참조할 수 있다. 각 명령의 ID는 한 번만 쓴다. 취소 요청 뒤의 미결 수량과 체결은 [수량과 상태](amount_state.md)에서 확인한다.
- 평가와 모사 각각에 대해 행에서 나온 명령을 해당 목록과 한 번에 비교했다. 가격·수량은 두 쪽의 JSON 타입까지 본다. 1로트와 참은 다르다. 이름 80자, 가격의 부호 있는 64비트 양 끝, 수량의 부호 없는 64비트 최댓값을 포함했다. [심사와 별도 철회](run_progress.md)의 소유 규칙은 유지했다.
- [원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m38-run-commands)의 `installed`는 설치한 Python·Rust 각각의 동기·비동기 결과다. 시험 서버는 실제 기록 월드의 접수증과 읽기 권한을 보존했다. 각 경로에서 빈 구간을 포함한 정상 중간 결과 30건을 확인했다. 내용·순서·누락·중복과 두 곳이 똑같이 잘못된 형식을 포함해 26가지씩 두 동작의 오류 52건을 거절했다. 최초 열기와 대사 대기에서도 각각 4건을 거절했다.
- 정상 열기 4건과 오류 후 원래 결과를 읽은 4건까지 각 경로에서 98회 조회했다. 상태 확인 한 번을 더한 요청·응답 본문 합계는 5,503B와 868,826B였다. 시험 서버에 변경·재개 요청은 없었고 새 참조 파일도 없었다. 네 경로에서 기존의 [재시작과 응답 유실 후 복구](accepted_run.md)도 다시 확인했다.
- 한 응답의 두 곳을 같은 유효한 값으로 바꾼 경우는 원본 저널과 대사해야 한다. 평가의 가상 명령과 모사에 기록한 명령 어느 쪽도 실제 체결의 근거로 쓰지 않는다. 외부 실측과 실계좌 주문은 생략했다.

## 같은 실행을 읽는 비용

macOS arm64에서 측정 순서를 매 쌍마다 바꾸고 두 번째 회차는 시작 순서를 뒤집었다. 구간별 예열 12쌍은 제외했다. 각 시간에는 실행 ID 확인, 로그 기록과 flush를 포함했다. 아래 화살표는 검사 추가 전과 최종 판이다. 전송량은 두 판에서 같았다. 마지막 열은 Python으로 연결 한 번을 쓴 요청과 응답의 HTTP 합계다. 두 언어의 측정 경로가 달라 언어끼리의 속도 순위로 해석할 수 없다.

| 입력 | 행 | 기준 | 요청 본문 B | 응답 본문 B | HTTP B |
| --- | --- | --- | --- | --- | --- |
| amount | 13 | 모사 명령 4건 | 56 | 10,703 | 11,110 |
| pair | 10 | 가상 명령 3건 | 56 | 8,103 | 8,509 |
| window | 96 | 가상 명령 1건 | 56 | 67,915 | 68,322 |
| review | 6 | 심사 대조군 | 56 | 11,422 | 11,829 |

`initial`은 Python 3.11.18에서 양쪽의 명령을 각각 해석한 첫 구현이다. `amount`의 검증 p50이 52.666µs에서 59.083µs로 늘었다. 최종 판은 한쪽의 형식을 확인하고 다른 쪽은 필드 일치와 숫자 타입을 검사한다. `paired`의 두 회차에서 추가 중앙값은 4.124µs와 4.333µs다. 이 구간의 1분 부하 평균은 37.8~45.2였다. 일부 p99와 합계가 늘었고 심사 대조군도 흔들렸다.

### Python의 검증과 핸들 생성

디코딩해 둔 동일 응답으로 4,096쌍을 비교했다. 합계는 ms, 나머지는 µs다.

| 회차 | 입력 | p50 | p95 | p99 | 최대 | 합계 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | amount | 51.667→55.791 | 81.375→92.375 | 293.542→335.208 | 69942.125→189842.958 | 550.778→860.273 |
| 1 | pair | 39.917→43.541 | 132.333→144.708 | 285.584→281.250 | 154467.917→86405.708 | 723.209→621.177 |
| 1 | window | 60.916→65.666 | 143.833→152.083 | 368.791→385.125 | 165383.958→116485.125 | 1034.217→888.010 |
| 1 | review | 41.208→41.042 | 48.667→48.958 | 223.667→191.250 | 87279.167→105650.334 | 627.560→587.095 |
| 2 | amount | 52.750→57.083 | 173.042→189.542 | 335.833→399.458 | 134440.000→169645.458 | 835.053→920.674 |
| 2 | pair | 39.750→43.375 | 144.500→158.458 | 311.542→335.500 | 150880.709→123822.625 | 557.142→1106.065 |
| 2 | window | 61.166→66.583 | 171.750→161.584 | 705.167→1525.750 | 93657.917→145435.625 | 761.637→1729.501 |
| 2 | review | 42.583→42.542 | 146.458→147.292 | 340.166→445.875 | 134930.083→104270.000 | 779.437→742.258 |

### Python의 로컬 기록 월드 조회

설치한 서버에서 192쌍씩 조회했다. 시간은 모두 ms다. p99는 8개 중 6개, 합계는 4개에서 줄었다.

| 회차 | 입력 | p50 | p95 | p99 | 최대 | 합계 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | amount | 3.963→3.886 | 10.809→9.782 | 73.394→43.520 | 83.249→58.222 | 1129.736→993.106 |
| 1 | pair | 3.177→3.122 | 6.034→8.227 | 26.049→70.623 | 38.946→81.674 | 746.572→997.790 |
| 1 | window | 9.842→10.092 | 43.229→64.967 | 103.485→94.379 | 133.434→134.130 | 2679.021→3169.179 |
| 1 | review | 4.227→4.343 | 10.760→10.858 | 43.387→40.890 | 81.465→41.625 | 1129.425→1154.279 |
| 2 | amount | 3.609→3.408 | 7.817→7.159 | 69.558→47.313 | 69.978→51.944 | 1042.893→907.587 |
| 2 | pair | 2.737→2.723 | 5.826→5.350 | 37.071→45.947 | 115.696→55.877 | 774.786→764.369 |
| 2 | window | 9.665→9.963 | 54.124→55.931 | 110.985→91.405 | 130.443→106.654 | 2840.726→2837.437 |
| 2 | review | 11.118→11.987 | 36.662→38.240 | 74.888→67.152 | 90.411→82.298 | 2831.802→2834.556 |

### Rust의 고정 응답 조회

`rust`는 release 빌드 두 개의 동기 SDK가 같은 로컬 HTTP 시험 서버에서 이미 접수한 실행을 384쌍씩 조회한 결과다. 시간은 모두 ms다. 1분 부하 평균은 90.7~93.7이었다. p99는 8개 중 4개, 합계는 3개에서 줄었다. 공유 빌드 디렉터리에서 두 실행 파일이 같았던 첫 빌드는 제외했다. 별도 디렉터리에서 빌드하고 `amount`·`pair`의 첫 명령 가격을 목록에서만 1틱 높인 응답을 먼저 보냈다. 이전 판이 수용하고 새 판이 거절한 뒤 정상 읽기를 측정했다.

| 회차 | 입력 | p50 | p95 | p99 | 최대 | 합계 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | amount | 2.129→2.164 | 6.586→5.981 | 14.293→12.722 | 28.372→16.868 | 1068.145→1031.323 |
| 1 | pair | 1.302→1.348 | 4.357→4.959 | 12.513→13.414 | 35.250→28.416 | 711.068→731.511 |
| 1 | window | 5.706→5.743 | 13.185→13.169 | 24.635→20.809 | 39.225→27.517 | 2448.212→2454.939 |
| 1 | review | 2.159→2.168 | 7.127→7.277 | 13.568→12.698 | 36.213→37.528 | 1150.517→1119.764 |
| 2 | amount | 2.083→2.143 | 6.174→6.546 | 9.060→13.306 | 15.564→19.519 | 1003.306→1078.864 |
| 2 | pair | 1.837→1.836 | 5.108→5.690 | 9.806→10.797 | 14.699→21.891 | 849.650→899.087 |
| 2 | window | 5.496→5.444 | 12.806→12.955 | 26.934→19.988 | 34.349→33.873 | 2405.205→2359.438 |
| 2 | review | 2.082→1.997 | 5.580→6.285 | 10.626→11.327 | 25.442→19.012 | 996.993→1005.834 |

## 공개 커밋으로 다시 측정한 결과

첫 검증 뒤 심사 원장 대조가 추가됐다. 아래 절차대로 공개된 검사 전·초기·최종 소스를 꺼내서 다시 확인했다. Python 서버 두 판은 각자의 임시 환경에 설치했다. Rust는 빌드 디렉터리를 나누고 수량과 두 시장 사례에서 가격이 1틱 다른 응답을 건넸다. 두 회차 모두 검사 전 실행 파일은 받아들였고 최종 실행 파일은 `invalid_response`로 거부했다. [반복 원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m38-run-commands)의 `rebuilt-initial`, `rebuilt-paired`, `rebuilt-rust`에서 이전 측정과 같은 횟수·시작 순서·기록 비용을 사용했다. 요청·응답 본문 크기는 이전과 같았다.

13행 모사에서 Python의 검증과 핸들 생성 p50은 검사 전보다 초기 판에서 5.999µs, 최종 판에서 4.333·4.250µs 늘었다. 1분 부하 평균은 초기 20.0~21.0, 최종 17.6~19.0이었다. 최종 판과 검사 전의 여덟 비교에서 Python 왕복 p50은 일곱 번, p99와 합계는 각각 세 번 줄었다. Rust의 고정 응답 조회는 1분 부하 평균 16.6~17.6에서 p50이 네 번, p99와 합계는 각각 여섯 번 줄었다. 부하와 응답 공급 방식이 다른 두 언어의 속도는 직접 비교하지 않는다.

## 재현

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비하고 전체 커밋 이력이 있는 저장소에서 실행한다.

```sh
set -eu
first=1a6d7c0ac0b227a4283d755596ab4e1652c2c465
trial=7fb111987d95b455b920f85956f0fd2afb040429
optimized=4597284d5beb0b9b18c54bb468d416461fd53037
checked=16da05f9627ab7553d9512a724de658eb4194a1e
git diff --exit-code "$optimized" "$checked" -- python rust
tmp=$(mktemp -d)
git worktree add --detach "$tmp/previous" "$first^"
git worktree add --detach "$tmp/initial" "$trial"
git worktree add --detach "$tmp/checked" "$checked"
for variant in previous checked
do
  tree="$tmp/$variant"
  (
    cd "$tree"
    cabal build exe:qmtl-kernel
    uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels-$variant"
    uv venv --python 3.11 "$tmp/runtime-$variant"
    uv pip install --no-index --python "$tmp/runtime-$variant/bin/python" "$tmp"/wheels-"$variant"/*.whl
  )
  mkdir "$tmp/probe-$variant"
  git -C "$tree" archive HEAD rust/qmtl-sdk | tar -x -C "$tmp/probe-$variant"
  crate="$tmp/probe-$variant/rust/qmtl-sdk"
  cp "$tmp/checked/scripts/run_command_cost.rs" "$crate/examples/"
  cargo build --release --locked --manifest-path "$crate/Cargo.toml" \
      --target-dir "$tmp/build-$variant" --example run_command_cost
  cp "$tmp/build-$variant/release/examples/run_command_cost" "$tmp/bin-$variant"
done
(
  cd "$tmp/initial"
  PYTHONPATH="$PWD/python" uv run --locked python -m scripts.run_progress_probe \
      --tools "$tmp/runtime-previous/bin" --before "$tmp/previous/python/qmtl" \
      --commands --groups 192 --replays 4096
)
cd "$tmp/checked"
bash scripts/check_install.sh
export PYTHONPATH="$PWD/python"
for order in '' '--reverse'
do
  uv run --locked python -m scripts.run_progress_probe --tools "$tmp/runtime-previous/bin" \
      --before "$tmp/previous/python/qmtl" --commands --groups 192 --replays 4096 $order
  uv run --locked python -m scripts.run_command_probe "$tmp/runtime-checked/bin" \
      "$tmp/bin-previous" "$tmp/bin-checked" --groups 384 $order
done
```
