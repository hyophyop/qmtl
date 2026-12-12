---
title: "아키텍처"
tags:
  - architecture
  - overview
author: "QMTL 팀"
last_modified: 2026-12-13
---

{{ nav_links() }}

# 아키텍처

## 무엇을 확인하려는가

| 질문 | 기준 문서 |
| --- | --- |
| 사용자가 전략을 제출하고 결과를 받는 방법은? | [Core Loop 계약](../contracts/core_loop.md) · [월드 라이프사이클](../contracts/world_lifecycle.md) |
| 어느 서비스가 상태를 소유하고 실행을 허용하는가? | [규범 아키텍처](architecture.md) · [용어집](glossary.md) |
| 구현과 테스트 근거는 어디에 있는가? | [Concept ID별 구현 추적성](implementation_traceability.md) |
| 다음 설계에서 무엇을 검증할 것인가? | [언어 중립 프레임워크와 시장별 실행기 제안](../design/README.md) |
| 배포와 장애 대응은 어떻게 하는가? | [운영 문서](../operations/README.md) · [백엔드 빠른 시작](../operations/backend_quickstart.md#fast-start-validate-and-launch) |
| 어느 문서를 수정해야 하는가? | [문서 관리 기준](documentation_system.md) |

## 설계 판단과 조립

[설계 원칙](design_principles.md)을 적용할 때는 [기능 지도](capability_map.md)에서 필요한 기능을 찾고, [의미 타입](semantic_types.md)으로 허용되는 입력을 확인한다. [Decision Algebra](decision_algebra.md)는 판단 결과가 언제 주문 의도나 실행 명령으로 바뀌는지 설명한다.

[런타임 조립과 워크플로 보장](runtime_composition.md)은 계획된 번들과 완료·복구 조건을 다룬다. 실제 지원 범위는 구현 추적표에서 확인한다. 구체적인 전략과 데이터 연결은 [아키텍처 예시](architecture_examples.md)에 있다.

## 구성 요소별 계약

### Control plane
- [Core Loop 자동화](core_loop_world_automation.md) — 캠페인과 승격 거버넌스.
- [Gateway](gateway.md): 외부 단일 진입점, 프록시/캐시/스트림 중계.
- [DAG Manager](dag-manager.md): 그래프/노드/큐 SSOT, Diff 및 큐 오케스트레이션.
- [WorldService](worldservice.md): 월드 정책, 결정, 활성화, WVG SSOT.
- [월드 할당 및 리밸런싱 계약](rebalancing_contract.md): 할당/리밸런싱 제어면의 별도 규범 계약.
- [ControlBus](controlbus.md): 내부 제어 이벤트 패브릭(Activation/Queue/Policy).
- [월드 이벤트 스트림 런타임](world_eventstream_runtime.md): Gateway 경유 activation/queue/policy fan-out 경계.

### Data plane
- [심리스 데이터 프로바이더 v2](seamless_data_provider_v2.md): 데이터 정합성·백필·SLA·관측.
- [CCXT × Seamless 통합](ccxt-seamless-integrated.md): CCXT 기반 히스토리/라이브를 Seamless로 제공.

### Execution & brokerage
- [거래소 노드 세트](exchange_node_sets.md): 실행 레이어 구성(블랙박스 노드 세트).
- [실행 레이어 노드](execution_nodes.md): 프리트레이드/사이징/실행/체결/리스크/타이밍 노드.
- [실행 상태 머신과 TIF 정책](execution_state.md): 주문 상태 전이 및 TIF 의미론.
- [Lean Brokerage Model](lean_brokerage_model.md): 브로커리지 통합 세부 사항.

### Risk
- [Risk Signal Hub](risk_signal_hub.md): 포트폴리오/리스크 스냅샷 SSOT.

## 참고 자료

### Engineering notes
- [SDK 레이어 가이드](../maintenance/engineering/sdk_layers.md): SDK 의존성 계층화 가이드.
- [심리스 데이터 프로바이더 모듈화 노트](../maintenance/engineering/seamless_data_provider_modularity.md): SDP 리팩터링/모듈 경계 노트.
- [RPC 어댑터 Command/Facade 설계안](../maintenance/engineering/rpc_adapters.md): RPC 어댑터 복잡도 저감 패턴.

### Reference appendices
- [아키텍처 런타임 신뢰성](../reference/architecture_runtime_reliability.md): determinism 체크리스트와 운영 신뢰성 보조 문서.

{{ nav_links() }}
