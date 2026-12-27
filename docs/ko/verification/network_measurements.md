# M11 경로를 바꿔도 남아야 할 기록과 비용

**5ms 안에 모든 모의 명령을 쓸 수 있다는 근거가 없다.** [M10에서 보존한 수신 기록](receiver.md)을 다시 보면 보통 부하에서 처음 기한을 넘기는 곳은 주로 명령 원장이다. 여러 소비자에게 입력이 몰리면 시세 적용을 기다리며 기한을 쓰기도 한다. 따라서 두 지연을 분리해 측정했다. 측정한 선택 기능은 자동으로 켜지 않는다.

## 무엇을 복구하는가

- [두 SDK의 구독](../contracts/market_data.md)은 논리 그래프와 요청 계획을 분리한다. 같은 요청 ID로 연결 수나 종목 그룹을 바꾸면 충돌한다. 수신기가 프로젝트의 접속 횟수와 새 세대를 한 트랜잭션에 기록한다. 기존 형식은 채택·보류 이력으로 세대의 하한을 복원한다. 세대 발급 실패 때 차감도 되돌린다. 종료 중인 연결은 종료할 때까지 한도를 차지한다.
- [공유 수신 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_market_host.py)에서 A는 41 이후 철회, B는 42까지 처리했다. 2번 연결의 옛 세대에서 온 43은 배제했다. 2세대에서 받은 43은 선택 직후 멈췄다. 151μs에 B만 43을 적용했고 원천 세션 S, 수신 시각 118μs와 만료 168μs를 유지했다. 재생은 당시 선택을 읽는다. 후보 경로를 다시 고르는 실험은 별도 실행이다.
- [기록 실행기](dispatch.md)의 `Journal.read().issued`는 경로를 기록한 발행의 키·지문·소유자 세대·주문·예약을 계획·풀·연결·세대·스트림·시도에 연결한다. 새 명령과 소비 근거를 같은 확정에 넣는다. 이전 형식에서 알 수 없는 경로를 만들어 내지 않는다. [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/network_paths.json)에서 다른 경로로 중복 요청해도 전송 권한은 되살아나지 않는다. 뒤늦은 체결 2단위를 한 번 반영해 예약 5에서 3이 남는다.
- [교체 판정](../architecture/network.md)은 열린 연결·준비·종료·보호 여력을 포함한다. 고정 목표를 보존하고 준비 전과 첫 유효본 이후에 판본·남은 예산·근거 수명을 다시 검사한다. 이는 명시적으로 제공한 합산 사용량 또는 사전 배정 한도 안에서만 유효하다. 다른 프로젝트의 IP 사용량은 알 수 없다.

## 처음 5ms를 넘은 위치

[기존 세 회차](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/baseline.json)는 회차마다 예정 570건에서 단절 15건을 뺀 모의 명령 555건이 모두 늦었다. 각 명령을 처음 넘은 경계에 한 번만 센다. 마지막 회차에서 수신 16, 선택 1, 적용 시작 125, 판단 0, 소비자 확정 28, 판단 파일 기록 4, 실행기 시작 3, 명령 원장 378, 마지막 파일 쓰기 0건이다. 세 회차의 명령 원장 첫 초과는 407·397·378건이다.

마지막 회차의 정상 1경로 첫 사건은 예정부터 판단 기록까지 4.057ms, 실행기 시작까지 4.097ms였다. 원장 작업 자체가 5.569ms여서 확정은 9.666ms, 331바이트 쓰기 완료는 9.795ms였다. 이 수치는 수신부터 거래소 승인까지의 시간이 아니다. 공개 입력 A의 0번부터 매 20번째 가용 대상에 별도 합성 X 계정을 연결해 기록한 비용이다.

## 상세 계측 자체의 비용

[계측 조건](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/protocol.json)과 [검산 결과](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/probe.json) · `08857759`, 2026-12-27 06:48:58~06:53:03 UTC, Darwin 25.5.0 arm64, 논리 CPU 10개, Python 3.11.18, SQLite 3.55.0. 각 부하에서 공통 로그만 또는 작업자 구간 계측도 켜고 각각 세 번씩 순서를 바꿔 새 프로세스로 실행했다. 두 구성 모두 필수 명령 117건 중 117건이 늦었다.

| 부하와 경로 수 | 필수 명령 | 명령 기록 p99 기본 → 상세 ms | 상세 선택 시 쓰기 소유자 대기 p99 ms | 상세 발행 전 SQLite 확정 p50 ms |
| --- | ---: | ---: | ---: | ---: |
| 정상 4 | 30 | 19.983 → 17.912 | 0.028 | 6.259 |
| 집중 4 | 21 | 33.146 → 33.713 | 1.901 | 5.408 |
| 집중 4, A·B 공유 | 21 | 37.860 → 38.761 | 6.953 | 5.611 |
| 편중 4 | 21 | 31.906 → 32.823 | 1.035 | 5.604 |
| 단절 1 | 24 | 21.413 → 18.740 | 0.012 | 6.071 |

정상 4경로에서 명령 원장 첫 초과는 기본 21건, 상세 24건이다. 상세 24건 중 12건이 SQLite 확정, 7건이 커널 호출 안에서 처음 넘었다. 커널 호출 p50은 0.609ms였다. 공유 집중에서는 계측을 추가하자 세 번 합친 CPU가 96.618ms 늘고 판단 기록 초과가 42건 늘었다. 실행 순서와 호스트 부하도 영향을 준다. 각 구간의 백분위는 다른 명령에서 올 수 있으므로 더하지 않는다.

## 선택 기능을 하나씩 바꾼 비용

[사전에 고정한 비교](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/adoption.json) · `7fcc6248`에서 다섯 부하 × 열 구성 × 세 반복을 각각 새 프로세스로 실행했다. 위 계측 시험과 구분해 이번에는 모든 구성에서 명령에 물리 시도를 기록했다. 수신은 WAL/FULL, 발행은 WAL/FULL과 `fullfsync`를 유지했다.

- `off`는 추가 작업자·대기열·후보 수집이 없다. `direct`는 임시 이름 사전을 만들지 않고 같은 저장 열을 직렬화한다. 인코딩하지 않고 이 변화를 관찰할 수 없어 관찰 전용 대조를 따로 두지 않았다.
- `ready-observe`는 쓰기 소유자가 풀렸을 때 이미 제출된 작업을 최대 네 건까지 세고 한 건씩 확정한다. `ready`는 해당 작업을 한 트랜잭션으로 확정한다. 묶음을 채우는 대기는 없다. 각 소비자의 위치와 실패 복구 범위를 분리한다. 선택 다음에 확정하는 적용은 별도 경계다.
- `workers-observe`는 계정 배정만 계산한다. `workers`는 독립된 합성 계정을 두 작업자로 나눈다. 한 계정의 원장과 전송은 같은 작업자에 남는다.
- `all`과 두 기법씩 결합한 세 구성을 각각 한 기법을 뺀 구성과 대조했다. [결과](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/candidates.json)의 `pairs`에 같은 반복·사건·소비자끼리 짝지은 차이와 첫 악화를 남겼다. `us` 쌍은 p50·p99다. `record`는 판단 파일, `write`는 모의 명령 파일까지다. `stage_us`는 구간 자체의 시간이다.

같은 호스트에서 2026-12-27 06:57:13~07:17:51 UTC에 순서대로 실행했다. 다른 개발·검사 부하가 있었고 CPU를 전용으로 배정하지 않았다. 각 구성에서 관측 예정 2,880건 중 수신 불가 75건, 필수 2,805건이다. 누락·중복·만료·종료 시 적체는 0이다. 모든 구성에서 모의 명령 117건을 한 번씩 썼고 모두 5ms를 넘었다.

| 구성 | 판단 초과 | 판단 기록 초과 | 대기 한도 초과 | 준비·종료 포함 CPU 합계 ms |
| --- | ---: | ---: | ---: | ---: |
| off | 1,192 | 1,340 | 589 | 9,646.9 |
| direct | 1,191 | 1,326 | 599 | 9,908.6 |
| ready-observe | 1,180 | 1,343 | 536 | 9,784.2 |
| ready | 1,176 | 1,298 | 514 | 9,624.7 |
| workers-observe | 1,130 | 1,275 | 552 | 9,511.5 |
| workers | 1,164 | 1,301 | 506 | 9,546.5 |
| ready-workers | 1,190 | 1,312 | 636 | 9,931.9 |
| direct-workers | 1,130 | 1,259 | 542 | 9,690.7 |
| direct-ready | 1,174 | 1,301 | 569 | 9,744.7 |
| all | 1,159 | 1,275 | 602 | 9,920.9 |

공유 집중에서 `ready-observe`와 `ready`의 쓰기 확정은 792회와 566회였다. 판단 기록 p99가 `off → ready-observe → ready`에서 31.881 → 25.721 → 22.769ms로 낮아졌지만 모의 명령 p99는 36.629 → 36.583 → 38.765ms였다. A의 판단 기록 초과는 271 → 277건, B는 281 → 281건이었다(끔 → 적용). 정상 4경로에서는 `workers`가 초과를 154 → 100건으로 줄여도 명령 p99가 18.471 → 23.519ms로 악화됐다.

- **자원** · 최대 소비자 대기열 78건, 준비된 쓰기 대기 최대 5건, 집중 회복 한도 위반 0건이다. `ready-workers`의 최장 적용 대기 113.659ms, 정상 주기 복귀 후 집중분 처리 13.512ms를 별도로 센다. CPU에는 커널 자식도 포함한다. 입력 기록을 읽은 부모의 RSS 정점은 최대 232,308,736바이트다. 구성마다 시세 본문 1,166,241, 시세 원장 본문 617,856, 판단 111,111, 명령 38,727바이트였다. WAL·파일시스템의 물리 쓰기량은 미측정이다. 재생은 외부 연결·조회·주문을 하지 않는다.
- **할당** · [격리한 인코딩](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/encoding.json)에서 합성 선택·판단 한 쌍을 1만 번씩 여섯 구간 대조했다. `direct`는 이름 사전 2개(객체 자체 544바이트)를 생략했다. 저장 본문 108바이트와 지문은 같고 쌍당 CPU 중앙값은 5,103 → 4,246ns였다. 별도로 추적한 메모리 정점은 2,887 → 2,511바이트다. 전체 할당 횟수나 종단 이득을 뜻하지 않는다.
- **채택** · [판정 규칙](network_cost.md)에 따라 기한·복구·대사와 한도를 먼저 검사한다. 모두 적격이면 세 구간의 최소 전체 CPU 절감을 한 구간에 적용하고 이미 센 준비 비용은 다시 차감하지 않는다. 이번에는 모든 부하에서 기준과 후보가 함께 부적격이라 `hold`다. 의무 기한을 요구하는 신규 행동을 보류한다. 연구용 재생과 보존한 의무 대사는 계속할 수 있다.

## 중단과 원복

[복구 기록](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/recovery.json) · `e18e4b22`에서 열 구성마다 두 소비자의 선택 확정 직후, 적용 확정 직후, 한 계정의 권한 소비 후 첫 바이트 전에 자식 프로세스를 종료했다. 쓰기 묶음은 두 건이 이미 준비된 조건을 고정했다. 재시작 때 모든 선택 기능을 끄고 원장을 다시 열었다.

선택만 남은 경우 123μs에 한 번 적용했다. 이미 적용한 경우 103μs의 결정을 보존했다. 둘 다 150μs에 만료된다. 소비 전이면 별도 모의 입력으로 331바이트를 한 번 썼다. 소비 후이면 새 세대에서도 0바이트, 예약 4단위, 대사 대기였다. 다른 계정은 발행이 없었다. 30건의 실행 준비부터 종료 확인까지 284~401ms, 이후 원장 재개와 검산까지 162~190ms였다. 이 값에는 검증용 프로세스와 파일 확인 비용이 포함된다. 호스트 유실·전원 차단·실전 복구 시간은 검증하지 않았다.

## 보존 기록 검산과 반복

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 실행한다. 보존한 [측정 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m11-network)의 지문과 입력·순서·기한·비용을 대조하고 현재 코드에서도 실제 프로세스 종료를 검사한다.

```bash
cabal build all
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.network_baseline
uv run --locked python -m scripts.network_report
uv run --locked python -m scripts.network_adoption
uv run --locked python -m scripts.network_recovery
uv run --locked python -m scripts.network_encoding
uv run --locked python -m pytest -p no:cacheprovider -W error tests/test_network_contract.py tests/scripts/test_network_*.py tests/runtime/test_network_recovery.py tests/runtime/test_dispatch_path.py tests/runtime/test_market_host.py tests/runtime/test_path_policy.py
```

아래는 깨끗한 체크아웃에서 별도 실행을 만든다. 같은 사건이라도 기기와 다른 작업의 부하에 따라 시각은 달라진다. 최초 실행의 구현 판본은 각 결과의 `version`에 있다. 새 측정으로 기존 검산 기준을 덮어쓰지 않는다.

```bash
trial_dir="$(mktemp -d)"
uv run --locked python -m scripts.network_probe --out "$trial_dir/probe.json.gz"
uv run --locked python -m scripts.network_report --write --folder "$trial_dir"
uv run --locked python -m scripts.network_probe --options --out "$trial_dir/candidates.json.gz"
uv run --locked python -m scripts.network_adoption --write --folder "$trial_dir"
uv run --locked python -m scripts.network_recovery --out "$trial_dir/recovery.json"
uv run --locked python -m scripts.network_encoding --out "$trial_dir/encoding.json"
```
