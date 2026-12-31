# 데이터 서비스 기동과 진단

이 문서는 [두 실행 모드](../architecture/architecture.md)의 단일 호스트 시험을 재현한다. [첫 실행](../contracts/first_run.md)의 입력과 [요청 규칙](../contracts/core_loop.md)을 사용한다. 운영자가 시작한 `distributed` 서비스에 접속하는 클라이언트는 그 서비스를 소유하지 않는다. `pseudo-distributed`에서는 프로젝트가 직접 시작한 자식만 종료한다. 두 배치에서 논리 DAG와 `research` 정책은 같다.

## 준비하고 실행하기

POSIX 환경에서 [빌드 도구](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)와 JDK 25 또는 26, `gh`를 준비한다. `QMTL_JAVA`는 Java 실행 파일의 절대 경로다. 설치 스크립트는 QuestDB 9.4.3 공개 배포본의 SHA-256을 확인하고 모듈만 꺼낸다.

```sh
bash scripts/install_questdb.sh "$PWD/.cache/questdb"
export QMTL_QUESTDB_JAR="$PWD/.cache/questdb/questdb.jar"
export PYTHONPATH="$PWD/python"
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m pytest -q -W error tests/runtime/test_services.py
```

시험은 별도 디렉터리와 루프백 포트에 QuestDB, WorldService, 이벤트 서비스, DAG Manager, Gateway 순서로 기동한다. 각 준비 응답을 확인한 후 다음 서비스를 시작한다. 기동 도중 오류가 나거나 정상 종료하면 확보한 프로세스를 역순으로 닫는다. 재시작 시 같은 프로젝트 디렉터리를 사용한다. 새 실습은 새 디렉터리에서 시작한다. 같은 디렉터리의 두 번째 소유자는 `project_busy`다.

## 설정과 메시지

개별 서비스는 `uv run --locked python -m qmtl_runtime.service --config /absolute/private.json`으로 기동한다. 파일은 소유자 전용이다. `--config`를 생략하면 표준 입력에서 같은 JSON을 읽는다. `Deployment.configuration(role)`이 생성하는 [실제 설정](https://github.com/hyophyop/qmtl/blob/next/python/qmtl_runtime/deployment.py)을 기준으로 한다. 비밀값을 명령행·로그·저장소에 넣지 않는다.

| 필드 | 사용법 |
| --- | --- |
| `role`, `project`, `mode`, `feed` | `gateway`, `world`, `dag`, `events` 중 하나. 프로젝트 ID, 명시한 모드와 `guided` 또는 `continuous` 피드를 지정한다. |
| `root`, `kernel`, `bind` | 서비스별 영속 디렉터리, Haskell 실행 파일의 절대 경로, `http://127.0.0.1:PORT`. 중복 주소와 누락한 의존성에는 기본값이 없다. |
| `dependencies`, `keys` | Gateway는 `world`와 `dag`, DAG Manager는 `world`와 `events`, 이벤트 서비스는 `questdb`를 사용한다. WorldService는 빈 객체 두 개를 쓴다. QuestDB는 격리한 로컬 HTTP 포트를 사용하며 나머지는 대상별 자격 증명이 필요하다. |
| `custody`, `diagnostics` | 프로젝트 인계 세대의 식별값을 요구한다. WorldService의 정책 판정 연습은 운영자 자격과 선택적인 진단 설정이 모두 필요하다. |
| `incoming`, `operator` | 인증 주체별로 다른 토큰을 사용한다. 권한 변경은 별도 운영자 토큰을 요구한다. 장애 주입은 시험에서만 활성화한다. |

`POST /v1`은 `Authorization: Bearer …`와 `X-Qmtl-Project`를 확인한다. JSON 객체는 2 MiB 이내로 제한한다. 중복 필드와 지원하지 않는 연산 버전을 거부한다. `op=submit`에는 `request_id`, `world`와 [DAG 예제](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/data_dag.json)의 `dag` 객체를 넣는다. `lookup`과 `resume`에는 `run` 또는 `request_id` 하나만 쓴다. 읽기는 기록을 조회하며 재개는 같은 실행을 다시 대사한다.

[운영자 기록 검산](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operator_evidence.json)에서 배치 `review`와 배분 `plan`은 여러 소비자나 전략의 근거를 한꺼번에 전달한다. 이 두 사건에는 전체 메시지 한도를 적용한다. 구독과 나머지 제어 사건은 직렬화한 사건당 8 KiB, 초기 설정은 32 KiB 이내다. 요청 하나와 현재까지의 기록을 포함한 커널 재생 요청은 각각 2 MiB 이내여야 한다. 넘으면 `message_limit`으로 거부하고 마지막 확정 상태를 유지한다. 기록이 일부만 저장되거나 요청 키가 소비되어서는 안 된다.

배치 대조군은 [전환 표본](../architecture/placement.md)의 첫 소비자를 네 명으로 늘리고 L·I·R 순서로 열거한 앞 64개 후보에 같은 적격 근거를 준다. 마지막 후보에서 C에게만 적체가 남으면 63개가 적격이다. 배분 대조군은 [최대분산 표본](../architecture/portfolio.md)의 기간을 32개와 256개로 늘린다. 각 전략은 자기 차례의 두 구간에서만 +10, −10의 편차를 가진다. 분산이 같고 공분산이 0이어서 처음 여덟 개가 상한 50에 도달하면 나머지 1,200을 균등하게 150씩 나눈다. 첫 전략에 남은 예약 320 중 270이 새 한도를 넘는다.

성공 응답에는 `ok=true`와 `value`가 있다. 제출은 원래 `receipt`와 현재 `grant` 및 `progress`를 나눈다. 실패 응답은 `ok=false`, `stage`, `error`, `next`와 근거 `context`를 제공한다. 응답 유실 시 같은 ID로 조회한다. 원래 정의와 다른 재시도는 `request_conflict`다. 미확정 결과는 새 ID로 발행하지 않는다.

## 장애 판정과 복구

`health`는 해당 프로세스와 커널을 확인한다. `ready`는 동작별 가능 여부와 의존성을 확인한다. DAG Manager의 `ready`에는 `subject`가 필요하다. Gateway의 `streams`는 스트림별 위치와 허용 동작을 표시한다. 확인하지 못한 의존성은 사용 가능으로 표시하지 않는다.

| 증거 | 허용 범위와 다음 행동 |
| --- | --- |
| `storage_unavailable`, `events_unavailable` | 새 발행과 분석을 막는다. 저장된 결과 조회는 월드와 DAG Manager가 확인되면 가능하다. 설정한 저장소나 로그를 복구한 뒤 재시도한다. |
| `waiting_history` | 13번까지 발행하고 12번 저장을 지연하면 최대 13·연속 11이다. 발행은 가능하다. 원본 로그에서 누락 행이 저장되면 고정 구독을 시작한다. |
| `waiting_input`, `ambiguous` | 읽을 수 있는 발행물이 없으면 기다린다. 여러 개면 태그 조건을 좁혀 다른 요청 ID로 제출한다. 고정한 구독은 기존 입력과 버전을 유지한다. |
| `read_revoked`, `forbidden` | 현재 읽기 권한을 복구한 뒤 다시 대사한다. 연구용 주문과 승격은 계속 거부한다. |
| `http / invalid_input` | [요청 본문과 예고한 길이](../architecture/architecture.md)를 확인한다. 본문이 덜 도착한 요청은 처리 전에 거부한다. |
| `transport / connection_failed`, `gateway / outcome_unknown` | 연결을 복구한 뒤 원래 요청 ID로 조회한다. [중단 시험](product.md)에서는 이미 접수된 작업과 적용 결과가 남았다. |
| `kernel / kernel_unavailable` | 해당 서비스의 [커널 송수신](../architecture/architecture.md)과 로그를 확인한다. 소유자를 다시 열어 확정된 기록과 원래 요청 ID를 대조한 뒤 재개한다. |
| `policy / permission_changed` | 판본이 바뀌어 응답을 보류했다. 이미 접수된 작업이 있을 수 있으므로 현재 권한으로 같은 ID부터 조회한다. |
| `policy / recovery_required` | [읽기 결정과 현재 설정](../contracts/core_loop.md)을 함께 복구한다. 철회 중인 설정을 새 허용으로 덮어쓰지 않는다. |
| `research_journal / recovery_required` | [학습·예측·평가](forecast.md)의 원래 접수와 결과 확인, 원천 기록을 대조한다. 보류 중에는 같은 판본의 결과를 새 ID로 대체하지 않는다. |
| `address_in_use` | 점유 중인 포트와 소유자를 확인한다. 포트를 자동으로 바꾸지 않는다. |
| `startup_failed`, `startup_exited` | 실행 파일과 디렉터리 권한을 확인한다. 이미 시작한 자식이 종료됐다면 `stage`의 로그를 확인한다. |
| `startup_timeout` | [기한과 판정 시각](../architecture/architecture.md), 호스트 부하와 의존 서비스의 준비를 확인한다. 소유자가 정리된 뒤 원래 경로와 요청 ID로 조회한다. |
| `services_unavailable` | 의존 서비스와 주소를 확인한다. 메모리 저장소로 전환하지 않는다. |

서비스별 SQLite WAL에는 접수, 정책, 입력 선택·적용, 원천 사건·구독·확인 위치를 각각 보존한다. QuestDB WAL 이력은 실제 조회한 행을 원본과 대조한다. 데이터 디렉터리를 보존한 프로세스 재시작이 복구 범위다. 표본은 스트림당 20건이며 이 시험은 호스트 유실, 원격 전송, 무제한 보존, 처리 기한, 실전 승인을 보장하지 않는다. [검증 기록](progress.md)에서 단계별 범위를 확인한다.

## 원천별 증거와 인계 시험

[독립 인계 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/storage_handoff.json)를 두 SDK와 두 모드의 같은 입력에 적용한다. 원천은 프로젝트와 스트림, 제공자와 자료 버전으로 구분한다. 생산자 세대만 바뀌면 같은 원천의 연속 위치를 잇는다. 적용 키는 실행과 원천 번호의 쌍이다. 같은 내용의 재전달로 효과를 반복하지 않는다.

- 쓰기 접수, 원본 로그의 내구 커밋을 확인한 시점, QuestDB에서 해당 내용을 처음 읽은 시점, 소비자가 받은 시점, 적용 결과의 커밋 확인, 원천의 적용 확인 저장을 따로 기록한다. 각 시각은 소유자가 관측한 값이다. 서로 다른 시계의 순서를 추정하지 않는다. 같은 호스트에서 인과 순서를 비교하고 벽시계 역행과 관측 누락은 표시한다. 시각이 없는 옛 기록에는 새 시각을 채우지 않는다.
- 접수된 번호까지 저장이 따라오지 못해도 원천을 바꾸지 않는다. 저장 이력의 연속 위치로 이력 경계를 고정한다. 새 사건의 로그 전달과 QuestDB 조회는 각각 진행할 수 있다. 적용 결과 커밋 직후 확인이 끊기면 동일 입력과 결과를 대사한 후 확인만 이어 간다.
- 13번까지 쓰고 구독하기 전에 별도의 생산권 시험을 수행한다. 요청 세대가 현재 세대와 다르면 내용에 관계없이 거절한다. 현 세대에서는 같은 번호·같은 내용을 중복으로, 다른 내용을 충돌로 처리한다. 앞번호가 빠진 새 쓰기는 보류한다. 인계와 재기동에서 현 세대를 한 번씩 올리며 늦은 인계도 거절한다. 최신 세대를 확인할 수 없는 복원본에는 쓰기를 허용하지 않는다.
- 기능 비교에서는 주소, 생성한 ID와 프로세스 번호의 차이만 대응시킨다. 원본 시각·입력 순서·버전·권한·오류·확인 위치와 각 구간 시간은 보존한다. 기한이 없는 D1의 결과로 전략 처리 기한 충족을 선언하지 않는다.

## 운영자 구성과 저장 이전

기본 경로와 별도 볼륨은 같은 서비스·어댑터를 사용한다. [설치](../getting_started.md) 후 전용 경로 두 곳을 새로 준비하려면 다음 명령을 실행한다. 한 번 구성한 위치를 두 SDK에서 함께 읽을 수 있다. 서비스가 실행되는 동안 다른 로컬 소유자는 열 수 없다.

```sh
qmtl-runtime provision --project .qmtl/analysis --data .qmtl/volume
qmtl demo --project .qmtl/analysis
qmtl-rs trace --project .qmtl/analysis --id analyze
qmtl-runtime backup --project .qmtl/analysis --to .qmtl/offline
qmtl-runtime relocate --project .qmtl/analysis --snapshot .qmtl/offline --to .qmtl/moved
qmtl trace --project .qmtl/moved --id analyze
```

기동 순서와 바인딩 주소, 저장 위치, 보존 조건, 서비스 지문과 커널의 경로·SHA-256은 `inventory.json`에 남는다. 종료 후 주소는 과거 기록이다. 전용 볼륨에서는 `volume.json`과 `layout.json`으로 프로젝트 및 소유 경로를 확인하고 커널을 `artifacts/<sha256>/`에 복사한 뒤 검증한다. 기본 경로는 설치한 커널을 읽는다. 서비스 사이에서는 프로젝트와 대상별 자격 외에 실행 빌드 지문도 확인한다. 개별 서비스의 내부 요청에는 `X-Qmtl-Artifact`가 필요하다.

| 소유자 | 보존할 원본 | 복구와 제한 |
| --- | --- | --- |
| 프로젝트 또는 운영자 | `identity.json`과 볼륨 연결 정보 | 개인 디렉터리와 파일 잠금을 유지한다. 비밀값은 백업으로 내보내지 않는다. 자격이나 활성 원본을 잃으면 이전을 중지한다. |
| Gateway | `gateway/state.sqlite`의 주체·요청·논리 정의·실행, 접수와 커밋 확인 | 같은 ID의 원래 접수와 현재 권한을 구분한다. `trace`로 제출 당시와 현재 빌드를 비교한다. |
| WorldService | `world/state.sqlite`의 읽기 정책·버전 | 철회된 연구용 읽기는 복원 후에도 거부한다. 주문 권한은 발급하지 않는다. |
| DAG Manager | `dag/state.sqlite`의 정의, 카탈로그, 고정된 입력, 적용 키·결과와 전달 기록 | 추적 요청 때 입력과 계산 결과를 다시 대조한다. 적용만 끝났다면 원천 확인을 이어 간다. |
| 이벤트 서비스 | `events/state.sqlite`의 원문, 세대, 경계와 적용 확인 | 재기동과 인계 때 세대를 바꾼다. 공백·내용 충돌과 오래된 생산자를 차단한다. |
| QuestDB | `questdb/db`의 `qmtl_quotes_v1` | 이벤트 로그로 재구성한다. 접수와 실제 조회를 분리하며 복구 중 연속 조회 위치를 확인한다. |

SQLite WAL과 본체를 함께 유지한다. 저장된 프로젝트는 보존 기간이 자동으로 끝나지 않는다. 이 구성은 보존 중인 단일 연구 프로젝트의 유한 표본에 한정된다. M4에서는 스키마 1을 2로, M5에서는 1·2를 3으로 전진시킨다. 누락한 시각은 미측정이다. 이전 뒤 구버전으로 열거나 일부 저널만 되돌리지 않는다. 서비스 혼합, 알 수 없는 버전, 누락된 저널은 먼저 대사한다.

M7 설치본은 네 저널을 스키마 7로 갱신한다. 월드는 기존 [읽기 권한](../contracts/core_loop.md)과 판본을 그대로 가져온다. Gateway는 스키마 6의 접수 근거를 보존한다. 그보다 이전 저널에서는 남은 기록만 연결하고 읽을 때 원래 정의로 계획을 다시 계산한다. 유실된 접수나 새 실행 권한을 만들 수 없다. 이전하기 전에 별도 백업으로 원본과 대사한다. [제품 검토](product.md)에서 별도 프로젝트로 중단과 재개를 확인했다.

[M8 전환 기준](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operator_upgrade.json)은 네 저널을 스키마 8로 전진시킨다. 월드는 운영자 요청·응답의 원래 대상과 전이를 대조하고 검증 근거와 판본을 한 번에 확정한다. 전환이 실패하면 해당 저널의 기존 판본을 유지한다. 유실된 근거를 추정하지 않는다. 원본과 백업에서 누락을 대사하고 같은 새 버전으로 재시도한다. 일부 저널이라도 전환한 프로젝트는 구버전으로 열 수 없다. 전환 뒤 기존 주문의 중단·늦은 통지와 적용 위치를 확인한다. 새 빌드에 기록 권한을 승계하지 않는다.

`backup`은 정지한 원본의 프로젝트·서비스 잠금을 획득하고 SQLite 백업 API로 네 저널을 복제한다. 무결성과 내용·스키마 지문을 대조한다. `relocate`는 최신 원본과 백업이 같을 때만 새 경로에 사본과 새 자격을 준비한다. 원본에 `retired.json`을 내구 저장한 뒤 대상의 활성화 보류를 해제한다. 이 사이에 끊기면 같은 인자로 재개한다. 원본이 아직 활성이라면 보류 중인 대상은 열지 않고 새 빈 경로로 다시 시작한다. 이전 후에는 새 프로필을 발급하고 `trace`에서 조회·적용·확인을 대조한다. 백업 단독 기동, 이전 주소의 재사용과 복사본 간 동시 운영은 지원하지 않는다. 관리자가 원본 파일을 변조하거나 전체 디스크를 과거로 돌리는 경우까지 검출하지 않는다.

## 외부 Gateway와 시험

`serve`의 기본 바인딩은 루프백이다. 다른 호스트에 열 때는 접근을 제한한 인터페이스 IPv4와 클라이언트가 접속할 이름을 지정한다. 인증서에는 바인딩 IP와 접속 이름이 모두 포함되어야 한다. 아래 예의 변수는 운영자가 준비한다. 인증서 체인, 소유자 전용 개인 키와 단일 신뢰 CA는 파일로 주입한다. 내부 포트는 같은 운영자 호스트의 루프백에 둔다.

```sh
qmtl-runtime serve --project .qmtl/external --profile .qmtl/remote.json \
  --tls-listen "$BIND_IP" --tls-host "$GATEWAY_HOST" \
  --tls-cert "$CHAIN_FILE" --tls-key "$KEY_FILE" --tls-ca "$CA_FILE"
```

프로필은 토큰을 포함한다. 운영자가 인증된 경로로 해당 사용자에게만 전달하고 소유자 전용으로 보관한다. 운영자 종료 시 생성한 원본 프로필은 삭제된다. 이미 전달한 복사본과 서버의 자격은 별도로 관리한다. SDK는 Gateway의 이름·인증서·모드·프로젝트·프로토콜 2와 요구 기능을 확인한다. `ready`에서 소유자·서비스별 도달 여부와 동작별 제한을 확인한다. 주소·권한·지원 기능 오류에는 자동 대체가 없다.

```sh
bash scripts/check_install.sh
uv run --locked python -m scripts.check_guest
```

첫 명령은 설치한 두 SDK와 실제 서비스의 네 조합, 전용 볼륨과 장애 사례를 검사한다. 두 번째는 별도 Docker Desktop 시험이다. Linux 게스트는 클라이언트 휠과 Rust 패키지로 빌드하고 짧게 발급한 시험 프로필만 읽기 전용으로 연결한다. 게스트에서 `host.docker.internal`로 호스트 루프백에 도달해야 한다. 호스트의 개인 키와 프로젝트는 마운트하지 않는다. 접속 종료·재접속·응답 유실·중단 후 같은 접수와 결과를 대조한다. [검증 기록](progress.md)에 환경과 미검증 범위를 남긴다.

## 두 모드의 정책 판정

운영자의 격리 시험에서만 `policy_check`에 [봉과 기준 시점](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/d3_boundaries.json) 또는 [승인·철회](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/authority.json) 한 건을 넣는다. WorldService는 각각 선택한 봉이나 미준비 사유, 기관 정책의 승인 범위 판정, 실행기 철회 시점 판정을 돌려준다. D3·D4·D5의 규칙은 [승인한 설계](../design/README.md)의 참조를 따른다. 모드·설치 언어별로 동일 입력을 독립 기대값과 대조한다. 이 조회는 결정 기록이나 실행 권한을 만들지 않으며 실제 계정에 접근하지 않는다. 일반 제출 경로와 운영자 진단의 접근 권한을 분리한다.
