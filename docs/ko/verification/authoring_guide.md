# 전략 작성 가이드를 처음부터 실행하기

[전략 작성 가이드](../contracts/strategy_authoring.md)를 순서대로 따라갈 때 `pair`에는 주문 출력이 아직 없다. 시장을 바꿀 때는 출력까지 연결한 `revised`를 사용한다. 이전 조각에서 만든 조건과 상태도 뒤에서 쓰므로 같은 언어의 예제를 한 파일로 실행한다.

## 첫 평가와 파일 비교

[로컬 세션이 포함된 설치](../getting_started.md)를 마치고 저장소 루트에서 [Python 예제](https://github.com/hyophyop/qmtl/blob/next/examples/python/authoring_guide.py)와 [Rust 예제](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/authoring_guide.rs)를 실행한다. 두 예제 모두 같은 호스트에 설치한 `qmtl-runtime`을 사용한다. 기존 출력 디렉터리는 거절한다.

```sh
out=$(mktemp -d)
python -I examples/python/authoring_guide.py "$out/python"
cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml \
  --example authoring_guide -- "$out/rust"
for declaration in "$out"/python/*.json
do
  cmp "$declaration" "$out/rust/${declaration##*/}"
done
printf '%s\n' "$out"
```

- 각 예제가 만든 `paper`에서 `day1@7`을 한 번 평가했다. 6행 중 중복 1행을 제외하고 판단 5건이다. X의 첫 호가 41에서 범위가 13틱이라 `empty`다. 접수증과 작업은 각각 한 건, 가상·기록 명령은 모두 0건이다.
- `desk.half_edge`와 `desk.confirm_bid`는 예제 월드에 준비되어 있다. 별도 등록 목록에는 `lab.watch` 1판만 생겼다. 나머지 선언은 제출하지 않았다. 두 디렉터리에서 같은 이름의 전략 15개는 바이트 단위로 일치했다. 로그·프로젝트 ID·요청 ID는 비교 대상에서 제외했다.
- [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/authoring_guide.json)와 첫 평가, 목표 수량, 기존 출력의 재사용, 100ms에서 51ms로 바꾼 기한, 시장 교환, 직전 값의 단위와 연산 판본을 대조했다. 내보낸 배열을 지워도 원본이 바뀌지 않았다. [실행 예제 검사](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_authoring_guide.py)는 문서 조각이 각 파일 안에 순서대로 있는지 확인한다. 문서에서 읽은 코드를 직접 실행하지 않는다.

## 실행 비용

[원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m39-authoring-guide)의 `installed`는 새 로컬 프로젝트에서 프로세스 시작부터 평가, 등록, 저장과 종료까지 한 번씩 잰 값이다. 개발 빌드의 Rust와 Python 3.11.18을 썼다. 빌드와 설치, 재실행 거절 검사는 시간에서 제외했다.

| 구현 | Python 초 | Rust 초 | 첫 결과 출력 B (Python / Rust) |
| --- | ---: | ---: | --- |
| 초기 예제 | 7.447 | 7.837 | 862 / 778 |
| 공백 축소와 고정 배열 | 7.573 | 9.310 | 778 / 778 |
| 결과를 변수에 받은 뒤 출력 | 8.956 | 9.784 | 778 / 778 |

두 SDK 모두 전략 파일 합계는 8,314B다. 출력 바이트에는 줄바꿈이 포함된다. 전체 실행 시간은 두 언어에서 모두 늘었다. 한 번씩 서로 다른 호스트 부하에서 실행한 값으로 코드 변경의 영향만 분리할 수 없다.

`paired`는 Mac arm64에서 Python이 이미 읽은 전략 15개를 한꺼번에 내보낸 시간이다. 하위 식이 없는 값에서 각 인자를 다시 검사하는 단계를 줄였다. 타입과 깊이는 생성 시 확인하며 등록 연산에는 항상 입력 식이 있다. 새 배열 생성, 원본과 대조, 파일 기록과 flush를 포함하고 HTTP는 사용하지 않았다. 매회 먼저 실행할 판을 바꾸고, 준비 12쌍을 제외한 1,024쌍의 순서를 다음 회차에 뒤집었다.

| 회차 | p50 µs | p95 µs | p99 ms | 합계 ms |
| --- | --- | --- | --- | --- |
| 1 | 190.250 → 183.000 | 292.667 → 333.416 | 31.490 → 14.494 | 908.648 → 657.599 |
| 2 | 186.292 → 178.792 | 203.875 → 194.375 | 1.462 → 6.249 | 496.496 → 829.018 |

두 회차 모두 중앙값은 줄었다. p99와 합계는 두 번째 회차에 늘었다. 측정 당시 1분 부하 평균이 약 106이었다. Rust 내보내기만의 시간, 외부 서비스 지연과 실주문은 확인하지 않았다.

## 부하가 낮을 때 다시 확인한 결과

부하가 높을 때의 결과를 보존하고 같은 15개 전략을 다시 내보냈다. 1분 부하 평균 9.27에서 같은 순서로 짝지은 1,024쌍씩 두 회차다. `paired-repeat`에는 초기 구현과 최종 구현의 시간이 들어 있다.

| 회차 | p50 µs | p95 µs | p99 µs | 합계 ms |
| --- | --- | --- | --- | --- |
| 1 | 182.417 → 174.834 | 201.709 → 197.000 | 249.375 → 225.625 | 191.887 → 183.912 |
| 2 | 180.291 → 172.875 | 196.084 → 188.000 | 227.125 → 229.584 | 188.810 → 181.126 |

각 SDK의 전체 실행도 초기와 최종 구현을 짝지어 여섯 번씩 확인했다. 홀수 회차는 초기 구현부터, 각 구현에서 Python부터 실행했다. 짝수 회차에는 두 순서를 모두 뒤집었다. 매번 새 프로젝트를 썼다. 다음 값은 설치판을 재사용한 `installed-repeat`과 Git에서 다시 빌드한 `installed-rebuilt`의 결과다. 모든 실행에서 파일 15개는 바이트 단위로 일치했고 첫 평가의 관측값은 독립 사례와 일치했다. 매번 기존 폴더에 대한 두 번째 실행은 거절했다.

| 설치판 | 언어 | 중앙값 초 | 합계 초 | 최종 구현이 더 빠른 쌍 |
| --- | --- | --- | --- | ---: |
| 기존 | Python | 3.0975 → 3.1019 | 19.4826 → 18.9383 | 3/6 |
| 기존 | Rust | 2.9649 → 2.9993 | 17.8657 → 18.1174 | 2/6 |
| 재빌드 | Python | 3.1257 → 3.0580 | 18.7451 → 18.5932 | 3/6 |
| 재빌드 | Rust | 2.8811 → 3.0128 | 18.2032 → 18.6656 | 3/6 |

기존 설치판의 1분 부하 평균은 5.98~7.76, 재빌드는 12.80~18.13이었다. Python의 내보내기 중앙값과 합계는 두 회차 모두 줄었다. 전체 실행 합계는 두 번 모두 Python에서 줄고 Rust에서 늘었다. 두 언어의 전체 실행이 빨라졌다고 판단할 근거는 부족하다. 사례 수가 적어 전체 실행의 p99는 추정하지 않았다.

## 검증 재현

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 `bash scripts/check_install.sh`는 빌드한 휠과 크레이트로 저장소 밖에서 [양쪽 예제를 검사](https://github.com/hyophyop/qmtl/blob/next/scripts/authoring_guide_checks.py)한다. 아래는 같은 저장소에서 내보내기 비용을 비교하는 명령이다.

```sh
repo=$PWD
initial=e0c4c286a765ba4e7b866291c0dc3f67119a28b9
compact=67304db2c96d5642c17a5827be247b2e5e5abb26
checked=c8d08b62330534a57d70904ecda2ac49e1e66039
tmp=$(mktemp -d)
git archive "$initial" python/qmtl | tar -x -C "$tmp"
git worktree add --detach "$tmp/current" "$checked"
git diff "$initial" "$compact" -- python/qmtl/expressions.py
cd "$tmp/current"
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.authoring_guide_probe \
    --before "$tmp/python/qmtl" --pairs 1024
```

이어서 같은 셸에서 휠과 크레이트를 각각 새로 빌드하고 설치한 뒤 전체 예제를 비교한다. 두 판본의 빌드 산출물은 별도 폴더에 둔다.

```sh
cd "$repo"
git worktree add --detach "$tmp/original" "$initial"
for variant in first result
do
  if [ "$variant" = first ]; then tree="$tmp/original"; else tree="$tmp/current"; fi
  package="$tmp/$variant"
  (
    cd "$tree"
    cabal build exe:qmtl-kernel
    uv run --locked python -m scripts.package_sdk
    uv run --locked python scripts/build_research_wheel.py --out "$package/artifacts"
    uv run --locked python -c 'from pathlib import Path
import sys
from scripts.sdk_conformance import install
install(Path(sys.argv[1]).resolve())' "$package"
    cp examples/python/authoring_guide.py "$package/"
  )
done
uv run --locked python -m scripts.installed_guide_probe "$tmp/first" "$tmp/result"
```
