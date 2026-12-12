---
title: "QMTL 규범 아키텍처"
tags:
  - architecture
  - design
author: "QMTL Team"
last_modified: 2026-12-13
spec_version: v1.0
---

{{ nav_links() }}

# QMTL 규범 아키텍처

## 범위

이 문서는 서비스 경계, 상태 소유권과 불변식을 정의한다. [아키텍처 지도](README.md)에서 구성 요소별 계약을 찾을 수 있다.
[구현 추적성](implementation_traceability.md)은 코드와 테스트가 뒷받침하는 범위를, [설계 방향](../design/README.md)은 검토 중인 변경을 다룬다.

<a id="core-loop-summary"></a>

## Core Loop의 책임 분담

전략 작성자는 [Core Loop 계약](../contracts/core_loop.md)에 따라 `Runner.submit(..., world=...)`으로 전략을 제출한다.
Gateway가 제출을 조정하고 DAG Manager가 그래프를 관리한다. WorldService는 [월드 라이프사이클](../contracts/world_lifecycle.md)에 따라 단계와 실행 권한을 결정한다.
데이터 입력과 재생은 데이터 계층과 SDK가, [할당과 리밸런싱](rebalancing_contract.md)은 별도 제어 경로가 담당한다.

## 0. 설계 원칙과 책임 경계

전략 작성자는 DAG와 월드를 선택하고, 시스템은 오케스트레이션과 정책 집행을 맡는다.
여러 전략에서 같은 계산을 공유하려면 노드가 같고 실행 문맥도 재사용을 허용해야 한다.
[설계 원칙](design_principles.md)에 따라 [기능](capability_map.md)을 조합하고 [의미 타입](semantic_types.md)과 [Decision Algebra](decision_algebra.md)로 연결 가능한 값과 명령을 구분한다.

### 책임 계층과 조립 경계

```mermaid
flowchart TB
    F["Product Facade<br/>Runner / CLI / SubmitResult"] --> U["Application Use Cases<br/>submit / evaluate / compute / promote / apply"]
    C["Composition & Operations<br/>process placement / adapter selection"] --> P["Ports & Adapters<br/>storage / bus / executor / HTTP-gRPC"]
    P --> U
    U --> D["Domain Authorities<br/>DAG identity / world policy / ExecutionDomain"]
```

호출이나 이벤트 흐름은 반대 방향으로 돌아올 수 있지만, 의미 의존성은 위 그림처럼
도메인 계약을 향한다.

| 관심사 | 의미·결정 소유자 | 조립 계층의 역할 |
| --- | --- | --- |
| ExecutionDomain | WorldService가 소유하는 월드 결정과 도메인 계약 | 같은 값을 전달하고 격리·게이트를 적용하며 재해석하지 않음 |
| World governance | WorldService의 정책·승격 유스케이스 | 승인 UI, RPC, 이벤트 전달, 운영 절차를 제공 |
| Durability | 각 상태/유스케이스 소유 모듈 | 소유자가 요구한 저장·로그·복구 port를 구현하고 운영 보장을 선택 |
| Runtime topology | 의미 소유권 없음 | 동일 계약을 in-process 또는 분산 프로세스로 배치 |
| Personal / institutional | 의미 소유권 없음 | 기존 계층을 묶은 조립 예시이며 새 코어 모드가 아님 |

제품 구성과 배치 방식은 독립적이다. 계획된 번들의 선택, 수명 주기와 보장 범위는 [런타임 조립과 워크플로 보장](runtime_composition.md)에서 정의한다.

토폴로지가 달라도 다음 불변식은 유지한다.

- NodeID, ComputeKey/EvalKey, 데이터·코드·정책·artifact provenance를 경계 간에 보존한다.
- GSG/WVG와 ExecutionDomain의 권한을 우회하지 않고, 미상·만료 상태에서는 fail-closed 한다.
- world/domain scoped mutable state와 cache를 격리하고 `shadow`에서는 외부 명령을 차단한다.
- 상태 소유자는 멱등성, 완료 조건, 재시작·reconciliation 결과를 정의해야 한다. Adapter는 충족하는 보장을 선언하고, 필수 보장이 없으면 해당 유스케이스를 fail-closed 해야 한다.

한 프로세스에서 직접 호출하는 배치도 같은 서비스 계약을 지켜야 한다. SDK나 테스트용 헬퍼가 WorldService의 정책이나 DAG Manager의 그래프 권한을 대체할 수 없다.

### 기본 안전 운용 원칙 (Default-Safe)

- 설정이 부족하거나 모호할수록 **compute-only(backtest) 안전 모드**로 강등한다. `execution_domain`이나 `as_of`가 비어 있을 때 live/dryrun으로 승격되어서는 안 된다.
- WorldService는 기본적으로 live를 가리키지 않는다. `allow_live`와 정책 검증(필수 지표·히스테리시스·dataset_fingerprint)이 통과되지 않으면 활성화나 도메인 스위치는 compute-only 상태를 유지해야 한다.
- 운영자가 명시적으로 live를 요청하더라도, 검증·정책 기준을 만족하기 전에는 활성화를 열지 않는다. 최소 설정 테스트나 샌드박스 시나리오에서 실매매가 열리지 않도록 “안전 기본값 → 명시적 승격” 흐름을 강제한다.

## 1. 시스템 구성: 계층 간 상호작용과 처리 흐름

아래 박스는 논리적 소유권 경계다. 배포 시 모두 별도 프로세스여야 한다는 뜻은 아니며,
직접 port 호출과 HTTP/gRPC·event adapter는 같은 애플리케이션 계약의 서로 다른 조립이다.

```mermaid
graph LR
  subgraph Client
    SDK[SDK / Runner]
  end
  subgraph Edge
    GW[Gateway]
  end
  subgraph Core
    WS[WorldService (SSOT Worlds)]
    DM[DAG Manager (SSOT Graph)]
    CB[(ControlBus — internal)]
    GDB[(Graph DB)]
    KQ[(Kafka/Redpanda)]
  end

  SDK -- HTTP submit/queues/worlds --> GW
  GW -- proxy --> WS
  GW -- proxy --> DM
  DM --> GDB
  DM --> KQ
  WS -- publish --> CB
    DM -- publish --> CB
    GW -- subscribe --> CB
    GW -- WS (opaque) --> SDK
```

1. **SDK**는 전략을 DAG로 직렬화하고 Gateway에 제출/질의한다. 실행 중에는 Gateway의 WS로부터 불투명(ControlBus 기반) 이벤트 스트림을 전달받아 활성/큐 변경을 반영한다.
2. **Gateway**는 외부 단일 접점으로서 WorldService/DAG Manager를 프록시하고, 캐시/서킷/관측을 담당한다. 또한 ControlBus를 구독하여 SDK로 이벤트를 재전송한다.
3. **WorldService**는 월드/정책/결정/활성의 SSOT이며, 결정·활성 업데이트를 ControlBus에 발행한다.
4. **DAG Manager**는 그래프/노드/큐의 SSOT이며, Diff와 큐 오케스트레이션을 수행하고 QueueUpdated 이벤트를 ControlBus에 발행한다.
5. **SDK**는 반환된 큐 매핑에 따라 로컬에서 필요한 노드만 실행하며, 활성 게이트(OrderGateNode)로 주문 발동을 제어한다.

이 구조는 DAG의 구성요소 단위 재사용을 통해 시간복잡도와 자원 소비를 최소화하며, DAG 전체가 아닌 부분 연산 재활용을 통해 글로벌 최적화를 달성한다.

### 1.1 노드 계열 개요: 리스크 · 타이밍 · 실행 · 오더 퍼블리싱

아래 다이어그램은 최신 노드군의 역할과 실행 시퀀스를 요약한다. 리스크/타이밍 게이트는 실행 전단에서 신호를 억제하거나 지연하며, 실행/퍼블리싱 단계는 브로커리지 모델·커밋 로그를 통해 주문을 기록·전달한다.

```mermaid
flowchart LR
    subgraph Inputs
        D1[StreamInput/Features]
    end
    subgraph Pre‑Trade Controls
        R[RiskControlNode\n(portfolio/position limits)]
        T[TimingGateNode\n(session/time rules)]
    end
    subgraph Execution Layer
        X[ExecutionNode\n(order type, TIF, slippage/fees)]
        P[OrderPublishNode\n(commit‑log / gateway proxy)]
    end

    D1 --> R --> T --> X --> P
```

참고 문서
- 운영 가이드: [리스크 관리](../operations/risk_management.md), [타이밍 컨트롤](../operations/timing_controls.md)

### 1.2 라벨 노드/노드셋 사용 규칙 (학습·평가 전용)

라벨 노드/노드셋은 **학습·평가 전용**이다. 미래 정보를 포함하는 지연 라벨 스트림은
주문/의사결정 경로에 연결되면 누수로 이어지므로, **실거래 경로에서 분리**해야 한다.

- 라벨 스트림은 오프라인 저장소·학습 파이프라인·평가지표 계산으로만 연결한다.
- 주문 경로(시그널 → 리스크/타이밍 → 실행 → 주문 퍼블리싱)에는 **라벨 노드를 절대 연결하지 않는다**.
- live 실행에서는 `NodeSetOptions.label_order_guard`로 라벨 출력이 주문 경로에 연결될 때
  경고(`warn`) 또는 차단(`block`, 기본값)을 선택할 수 있다.

올바른 배선 예시는 다음과 같다.

```mermaid
flowchart LR
    subgraph Decision/Order Path
        S[Signal Node]
        R[Risk/Timing Gate]
        O[Order Publish]
        S --> R --> O
    end

    subgraph Labeling (offline only)
        P[Price/Input]
        E[Entry Events]
        L[Label NodeSet (delayed labels)]
        P --> L
        E --> L
        L --> T[Label Store / Training]
    end

    L -. 금지: 주문 경로 연결 .-> R
```
- 레퍼런스: [Brokerage API (실행/슬리피지/수수료)](../reference/api/brokerage.md), [Commit‑Log 설계](../reference/commit_log.md), [World/Activation API](../reference/api_world.md), [Order & Fill Event Schemas](../reference/api/order_events.md)

### 1.3 시퀀스: SDK/Runner ↔ Gateway ↔ DAG Manager ↔ WorldService

SDK/Runner가 전략을 제출하고, Gateway가 DAG Manager/WorldService를 중개하며, ControlBus 이벤트를 통해 활성/큐 변경이 실시간 반영되는 전체 플로우를 도식화한다.

```mermaid
sequenceDiagram
    participant SDK as SDK/Runner
    participant GW as Gateway
    participant DM as DAG Manager
    participant WS as WorldService
    participant CB as ControlBus

    SDK->>GW: POST /strategies (DAG submit)
    GW->>DM: Diff + Topic Plan
    DM-->>GW: queue_map + VersionSentinel
    GW-->>SDK: 202 Ack + queue_map
    GW->>WS: Worlds proxy (activation/query)
    WS-->>CB: ActivationUpdated
    DM-->>CB: QueueUpdated
    CB-->>GW: events (activation/queues)
    GW-->>SDK: WS stream relay
    SDK->>SDK: Check decision, activation, risk and timing
    alt Authorized live execution
        SDK-->>GW: OrderPublish (optional)
    else Missing or stale authorization
        SDK->>SDK: Keep order gate closed
    end
```

관련 구현·사양은 아래 문서를 참고한다: [Gateway 사양](gateway.md), [DAG Manager 사양](dag-manager.md), [WorldService](worldservice.md). 운영·사용 관점의 예시는 [operations/](../operations/README.md) 및 [reference/](../reference/README.md) 하위 문서에 정리되어 있다.

### 1.4 Execution Domains & Isolation

- Domains: `backtest | dryrun | live | shadow`. ExecutionDomain은 WorldService가 소유·결정하는 1급 개념이며, 게이팅과 프로모션은 2‑Phase Apply(Freeze/Drain → Switch → Unfreeze)로 백엔드에서 구동한다. SDK/Runner는 도메인을 “선택”하지 않으며, 오직 월드 결정의 결과를 반영한다. 제출 메타의 `execution_domain` 값은 **힌트**일 뿐이며 Gateway가 WS 결정과 일치하도록 정규화·강등한다(특히 `live` 요청은 WS 결정 부재 시 무시되고 compute‑only로 강등됨).
- [DAG Manager의 ComputeKey](dag-manager.md)는 실행과 캐시를 격리한다. 서비스가 월드 결정과 제출 메타데이터로 키를 도출·검증하며 SDK는 키를 주입할 수 없다. 문맥을 넘는 캐시 적중 허용치는 0이다.
- WVG 확장: `WorldNodeRef = (world_id, node_id, execution_domain)`로 도메인별 상태/검증이 분리된다. WVG 스코프의 `EdgeOverride`로 기본 교차‑도메인 경로(예: backtest→live)를 비활성화하고, 프로모션 후 정책으로만 활성화한다. 구현은 [`EdgeOverrideRepository`]({{ code_url('qmtl/services/worldservice/storage/edge_overrides.py#L13') }})와 WorldService [`/worlds/{world_id}/edges/overrides`]({{ code_url('qmtl/services/worldservice/routers/worlds.py#L109') }}) 라우트가 담당한다.
- Envelope 매핑: Gateway/SDK는 `DecisionEnvelope.effective_mode`를 ExecutionDomain으로 “표시만” 하여 ControlBus/WebSocket 사본에 `execution_domain` 필드를 덧붙여 중계한다(WS의 정규 스키마에는 포함되지 않는다). SDK/Runner는 이를 입력으로만 취급하며 도메인을 자의적으로 변경하지 않는다. 매핑은 `validate→backtest(주문 게이트 OFF)`, `compute-only→backtest`, `paper/sim→dryrun`, `live→live`이며, `shadow`는 운영자 전용이다.
- Runner/SDK는 `shadow`를 별도 execution domain으로 유지하되, `shadow`에서 주문 발행 경로는 하드 차단된다. `offline`/`sandbox` 등의 모호 토큰은 backtest로 강등된다.
- Queue 네임스페이스: 프로덕션 배포에서는 `{world_id}.{execution_domain}.<topic>` 프리픽스로 토픽을 분리해야 한다(SHALL). 교차 도메인 구독·발행은 ACL로 금지하며, 운영 환경에서만 예외를 명시적으로 허용한다. 기본 도메인 표기는 운영적 네임스페이스 목적의 “live”를 따른다. 단, 실행 모드 기본값은 WS 결정 부재·만료 시 “compute‑only(backtest, 주문 게이트 OFF)”이다.
- WorldNodeRef 독립성: 서로 다른 `execution_domain` 조합은 상태·큐·검증 결과를 공유할 수 없다(SHALL). 공유가 필요한 경우 Feature Artifact Plane(§1.5)처럼 불변 아티팩트만 사용한다.
- Promotion guard: WVG의 `EdgeOverride`는 기본적으로 backtest→live 경로를 비활성화하며(SHALL), 2‑Phase Apply 완료 후 정책에 따라 명시적으로만 해제한다.

### 1.5 Feature Artifact Plane (Dual-Plane)

- 목표: Feature Plane(불변)과 Strategy/Execution Plane(도메인 스코프)을 분리하여 안전하게 재사용하면서 격리를 유지한다.
- Feature Artifact Key (SHALL): `(factor, interval, params, instrument, t, dataset_fingerprint)`.
- 설계 의도: 아티팩트는 도메인 간 재현 가능한 재사용을 위한 “불변·읽기 전용” 매체이며, 런타임 캐시/상태는 도메인 격리를 전제로 한 일시적 최적화 수단이다(교차 도메인 공유 금지).
- 저장소: 파일 시스템, 객체 스토리지, RocksDB 등 불변 백엔드 중 하나를 사용하고, 라이브에서는 읽기 전용으로 마운트한다(SHOULD).
- 공유 원칙: 도메인 간 공유는 Feature Artifact 파일만 읽기 전용으로 허용한다(SHALL). 런타임 캐시(ComputeKey 기반)나 상태는 도메인 간 공유가 금지된다.
- Retention/Backfill: 아티팩트는 버전 관리되며, 백테스트/리플레이 요구에 맞춰 보존 정책과 백필 경로를 문서화한다(SHOULD). 삭제 전에는 소비자 영향도를 평가한다.
- ComputeKey 연계: 런타임에서 캐시 히트가 발생하면 `ComputeKey`는 현 도메인의 값만 참조해야 하며, Feature Artifact는 입력 창구로만 사용한다.
- 구현 메모: 현재 저장소/어댑터 범위는 [QMTL 구현 추적성](implementation_traceability.md)에서 관리한다. 이 문서의 규범은 “백테스트/드라이런은 기록 가능, 라이브/섀도우는 읽기 전용 소비”라는 계약 자체이다.
- Dataset Fingerprint: 모든 아티팩트·스냅샷은 `dataset_fingerprint`에 고정된다. Fingerprint가 일치하지 않으면 하이드레이션/조회가 차단되어 프로모션 경로에서 데이터 혼합을 방지한다.
- CLI/Backfill 워크플로: 로컬 백필 시 `cache.feature_artifact_dir: /mnt/artifacts`처럼 경로를 고정하고, 필요 시 `cache.feature_artifact_write_domains`로 쓰기 허용 도메인을 제한하여 리플레이와 검증 파이프라인을 분리한다.

### 1.6 Clock & Input Guards

- 백테스트/드라이런은 VirtualClock을 사용하고(as_of 필수) 라이브는 WallClock을 사용한다(SHALL). 혼용 호출은 빌드/정적 검증 단계에서 실패해야 한다.
- 모든 백테스트 입력 노드는 `as_of`(dataset commit)를 명시해야 하며(SHALL), Gateway는 누락 시 거부하거나 안전 모드로 강등한다.
- SDK는 노드/런너 레벨에서 클록 타입을 “주석 수준으로 선언”할 수 있으나, 최종 권한은 백엔드(WS/GW)에 있다. 정책과 결정과 상충할 경우 WS/GW는 요청을 거부하거나 안전 모드(backtest, 주문 게이트 OFF)로 강등한다.

### 1.7 전역 그래프와 월드별 그래프

- DAG Manager가 소유한 전역 전략 그래프(GSG)는 내용을 기준으로 노드를 식별하며 변경은 추가로만 기록한다. 동일 내용에는 하나의 NodeID만 허용한다.
- WorldService가 소유한 월드별 그래프(WVG)는 GSG를 참조하며 검증 결과, 활성 상태, 정책과 `EdgeOverride`를 월드별로 관리한다. Gateway는 이 상태를 중계하고 캐시한다.
- 검증과 중단 결정은 월드별로 격리한다. 전파 범위, 규칙과 TTL이 명시된 경우에만 다른 월드에 전파할 수 있다.

## 2. 전략 상태 전이 시나리오와 원인-결과 연쇄

| 시나리오 유형 | 1차 원인                | 2차 시스템 반응                | 3차 결과 및 해석                                    |
| ------- | -------------------- | ------------------------ | --------------------------------------------- |
| **낙관적** | 동일 연산 해시 재사용 가능      | DAG Diff 결과 일부 노드 실행 불필요 | 리소스 최적화, 전략 처리 시간 단축                          |
| **중립적** | 동시 큐 생성 요청           | Kafka의 Idempotent API 동작 | 중복 큐 생성 회피, 트랜잭션 정합성 유지                       |
| **비관적** | Gateway의 Redis 상태 유실 | 복구 불가능한 상태 손실 위험         | AOF 및 PostgreSQL Write-Ahead Logging 활용 복구 수행 |

---

## 3. 그래프 식별과 입력 처리

SDK와 Gateway는 `CanonicalNodeSpec`으로 노드 사양을 정규화한다. Gateway는 제출된 NodeID와 재계산한 값이 다르면 거부한다.
해시 입력, 스키마 호환성, TagQuery 정규화와 실행 키 산식은 [DAG Manager §1.3–1.4](dag-manager.md)에서 정의한다.
[TagQuery](../reference/tagquery.md)로 새 큐를 발견해도 노드의 정체성은 유지한다.

Version Sentinel은 전략 코드와 독립적으로 배포 버전을 구분한다. 운영자는 [카나리아 배포](../operations/canary_rollout.md)에 따라 트래픽을 조정하며 변경은 [ControlBus](controlbus.md)로 전달한다.

### 3.1 Python SDK의 다중 입력 윈도우

- SDK는 업스트림과 `interval`별로 최근 `period`개 값을 관리한다. 논리적으로 각 값은 업스트림, 간격, 윈도우 위치와 필드로 식별한다. 시간 버킷은 `timestamp - (timestamp % interval)`로 맞춘다.
- 정기 입력의 간격이 어긋나면 누락을 표시하고 해당 입력의 재동기화 또는 결측 처리 정책을 적용한다. 각 필수 윈도우가 채워져야 계산을 시작할 수 있다.
- `Node.feed`는 캐시와 준비 상태를 갱신하고 Runner가 계산을 호출한다. 순수한 `compute_fn`은 읽기 전용 [CacheView](../guides/cacheview_helpers.md)를 받아 결과를 반환한다. 큐 발행과 저장은 계산 밖에서 수행한다.

윈도우 길이는 해당 시점에 관측할 수 있었던 정보를 보장하지 않는다. 데이터셋의 `as_of`와 개별 이벤트 수신 시각을 구별한다. 여러 언어에서 같은 준비 상태를 판정하는 방법은 [시간 정렬 검증 제안](../design/README.md)에서 다룬다.

### 3.2 운영 신뢰성과 결정성

운영 신뢰성 제안, determinism 체크리스트, 관측·런북 연결은 [아키텍처 런타임 신뢰성](../reference/architecture_runtime_reliability.md)으로 분리한다. 본 문서는 런타임 튜닝 항목보다 서비스 경계와 불변식에 집중한다.

---

## 4. 평가 키와 월드 바인딩

### 4.1 평가 문맥

[WorldService의 EvalKey](worldservice.md)는 검증 결과를 재사용할 수 있는 범위를 정한다. 동일한 NodeID라도 월드, 도메인, 계약, 데이터, 코드 또는 자원 정책이 달라지면 재평가한다.

### 4.2 World ID 전달 흐름

`world_id`는 전략 실행 시 `Runner`로부터 `TagQueryManager`와 `ActivationManager`로 전달되어 큐 조회와 활성 이벤트 구독에 사용됩니다. 이 값은 다시 각 노드의 `world_id` 속성과 메트릭 레이블에 주입되어 월드별 데이터가 명확히 구분됩니다.

```mermaid
sequenceDiagram
    participant R as Runner
    participant T as TagQueryManager
    participant A as ActivationManager
    participant N as Nodes / Metrics
    R->>T: world_id
    R->>A: world_id
    T->>N: queue lookup with world_id
    A->>N: activation(world_id)
```

```python
from qmtl.runtime.sdk import Strategy, StreamInput, Runner

class FlowExample(Strategy):
    def setup(self):
        price = StreamInput(tags=["BTC", "price"], interval="1m", period=30)
        self.add_nodes([price])

Runner.submit(FlowExample, world="arch_world")
```

위 호출에서 `TagQueryManager`는 `GET /queues/by_tag` 요청에 `world_id`를 포함하고, `ActivationManager`는 `/worlds/{world_id}/activation`을 주기적으로 조회하여 주문 게이트와 메트릭에 반영합니다.

### 4.3 WorldStrategyBinding (WSB)

- **정의:** `WSB = (world_id, strategy_id)` 바인딩 레코드. 제출 시 각 월드에 대해 멱등적으로 생성된다.
- **제출 방식:** Gateway의 `/strategies`는 이제 `world_ids[]`(복수) **또는** `world_id`(단수, 하위호환)를 받는다. SDK는 여전히 단일 `world_id` 실행을 권장하며, 다중 월드 운용 시에는 월드마다 프로세스를 분리한다.
- **동작:** Gateway는 DAG Diff 이후 WorldService에 **WSB upsert**를 호출하여 해당 월드의 WVG에 `WorldNodeRef(root)`를 생성/갱신한다. Activation 및 Decision은 **항상 WVG(월드-로컬)** 에 기록된다.


Runner는 WorldService가 발급한 `DecisionEnvelope`와 `ActivationEnvelope`를 따르며, 유효한 결정과 활성이 모두 확인될 때까지 주문을 차단한다. 승격 조건과 2단계 적용 절차는 [Core Loop 자동화](core_loop_world_automation.md)에서 관리한다.

### 4.4 구현 예시와 데이터 on-ramp

전략 예시, Seamless on-ramp, TagQuery 예시, 교차 시장 예시는 [QMTL 아키텍처 예시](architecture_examples.md)로 분리한다. 월드 기반 데이터 wiring 계약은 [월드 데이터 preset 계약](../world/world_data_preset.md)에서 관리한다.

## 5. 구성요소 역할 및 기술 스택

| 컴포넌트 | 1차 책임 | 대표 adapter/기술 |
| --- | --- | --- |
| SDK / Runner | 사용자 facade, DAG 직렬화, 로컬 노드 실행; 정책·전역 SSOT는 소유하지 않음 | Python 3.11, Ray, Pydantic |
| Gateway | 외부 제출 경계, 제출 workflow/FSM, 서비스 호출 조정, 이벤트 중계 | FastAPI, Redis, PostgreSQL, xstate-py |
| DAG Manager | GSG·Queue metadata 권위, DAG diff, 큐 lifecycle 조정 | Neo4j 5.x, APOC, Kafka Admin Client |
| WorldService | WVG, 월드 정책·결정·활성, 승격 lifecycle 권위 | FastAPI, Redis, PostgreSQL |
| Infra / Adapters | 소유 모듈의 port를 구현하는 메시지·저장·실행·관측 메커니즘 | Redpanda, Prometheus, Grafana, MinIO |

---

### 5.1 상태 소유권과 복구

Durability는 stack 전체의 단일 등급이 아니다. 각 상태 소유 모듈은 권위 저장소,
승인 전에 durable해야 하는 전이·산출물, 멱등성 키, projection/cache 재구축,
재시작·reconciliation 후 보존할 결과를 자신의 계약으로 정의해야 한다. 저장 매체,
WAL/AOF, 복제, broker 사용 여부는 adapter와 운영 조립이 선택한다. Adapter가 더 약한
보장만 제공한다면 이를 명시하고, 필수 보장을 요구하는 유스케이스를 차단해야 한다.

[런타임 조립과 워크플로 보장](runtime_composition.md)은 상태 소유자가 완료 단계별로 제시해야 하는 근거를 정의한다. 예를 들어 WorldService의 apply 완료만으로 실행 게이트 수렴을 판단할 수 없다. 미결정 사항은 [ACK와 순서 공백 복구 RFC](../design/ack_resync_rfc.md)에서 다룬다.

## 6. Commit-Log 경계

QMTL은 서비스 경계를 넘는 중요 상태 전이를 **append-only commit log**에 남긴다.
이 로그가 모든 모듈 상태의 SSOT라는 뜻은 아니다. 각 상태 소유자는 권위 저장소와
log/projection의 관계, replay 또는 reconciliation 복구 절차를 자신의 계약으로 정의한다.

1. 각 ComputeNode의 출력은 고유 Kafka 토픽(큐)에 append되어, 과거 데이터를 필요 시 재생(replay)할 수 있다.
2. DAG Manager는 큐 생성/갱신과 `QueueUpdated`, `sentinel_weight`와 같은 컨트롤 이벤트를 ControlBus 토픽에 발행한다.
3. Gateway는 전략 제출 이벤트를 `gateway.commitlog_topic`(기본값: `gateway.ingest`)에 기록한 뒤 Diff 결과를 처리하며, 처리 성공 후 Kafka consumer group 오프셋을 커밋해 최소 한 번(at-least-once) 처리 보장을 제공한다.
4. WorldService의 활성/결정 이벤트는 ControlBus를 통해 발행되며, Gateway는 이를 구독해 SDK/클라이언트로 중계한다.

이와 같은 로그 기반 설계는 서비스별 **소유권 경계**를 명확히 하며, 모듈이 선언한
복구 의미를 구현하는 토대를 제공한다. 특정 broker나 저장소를 선택하는 것만으로
복구·가용성 보장이 성립하지는 않는다.

---

## 7. 보조 참고 문서

- [아키텍처 런타임 신뢰성](../reference/architecture_runtime_reliability.md): determinism 체크리스트, 운영 신뢰성 제안, 관측 연결
- [QMTL 아키텍처 예시](architecture_examples.md): 전략 예시와 data on-ramp 예시
- [월드 이벤트 스트림 런타임](world_eventstream_runtime.md): activation/queue/policy fan-out 경계
- [ACK/Gap Resync RFC (초안)](../design/ack_resync_rfc.md): ACK/gap resync 설계 논점


{{ nav_links() }}
