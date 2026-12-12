---
title: "런타임 조립과 워크플로 보장"
tags:
  - architecture
  - runtime
  - composition
  - reliability
author: "QMTL 팀"
last_modified: 2026-08-10
status: planned
---

{{ nav_links() }}

# 런타임 조립과 워크플로 보장

## 상태와 목적

이 문서는 QMTL이 하나의 사용자 제출 흐름을 유지하면서도, 개인의 가벼운 로컬 실행부터
기관형 다중 서비스 배치까지 같은 의미 계약을 조립하는 기준이다.

"local-lite", "single-host-full", "distributed"는 계획된 delivery bundle 식별자다.
현재 어느 식별자도 구현·패키징·운영 적격성을 통과한 공식 제공 범위를 뜻하지 않는다.
구현 상태와 증거는 [구현 추적성](implementation_traceability.md) 및 운영·검증 문서에서
별도로 확인한다.

이 문서는 두 계약을 함께 고정한다.

- bundle은 서비스 배치, adapter, 운영 기본값을 조립하지만 정책·도메인 완료 의미를
  재정의하지 않는다.
- 효과가 있는 workflow는 accepted, committed, propagated,
  execution-safe/reconciled를 구별하고, retry와 복구가 그 구별을 보존한다.

관련 문서:

- [아키텍처 개요](architecture.md)
- [QMTL 설계 원칙](design_principles.md)
- [Core Loop 계약](../contracts/core_loop.md)
- [월드 라이프사이클 계약](../contracts/world_lifecycle.md)
- [ControlBus](controlbus.md)
- [ACK/Gap Resync RFC (초안)](../design/ack_resync_rfc.md)

## 계층과 비목표

QMTL은 새로운 전역 mode 축을 더하지 않는다. 의미와 권한은 바깥 조립보다 먼저 정의한다.

| 계층 | 소유하는 것 |
| --- | --- |
| 사용자 facade | 단일 제출과 읽기 결과 surface. 현재 Runner, 이후 계획된 QMTLRuntime/RunnerSession |
| application workflow | submit, diff, evaluate, apply의 입력·오류·완료 조건 |
| 도메인 권위 | Gateway submission workflow, DAG Manager GSG, WorldService WVG/policy |
| composition bundle | service placement, adapter 선택, resource lifecycle, readiness |
| infrastructure | storage, event transport, process supervisor |

- DeploymentProfile(dev | prod)은 의존성 검증과 fail-fast 자세다. bundle 선택이나
  ExecutionDomain 값이 아니다.
- ExecutionDomain과 월드 정책은 계속 WorldService가 소유한다. bundle 또는 facade는
  그 값을 선택하거나 더 강한 도메인으로 승격하지 않는다.
- runtime topology는 논리 서비스를 배치하는 방법이다. bundle은 특정 유스케이스를 위해
  topology, adapter, 운영 기본값을 함께 고르는 조립물이다.
- durability는 stack의 boolean이나 bundle 이름이 아니라, 각 상태 소유자와 유스케이스의
  SSOT·로그·projection·재시작 계약이다.

여기서 runtime delivery bundle은 product/operations bundle의 runtime 조립 부분을
명시하는 이름일 뿐, 그와 대등한 새 축이 아니다. 예를 들어 personal 또는 institutional
product bundle은 runtime instance마다 하나의 delivery bundle을 선택할 수 있다.

이 로드맵의 첫 bundle들은 service-boundary composition이다. Gateway, WorldService,
DAG Manager를 실제 서비스 프로세스와 기존 HTTP/gRPC/event 경계로 조립한다. 같은
프로세스의 직접 port 호출을 사용하는 embedded topology는 설계상 허용된 향후 선택지이지만,
이 bundle 로드맵의 첫 구현이나 약한 fallback이 아니다.

따라서 다음은 비목표다.

- profile: local 또는 local ExecutionDomain을 새로 만드는 것
- Runner/SDK가 WorldService 또는 DAG Manager의 SSOT를 대체하는 것
- bundle 미기동 시 더 약한 bundle이나 dev fallback으로 자동 전환하는 것
- 저장소 제품 하나를 durable bundle의 충분조건으로 선언하는 것

## Composition bundle 모델

### 선택과 사용자 표면

사용자는 bundle마다 다른 제출 API를 배울 필요가 없어야 한다. 현재 제품 진입점은
Runner.submit(..., world=...)이며, 이후의 QMTLRuntime/RunnerSession façade는 그 단일
흐름을 instance-scoped 수명 주기로 제공하는 계획된 표면이다.

목표 형태는 다음과 같다. 이는 현재 공개 API가 아니라 #2111에서 구현할 계약 방향이다.

    async with QMTLRuntime.open(bundle="local-lite", config=...) as runtime:
        result = await runtime.submit(strategy, world="research")

동기 표면이 추가되더라도 runtime 전체 수명과 event loop를 단독 소유하는 별도 wrapper여야
한다. 이미 실행 중인 임의 loop에서 생성된 runtime을 Runner.submit의 별도 thread/loop로
암묵 전환해서는 안 된다.

bundle 선택은 명시적이고 검증 가능해야 한다. 요청된 bundle 또는 capability를 만족하지
못하면 초기화·설정 검증에서 실패해야 하며, local-lite 또는 dev fallback으로 조용히
강등해서는 안 된다.

### 서비스 경계와 공통 흐름

세 bundle은 동일한 논리 흐름을 유지한다.

| 호출/이벤트 | 책임 |
| --- | --- |
| Runner 또는 계획된 QMTLRuntime → Gateway | submit의 외부 경계와 workflow 조정 |
| Gateway → WorldService | world policy, evaluation, activation |
| Gateway → DAG Manager | DAG diff, queue binding |
| WorldService/DAG Manager → ControlBus → Gateway | versioned control event와 relay/reconciliation |

Gateway는 제출 workflow의 조정자다. WorldService와 DAG Manager의 권위를 흡수하지 않으며,
HTTP/gRPC 성공만으로 그 서비스의 상태를 추정하지 않는다. 이벤트는 요청/응답의 부수물이
아니라 별도의 순서·중복·reconciliation 계약을 가진다.

### Capability manifest

각 bundle은 코드나 구성에서 다음을 선언하는 versioned capability manifest를 가져야 한다.

- bundle ID와 revision, 포함하는 논리 서비스와 실제 endpoint/protocol
- 선택한 adapter와 각 adapter가 충족하는 상태 소유자별 보장
- 지원하는 workflow 단계와 읽기·쓰기·외부 효과 eligibility
- 생성하여 소유하는 resource와 외부에서 빌린 resource
- 허용하는 DeploymentProfile, 시작 순서, readiness 기준, 종료·복구 절차
- 명시적으로 지원하지 않는 action과 그 fail-closed 이유

manifest는 durable=true 같은 전역 flag를 사용하지 않는다. strategy submission 재시도,
DAG queue metadata 복구, World activation 재구축, ControlBus replay는 서로 별도 capability다.

### 현재 실행 계약 경계

첫 코드 계약은 bundle을 실행하는 root가 아니라, 후속 root가 소비할 선택·검증 경계다.

- `qmtl.foundation.runtime_bundle`은 bundle ID, service binding, 상태 소유자별 adapter
  guarantee, owned/borrowed resource, action eligibility와 명시적 unsupported reason을
  immutable manifest로 표현한다. 선택은 정확한 ID만 조회하며 capability, action, profile이
  맞지 않으면 오류로 끝난다. 포함 관계 검사는 conformance 용도일 뿐 선택 시 대체 근거가
  아니다.
- 통합 설정의 선택 입력은 선택적인 `composition` section의 `bundle`,
  `required_capabilities`, `requested_actions`다. `profile`은 계속 최상위 설정이고,
  ExecutionDomain은 composition field가 아니다. `qmtl config validate --target composition`은
  명시한 선택을 검증한다.
- executable manifest registry는 현재 의도적으로 비어 있다. 문서의 세 bundle 이름을
  registry에 미리 등록하지 않으므로, 현재 어느 bundle을 요청해도 "실행 가능"으로 보이거나
  더 약한 설정으로 fallback하지 않는다.

워크플로 계약의 regression authority는
`tests/e2e/core_loop/test_workflow_conformance_contract.py`의 test-local fixture다. 이 fixture는
서비스의 개별 상태 machine을 통합하지 않고, raw HTTP/gRPC success의 accepted 상한,
same-key/fingerprint 재시도, timeout의 unknown, owner record 기반 restart, 순서 역전 event와
snapshot reconciliation의 관측 의미를 고정한다. 실제 서비스 adapter가 이 fixture에
conform한다는 증거와 bundle registry 등록은 후속 작업의 책임이다.

### 계획된 bundle과 capability 포함 관계

| Bundle | 사용자 의도와 배치 | 최소 조립 경계 | 명시적 비주장 |
| --- | --- | --- | --- |
| local-lite | 개인의 빠른 전략 작성·검증을 위한 한 호스트 실행 | 실제 Gateway, WorldService, DAG Manager 서비스와 경량 local adapter | live promotion, capital apply, 외부 주문, durable/restart 보장은 manifest가 별도로 증명하지 않는 한 제공하지 않음 |
| single-host-full | 한 대의 호스트에서 production-shaped 서비스를 함께 검증·운영 | 세 서비스, 필요한 persistence/event adapter, readiness와 recovery 경계 | multi-host HA, rolling upgrade, 지역 장애 내성 |
| distributed | 원격 또는 여러 호스트에 서비스를 배치하는 기관형 운영 | 같은 application contract, 원격 endpoint/service discovery, production adapter 계약 | 이름만으로 HA·승격·외부 효과 적격성을 주장하지 않음 |

사용자 workflow capability의 목표 포함 관계는
local-lite ⊆ single-host-full ⊆ distributed-qualified다. distributed-qualified는
네 번째 bundle이 아니라, 특정 distributed manifest가 필요한 검증을 통과했음을 나타내는
상태다. 이 관계는 서비스 의미나 저장 매체가 같다는 뜻이 아니라, 상위 bundle이 하위
bundle의 허용된 사용자 흐름과 결과 의미를 보존한다는 뜻이다.

local-lite는 WorldService가 허용한 backtest/dryrun 흐름을 간단히 만들 수 있어야 한다.
그러나 WorldService의 ExecutionDomain 결정을 재정의하거나 더 강한 action을 자동 허용하는
근거가 되지는 않는다. single-host-full은 이벤트·저장·재시작 증거를 추가할 수 있지만,
그 자체로 HA를 의미하지 않는다.

single-host-full은 production-shaped adapter를 한 호스트에 조립하는 자리다. 예를 들어
QuestDB나 Redis를 사용하는 구성은 각 상태 소유자의 필요 capability와 recovery evidence를
명시할 때 이 bundle에 속할 수 있다. 해당 제품이 존재한다는 사실만으로 Core Loop 전체의
완료·복구 보장이 충족되지는 않는다.

## 소유권, 수명 주기, 격리

bundle은 composition root로서 자신이 생성한 프로세스·client·storage handle·background
task만 소유한다. 외부에서 주입받은 resource는 borrowed이며, bundle 종료 시 close하지
않고 명시된 lease만 해제한다.

수명 주기 구현은 다음을 만족해야 한다.

1. 시작은 의존성 순서와 readiness를 확인한 뒤 다음 단계로 진행한다.
2. 부분 시작 실패나 취소 시, 이미 시작한 owned resource를 역순으로 회수한다.
3. start/stop 재호출과 double-close가 안전하며, 종료는 남은 task·listener를 남기지 않는다.
4. 서로 다른 bundle instance는 graph path, topic namespace, cache, runner service,
   event checkpoint를 공유하지 않는다.

이 계약은 단순한 idempotent lifecycle보다 먼저 resource ownership을 명시한다. 하나의
프로세스에서 두 runtime을 열 수 있다는 주장은 위 격리·소유권 검증 없이는 할 수 없다.

## Workflow 완료, 멱등성, 복구

### workflow 소유권

workflow 완료는 bundle이 아니라 효과와 SSOT를 소유하는 모듈이 정의한다.

| Workflow | 권위 상태·결과 소유자 | recovery/reconciliation 책임 |
| --- | --- | --- |
| strategy submission | Gateway의 submission workflow. 그래프·월드 SSOT는 소유하지 않음 | Gateway가 같은 operation identity로 DAG Manager와 WorldService의 결과를 조회·수렴 |
| DAG diff와 queue binding | DAG Manager의 GSG·Queue metadata | DAG Manager가 diff/queue operation과 event 발행 상태를 재구성 |
| World evaluation, apply, activation | WorldService의 WVG·policy·activation state | WorldService가 권위 snapshot/run state를 제공하고 필요한 소비자는 이를 기준으로 reconcile |
| control-event relay 적용 | Gateway의 relay checkpoint와 client-facing projection | Gateway가 sequence·snapshot/state hash를 사용해 relay state를 보정. source event의 SSOT는 발행 서비스에 남음 |

구현 경계는 service-wide client나 거대한 port가 아니라 workflow별 application contract여야
한다. command, event subscription, 권위 snapshot/reconcile은 서로 다른 port로 두고,
transport는 가장자리에서만 HTTP/gRPC status를 application error로 매핑한다. 효과 있는
command의 context는 최소 principal 또는 authorization scope, correlation ID,
idempotency key를 잃지 않아야 한다.

### 관측 가능한 완료 단계

이 단계는 모든 모듈에 하나의 새 enum을 강제하지 않는다. 효과 있는 각 workflow가 자신의
상태와 evidence를 아래 의미로 매핑해야 한다.

| 단계 | 필요한 의미와 evidence | 아직 뜻하지 않는 것 |
| --- | --- | --- |
| accepted | 요청이 인증·정규화·권한 검사를 통과하여 workflow identity를 얻음 | 권위 상태 변경, 재시작 후 발견 가능성, 하위 서비스 적용 |
| committed | 상태 소유자가 권위 상태와 같은 요청을 식별·재시도할 기록을 원자적으로 남김 | event consumer 적용, execution gate 수렴 |
| propagated | workflow가 선언한 필수 consumer가 versioned 변경을 적용했거나 확인 가능한 delivery checkpoint를 남김 | 모든 선택적 SDK/WebSocket consumer 수신, 외부 효과 허용 |
| execution-safe/reconciled | 필요한 gate, 권위 snapshot, 순서·중복 보정이 다음 제어된 action에 안전한 상태로 수렴 | live promotion 승인, 주문이 실제로 발생했다는 보장 |

rejected와 failed는 명시적 종료 결과다. 반면 timeout, 연결 단절, process crash 직후에는
결과를 failed로 추정하지 않고 unknown으로 취급한다. unknown은 동일 workflow identity를
조회·reconcile해야 하는 관측 결과이지, 새 효과를 시작해도 된다는 신호가 아니다.

현재 WorldService apply 완료와 Gateway의 단일 Activation ACK는 서로 다른 evidence다.
ACK는 Gateway가 해당 activation event를 순서대로 적용했다는 propagated evidence가 될 수
있지만, 모든 SDK/WebSocket 소비자나 외부 실행까지의 완료를 뜻하지 않는다.
snapshot/state-hash reconciliation과 필요한 gate 확인 전에는 execution-safe/reconciled라고
주장할 수 없다.

### HTTP, gRPC, event acknowledgement

raw HTTP 2xx 또는 gRPC OK는 transport acknowledgement일 뿐 workflow 완료 단계를 자동으로
뜻하지 않는다. 효과 있는 command의 응답은 구현 시 다음을 명시해야 한다.

- workflow_id, 현재 단계, authorization scope, correlation ID
- idempotency key와 정규화된 request fingerprint의 식별
- 단계별 evidence 또는 이를 조회할 status/reconciliation surface

응답에 단계와 evidence가 없다면 성공 응답은 최소 accepted로만 해석한다. 409는 같은
scope/key에 다른 fingerprint를 재사용한 충돌이며 새로운 효과를 발생시켜서는 안 된다.
timeout, 연결 실패, 5xx는 unknown으로 취급한다.

ControlBus의 ActivationAck는 Gateway의 수신·순서 적용 확인이다. 하위 WebSocket 수신이나
주문 경로 재개를 뜻하지 않는다. sequence gap이 감지되면 정상 연속 처리 또는 RFC의
liveness 절차 전까지 ACK와 relay를 보류한다. 강제 재정렬만으로는 semantic convergence가
아니며, execution-safe/reconciled를 주장하려면 권위 snapshot으로 reconcile해야 한다.
구체적인 gap timeout과 freeze 정책은
[ACK/Gap Resync RFC](../design/ack_resync_rfc.md)를 따른다.

### 멱등성, 부분 실패, 재시작 규칙

- 효과 있는 command는 authorization scope 안에서 stable한 idempotency key를 가진다.
  façade가 키를 생성할 수는 있지만, retry는 반드시 같은 키를 재사용해야 한다.
- 상태 소유자는 workflow kind, authorization scope, idempotency key와 canonical request
  fingerprint를 함께 기록한다. 같은 fingerprint의 duplicate는 같은 workflow와 최신
  evidence를 반환하거나 reconcile하고, 다른 fingerprint는 충돌로 거부한다.
- Gateway가 DAG Manager 또는 WorldService 호출 뒤 응답을 잃으면 새 diff·queue·apply를
  추측하여 시작하지 않는다. 같은 operation identity로 하위 소유자에게 결과를 조회하고,
  필요한 경우 저장된 단계에서 재개한다.
- 재시작 후 committed를 다시 주장하려면 권위 기록, idempotency record, 필요한
  outbox/checkpoint와 projection 재구축 경로가 모두 manifest의 보장 안에 있어야 한다.
  그렇지 않으면 해당 workflow는 accepted 또는 unknown으로 내려가고 fail-closed 한다.
- event는 중복·재전달될 수 있다. consumer는 event identity 또는 owner가 선언한
  scope/version/sequence로 중복을 제거하고, 순서 gap에서는 추측 적용 대신 snapshot
  reconciliation을 사용한다.

### 대표 반례

| 상황 | 올바른 결과 | 금지되는 추론 |
| --- | --- | --- |
| 동일 제출을 같은 key와 fingerprint로 재시도 | 기존 workflow의 단계·evidence를 반환하거나 reconcile | 새 strategy binding, 새 queue, 새 apply를 생성 |
| Gateway가 DAG diff 응답 전에 crash | 재시작 후 동일 operation identity로 DAG Manager 상태를 확인 | timeout을 실패로 단정하고 다른 diff를 전송 |
| activation event가 순서 역전 또는 중복 도착 | gate를 닫고 연속 sequence 또는 snapshot으로 수렴한 뒤 ACK/relay | 늦은 unfreeze를 즉시 적용하거나 ACK 하나로 실행 안전을 주장 |
| local-lite 재시작 후 경량 adapter state가 유실 | manifest가 약한 recovery를 보고하고 필요한 action을 차단 | 이전 committed 또는 live/promotion 적격성을 유지 |

## Eligibility와 검증

live promotion, capital apply, 외부 주문 같은 action은 transport 성공이나 propagated만으로
열리지 않는다. 최소한 다음을 모두 만족해야 한다.

1. WorldService 정책·권한·거버넌스가 action을 허용한다.
2. 해당 workflow가 요구하는 execution-safe/reconciled evidence가 있다.
3. 선택한 bundle manifest가 그 workflow의 persistence, event, recovery capability를
   명시적으로 충족한다.
4. 필요한 운영 승인과 외부 effect guard가 통과한다.

이 규칙은 local-lite의 편의성을 제한하는 것이 아니라, 개인이 간단히 사용할 수 있는
안전한 backtest/dryrun path와 기관형 action path를 같은 의미 계약 안에서 공존시키는
경계다.

bundle claim의 regression authority는 cross-bundle conformance fixture다. 같은 전략·월드·
중복 key·fault scenario를 각 bundle의 실제 service protocol 경로에 적용하고, 정규화된
workflow stage, domain isolation, 권위 상태, event/reconciliation 결과를 비교해야 한다.
test stub 또는 loopback process-hosting fixture는 해당 fixture가 증명하는 범위만 증명하며,
no-socket embedded 또는 restart-safe bundle claim으로 이름을 바꾸어서는 안 된다.

## 구현 순서와 열려 있는 경계

이 문서는 구현 완료 선언이 아니라 후속 작업의 경계다.

1. #2107은 bundle selector, capability manifest, ownership·readiness validation을 구현한다.
2. #2108은 여기의 stage·idempotency·unknown/reconcile 규칙을 executable fixture로 만든다.
3. 그 다음 서비스 process contract와 conformance harness, instance-scoped façade, local
   supervisor/adapter, local-lite, single-host-full, distributed foundation 순으로 진행한다.

아직 결정하지 않는 항목도 명시적으로 남긴다.

- 경량 local adapter와 production adapter의 구체적인 저장소 제품 선택
- durable capability별 보존 기간, 복제 수준, SLO
- SDK/WebSocket 하위 consumer ACK를 activation gate에 포함할지 여부
- multi-host HA, rolling upgrade, 지역 장애 대응의 qualification 기준

이 항목들은 bundle 이름이나 DeploymentProfile 값으로 암묵 결정하지 않는다. 각각의 상태
소유자·운영 계약·검증 fixture에서 결정하고, 결정 전에는 더 강한 action을 fail-closed 한다.

{{ nav_links() }}
