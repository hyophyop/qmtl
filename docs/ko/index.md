# QMTL 차세대 설계

전략 작성자는 **무엇을 관측하고 어떤 결과를 원하는지** 한 번 정의한다. QMTL은 연산을 어디서 수행할지 정하고, 전략을 평가해 허용한 범위에서 실행하며, 여러 전략이 함께 사용한 자본과 그 결과를 설명한다.

새 구현의 설계 기준은 `v2.0`이다. 첫 구현에서는 [Haskell 코어와 LiquidHaskell 검증](design/README.md#haskell-liquidhaskell)을 주력으로 삼는다. 첫 공개 SDK 언어는 Python과 Rust로 잠정 고정한다. 구현 완료와 지연 보장은 각각 [구현 추적표](architecture/implementation_traceability.md)와 [실행 시험](verification/replay.md)에서 근거를 확인한다.

[Phase 2 결정 기록](design/README.md)에서 승인된 D1~D5의 정본, 이슈별 계약과 구현 중 검증할 가설을 확인한다.

[구현 로드맵](roadmap.md)에서 M1~M13의 진행 순서, 단계별 검증과 GitHub 이슈를 확인한다.

[수신·전송 경로](architecture/network.md)와 [기법별 추가 비용](verification/network_cost.md)은 M11~M13의 설계와 검증 계획이다.

[설치와 실행 명령](getting_started.md)으로 로컬 표본과 복구를 직접 확인한다.

[제품 검토](verification/product.md)에서 두 SDK의 설치 결과와 [학습·판단](verification/forecast.md), [B1 승인·대사](verification/campaign.md), 부하별 기한과 복구 범위를 확인한다. 연구용 표본과 기록 전용 실행을 지원한다. 실계정 주문은 지원하지 않는다.

[M8 검증](verification/consistency.md)에서 계정 평가, 분석 완료, 중단 재시도와 이전 결과를 확인한다.

[M9 전송 지연](verification/dispatch.md)에서 첫 기한 초과와 기록 전용 개선의 효과를 확인한다.

[M10 공개 시세](verification/receiver.md)에서 두 SDK의 수신·복구 절차와 연결 수에 따른 시간·비용을 확인한다.

## 처음에는 두 DAG를 제출한다

[첫 실행 설계](contracts/first_run.md)에서 호가를 발행해 QuestDB에 저장한 뒤 TagQuery로 찾아 이력과 새 호가를 이어 계산한다. [두 실행 모드](architecture/architecture.md)는 같은 서비스 경로를 쓴다. 명시한 구독을 제공하는 일과 중복 연산을 자동으로 줄이는 일은 구분한다. 이 데이터 예제 다음에 전략의 판단과 계정 책임을 살펴본다.

## 한 호가가 두 전략에 도달하면

월드는 전략을 함께 평가하고 권한과 자본을 배분하는 정책 단위다. 월드 W의 A는 보유량을 조절하고 B는 호가를 유지한다. C는 더 이른 시점까지의 입력으로 과거를 재생한다. A와 B의 스프레드를 한 번만 구할 수 있어도 주문과 자본 사용의 책임은 각자에게 남는다. 그래서 계산 계획에 더해 **제출부터 재평가까지의 절차**와 **월드 전체의 원장 대사**가 필요하다.

아래 식별자는 설계 검토용이다. 이 사례의 A는 [최소 완료 봉 전략](architecture/sdk.md)에 호가와 공통 이력 피처를 추가한 변형이다. A와 B는 평가를 마치고 배분 `L3`과 활성화 `V7`을 적용했다. 같은 호가를 받는 두 경로에서 B의 신규 매수를 추적한다.

| 책임과 근거 | 정상 경로 | 완료 봉 지연과 권한 철회가 겹치는 경로 |
| --- | --- | --- |
| 관측자가 고정한 호가 `Q41`, 10:01:02 | 10:01 봉이 이미 적용됐다. | 10:01 봉은 10:01:05에 도착한다. 직전 봉을 62초까지 허용한 이 사례에서는 10:00 봉을 쓴다. |
| 계획기가 검증한 부분 그래프 `G`, 빌드 `K` | 매도 9, 매수 4에서 두 전략 모두 5틱을 구한다. C는 기준 시점이 다르다. | 호가만 읽는 G는 같다. 봉에 의존하는 피처의 입력 버전이 달라 해당 결과는 다시 계산한다. |
| 전략별 판단과 실행 배치 `P2` | 스프레드는 각자 계산하고, 근거가 있는 공통 이력 피처만 공유한다. A는 목표를, B는 호가 의도 `D41`을 낸다. | 지연된 봉을 사용하지 않고 B가 같은 의도를 냈다고 가정한다. [D3 기본 정책](architecture/time.md)에서는 미준비로 이 판단의 신규 주문을 막는다. |
| 계정 예약 `R8`과 전송 직전 검사 | B의 권한과 예약이 유효해 명령 `O8`을 전송한다. | 예약 직후 실행기가 B의 철회 `V8`을 적용한다. 전송을 막고 미전송 근거로 예약을 해제한다. A의 권한은 그대로다. |
| 체결 `F8`과 원장 `J9` | 통지된 체결만 한 번 반영하고 비용을 B에 귀속한다. | O8에서 새 체결이 생기지 않는다. 기존 다른 주문의 늦은 체결은 원래 귀속을 유지한다. |

각 실행의 ID로 위 기록을 묶는다. 두 경로의 첫 차이는 입력 버전이며, 이 예에서 전송 여부를 가른 사건은 철회 적용이다. 기회를 놓친 결과의 추정치는 장부에 넣지 않는다.

## 이 사례에서 확인할 반례

- [Q41 입력 고정](architecture/time.md) 뒤에 완성한 순수 계산은 계보와 기한을 확인한다. 뒤늦게 받은 독립 피처, Q42의 가격과 체결은 별도 관측이다. [상태 보유 전략 B1](architecture/sdk.md)은 체결과 타이머도 판단을 일으킨다.
- 위 표는 **전송 전** 철회다. [공동 주문의 철회](architecture/execution.md)는 이미 12개를 주문해 6개가 체결된 뒤 B만 철회하는 별도 사례다. 분리 주문을 대조군으로 두고 [확정 귀속의 보존](architecture/portfolio.md)과 예약 해제를 추적한다.
- [배치 후보 축소](architecture/placement.md)가 더 나은 조합을 놓치거나 [전체 p99](verification/replay.md)가 전송 지연을 가릴 수 있다. [유한 검산](verification/assurance.md)과 실제 부하 시험의 증거를 분리한다.

## 질문별 정본

| 순서 | 질문 | 규칙을 정하는 문서 |
| --- | --- | --- |
| 1. 제품 | 제출 후 무엇을 확인할 수 있는가? | [첫 두 DAG](contracts/first_run.md) · [전략 생애주기와 월드 승인](contracts/core_loop.md) |
| 2. 원칙 | 어떤 책임과 경계를 보존하는가? | [설계 원칙](architecture/design_principles.md) · [기능과 소유자](architecture/architecture.md) |
| 3. 데이터 | 당시 알 수 있었고 재사용 가능한 값인가? | [의미 타입](architecture/semantic_types.md) · [관측 시점](architecture/time.md) · [동일성과 재사용](architecture/computation.md) |
| 4. 행동 | 누가 판단하고 한도와 주문을 바꾸는가? | [판단과 변경안](architecture/decision_algebra.md) · [실행 권한과 예약](architecture/execution.md) · [배분과 성과](architecture/portfolio.md) |
| 5. 구현 | 한 번 작성한 전략을 어디에서 실행하는가? | [전략 작성과 제출](contracts/strategy_authoring.md) · [SDK와 실행 아티팩트](architecture/sdk.md) · [로컬 계산과 공유 선택](architecture/placement.md) |
| 6. 검증 | 어떤 근거로 채택하고 지원 범위를 정하는가? | [설계 결정과 미결 사항](design/README.md) · [명세와 증명](verification/assurance.md) · [재생과 부하 시험](verification/replay.md) · [실측 결과](verification/latency.md) |

저지연 검증은 Predict 호가의 약 50ms 간격과 동시각 집중 입력을 구분한다. [실행 구간과 대기 이유](architecture/placement.md) → [전송 전 복구와 정정](architecture/execution.md) → [행동별 예산과 부하 시험](verification/replay.md) → [지원 범위](contracts/core_loop.md) 순으로 확인한다.
