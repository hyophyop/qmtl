# 등록 연산의 이름과 계산 의미 대조

[등록 연산](../architecture/sdk.md)으로 만든 계산이 작성자의 함수와 달라질 수 있는 경우를 [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operation_bindings.json)로 확인했다. 이름과 서명이 같아도 생성자가 다르면 가격이나 수량이 바뀐다. [전략 작성 가이드](../contracts/strategy_authoring.md)의 세 선언은 이름·판본과 등록 검산값을 그대로 쓸 수 있다.

## 차이를 찾고 다시 등록하기

| 사례 | 작성한 함수의 결과 | SDK 생성자를 쓴 결과 |
| --- | --- | --- |
| −3틱을 2로 내림 나눈 뒤 생성자가 1틱을 더함 | −1틱 | −2틱 |
| 두 조건이 참이고 가격이 4틱일 때 `Full.bid`가 1랏을 더함 | 2랏 | 1랏 |
| 값이 있는 참을 `Missing`으로 간주 | 다음 상태 거짓, 빈 집합 | 다음 상태 참, 4틱에 1랏 |

수정 전에는 첫 두 경우에 Python과 Rust 모두 다른 계산을 받아들였다. Rust에서 `Ok`가 2틱을 더하는 같은 서명의 함수이면 첫 입력의 직접 계산은 0틱, 선언한 계산은 −2틱이었다. Python에서는 정상적인 `Missing`을 바깥 함수에서 가져와도 거절했다.

- Python에서 `unsupported_operation`의 단계가 `operation`이고 위치가 `source`라면 바깥 함수와 모듈의 이름을 함께 확인한다. SDK의 `Ticks`, `Full`, `Missing`과 내장 `isinstance`를 그대로 사용한다. 다른 함수의 소스를 가리키는 래퍼를 벗겨 원래의 계산에 직접 `@operation`을 붙인다. 빈 참조와 사용자 코드를 실행해야 대상을 알 수 있는 이름도 거절한다.
- Rust에서 `E0308`이면 `Ticks`와 `Ok`가 각각 SDK와 표준 라이브러리의 생성자인지, 처리기 서명의 `Full`과 `Observed`가 SDK 타입인지 확인한다. 다른 생성자와 타입을 같은 이름으로 바꾼 반례 4개는 이전 판에서 컴파일됐고 수정 후 모두 거절됐다. 같은 대상을 가져온 별칭은 통과했다.
- 설치한 Python에서 잘못된 세 선언을 거절한 뒤 등록 목록은 이전과 같았고 제출 요청은 없었다. 같은 이름과 판본으로 정상 선언을 등록했다. 설치한 Rust에서 이를 읽고 다시 등록했다. 양쪽에서 내림 나눗셈 7건, 연속 확인 4건, 누락을 포함한 선택형 입력 6건과 빌드 식별자 3개가 일치했다. 별도 실행에서도 [저장 파일 교환과 중단 복구](operations.md)를 확인한다.

첫 Python 시험은 13건 중 7건이 실패했다. 추가 시험에서 동적으로 이름을 찾는 사전이 조회 코드를 실행하는 경우도 재현해 차단했다. 선언을 확인할 때 사용자 함수를 시험 삼아 호출하지 않는다. 반례의 직접 계산은 시험에서만 수행했다. 검증 범위는 사용자가 관리하는 소스와 SDK의 지원 구문이다. 임의의 함수가 수학적으로 동등한지, 실행 중 소스나 SDK 자체가 변조되지 않았는지 증명하지 않는다.

## 선언과 실행 비용

[측정 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m41-operation-bindings)의 `initial`은 검사 전과 첫 구현, `improved`는 첫 구현과 최종 판, `final`과 `rust`는 검사 전과 최종 판의 비교다. 표의 화살표도 검사 전에서 최종 판으로의 변화다. macOS 26.5.2 arm64에서 판마다 12번 준비 실행 후 각 쌍의 순서를 번갈아 바꾸고, 두 번째 회차는 시작 순서를 뒤집었다. 다른 검증도 실행 중이었다. 시스템 부하는 각 기록의 `load`에 남겨 두었다. 각 합계는 한 판의 한 회차에 해당한다.

### Python

Python 3.11.18에서 각 구간을 회차당 1,024쌍 실행했다. 선언에는 함수 소스 읽기와 명세 직렬화, 계산에는 이미 선언한 연산을 사용했다. 전체 구간에는 선언, 등록 본문 생성과 17개 계산이 들어간다. 각 구간에서 결과 바이트 확인과 임시 로그 쓰기·버퍼 비우기까지 포함했다. 로그는 각각 112·252·1,189B다. 등록 본문 246·262·429B는 양쪽이 일치했다. HTTP를 사용하지 않았다.

| Python 구간 | p50 µs | p99 µs | 합계 ms |
| --- | ---: | ---: | ---: |
| 선언 3개 · 1 | 580.500 → 481.833 | 1717.500 → 1324.916 | 705.701 → 577.744 |
| 선언 3개 · 2 | 576.250 → 479.042 | 1870.875 → 1656.917 | 717.667 → 600.318 |
| 계산 17건 · 1 | 45.500 → 45.375 | 193.541 → 188.417 | 53.660 → 54.256 |
| 계산 17건 · 2 | 46.250 → 46.291 | 177.042 → 192.083 | 55.957 → 56.505 |
| 선언부터 로그까지 · 1 | 667.833 → 568.750 | 3383.000 → 2192.666 | 895.542 → 733.539 |
| 선언부터 로그까지 · 2 | 659.625 → 563.083 | 1391.458 → 1172.084 | 740.609 → 628.660 |

첫 구현에서 선언 중앙값이 3.292·3.999µs 늘었다. 구문 트리 두 개를 문자열로 변환하던 과정을 없애고 필드의 타입과 값을 직접 대조했다. 세 함수의 필드 편집 1,287건에서 이전 구문 판정과 일치했다. 최종 판의 전체 구간 중앙값은 검사 전보다 14.8%·14.6% 줄었다. 계산만의 합계는 두 회차에서 모두 늘었다. 첫 구현과 최종 판을 비교한 두 번째 회차에는 선언 p99가 1,931.084→1,960.875µs로 늘었다.

### Rust

rustc 1.100.1로 서로 다른 출력 디렉터리에 빌드했다. 반례 4개의 수락 여부가 다른 것을 먼저 확인했다. 회차당 128쌍으로 같은 정상 선언을 포함한 검사 프로그램의 타입 확인과 메타데이터 생성 시간을 쟀다. 컴파일러 시작과 진단 수집을 포함하고 의존성 빌드와 링크는 제외했다.

| Rust 구간 | p50 ms | p99 ms | 합계 초 |
| --- | ---: | ---: | ---: |
| 컴파일 검사 · 1 | 69.698 → 72.873 | 197.416 → 151.344 | 10.472 → 10.562 |
| 컴파일 검사 · 2 | 66.745 → 67.790 | 123.193 → 124.240 | 9.132 → 9.416 |
| 프로세스 전체 · 1 | 9.278 → 9.319 | 15.855 → 62.031 | 1.253 → 1.404 |
| 프로세스 전체 · 2 | 9.014 → 8.967 | 12.484 → 11.194 | 1.178 → 1.166 |

정상 입력의 최적화 실행 파일은 두 판의 SHA-256이 같았다. 전체 프로세스에는 시작부터 로컬 고정 응답 여섯 건, 계산 결과 대조, 종료와 653B 로그 기록까지 들어간다. HTTP 본문은 상태 확인, 목록, 등록 세 건과 요청 범위 조회를 합쳐 송신 1,022B, 수신 1,530B였다. 두 판의 크기가 같았다. 첫 회차의 실행 p99가 15.855→62.031ms로 변했다. 같은 실행 파일의 변동으로, 컴파일 단계의 변경으로 실행 속도가 향상됐다는 근거가 되지 않는다. 실계좌 주문과 외부 시세 실측은 생략했다.

아래 명령으로 새 디렉터리와 가상 환경에서 얻은 22행을 `fresh-`로 시작하는 파일에 담았다. Python의 전체 구간 중앙값은 674.709→575.541µs, 670.292→570.416µs였다. 계산만의 합계는 이번에는 두 번 모두 줄었고 p99는 늘었다. Rust 컴파일 검사 중앙값은 69.283→71.814ms, 67.679→69.652ms였다. 두 실행에서 공통으로 확인한 변화는 Python의 선언 비용 감소와 Rust 컴파일 검사 중앙값 증가다.

## 재현

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비한다. 현재 설치판 시험은 저장소 루트에서 `bash scripts/check_install.sh`로 실행한다. 아래 비교에는 커밋 이력과 Cargo의 잠긴 의존성 캐시가 필요하다. 새 디렉터리에 소스를 풀어 빌드하고 마지막에 경로를 출력한다.

```sh
set -eu
old=c873700b02f05c9a25108f946c142c9e19f869dd
initial=c030a62ca48d5efd836d4e8391b36ef10aa1581f
checked=f7ca8026e89de176230a7dddc073c18337ad5db3
tmp=$(mktemp -d)
mkdir "$tmp/old" "$tmp/initial" "$tmp/checked"
git archive "$old" python/qmtl rust/qmtl-sdk | tar -xf - -C "$tmp/old"
git archive "$initial" python/qmtl | tar -xf - -C "$tmp/initial"
git archive "$checked" | tar -xf - -C "$tmp/checked"
cd "$tmp/checked"
cabal build exe:qmtl-kernel
uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheel"
uv venv --python 3.11 "$tmp/env"
uv pip install --no-index --python "$tmp/env/bin/python" "$tmp"/wheel/*.whl
for variant in old checked
do
  crate="$tmp/$variant/rust/qmtl-sdk"
  client="$crate/examples/binding_client.rs"
  cp rust/qmtl-sdk/checks/operation_bindings.rs "$client"
  cat >>"$client" <<'RS'

fn main() -> Result<()> {
    let path = std::env::args().nth(1).unwrap();
    println!("{}", verify(&path)?);
    Ok(())
}
RS
  cargo build --release --locked --offline -j 3 --manifest-path "$crate/Cargo.toml" \
    --example binding_client --target-dir "$tmp/$variant/target"
done
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.operation_registration_probe --tools "$tmp/env/bin" \
  --before "$tmp/old/target/release/examples/binding_client" \
  --checked "$tmp/checked/target/release/examples/binding_client" --pairs 128
PYTHONPATH="$tmp/initial/python:$PWD/python" uv run --locked python \
  -m scripts.operation_binding_probe --before "$tmp/old/python/qmtl" --pairs 1024
for variant in initial old
do
  uv run --locked python -m scripts.operation_binding_probe \
    --before "$tmp/$variant/python/qmtl" --pairs 1024
done
printf '%s\n' "$tmp"
```
