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
| `incoming`, `operator` | 인증 주체별로 다른 토큰을 사용한다. 권한 변경은 별도 운영자 토큰을 요구한다. 장애 주입은 시험에서만 활성화한다. |

`POST /v1`은 `Authorization: Bearer …`와 `X-Qmtl-Project`를 확인한다. JSON 객체는 2 MiB 이내로 제한한다. 중복 필드와 지원하지 않는 연산 버전을 거부한다. `op=submit`에는 `request_id`, `world`와 [DAG 예제](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/data_dag.json)의 `dag` 객체를 넣는다. `lookup`과 `resume`에는 `run` 또는 `request_id` 하나만 쓴다. 읽기는 기록을 조회하며 재개는 같은 실행을 다시 대사한다.

성공 응답에는 `ok=true`와 `value`가 있다. 제출은 원래 `receipt`와 현재 `grant` 및 `progress`를 나눈다. 실패 응답은 `ok=false`, `stage`, `error`, `next`와 근거 `context`를 제공한다. 응답 유실 시 같은 ID로 조회한다. 원래 정의와 다른 재시도는 `request_conflict`다. 미확정 결과는 새 ID로 발행하지 않는다.

## 장애 판정과 복구

`health`는 해당 프로세스와 커널을 확인한다. `ready`는 동작별 가능 여부와 의존성을 확인한다. DAG Manager의 `ready`에는 `subject`가 필요하다. Gateway의 `streams`는 스트림별 위치와 허용 동작을 표시한다. 확인하지 못한 의존성은 사용 가능으로 표시하지 않는다.

| 증거 | 허용 범위와 다음 행동 |
| --- | --- |
| `storage_unavailable`, `events_unavailable` | 새 발행과 분석을 막는다. 저장된 결과 조회는 월드와 DAG Manager가 확인되면 가능하다. 설정한 저장소나 로그를 복구한 뒤 재시도한다. |
| `waiting_history` | 13번까지 발행하고 12번 저장을 지연하면 최대 13·연속 11이다. 발행은 가능하다. 원본 로그에서 누락 행이 저장되면 고정 구독을 시작한다. |
| `waiting_input`, `ambiguous` | 읽을 수 있는 발행물이 없으면 기다린다. 여러 개면 태그 조건을 좁혀 다른 요청 ID로 제출한다. 고정한 구독은 기존 입력과 버전을 유지한다. |
| `read_revoked`, `forbidden` | 현재 읽기 권한을 복구한 뒤 다시 대사한다. 연구용 주문과 승격은 계속 거부한다. |
| `startup_failed`, `services_unavailable` | 실패 단계의 포트, 실행 파일, 디렉터리 권한과 대상 서비스를 확인한다. 주소 대체나 메모리 저장 전환은 없다. |

서비스별 SQLite WAL에는 접수, 정책, 입력 선택·적용, 원천 사건·구독·확인 위치를 각각 보존한다. QuestDB WAL 이력은 실제 조회한 행을 원본과 대조한다. 데이터 디렉터리를 보존한 프로세스 재시작이 복구 범위다. 표본은 스트림당 20건이며 이 시험은 호스트 유실, 원격 전송, 무제한 보존, 처리 기한, 실전 승인을 보장하지 않는다. [검증 기록](progress.md)에서 단계별 범위를 확인한다.

## 원천별 증거와 인계 시험

[독립 인계 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/storage_handoff.json)를 두 SDK와 두 모드의 같은 입력에 적용한다. 원천은 프로젝트와 스트림, 제공자와 자료 버전으로 구분한다. 생산자 세대만 바뀌면 같은 원천의 연속 위치를 잇는다. 적용 키는 실행과 원천 번호의 쌍이다. 같은 내용의 재전달로 효과를 반복하지 않는다.

- 쓰기 접수, 원본 로그의 내구 커밋을 확인한 시점, QuestDB에서 해당 내용을 처음 읽은 시점, 소비자가 받은 시점, 적용 결과의 커밋 확인, 원천의 적용 확인 저장을 따로 기록한다. 각 시각은 소유자가 관측한 값이다. 서로 다른 시계의 순서를 추정하지 않는다. 같은 호스트에서 인과 순서를 비교하고 벽시계 역행과 관측 누락은 표시한다. 시각이 없는 옛 기록에는 새 시각을 채우지 않는다.
- 접수된 번호까지 저장이 따라오지 못해도 원천을 바꾸지 않는다. 저장 이력의 연속 위치로 이력 경계를 고정한다. 새 사건의 로그 전달과 QuestDB 조회는 각각 진행할 수 있다. 적용 결과 커밋 직후 확인이 끊기면 동일 입력과 결과를 대사한 후 확인만 이어 간다.
- 13번까지 쓰고 구독하기 전에 별도의 생산권 시험을 수행한다. 요청 세대가 현재 세대와 다르면 내용에 관계없이 거절한다. 현 세대에서는 같은 번호·같은 내용을 중복으로, 다른 내용을 충돌로 처리한다. 앞번호가 빠진 새 쓰기는 보류한다. 인계와 재기동에서 현 세대를 한 번씩 올리며 늦은 인계도 거절한다. 최신 세대를 확인할 수 없는 복원본에는 쓰기를 허용하지 않는다.
- 기능 비교에서는 주소, 생성한 ID와 프로세스 번호의 차이만 대응시킨다. 원본 시각·입력 순서·버전·권한·오류·확인 위치와 각 구간 시간은 보존한다. 기한이 없는 D1의 결과로 전략 처리 기한 충족을 선언하지 않는다.
