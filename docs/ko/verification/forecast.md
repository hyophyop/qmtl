# 학습에서 사후 평가까지 재현하기

[첫 평균을 확인한 설치본](../getting_started.md)을 사용한다. 이 실습에서 확인할 질문은 “610ms까지 도착한 자료로 어떤 변경안을 만들었고, 655ms에 확인한 결과로 어떻게 평가했는가?”다. 시각과 계정은 작성자가 제공한 재생 입력이다.

## 같은 프로젝트를 두 언어로 연다

저장소 루트에서 순서대로 실행한다. Python이 제출한 요청과 같은 ID와 입력을 Rust로 제출한다. 먼저 실행한 프로그램이 로컬 서비스를 닫은 다음에 다른 프로그램을 시작한다.

```sh
umask 077
root=$(mktemp -d /tmp/qmtl-study.XXXXXXXX)
export PATH="$PWD/.qmtl-sdk/bin:$PATH"
.qmtl-sdk/bin/python examples/python/forecast.py local "$root/project" > "$root/python.json"
cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example forecast -- local "$root/project" > "$root/rust.json"
.qmtl-sdk/bin/python -m json.tool "$root/python.json"
qmtl trace --project "$root/project" --id example-forecast
qmtl-rs trace --project "$root/project" --id example-grade
```

[Python 예제](https://github.com/hyophyop/qmtl/blob/next/examples/python/forecast.py)는 `Session.study`에 `Fit`, `Forecast`, `Grade`를 전달한다. [Rust 예제](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/forecast.rs)는 `Study::fit`, `Study::forecast`, `Study::grade`로 각 요청을 만든다. 두 SDK의 비동기 세션도 `study`를 지원한다. [운영자가 시작한 게이트웨이](services.md)에서는 두 예제의 `local "$root/project"`를 `connect PROFILE`로 바꾼다. 프로필은 운영자가 발급한 비공개 파일이다.

## 출력에서 원인을 찾는다

두 파일을 JSON으로 읽고 단계마다 `receipt.run`, `receipt.artifact`, `progress.reference`와 `progress.result`가 같은지 확인한다. 단계 사이에는 서로 다른 실행 ID가 있어야 한다. [표본과 기준](../contracts/forecast.md)에서 산출한 다음 값을 대조한다.

| 요청 ID | 확인할 항목 | 기대값 |
| --- | --- | --- |
| `example-fit` | `fit.progress.result`의 라벨과 구간별 개수 | 10개 호가에서 9개 라벨, 마지막 확인 575ms, 완성 600ms |
| `example-forecast` | `forecast.progress.trace.input.model`과 학습 참조, 점수와 수량 | 1틱에서 2/3, 증가, 보유 3 → 목표 8, 의도 5, 추가 후보 3 |
| `example-grade` | `grade.progress.trace.input.prediction`과 예측 참조, 사후 결과 | 650ms 호가를 655ms에 확인, 상승, 제곱 오차 1/9 |

`progress.orders`는 비고 `grant.trade`와 `progress.trading`은 거짓이다. 기존 주문의 일부가 체결된 이후에는 재고와 잔량 양쪽이 같은 체결까지 반영됐는지부터 확인한다.

## 실패와 정정을 조사한다

- 접수 전 오류는 `stage`, `error`, `next`를 확인한다. 예를 들어 사후 라벨이 저장·변환을 거쳐도 피처에 포함되면 `noncausal_input`이다.
- 접수 뒤에는 원래 ID로 조회한다. `progress.complete`가 거짓이면 `state`, `stage`, `next`를 읽는다. 입력과 권한을 확인하지 않고 새 모형으로 대체하지 않는다. `recovery_required`면 기존 자료를 보존하고 [저널과 소유자](services.md)를 대조한다.
- 원천을 정정할 때는 판본과 요청 ID를 바꾸고 새 모형·예측 참조를 순서대로 사용한다. 같은 판본을 덮어쓰면 `source_conflict`다. 이전 빌드의 완료 결과는 원래 권한으로 조회하며 새 계산에는 현재 빌드에서 받은 참조가 필요하다.

[원천 복구](../contracts/forecast.md)가 필요한 경우 쓰기를 멈추고 같은 프로젝트의 보존한 원본과 검증 기록을 대조한다. 임의로 호가를 다시 채우면 원래 판본을 확인할 수 없다. 원래 근거를 복구한 뒤 같은 실행을 조회하고, 미완료 요청은 기존 ID로 재개한다. [설치 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/forecast_repair.py)은 임시 프로젝트에서 기록 누락·변경과 산출물 유실을 각각 재현한다.

[계보 복구 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/study_lineage.py)에서는 `example-grade`와 같은 평가가 앞선 예측과 학습에 모두 의존하는지 확인한다. `research_journal / recovery_required`이면 [두 소유자의 근거](../contracts/forecast.md)를 조사한다. 학습의 Gateway 확인 기록만 유실된 경우 아래처럼 원래 학습을 먼저 재개한다. 예측의 참조가 원래 값과 같은지 확인한 뒤 마지막 명령으로 보류된 평가를 재개한다.

```sh
qmtl resume --project "$root/project" --id example-fit
qmtl-rs trace --project "$root/project" --id example-forecast
qmtl resume --project "$root/project" --id example-grade
```

[구간 제출 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/forecast_windows.py)은 10번을 550ms에 고정한 뒤 서비스를 다시 시작한다. 11번을 650ms로 제출할 때는 `source_conflict`의 단계가 `research_time`인지 확인한다. 올바른 600ms 자료로 다시 제출하면 점수 2/3과 사후 오차 1/9를 얻는다. `recovery_required`가 나온 경우 [구간 양쪽의 원본과 검증 기록](../contracts/forecast.md)을 먼저 확인한다. 순번 자체를 읽을 수 없어 손상 범위를 정할 수 없으면 해당 판본 전체를 보류한다. 다른 시계열과 판본은 별도로 조회한다.

아래 명령으로 [독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/forecast.json)과 [두 모드의 설치 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/forecast_checks.py)을 대조한다. 첫 명령은 순수 계산을, 두 번째는 설치·재시작과 정정 전후의 결과를 확인한다.

```sh
cabal test contracts --test-show-details=direct
bash scripts/check_install.sh
```

이 실습은 고정한 한 구간의 경험 비율과 지정가 변경안을 다룬다. 외부 모형, 실제 시세 수집의 정확성, 예측력, 실계정 주문과 수익성은 검증하지 않는다. 기록용 전송과 승인은 [B1 실습](campaign.md)에서 별도로 확인한다.
