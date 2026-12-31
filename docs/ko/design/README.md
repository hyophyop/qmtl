# 설계 결정과 미결 사항

**Phase 2 완료 · 설계 판본 `v2.0`** — 2026-12-13에 제품 책임자가 D1~D5를 승인했다. `next-design-v1` 태그는 승인 당시의 기준선이다. 당시 [설계 지도](../index.md)와 두 에픽을 대조한 범위는 이슈 25건과 하위 이슈 23건의 완료 기준 137개다. 에픽의 하위 연결과 이후 보완은 이 수에 포함하지 않았다.

- **폐기 확정** — [이전 Rust 전면 이식](https://github.com/hyophyop/qmtl/issues/2018)은 종료했다. Rust SDK와 언어 비교는 계속한다.
- **유지할 방향** — 두 모드에서 같은 실제 서비스와 제출 경로를 쓴다. 첫 공개 SDK는 Python과 Rust로 잠정 고정한다.
- **승인 범위** — 아래 계약은 새 구현이 보존할 관측 결과와 금지할 전이를 정한다. 각 규칙은 연결된 정본에서 관리한다. 구현 중 비교할 여섯 가지 가설과 운영 수치는 열어 둔다. [구현 추적표](../architecture/implementation_traceability.md)의 상태는 빌드와 실행 근거에 따라 갱신한다.
- **D2 후속 설계** — [전략 작성과 제출](../contracts/strategy_authoring.md)은 기본 사용법과 직접 조합을 같은 [Haskell 검증 경계](../architecture/sdk.md)로 연결한다. D1~D5와 기존 전송 규칙을 유지한다. [월드 제출](../verification/world_submission.md)과 [조합과 복구](../verification/composition.md)의 설치 시험 범위를 확인한다. 범용 실행은 별도 검증이 필요하다.
- **M10 추가 설계** — [멀티 웹소켓 수신](../contracts/market_data.md)은 기존 관측 규칙을 여러 연결에 적용한다. 실제 채널별 지원 범위와 지연 이득은 검증할 항목이다.
- **M11~M13 설계 제안** — [경로 변경](../architecture/network.md)에서 관측과 발행 권한을 보존한다. [추가 비용과 원복](../verification/network_cost.md)을 검증한 조건에서만 기법을 채택한다.
- **탐색 검토** — [계약과 시장 규칙의 해석](contract_rules.md)은 사례와 대안을 비교한다. 채택과 구현은 보류했다.

## Haskell과 LiquidHaskell을 선택한 이유

첫 구현의 주력 언어는 **Haskell**, 핵심 불변식의 검증 도구는 **LiquidHaskell**로 잠정 선택했다. [언어가 기본으로 막는 오류](../architecture/design_principles.md)를 먼저 비교한 뒤, 같은 전이 함수에 어떤 보장을 더할 수 있는지 평가했다.

1. **재생할 수 있는 판단** — 시각이나 환경을 읽으면 일반적인 Haskell 함수의 결과에 `IO`가 드러난다. [실행기](../architecture/architecture.md)가 외부 값과 적용 순서를 기록한 뒤 순수 함수에 전달하면 재생에서도 같은 입력을 줄 수 있다.
2. **같은 입력에서 나온 값만 조합** — 스프레드가 둘 다 5틱이어도 Q41과 Q42는 서로 다른 관측이다. [입력을 고정할 때마다 새 타입 표지](../architecture/semantic_types.md)를 만들면 검증된 범위 안에서 다른 시점의 파생값을 섞는 코드를 거부할 수 있다.
3. **값 사이의 관계 검사** — 잔량과 사용량이 모두 정수여도 합계가 한도와 다를 수 있다. LiquidHaskell은 같은 함수에 이 관계를 명세해 잔량을 1만큼 부풀린 구현을 찾아냈다.

[네 언어의 반례 실험](../verification/assurance.md#haskell-rust-elixir-roc)에서 Roc은 외부 효과와 철회 분기 누락을 기본으로 막았다. Rust는 권한 값의 두 번째 이동을 막았고, 추가 타입 설계로 시점 혼합도 막았다. 다만 Roc에서는 실행 중 생성한 두 입력 번호가 같은 타입이어서 명시적 비교가 필요했다. Rust와 Elixir에서는 같은 입력에 환경 변수만 바꿔도 판단이 달라졌다.

Haskell을 선택한 이유는 한 전이 함수에 위 세 검사를 단계적으로 적용할 수 있기 때문이다. 분기 누락을 빌드 오류로 만드는 설정은 별도로 필요하다. [실제 코어 검증](../verification/progress.md)에서 D3의 빌드·속성 시험·플러그인 재검사 비용을 구분해 측정했다.

Roc은 고정한 입력만 받는 사용자 연산, Elixir의 [OTP 감독 트리](https://hexdocs.pm/elixir/Supervisor.html)는 수집기 장애 격리의 비교 후보다. 두 언어 모두 첫 구현의 의존성에는 포함하지 않는다. 증명 범위는 D3 완료 봉 선택에서 추가로 잡은 오류와 유지 비용을 비교해 정한다. 처리 기한과 복구는 [같은 전략의 실행 시험](../verification/replay.md)으로 판정한다.

## 승인한 제품 결정

D1·D2는 연구용 첫 실행과 최초 연산 범위를 정한다. D3는 실행과 재생에 공통으로 적용한다. D4·D5는 실전 권한의 발급과 차단을 정한다. 설계 승인은 실전 권한을 부여하지 않는다.

| 결정과 이슈 | 확정한 동작과 정본 | 판단 근거 |
| --- | --- | --- |
| **D1 첫 완료 기준** [#2114](https://github.com/hyophyop/qmtl/issues/2114) · [#2110](https://github.com/hyophyop/qmtl/issues/2110) · [#2120](https://github.com/hyophyop/qmtl/issues/2120) | 양 SDK에서 `pseudo-distributed`로 실제 [두 DAG](../contracts/first_run.md)를 제출하고 실패 후 복구하는 것을 첫 연구용 목표로 둔다. 두 모드 지원은 네 조합 검증 뒤, 주문 판단은 호가·체결·타이머에 반응하는 [B1 전략](../architecture/sdk.md)을 별도로 재생해 평가한다. | 네 조합을 동시에 요구하면 로컬 사용성 검증이 외부 배포에 묶인다. Python만 통과시키면 언어 중립성 결함을 늦게 발견한다. |
| **D2 최초 SDK 연산** [#2126](https://github.com/hyophyop/qmtl/issues/2126) | 처음에는 [버전이 있는 내장 연산](../architecture/sdk.md)으로 발행·QuestDB 저장·TagQuery 고정 구독·틱 차이·최근 3건 평균을 제공한다. 다음에 상태·트리거와 등록한 사용자 연산 한 건을 같은 전략으로 시험한다. | 임의 콜백을 처음부터 허용하면 시계·외부 상태·언어 호출이 숨어 재현성과 비용을 확인하기 어렵다. 내장 연산만으로는 사용자 전략의 표현력을 입증하지 못한다. |
| **D3 완료 봉 기본값** [#2124](https://github.com/hyophyop/qmtl/issues/2124) · [#2125](https://github.com/hyophyop/qmtl/issues/2125) | 기본은 [주기와 달력상 최근에 종료됐어야 할 봉](../architecture/time.md)을 요구한다. 이전 봉은 전략이 대체와 최대 나이를 명시할 때만 허용한다. 수신·확정 근거가 없으면 제외한다. | 10:01:02에 10:01 봉이 아직 없으면 기본은 미준비다. 명시한 ≤62초 정책에서는 10:00 봉을 쓴다. 후자는 판단을 더 자주 내리지만 다른 구간의 값이 들어간다. |
| **D4 실전 승인** [#2129](https://github.com/hyophyop/qmtl/issues/2129) · [#2130](https://github.com/hyophyop/qmtl/issues/2130) | 평가·모의·승격 후보 선정을 자동화한다. 최초 실전과 승인 범위 확대에는 [명시적 운영 승인](../contracts/core_loop.md)을 요구하고 기관은 기본적으로 작성자와 승인자를 분리한다. | 자동 승격보다 절차가 늘지만 새 빌드·계정·위험 범위로 권한이 넘어가는 것을 막는다. 연구용 두 DAG에는 거래 승인이 필요 없다. |
| **D5 철회 효력** [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2128](https://github.com/hyophyop/qmtl/issues/2128) | [실행기 철회 적용과 권한 만료](../architecture/execution.md) 중 먼저 도달한 때부터 신규 노출을 막는다. 월드 확정 즉시 차단이 필요한 경우 이를 입증한 경로만 허용한다. | 매 주문의 원격 확인을 피할 수 있으나 철회 확정과 적용 사이에 전송될 수 있다. 허용 공백을 정하지 않았거나 상한을 보장할 수 없으면 실전 신규 노출을 보류한다. |

**수치는 별도 결정한다.** Predict 호가의 약 50ms는 한 스트림의 입력 간격이다. 지원을 요청할 때 운영자가 필수 사건·시장 수·입력 부하, 판단과 전송의 기한·허용 초과율, 과부하 회복 시간과 철회 허용 공백을 시험 전에 지정한다. 측정은 그 요구를 충족하는 범위를 찾는다. 수치가 없는 시험은 탐색 결과로 남긴다.

**승인 이후 저지연 설계 보완** — D1~D5를 유지한다. 두 모드에서 [실행 구간의 소유자와 대기 이유](../architecture/placement.md), [전송 전 복구와 지연 정정](../architecture/execution.md), [행동별 기한과 장애 시험](../verification/replay.md)을 지원 판정 근거로 요구한다. 로컬 직접 호출을 첫 대조군으로 둔다. 큐·IPC·저장 기술, 프로세스 수와 지연 목표는 구현 중 비교한다. 호가 자료 검산만으로 [실전 적격성](../contracts/core_loop.md)을 부여하지 않는다.

## 환경과 무관하게 유지할 도메인 계약

[#2121](https://github.com/hyophyop/qmtl/issues/2121)은 같은 관측 이력에서 한 번 제출한 전략의 판단, 허용 행동과 원장 결과를 설명한다. [의미 타입](../architecture/semantic_types.md)과 [판단에서 명령까지의 변환](../architecture/decision_algebra.md)을 실행 위치와 분리한다.

| 이슈와 정본 | 확정한 설계 계약 | 구현 또는 검토에서 확인할 근거 |
| --- | --- | --- |
| [#2122](https://github.com/hyophyop/qmtl/issues/2122) [추적표](../architecture/implementation_traceability.md) | 질문별 정본과 소유자를 하나씩 둔다. 설계·승인·지원은 구분한다. | 결정 한 건의 전후 기대값과 양 언어 경로, 변경 영향과 실제 근거를 추적한다. |
| [#2123](https://github.com/hyophyop/qmtl/issues/2123) [계산](../architecture/computation.md) | 연산·그래프·빌드·결과·상태를 구별한다. 발행물 구독과 자동 공유를 분리한다. | 포트 교환, 고정·추종, 권한 철회, 생산자 교체와 배치 비용을 비교한다. |
| [#2124](https://github.com/hyophyop/qmtl/issues/2124) [시간](../architecture/time.md) | 원천 고정, 파생 완료, 판단 기한과 전송 검사를 분리한다. | Q41·Q42, 늦은 독립 입력, 완료 봉 경계와 이력 전환을 대조한다. |
| [#2125](https://github.com/hyophyop/qmtl/issues/2125) [검증](../verification/assurance.md) | 유효 입력의 허용과 잘못된 상태의 거부를 각각 확인한다. | 언어의 기본 강제성, 추가 설계와 증명의 효과를 변형별로 구별한다. |
| [#2126](https://github.com/hyophyop/qmtl/issues/2126) [SDK](../architecture/sdk.md) | 전략을 한 번 정의하고 재생·실행에 같은 의미로 사용한다. | 두 SDK에서 A·B·B1·M의 트리거, 상태 복구, 사용자 연산과 미지원 사유를 확인한다. |
| [#2127](https://github.com/hyophyop/qmtl/issues/2127) [실행 권한](../architecture/execution.md) | 월드는 권한, 시장 실행기는 최종 전송, 계정 원장은 예약을 소유한다. | 예약 직후 철회, 만료 중 취소, 부분 체결·교체와 동시 한도 요청을 대조한다. |
| [#2128](https://github.com/hyophyop/qmtl/issues/2128) [재생 시험](../verification/replay.md) | 필수 사건 보존·적체 회복·기한을 각각 판정한다. | 예상 전송 건을 분모로 미발행·미완료·정당한 차단과 유형별 지연을 확인한다. |
| [#2129](https://github.com/hyophyop/qmtl/issues/2129) [제출과 승인](../contracts/core_loop.md) | 평가·승인·실행 준비·실제 전송과 체결을 분리한다. | 공백·중단·재시작 후 현재 단계, 제한·잔여 의무와 재개 근거를 조회한다. |
| [#2130](https://github.com/hyophyop/qmtl/issues/2130) [원장](../architecture/portfolio.md) | 상위 한도와 확정 귀속을 보존하고 실제 대사와 제외 실험을 분리한다. | 상위 10에 두 요청 6, 분할·중복 통지, 정정과 미상 체결을 대조한다. |

## 두 실행 모드가 함께 지킬 계약

[#2106](https://github.com/hyophyop/qmtl/issues/2106)은 같은 기대값을 실제 서비스로 검증한다. 로컬 두 제출, 원격 연결, 단일 호스트 재시작과 다중 호스트 인계의 통과 범위를 각각 표시한다.

| 이슈와 정본 | 확정한 설계 계약 | 구현 또는 검토에서 확인할 근거 |
| --- | --- | --- |
| [#2107](https://github.com/hyophyop/qmtl/issues/2107) [서비스](../architecture/architecture.md) | 동작별 지원과 모드·월드 권한을 분리한다. | 저장 기능 누락 시 해당 동작만 보류하고 묵시적 전환을 막는다. |
| [#2108](https://github.com/hyophyop/qmtl/issues/2108) [제출과 승인](../contracts/core_loop.md) | 재시도는 효과를 늘리지 않는다. 접수·확정·전파·대사를 구분한다. | 응답 유실·충돌·철회 대사 후 현재 허용 행동을 확인한다. |
| [#2109](https://github.com/hyophyop/qmtl/issues/2109) [서비스](../architecture/architecture.md) | 서비스 생존과 의존성 준비를 구분한다. | 명시한 연결 대상과 의존성 장애별 오류·복구 안내를 확인한다. |
| [#2110](https://github.com/hyophyop/qmtl/issues/2110) [재생 시험](../verification/replay.md) | 같은 입력·적용 순서·권한에서 결정과 거부 이유가 보존된다. | 두 SDK × 두 모드에 독립 기대값을 적용한다. 같은 오답도 실패다. |
| [#2111](https://github.com/hyophyop/qmtl/issues/2111) [서비스](../architecture/architecture.md) | 세션별로 연결·권한·작업을 격리한다. | 한쪽 재기동 후 다른 쪽 구독과 호출자 루프를 확인한다. |
| [#2112](https://github.com/hyophyop/qmtl/issues/2112) [서비스](../architecture/architecture.md) | 소유한 자원만 정리하고 재개 위치를 보존한다. | 동시 기동·중도 취소 후 포트와 프로세스 누수를 확인한다. |
| [#2113](https://github.com/hyophyop/qmtl/issues/2113) [첫 실행](../contracts/first_run.md) | 실제 표본 경로와 QuestDB를 자동 준비한다. | 저장 지연 중 발행 위치와 연속 조회 위치를 구별한다. |
| [#2114](https://github.com/hyophyop/qmtl/issues/2114) [첫 실행](../contracts/first_run.md) | 연구용 두 제출로 저장·발견·계산한다. 거래는 차단한다. | 이력·구독 중복 제거 후 스프레드 20개와 평균 18개, 공백·충돌 시 보류를 확인한다. |
| [#2115](https://github.com/hyophyop/qmtl/issues/2115) [시간](../architecture/time.md) · [저장](../architecture/architecture.md) | 동작별 내구·전달·적용 근거를 구분한다. | 중복·내용 충돌·순서 공백과 생산권 인계 뒤 위치를 대사한다. |
| [#2116](https://github.com/hyophyop/qmtl/issues/2116) [재생 시험](../verification/replay.md) | 한 호스트의 운영용 구성은 검증 환경으로 둔다. | 같은 표본의 기동·저장 비용과 재시작 복구 범위를 비교한다. |
| [#2117](https://github.com/hyophyop/qmtl/issues/2117) [실행 권한](../architecture/execution.md) | 미확정 의무를 보존하고 한쪽에만 반영한 체결로 판단하지 않는다. | 두 월드에서 중복 체결 뒤 가용 2, 잔량 취소 확정 뒤 5를 확인한다. |
| [#2118](https://github.com/hyophyop/qmtl/issues/2118) [서비스](../architecture/architecture.md) | 원격 인증 실패 시 로컬로 전환하지 않는다. | 재접속·종료 후 외부 상태와 서비스 수명을 확인한다. |
| [#2119](https://github.com/hyophyop/qmtl/issues/2119) [재생 시험](../verification/replay.md) · [소유권](../architecture/architecture.md) | 인계 뒤 이전 세대의 발행·전송·한도 사용을 막는다. | 단절·이전·롤백·복원 후 실제 복구 시간과 미대사 항목을 확인한다. |
| [#2120](https://github.com/hyophyop/qmtl/issues/2120) [첫 실행](../contracts/first_run.md) | 프로젝트 생성부터 실행 조회·실패 복구까지 같은 경로를 제공한다. | 설치 패키지로 첫 평균·최초 오류 진단까지의 시간과 수동 작업을 잰다. |

## 구현 중 비교할 가설

먼저 [재생 시험](../verification/replay.md)에서 독립 기대값과 최초 불일치를 확인한다. 필수 사건 누락, 권한 위반, 한도 초과가 있는 후보는 비용 비교에서 제외한다. [배치](../architecture/placement.md)와 빌드가 바뀌면 해당 근거를 다시 확인한다.

| 비교 대상 | 같은 조건에서 바꿀 것 | 채택 또는 보류 기준 |
| --- | --- | --- |
| 자동 공유 [#2123](https://github.com/hyophyop/qmtl/issues/2123) | 원천을 읽고 재계산할 수 있으면 독립 증분 계산과 비교한다. 발행물이 필수면 직접 구독을 기준으로 추가 비용을 잰다. | 소비자별 계보·기한을 지키며 전환·복구·전달을 포함한 순비용이 줄 때만 합친다. |
| 계획 탐색 [#2123](https://github.com/hyophyop/qmtl/issues/2123) | 작은 그래프의 전수 탐색과 후보 축소를 대조한다. 비용 급등·소비자 이탈에서 절감액 최솟값과 사전 지정 하위 분위수를 비교한다. | 탐색 시간·메모리, 놓친 최적안과의 비용 차이, 전환 횟수와 실제 절감이 허용 범위에 들어야 한다. 미탐색 구간은 최적이라고 부르지 않는다. |
| 언어와 증명 [#2125](https://github.com/hyophyop/qmtl/issues/2125) | 완료 봉 선택을 먼저 검증한다. 같은 함수의 증명 전후와 속성 시험을 비교한다. 정상 코드와 시점 혼합·효과 은닉·잘못된 명세를 함께 주입한다. | 언어 자체의 거부, 별도 타입 설계, 도구와 실행 검사를 나눠 기록한다. 추가 탐지와 유지 비용이 확인된 규칙에만 증명을 확대한다. |
| 실행 계획 [#2126](https://github.com/hyophyop/qmtl/issues/2126) · [#2128](https://github.com/hyophyop/qmtl/issues/2128) | 한 제출물로 전체·증분 계산과 로컬 빌드·언어 경계·워커를 대조한다. 예열과 이벤트별 복사·지연 평가·할당·GC·기록을 분리한다. | 같은 결정·거부·복구를 확인한 뒤 지속·집중·다중 시장 부하별로 기한을 판정한다. 검증한 빌드와 부하만 지원한다. |
| 한도 예약 [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2117](https://github.com/hyophyop/qmtl/issues/2117) | 단일 원장 예약을 기준으로 선차감한 위임 한도를 비교한다. 동시 요청, 응답 유실, 철회와 인계를 겹친다. | 상위 한도와 미확정 의무가 보존된 후보끼리 지연·충돌·묶인 자본을 비교한다. 회수가 불명확한 위임은 재배정하지 않는다. |
| 주문과 귀속 [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2130](https://github.com/hyophyop/qmtl/issues/2130) | 분리 주문과 공동 주문의 부분 철회·추가 체결을 대조한다. 내부 상계와 전략 제외 후 현금 보유·재배분은 각각 별도 실험이다. | 우선순위 손실·취소 비용과 귀속 보존을 검증하기 전에는 공동 주문을 보류한다. 양측 이전·복구를 입증하기 전에는 상계하지 않는다. 제외 효과는 가정별 추정치로 남긴다. |

### 반례로 좁힌 설계 범위

| 상태 | 판단과 근거 |
| --- | --- |
| 계약에 반영 | 원천 입력을 고정한 뒤 순수 계산을 끝낼 수 있다. 독립 외부 입력의 사용 가능성, 판단 기한, 전송 직전 권한은 각각 검사한다. |
| 배제 | 누적 비례 내림과 고정 순서 잔여 배정은 추가 체결로 기존 귀속을 줄일 수 있다. 전체 판단 p99만으로는 전송 필요 건의 지연과 누락을 판정할 수 없다. |
| 유한 검산 | 전송 전 고정한 단위별 귀속 순서는 작은 요청 벡터에서 단조성·상한·분할 일치를 만족했다. [검증 기록](../verification/progress.md)에서 수량 보존과 정제 타입의 범위를, [기록 실습](../verification/campaign.md)에서 원장 귀속과 보류한 운용 가설을 확인한다. |
| 대조군과 보류 | 분리 주문부터 시험한다. 공동 주문은 부분 철회와 우선순위 보존 조건, 내부 상계는 양측 이전과 복구 조건을 각각 입증하기 전까지 보류한다. |

## 결정에서 검증까지 추적하는 예

D3 확정 전에는 10:01:02에 10:01 봉이 미수신인 경우의 기본값이 미결이었다. 이제 [`TIME-OBSERVATION`](../architecture/time.md)은 기본 미준비를 요구한다. 이전 봉을 최대 62초까지 허용한 전략에서만 10:00 봉이 이 예의 대조군이 된다. 62초는 예시의 매개변수다.

버전 전환 시 [SDK](../architecture/sdk.md)의 그래프에 선택 정책을 반영하고 [재사용 조건](../architecture/computation.md)을 다시 검사한다. 과거 실행에서 쓰던 정책을 복원할 수 없으면 새 기본값으로 과거 판단을 재현했다고 표시하지 않는다. [명세 검증](../verification/assurance.md)과 [재생 시험](../verification/replay.md)에 두 정책의 독립 기대값과 실제 결과를 따로 연결한다.
