# M46 이후 설계 대조표

[d4c2fd54](https://github.com/hyophyop/qmtl/commit/d4c2fd54c30bc8ded93f80bd25535c74981d23f7)의 [추적표](../architecture/implementation_traceability.md)에서 `partial`이었던 42개를 대조했다. 설계상 필요한 입력·전이·거부·복구 중 하나라도 빠진 **구현** 21개와 동작이 있어 추가 근거가 필요한 **검증** 21개다. 구현 항목도 검증을 거친다. 검증 중 새로 발견한 결함은 해당 단계의 기록에 남긴다.

상세 검토를 마친 결과 **구현 보완 22개, 검증 보완 20개**였다. 아래의 화살표는 착수 후 판정이 바뀐 한 건을 표시한다. 조회의 `initial`은 착수 판정, `required`는 상세 검토에서 확인한 작업, `current`는 현재 추적표 상태다. `--json`에서는 `audit_totals`로 세 집계를 함께 확인할 수 있다.

아래는 착수 시점의 판정과 수정 내역이다. 각 규칙은 설계 원문, 당시 코드와 [로드맵](../roadmap.md) 이슈로 연결된다. 지금 지원하는 범위와 회귀 시험은 추적표, 병합과 재현 절차는 [검증 기록](progress.md)에서 확인한다. 외부 실측은 생략한다. 기록·합성 사례로 거래소 지연, 실계정 체결이나 실전 적격성을 주장하지 않는다.

`uv run --locked python -m scripts.roadmap_status --design-only --audit`로 처음 판정과 현재 상태를 이슈별로 대조한다. `--design-only`를 빼면 GitHub도 조회한다. [단계별 대조 결과](design_results.md)에서 반례와 재현 방법을 확인한다.

M56에서 원래 42개 규칙 모두에 구현과 시험을 연결했다. 표의 숫자는 상세 검토에서 필요했던 작업을 규칙 단위로 센 값이다. [#2258](https://github.com/hyophyop/qmtl/issues/2258)은 신규·취소만 지원하는 어댑터의 정정 요청 처리도 필요해 구현 보완으로 옮겼다.

| 단계별 결과와 재현 절차 | 구현 보완 | 검증 보완 |
| --- | ---: | ---: |
| [M47](design_results.md#m47) 예측 입력과 판단의 인과성 | 1 | 10 |
| [M48](design_results.md#m48) 부호 있는 목표와 슬롯별 주문 계획 | 6 | 0 |
| [M49](design_results.md#m49) 동적 입력과 여러 원천의 이력 인계 | 3 | 1 |
| [M50](design_results.md#m50) 소비자별 계산 공유와 배치 전환 | 1 | 1 |
| [M51](design_results.md#m51) 계정 자원 예약과 실행 경계 | 2 | 3 |
| [M52](design_results.md#m52) 연속 배분과 전략별 성과 대사 | 1 | 2 |
| [M53](design_results.md#m53) 거래·증분 호가 복구와 경로 교체 | 2 | 0 |
| [M54](design_results.md#m54) 두 시장의 완료 봉과 조합 전략 | 2 | 1 |
| [M55](design_results.md#m55) 월드 재평가와 승인 범위 | 3 | 0 |
| [M56](design_results.md#m56) 월드 전 과정과 설치판 복구 검증 | 1 | 2 |

## M47 · 예측 입력과 판단의 인과성

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`PRIN-LANGUAGE-GUARANTEES`](../architecture/design_principles.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Observation.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Observation.hs) 관측 표지와 완료 봉 선택에 컴파일 반례와 D3 검사가 있다. | 새 입력 경계도 같은 거부를 보존하는지 빌드·실행 반례로 구분한다. |
| [`CAP-FEATURE-EXTRACTION`](../architecture/architecture.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) 허용된 식만 피처로 바꾸고 주어진 호가에서 평가한다. | 외부 조회 없이 같은 관측에서 중첩식과 단순식의 값을 비교한다. |
| [`CAP-LABELING`](../architecture/architecture.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) 학습 표본에 미래 시점과 적용 시각이 남는다. | 마지막 라벨의 적용 전과 직후에 학습·평가 가능 여부를 대조한다. |
| [`CAP-INFERENCE`](../architecture/architecture.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) 추론 전에 학습 범위와 모형 완성 시점을 검사한다. | 완성 시각 동률, 다른 판본, 학습하지 않은 구간을 대조한다. |
| [`CAP-DECISION`](../architecture/architecture.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) 전략은 읽기 전용 입력에서 판단을 반환한다. | 같은 판단을 다시 계산해도 원장·발행 상태가 변하지 않아야 한다. |
| [`DEC-SCORE`](../architecture/decision_algebra.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) 50ms 상승 확률을 정수 비율로 구한다. | 대상과 구간, 0과 1, 경계 확률에서 임계값을 독립 분수로 검산한다. |
| [`DEC-DIRECTION`](../architecture/decision_algebra.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Decision.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Decision.hs) 증가·감소·유지·해소와 크기 미지정을 구분한다. | 유지와 목표 0, 크기 누락을 같은 보유량에서 비교한다. |
| [`SEM-CAUSAL-STREAM`](../architecture/semantic_types.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Observation.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Observation.hs) 동일 입력의 늦은 순수 계산을 허용하고 계보를 확인한다. | Q41과 값이 같은 Q42, 늦게 적용한 독립 입력과 기한 동률을 비교한다. |
| [`SEM-DELAYED-STREAM`](../architecture/semantic_types.md) | 구현 [#2248](https://github.com/hyophyop/qmtl/issues/2248) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) 저장·형변환을 거친 라벨도 거절하지만 예측 제출 오류에서 출처와 포트가 사라진다. | 첫 위반 포트와 지연 원천을 두 SDK와 커널에서 보존하고 이후 체결 관측은 허용한다. |
| [`SEM-IMMUTABLE-ARTIFACT`](../architecture/semantic_types.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [forecast.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/forecast.py) 정정과 재개가 내용 지문과 상위 계보를 확인한다. | 변경된 입력과 이전 결과를 함께 읽어 시점·판본·읽기 권한을 재확인한다. |
| [`SEM-DECISION-VALUE`](../architecture/semantic_types.md) | 검증 [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) 실행 이력은 판단의 전략과 위치를 보존한다. | 같은 판단에 대한 재계획·거부가 판단을 바꾸거나 발행 권한을 주지 않음을 검증한다. |

## M48 · 부호 있는 목표와 슬롯별 주문 계획

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`DEC-POSITION-TARGET`](../architecture/decision_algebra.md) | 구현 [#2250](https://github.com/hyophyop/qmtl/issues/2250) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) 기존 수량 목표는 음수 목표와 비중 환산 근거를 표현하지 못한다. | 부호 있는 목표와 비중, 배분·평가·단위·반올림 판본을 고정한다. |
| [`DEC-ORDER-INTENT`](../architecture/decision_algebra.md) | 구현 [#2250](https://github.com/hyophyop/qmtl/issues/2250) | [Decision.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Decision.hs) 예측 결과의 지정가는 유효하지만 독립 의도를 계획기에 넣을 경로가 없다. | 직접 지정가의 방향·수량·가격·만료를 검증하고 미지원 유형과 중복 보충을 차단한다. |
| [`DEC-QUOTE-INTENT`](../architecture/decision_algebra.md) | 구현 [#2251](https://github.com/hyophyop/qmtl/issues/2251) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) 정해진 매수 슬롯 출력으로 복수 슬롯의 조건 변경을 모두 지정할 수 없다. | 관리 집합에서 전체·일부·명시 철회와 중복·범위 밖 슬롯을 구분한다. |
| [`PLAN-POSITION-PLANNER`](../architecture/decision_algebra.md) | 구현 [#2250](https://github.com/hyophyop/qmtl/issues/2250) | [Planner.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Planner.hs) 매수 부족분 계산에 반대 방향·부호 전환과 다중 잔량 처리가 빠졌다. | 일치하는 체결 위치로 양방향 잔량을 비교하고 불일치·미확정이면 대사한다. |
| [`PLAN-QUOTE-PLANNER`](../architecture/decision_algebra.md) | 구현 [#2251](https://github.com/hyophyop/qmtl/issues/2251) | [Planner.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Planner.hs) 단일 호가 변경안만으로 정책별 보충과 조건 재검사를 전달하기 어렵다. | 슬롯별 유지·보충·취소 후 재검사에 상태·권한 판본과 전제를 붙인다. |
| [`CAP-EXECUTION-PLANNING`](../architecture/architecture.md) | 구현 [#2251](https://github.com/hyophyop/qmtl/issues/2251) | [Planner.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Planner.hs) 전략별 분기 사이에 모든 의도를 읽기 전용으로 계획하는 공통 진입점이 없다. | 명시적 입력에서만 계획을 만들고 예약·발행 없이 변경된 전제를 거부한다. |

## M49 · 동적 입력과 여러 원천의 이력 인계

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`GRAPH-TAGQUERY`](../architecture/computation.md) | 구현 [#2252](https://github.com/hyophyop/qmtl/issues/2252) | [Discovery.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Discovery.hs) 태그·카디널리티·교체를 처리하나 초기 목록 밖 입력의 계약과 조회 실패 처리가 부족하다. | 스키마·단위·시점과 권한을 검사해 동적 목록을 적용하고 조회 실패와 빈 결과를 분리한다. |
| [`TIME-HISTORY-HANDOFF`](../architecture/time.md) | 구현 [#2253](https://github.com/hyophyop/qmtl/issues/2253) | [Stream.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Stream.hs) 단일 스트림의 겹침·공백 복구만으로 원천별 경계와 전체 적용 순서를 복원할 수 없다. | 원천별 H와 버퍼를 함께 검증하고 정정·세션 변경·재시작에서 누락과 중복을 막는다. |
| [`CAP-OBSERVATION`](../architecture/architecture.md) | 검증 [#2254](https://github.com/hyophyop/qmtl/issues/2254) | [evidence.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/evidence.py) 수신·적용과 공백은 이미 구분한다. | 같은 시각의 독립 원천과 순서 공백에서 두 위치와 유실 범위를 대조한다. |
| [`TIME-OBSERVATION`](../architecture/time.md) | 구현 [#2253](https://github.com/hyophyop/qmtl/issues/2253) | [Observation.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Observation.hs) 개별 고정과 기한 검사는 있으나 여러 원천의 수신·적용·정책 판본이 함께 남지 않는다. | 같은 시각에도 적용 순서대로 관측 벡터를 고정하고 시계·정책이 다른 입력을 격리한다. |

## M50 · 소비자별 계산 공유와 배치 전환

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`GRAPH-REUSE`](../architecture/computation.md) | 검증 [#2256](https://github.com/hyophyop/qmtl/issues/2256) | [Identity.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Placement/Identity.hs) 문맥·계보·권한과 생산 세대를 확인하는 연산이 있다. | 계산과 발행 재사용, 독립 읽기를 나눠 철회·생산자 인계·창 복원 때 대조한다. |
| [`PLAN-COMPUTE-PLACEMENT`](../architecture/placement.md) | 구현 [#2255](https://github.com/hyophyop/qmtl/issues/2255) | [Choice.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Placement/Choice.hs) 비용 비교와 후보 열거는 있으나 소비자별 근거를 적용 가능한 전환까지 연결하지 않는다. | 기한·필수 입력·회복과 근거 만료를 비용보다 먼저 확인하고 예열 후 안전하게 전환하거나 보류한다. |

## M51 · 계정 자원 예약과 실행 경계

상세 대조에서 `CAP-EXECUTION-ADAPTERS`는 구현 보완이 필요한 것으로 정정했다. [정정 미지원 제품과 전송 중단의 대조](design_results.md#m51)에 판정 근거가 있다. 아래 표는 착수 당시 분류를 보존한다.

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`CAP-EXECUTION-STATE`](../architecture/architecture.md) | 검증 [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Account.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Account.hs) 계정이 잔량·예약·사용량과 소유 세대를 관리한다. | 체결과 취소 확인 순서, 재전달·인계 후 같은 계정의 잔여 의무를 검산한다. |
| [`CAP-EXECUTION-ADAPTERS`](../architecture/architecture.md) | 검증→구현 [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Venue.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Venue.hs) 기록 어댑터가 기능 판본과 불명확한 전송 결과를 구분한다. | 지원하지 않는 정정과 부분 쓰기 뒤 재발행 금지, 조회와 늦은 통지를 확인한다. |
| [`EXEC-RESERVATION`](../architecture/execution.md) | 구현 [#2257](https://github.com/hyophyop/qmtl/issues/2257) | [Account.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Account.hs) 로트 한도와 공동 주문 검산은 있지만 가격·수수료·매도 가능 재고를 함께 예약할 수 없다. | 계정별 현금·재고와 비용을 원자적으로 확인하고 취소·체결·대사·인계 때 보존한다. |
| [`SEM-MUTABLE-EXECUTION-STATE`](../architecture/semantic_types.md) | 검증 [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Account.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Account.hs) 계정과 전략 소유자의 전용 상태를 분리한다. | 공유 피처, 다른 전략과 격리 재생이 예약이나 상태 판본을 덮지 못하는지 확인한다. |
| [`SEM-COMMAND-VALUE`](../architecture/semantic_types.md) | 검증 [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Venue.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Venue.hs) 실행기의 일회성 허가와 별도 체결 통지가 있다. | 예약 뒤 철회·기한·세대 변경과 통지 재전달 시 명령 수량을 체결로 기록하지 않는다. |

## M52 · 연속 배분과 전략별 성과 대사

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`CTRL-WORLD-ALLOCATION-TWO-STEP`](../architecture/portfolio.md) | 구현 [#2259](https://github.com/hyophyop/qmtl/issues/2259) | [Limit.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Limit.hs) 배분 목표 산출과 단일 계획 적용은 분리돼 있으나 연속 계획의 승인·중복 이력이 연결되지 않는다. | 근거가 있는 목표만 승인하고 두 판본을 재확인해 적용하며 이전 계획을 재시도해도 원래 결과를 돌려준다. |
| [`CTRL-REBALANCING-SCHEMA-HANDSHAKE`](../architecture/portfolio.md) | 검증 [#2260](https://github.com/hyophyop/qmtl/issues/2260) | [Limit.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Limit.hs) 기존 적용에서 단위·통화·판본과 범위를 대조한다. | 각 필드만 바꾼 거부와 취소 중 늦은 체결의 원래 귀속 규칙을 대조한다. |
| [`PORTFOLIO-CONTRIBUTION`](../architecture/portfolio.md) | 검증 [#2260](https://github.com/hyophyop/qmtl/issues/2260) | [Comparison.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Comparison.hs) 확정 귀속과 고정 기회 제외 재생이 별도다. | 계정 합계·미배분·정정, 현금 유지와 재배분, 낙폭·한도 초과·기회 누락을 검산한다. |

## M53 · 거래·증분 호가 복구와 경로 교체

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`CONTRACT-MARKET-DATA`](../contracts/market_data.md) | 구현 [#2261](https://github.com/hyophyop/qmtl/issues/2261) | [market_stream.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/market_stream.py) 최우선 수신을 공유하지만 거래 비교와 증분 범위 연결만으로 실제 메시지의 중복과 호가창 복원을 검증할 수 없다. | 기록 입력으로 거래 식별과 스냅샷·증분 호가 복구를 수행하고 보장할 수 없는 연속성은 거부한다. |
| [`PLAN-NETWORK-PATHS`](../architecture/network.md) | 구현 [#2262](https://github.com/hyophyop/qmtl/issues/2262) | [path_transition.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/path_transition.py) 고정 수신·기록 전송과 후보 판정 사이에 선택한 경로의 교체와 복구를 잇는 단계가 빠졌다. | 격리 경로에서만 중첩 예산·세대·선택 기록을 인계하고 장애 후 원래 만료와 한 번의 발행을 보존한다. |

## M54 · 두 시장의 완료 봉과 조합 전략

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`SDK-STRATEGY-IR`](../architecture/sdk.md) | 구현 [#2263](https://github.com/hyophyop/qmtl/issues/2263) | [Protocol.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/app/Protocol.hs) 단일 시장 완료 봉과 두 시장 정렬을 같은 조합에서 사용할 수 없다. | 두 SDK가 완료 봉·시장 역할·트리거를 같은 의미로 내리고 잘못된 연결 위치를 동일하게 보고한다. |
| [`SDK-AUTHORING`](../contracts/strategy_authoring.md) | 검증 [#2264](https://github.com/hyophyop/qmtl/issues/2264) | [gateway.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/gateway.py) 설치판에 제출·재개·조회와 교차 언어 예제가 있다. | 같은 작성물을 두 언어와 배치에서 제출해 첫 보류·복구·심사와 계정 의무를 확인한다. |
| [`SDK-COMPOSITION`](../architecture/sdk.md) | 구현 [#2263](https://github.com/hyophyop/qmtl/issues/2263) | [Composition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Composition.hs) 시간 창과 두 시장 입력을 섞은 사용자 식과 의존 출력별 준비 판정에 제약이 있다. | 전용 상태와 명명된 출력을 조합해 의존 입력이 없는 결과만 보류하고 재시작 뒤 같은 전이를 얻는다. |

## M55 · 월드 재평가와 승인 범위

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`CAP-RISK-POLICY`](../architecture/architecture.md) | 구현 [#2265](https://github.com/hyophyop/qmtl/issues/2265) | [Policy.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Policy.hs) 한도와 발행 직전 검사는 있으나 월드에서 행동별 기한·잔여 노출을 함께 도출하는 단계가 빠졌다. | 노출 증가와 축소·조회·대사의 범위와 기한을 분리하고 실행기의 최종 거부를 유지한다. |
| [`CTRL-CAMPAIGN-TICK`](../contracts/core_loop.md) | 구현 [#2265](https://github.com/hyophyop/qmtl/issues/2265) | [Campaign.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Control/Campaign.hs) 기록 월드 재검사에 모든 근거 변경과 실행기별 중단 이력이 포함되지 않는다. | 동일 원인 재전달을 한 번 처리하고 공백·만료·정책 변경 후 새 근거에만 재개한다. |
| [`CTRL-LIVE-PROMOTION-GOVERNANCE`](../contracts/core_loop.md) | 구현 [#2266](https://github.com/hyophyop/qmtl/issues/2266) | [Review.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Control/Review.hs) 기록 승인과 작성자 분리는 있으나 범위 변경·롤백·무응답 실행기에 대한 D4 판정이 불완전하다. | 모든 승인 좌표와 역할을 고정해 확대·롤백에 재승인을 요구하고 중단 범위별 잔여 의무를 보고한다. |

## M56 · 월드 전 과정과 설치판 복구 검증

| 규칙 | 착수 판정 | 기준 코드와 확인한 범위 | 당시 완료 조건 |
| --- | --- | --- | --- |
| [`CAP-RUNTIME-MODES`](../architecture/architecture.md) | 검증 [#2268](https://github.com/hyophyop/qmtl/issues/2268) | [kernel.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/kernel.py) 로컬·게스트의 기동과 종료, 권한과 오류 경로가 있다. | 두 모드에서 재기동·동시 세션·불완전 응답을 대조하고 임의 대체와 재전송이 없음을 확인한다. |
| [`CONTRACT-CORE-LOOP-GOLDEN-PATH`](../contracts/core_loop.md) | 검증 [#2268](https://github.com/hyophyop/qmtl/issues/2268) | [kernel.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/kernel.py) 제출·재시도·권한 재검사와 철회 경로가 연결돼 있다. | 정의 하나로 접수 유실부터 심사·중단·재조회까지 같은 실행과 미결 의무를 대조한다. |
| [`CONTRACT-WORLD-LIFECYCLE`](../contracts/core_loop.md) | 구현 [#2267](https://github.com/hyophyop/qmtl/issues/2267) | [recording.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/recording.py) 기록 실행 단계는 있지만 평가·후보·승인·대사별 근거를 한 실행에서 추적하기 어렵다. | 평가 성공과 후보 선정을 구분해 입력 범위·평가·모사·정책·현재 적용·잔여 의무를 연결한다. |
