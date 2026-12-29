# 설치하고 첫 평균 확인하기

[두 DAG의 표본](contracts/first_run.md)을 직접 실행한다. 실거래 키, 외부 거래소, 수동 백필, 별도 서비스 설정은 필요 없다. 이 예제는 `research` 월드만 사용한다. 같은 프로젝트를 다시 열면 기존 요청과 결과가 이어진다.

## 설치

현재 배포물은 같은 호스트에서 빌드해 검사하는 연구용 패키지다. [개발 도구](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) 중 GHC 9.14.1, Cabal 3.18.2.0, `uv`, `gh`와 Rust 도구 모음을 사용한다. POSIX 환경의 새 체크아웃 루트에서 실행한다. JDK 25 또는 26의 `java`를 준비한다. 다른 버전이 기본이면 `QMTL_JAVA`에 원하는 실행 파일의 절대 경로를 지정한다.

```sh
bash scripts/install_questdb.sh "$PWD/.cache/questdb"
export QMTL_QUESTDB_JAR="$PWD/.cache/questdb/questdb.jar"
cabal update
cabal build exe:qmtl-kernel
uv run --locked python scripts/build_research_wheel.py
uv venv --python 3.11 .qmtl-sdk
uv pip install --python .qmtl-sdk/bin/python --no-index dist/qmtl_research-*.whl
cargo install --locked --debug --path rust/qmtl-sdk --root "$PWD/.qmtl-sdk"
export PATH="$PWD/.qmtl-sdk/bin:$PATH"
unset QMTL_KERNEL QMTL_QUESTDB_JAR
```

완성된 휠에는 Python SDK, 로컬 서비스, Haskell 커널과 검증한 QuestDB 모듈이 있다. 설치 후 필요한 외부 실행 환경은 Python 3.11 이상과 Java 두 개다. Rust 예제는 Rust 클라이언트와 같은 서비스 기동 도구를 사용한다. 사용자가 운영할 서버, 입력할 포트·토큰은 각각 0개다. 로컬 패키지를 공개 레지스트리에 게시하지 않는다.

전략 판단부터 확인하려면 [월드 제출 예제](verification/world_submission.md)에서 시작한다. 예제의 `paper` 월드는 기록만 다룬다.

## 첫 두 제출

```sh
qmtl demo --project .qmtl/python
qmtl-rs demo --project .qmtl/rust
```

각 명령은 다른 프로젝트에서 수집 `publish`와 분석 `analyze`를 한 번씩 제출한다. `value.publish.progress`에서 스트림·버전, 태그, 틱 단위와 첫 세 행, `published=13`, `contiguous=13`을 확인한다. `value.analyze.progress`의 `binding.stream`은 첫 스트림과 같다. `duplicates`는 12·13이며 `results`의 행은 번호·스프레드·최근 3건의 합 순서다. 첫 두 합은 `null`이다. 14번 행 `[14,4,9]`의 평균은 `9 / mean_denominator = 3`틱이다. 완료 시 스프레드 20개와 평균 18개를 얻는다. `ok`는 요청 처리 결과이고 `progress.complete`는 실행의 완료 여부다.

SDK 코드는 [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/first_run.py), [비동기 Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/async_sessions.py), [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/first_run.rs), [비동기 Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/async_sessions.rs)에서 확인한다. Python의 `Session`과 `AsyncSession`, Rust의 `Session`과 `AsyncSession`은 인스턴스별로 연결한다. Tokio 안에서는 비동기 API를 쓴다. CLI의 `publish`와 `analyze`를 같은 프로젝트에서 따로 실행해도 된다. `--feed continuous`를 쓰면 구독 전에도 발행한다. 이때 이력 경계는 바뀔 수 있다.

## 조회와 복구

```sh
qmtl lookup --project .qmtl/python --id analyze
qmtl-rs lookup --project .qmtl/rust --id analyze
qmtl resume --project .qmtl/python --id analyze
qmtl-rs resume --project .qmtl/rust --id analyze
qmtl trace --project .qmtl/python --id analyze
qmtl-rs trace --project .qmtl/rust --id analyze
```

`--id` 대신 `--run`과 `receipt.run` 값을 사용할 수 있다. 같은 프로젝트·주체·요청 ID에서 같은 논리 정의를 재시도하면 원래 접수와 현재 진행이 돌아온다. 새 실습에는 다른 디렉터리를 쓴다. 해당 디렉터리의 `identity.json`과 서비스별 상태를 보존하고 공유하거나 커밋하지 않는다. 기본 기동 시 프로젝트가 소유한 서비스만 시작하고 종료 시 역순으로 정리한다.

| 관측 | 다음 조치 |
| --- | --- |
| `address_in_use`, `project_busy` | 먼저 연 소유자와 포트·프로젝트를 확인한다. 기존 세션을 이용하거나 별도 경로를 쓴다. |
| `startup_failed`, `startup_exited` | `stage`의 실행 파일과 디렉터리 권한을 확인한다. 시작 후 종료됐다면 해당 서비스 로그를 확인한다. |
| `startup_timeout` | [준비 기한](architecture/architecture.md)까지 응답을 확인하지 못했다. 호스트 부하와 대상 서비스 상태를 확인한다. 소유자 정리가 끝나면 같은 경로를 열고 기존 ID를 조회한다. |
| `recovery_required`와 `stage=receipt` | [원래 접수](contracts/core_loop.md)의 증거와 제출 정의를 대사한다. 원본을 복구한 뒤 같은 ID로 재개한다. |
| `waiting_history`, `gap`, `conflict` | 발행·연속·적용 위치와 빠진 번호를 확인한다. 같은 원본을 복구해 재개한다. 다른 세션의 데이터로 채우지 않는다. |
| `ambiguous`, `waiting_input` | 태그를 좁혀 새 정의와 ID를 사용하거나 읽을 수 있는 수집 결과를 기다린다. |
| `outcome_unknown`, `request_conflict` | 원래 ID를 조회하고 원래 정의로 재시도한다. 새 ID로 미확정 효과를 반복하지 않는다. |
| `read_revoked`, `forbidden` | 읽기 권한 복구 후 재개한다. 이 예제는 주문과 실전 승격을 지원하지 않는다. |
| `unsupported_ir`, `unsupported_operation` | [지원하는 연산과 버전](architecture/sdk.md)을 확인한다. |

## 외부 서비스에 접속하기

한 호스트에서 운영자가 먼저 실행한다. 두 셸에서 같은 설치 경로를 사용한다.

```sh
qmtl-runtime serve --project .qmtl/operator --profile .qmtl/operator.json
```

다른 셸에서 같은 정의를 제출하고 다른 SDK로 조회한다.

```sh
qmtl demo --profile .qmtl/operator.json
qmtl-rs lookup --profile .qmtl/operator.json --id analyze
```

클라이언트 종료 후에도 운영자 서비스와 데이터는 남는다. 운영자가 `Ctrl+C`로 종료하면 이 프로세스가 만든 연결 파일을 정리한다. 프로필은 소유자만 읽을 수 있게 한다. [서비스별 설정](verification/services.md)과 [검증 기록](verification/progress.md)에 장애별 지원 범위를 기록한다. 전체 설치 시험은 `bash scripts/check_install.sh`로 재현한다.

## 원천 위치와 외부 접속

`trace`의 `value.progress.trace`에서 `published`, `contiguous`, `applied`, `ack`를 순서대로 확인한다. 완료한 첫 예제에서는 네 값이 모두 20이다. `events`에는 번호별 원문·계산값과 각 단계의 관측 시각이 들어 있다. `request`는 최초 접수 당시의 빌드와 시각이다. 과거 관측이 없거나 시각이 역행하면 `complete_evidence`가 거짓일 수 있다. 재시도 시 원래 요청 ID를 유지한다.

원격 연결만 필요한 Python 환경에는 별도 가상환경을 사용한다.

```sh
uv run --locked python scripts/build_research_wheel.py --client-only
uv venv --python 3.11 .qmtl/client
uv pip install --python .qmtl/client/bin/python --no-index dist/qmtl_client-*.whl
.qmtl/client/bin/qmtl ready --profile .qmtl/operator.json
qmtl-rs ready --profile .qmtl/operator.json
```

원격 호스트에서는 운영자가 발급한 TLS 프로필을 위 경로에 소유자 전용으로 배치한다. 주소와 CA, 프로젝트 및 권한을 확인한 후 위와 같은 `demo`·`trace`에 `--profile`을 사용한다. 원격 준비가 실패하면 프로필과 외부 서비스를 점검한다. [운영자 안내](verification/services.md)에 인증서 설정, 별도 저장 볼륨과 오프라인 이전 절차가 있다.

## 전략 검토와 대사

이어서 [Python·Rust로 전략을 작성하고 제출](contracts/strategy_authoring.md)한다. [실행 결과 확인](verification/run_rows.md)에서는 입력을 받은 시장과 주문 대상이 다른 행, 명령을 내지 않은 판단, 같은 실행을 다시 읽는 방법을 확인한다. 전략을 바꾼 뒤에는 [두 실행의 첫 상태 차이](verification/comparison_state.md)를 확인한다.

같은 연구용 휠로 [B1을 평가하고 승인·중단하기](verification/campaign.md)를 실행한다. 작성자와 운영자가 다른 요청을 사용하며 외부 주문은 전송하지 않는다.

[학습·판단·사후 평가 실습](verification/forecast.md)에서는 모형과 점수를 재현하고 기존 주문 잔량을 반영한 변경안을 확인한다.
