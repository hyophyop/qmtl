# 월드 제출과 응답 유실 복구

[M15](../roadmap.md#m15)의 [사용 계약](../contracts/strategy_authoring.md)을 설치한 Python·Rust SDK로 검산했다. **`day1@7`의 41번 호가에서는 조건이 거짓이고, `gap@7`에서는 판단에 필요한 봉이 없다.** 두 경우 모두 평가가 끝나지만 필요한 다음 조치는 다르다.

## 첫 결과 읽기

[Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/world.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/world.rs)의 첫 실행은 프로젝트 디렉터리만 받는다. [설치 절차](../getting_started.md)로 준비한 환경에서 각 예제를 새 디렉터리로 실행한다. `.qmtl-sdk/bin/python examples/python/world.py .qmtl/py-world`, `cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example world -- .qmtl/rs-world`를 사용한다. 두 클라이언트의 동기·비동기, 로컬·연결 모드를 검증했다. 연결 모드에서는 서비스가 별도 프로세스로 실행되며 클라이언트가 소유하지 않는다.

| 관측 | 결과 | 해석 |
| --- | --- | --- |
| `day1@7` | 0~50ms, 입력 6개, 판단 5회, 중복 1개 | 41번 호가의 60봉 폭 13틱이 최대 12틱을 초과한다. `empty`는 매수 잔량을 원하지 않는 유효한 판단이다. |
| `gap@7` | 첫 행 `unavailable`, `closed.minute`, -1,740,000ms | 첫 판단에 필요한 완료 봉이 없다. 비어 있는 전체 집합을 발행하지 않는다. 입력을 보충하고 새 평가로 확인한다. |
| 최대 폭 13틱 | 평가의 가상 명령 수와 모사의 기록 명령 수 일치 | 같은 판단 행을 검산한다. 평가의 기록 명령 수와 모사의 가상 명령 수는 0이다. 실전 전송과 측정 손익은 없다. |
| `campaign("demo", "A")` | 충족 시 `candidate`, 결측 시 심사 보류 | 결측을 보충한 요청의 후보 여부를 다시 판정한다. [별도 승인과 활성화](campaign.md)가 필요하다. |

`explain(maker)`와 `maker.explain()`는 각각 Python과 Rust의 오프라인 선언이다. 월드 계획은 `world.request(...).explain()` 또는 `world.request(...)?.explain()?`으로 고정한다. `details` 또는 `details()`에서 입력 이력, 트리거, 빌드와 배치 후보를 읽고 그 계획의 `submit()`을 호출한다. Python에서 원래 `Trial`이나 `Campaign`을 넘길 수 있다. Rust에서는 `world.trial(&trial)?`와 `world.review(&campaign)?`이 명시한 동작을 유지한다.

## 입력과 참조의 위치

- `gateway/recordings.json`이 없으면 예제 목록을 제공한다. 프로젝트가 별도 저장소를 쓰면 그 저장소의 `gateway`에 둔다. 비공개 파일은 `schema=1`과 `entries` 배열을 가진다. 각 항목은 `name`, 양의 `revision`, 주체 목록 `readers`, 불리언 `default`와 `Recording`의 `recording`이다. [권한별 입력 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_submission.json)와 [등록 검사](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_world_authoring.py)를 참조한다.
- 명시한 목록이 비어 있어도 예제로 대체하지 않는다. 목록을 지워도 같은 이름의 예제 권한으로 등록 자료의 과거 접수증을 열 수 없다. [백업과 소유권 이전](services.md)에서 자료 목록과 독자까지 비교한다. 읽기 권한·빌드·소유자·자료 내용이 바뀌면 확인한 계획을 재사용할 수 없다.
- 로컬은 프로젝트 루트, 연결 모드는 비공개 프로필이 있는 디렉터리에 `.qmtl-requests-<scope>`를 만든다. 프로젝트·주체·월드가 같은 두 SDK가 이 디렉터리를 함께 쓴다. 내부 `.qref`는 요청 ID와 제출 본문, 정규 계획, 자료 출처, 빌드와 확인 근거를 담는다. 토큰이나 접속 주소는 저장하지 않는다. 전략과 직접 제공한 입력이 포함되므로 디렉터리를 비공개로 보존한다.
- 파일과 디렉터리를 동기화하고 기존 키를 덮어쓰지 않는다. 파일 손상, 심볼릭 링크, 공개 권한을 거부한다. 서비스 저널과 클라이언트의 미확정 요청 목록은 별도다. 다른 호스트에 목록을 자동 복제하지 않는다. 원래 ID를 알면 현재 권한으로 조회할 수 있다.

## 장애 후 확인 순서

1. `world.requests()`에서 ID를 찾아 `world.lookup`으로 조회한다. 참조가 있어도 접수 전에 중단됐을 수 있다. 응답이 없을 때 동일한 요청을 자동 발행하지 않는다.
2. `summary()`는 이 핸들로 받은 관측이다. 현재 권한과 상태는 `status()`, `wait()`, `trace()`, `result()`로 다시 확인한다. 같은 ID의 재제출로 보류 중인 실행이 진행되지 않는다. 필요하면 `resume()`을 명시한다.
3. `withdraw()`는 모사 실행을 대상으로 하는 별도 요청이다. 미결 예약과 취소 확인을 구별한다. 첫 기록 후 중단한 사례의 철회 뒤에도 예약 1랏이 남았다.

[설치 검사](https://github.com/hyophyop/qmtl/blob/next/scripts/world_checks.py)는 접수에서 멈추고 마지막 응답 바이트를 누락시킨 뒤 Gateway를 강제 종료한다. 두 언어가 각각 명시 ID와 자동 ID로 보낸 네 요청을 상대 언어에서 복구한다. 각 최초 제출은 1회, 자동 재발행은 0회다. 권한 철회, 시간 초과, 대기 취소, 다른 자료 판본과 배치·동작 충돌을 별도로 검산한다.

## 계획 확인 비용

[비교 스크립트](https://github.com/hyophyop/qmtl/blob/next/scripts/world_planning.py)는 같은 전략과 60봉·6행을 대상으로 확인과 제출 직전 재검사를 512쌍 번갈아 실행한다. 분리 경로는 전략 검사를 먼저 호출한 뒤 통합 검사도 수행하는 대조군이다. 각 쌍의 정규 계획과 확인 근거가 일치했다.

| 경로 | 커널 호출 합계 | 요청 / 응답 바이트 합계 | 두 검사 p50 / p95 / p99 (ms) |
| --- | ---: | ---: | ---: |
| 분리 | 2,048 | 6,085,632 / 741,376 | 1.790 / 3.177 / 4.098 |
| 통합 | 1,024 | 5,741,568 / 398,336 | 1.573 / 2.613 / 4.540 |

호출 수와 바이트·중앙값은 줄었지만 p99는 0.442ms 늘었다. 앞선 64쌍의 p95도 3.214 → 3.423ms로 늘어 꼬리 지연 개선은 확인하지 못했다.

macOS 26.5.2 arm64, Python 3.11.18, GHC 9.14.1에서 다른 검사와 병행한 표본이다. 이미 기동한 커널과의 왕복, 대조·계측, 로그 쓰기와 버퍼 비우기를 포함한다. SDK의 확인 요청 본문은 이름으로 500바이트, 직접 전송으로 5,749바이트다. HTTP·권한 조회·파일 영속화·전략 실행은 시간 비교에서 제외한다. 주문 기한이나 물리 네트워크에 적용하지 않는다.

```bash
cabal build exe:qmtl-kernel
export PYTHONPATH="$PWD/python:$PWD"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m pytest -q tests/runtime/test_world_authoring.py
uv run --locked python -m scripts.world_planning
bash scripts/check_install.sh
```
