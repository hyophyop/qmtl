# 등록 연산의 검산과 중단 후 재개

[M17](../roadmap.md#m17)은 [작성 예제](../contracts/strategy_authoring.md) 중 틱 내림과 연속 확인 처리기를 다룬다. 계산·호출의 범위는 [등록 계약](../architecture/sdk.md)에 있다. [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/operations.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/operations.rs)에서 예제 두 가지와 다른 계산 두 가지를 정의한다. 명세와 검산 사례만 등록하며 임의의 함수 본문은 실행기로 보내지 않는다. Python 데코레이터는 함수의 소스를 읽을 수 있어야 한다.

## 비교할 결과

| 연산 | 확인할 차이 | 선언 크기 |
| --- | --- | ---: |
| `desk.half_edge@1` | −3틱을 2로 나눈 결과가 −2틱 | 522바이트 |
| `lab.third@1` | 같은 입력을 3으로 나눈 결과가 −1틱 | 517바이트 |
| `desk.confirm_bid@1` | 42·45번의 매수 의도가 각각 1랏 | 558바이트 |
| `lab.confirm@1` | 같은 두 사건의 매수 의도가 각각 2랏 | 553바이트 |

1. `world.register`로 사용자 연산을 등록하고 다른 언어의 `world.registry`에서 읽는다. `explain`으로 의미와 빌드, 두 배치의 작업량을 확인한다. 기록 계산은 양쪽 모두 커널과 한 번 왕복한다. 별도 워커는 프로세스 한 개를 추가로 시작한다. `elapsed_ns`는 미측정이다. 등록 없이 새 연산을 제출하면 `no_artifact`와 `edge` 또는 `handler`가 남는다.
2. [두 시장의 10개 사건](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operations.json)에서 보조 시장 도착과 중복·시각 불일치를 빼면 네 번 계산한다. 매수할 가지에서 보조 시장을 읽지 않아도 시각이 맞지 않으면 상태와 판단을 진행하지 않는다. `day1@7`은 중복 41번을 제외한 다섯 호출로 상태와 매수 의도를 함께 정한다. `gap@7`에서는 처리기 호출이 없다.
3. [설치 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/operation_checks.py)은 두 방향에서 4개 선언의 바이트, 그래프, 등록 빌드, 모의 명령과 최종 상태를 비교한다. 등록 직후 Gateway를 재시작한다. 첫 호출을 저장한 직후 또는 첫 결과를 확정한 직후 DAG Manager를 중단하고 다른 SDK에서 원래 키로 재개한다. 다시 재개해도 같은 실행과 명령을 반환한다.
4. [응답 검산](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_operations_pending.py)은 7건 중 여섯 번째, 확장한 21건 중 스무 번째만 채택한다. 기록 실행기는 적용 시각에 응답이 도착하는 가상 모형이다. 별도 시험이 시작·마감 경계와 늦은 응답을 주입한다. 5ms 이내의 실제 실행을 보장하지 않는다.

커널이 반환하는 행은 검산 전까지 잠정 결과다. DAG Manager는 대기 키를 저장하고 각 인자에서 결과를 다시 계산한다. 일치하면 해당 사건의 결과, 상태, 모의 명령과 다음 위치를 함께 기록한다. 재개 전에는 입력·빌드에 묶인 확정 앞부분을 처음부터 대조한다. [손상·혼입·중복 체결](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_operations.py)도 검사한다. 재계산 횟수와 확정한 전이 횟수는 다를 수 있다.

## 저장한 앞부분의 대조 비용

[비교 도구](https://github.com/hyophyop/qmtl/blob/next/scripts/operation_probe.py)로 macOS 26.5.2 arm64, Python 3.11.18에서 연속 확인 규칙과 같은 합성 호가 96개를 세 번씩 준비하고 256쌍 교대로 실행했다. 기록 소유자, 커널 파이프, 메모리 SQLite, 고정한 권한 응답, 전체 결과와 저장한 행 대조, 시계와 로그 쓰기·flush를 포함한다. 전체 검사도 동시에 진행했다. HTTP, 물리 디스크 동기화, 실제 시세와 주문은 제외했다.

| 96개 사건 | p50 | p95 | p99 | 누적 |
| --- | ---: | ---: | ---: | ---: |
| 매번 전체 직렬화 | 66.733ms | 116.829ms | 161.341ms | 19.282초 |
| 추가한 행만 반영 | 32.994ms | 69.454ms | 119.327ms | 10.025초 |

버전별로 커널 요청 3,666,176바이트와 응답 14,390,016바이트를 교환했다. 실행당 권한 호출 98회, SQLite 변경 389건, 시각을 제외한 결과 65,073바이트로 양쪽이 같다. 읽기와 복구 시에는 앞부분 전체를 독립적으로 다시 직렬화한다. 1,024건으로 늘린 두 쌍에서도 결과가 모두 같았다. 이 경계 시험은 분위수를 추정하기에 부족하다.

`PYTHONPATH=python uv run --locked python -m scripts.operation_probe "$(cabal list-bin exe:qmtl-kernel)" --pairs 256 --before <변경-전-python/qmtl_runtime>`으로 비교한다. 비교용 디렉터리는 이 저장소의 `Bind typed portable functions` 커밋에서 꺼낸다. `--before`를 생략하면 같은 버전을 두 번 실행한다.
