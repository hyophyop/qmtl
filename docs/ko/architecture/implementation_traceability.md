---
spec_version: v2.0
---

# 설계와 구현 근거

[승인한 설계 판본 `v2.0`](../design/README.md)의 첫 검증을 위한 **독립 기대값**이다. D1은 `CONTRACT-FIRST-RUN`·`CAP-RUNTIME-MODES`, D2는 `SDK-STRATEGY-IR`, D3는 `TIME-OBSERVATION`, D4는 `CTRL-LIVE-PROMOTION-GOVERNANCE`, D5는 `EXEC-RESERVATION`에서 추적한다. 해당 규칙에 코드·검증 사례·빌드·실행 기록을 연결한다. [구현과 검증 기록](../verification/progress.md)에서 단계별 결과와 미검증 범위를 확인한다.

## 먼저 확인할 사례

| 규칙의 출처 | 첫 검증과 반례 |
| --- | --- |
| [첫 두 DAG](../contracts/first_run.md) · [두 모드](architecture.md) | `CONTRACT-FIRST-RUN` · `CAP-RUNTIME-MODES` — 양 SDK·두 모드에서 [세션 격리와 복구](../verification/replay.md), 중복 제출·철회 후 조회와 외부 자원 보존을 대조한다. 로컬 통과와 원격 인계 결과를 구분한다. [서비스 시험](../verification/services.md)은 네 조합과 Linux 게스트에서 실제 제출·복구와 연구용 승격 차단을 확인했다. |
| [입력 발견](computation.md) · [이력 연결](time.md) | `GRAPH-TAGQUERY` · `TIME-HISTORY-HANDOFF` — 매칭 방식의 혼입, 입력 교체, 12번 공백과 이력 중복을 [독립 사례](../verification/replay.md)로 대조한다. |
| [언어 선택](design_principles.md) | `PRIN-LANGUAGE-GUARANTEES` — [네 언어의 독립 예제](../verification/assurance.md#haskell-rust-elixir-roc)에서 외부 읽기·철회 누락·권한 중복·시점 혼합을 비교하고 LiquidHaskell로 잔량 반례를 검출했다. 실제 코어에서는 정상 전이와 오류 변형을 다시 빌드하고 D3 완료 봉 선택부터 검증한다. |
| [원칙](design_principles.md) · [기능과 소유자](architecture.md) | 계산을 합쳐도 예약과 전송 주체가 바뀌지 않는다. |
| [의미 타입](semantic_types.md) · [시간](time.md) | `SEM-CAUSAL-STREAM` · `TIME-OBSERVATION` — Q41 고정 뒤 완성한 스프레드와 독립 외부 피처를 구분한다. 기한 경계·초과, Q42 혼입, 철회 사례를 대조한다. |
| [SDK](sdk.md) · [판단](decision_algebra.md) | `SDK-STRATEGY-IR` · `DEC-QUOTE-INTENT` — A·B·B1·M의 입력 연결, 체결 트리거, 동시각 타이머와 복구 후 상태를 양 SDK에서 확인한다. 체결이 절반만 반영된 판단과 대응 주문이 없는 변경 전략에 원래 체결을 주입한 모의 실행은 실패다. |
| [재사용](computation.md) · [배치](placement.md) | `GRAPH-REUSE` · `PLAN-COMPUTE-PLACEMENT` — 전수 탐색 대비 적격 후보 누락과 선택 손실을 확인하고 비용 급등·생산자 교체 시 지연과 실제 순절감을 대조한다. |
| [제품](../contracts/core_loop.md) · [실행](execution.md) | `EXEC-RESERVATION` · `CTRL-LIVE-PROMOTION-GOVERNANCE` — B 철회 뒤 분리·감축·전체 취소의 미확정 의무를 대조한다. 두 월드의 [복구 시험](../verification/replay.md)에서는 잔량 취소 확정 전후의 가용량과 현재 권한을 확인한다. |
| [성과](portfolio.md) | `CTRL-REBALANCING-SCHEMA-HANDSHAKE` · `PORTFOLIO-CONTRIBUTION` — (2, 1, 2) 반례와 고정 순서의 수량 보존을 검산했다. 실원장 귀속과 제외 재생은 미검증이다. |
| [실행 시험](../verification/replay.md) | `CAP-EXECUTION-ADAPTERS` · `CONTRACT-CORE-LOOP-GOLDEN-PATH` — B1의 전체·증분 실행, GC와 전송 경계별 비용을 잰다. 전체 p99가 가린 500건과 미발행 변형을 검출한다. |
| [저지연 검산](../verification/replay.md) | `TIME-OBSERVATION` · `PLAN-COMPUTE-PLACEMENT` · `EXEC-RESERVATION` — `latency_path.json`으로 동시각 입력, 행동 예산, 전송 중단과 정정 중 체결을 대조한다. [송신 중단과 게스트 유실](../verification/progress.md)은 별도 복구 시험으로 확인했다. 기한 충족 여부는 부하별로 판정한다. |

[명세 검증](../verification/assurance.md)은 함수와 전제에 대한 근거를, [실행 시험](../verification/replay.md)은 특정 계획과 부하의 근거를 제공한다. [결정 기록](../design/README.md)에는 검증하지 않은 범위도 남긴다.

## 규칙별 상태

`normative-only`는 설계 검토 원칙, `planned`는 구현 예정, `partial`은 일부 코드가 연결된 상태, `implemented`는 구현과 시험이 연결된 상태다. 상태는 계약의 승인 여부와 독립적이다. 자동 검사는 식별자, 출처, 상태와 경로의 일치만 확인한다.

<details markdown="1">
<summary>규칙 ID와 정본 파일 목록 펼치기</summary>

```yaml
traceability:
  - {concept_id: CONTRACT-FIRST-RUN, source_doc: first_run.md, status: partial, code: [python/qmtl_runtime/runs.py, python/qmtl_runtime/events.py, python/qmtl/session.py, rust/qmtl-sdk/src/session.rs], tests: [tests/runtime/test_services.py, contracts/fixtures/first_run.json, scripts/sdk_conformance.py, scripts/lifetime_checks.py, scripts/mode_checks.py]}
  - {concept_id: CAP-RUNTIME-MODES, source_doc: architecture.md, status: partial, code: [python/qmtl_runtime/deployment.py, python/qmtl_runtime/gateway.py, core/Qmtl/Plan.hs, python/qmtl_runtime/owner.py, python/qmtl_runtime/layout.py, python/qmtl_runtime/snapshots.py, python/qmtl_runtime/tls.py, app/PolicyWire.hs, python/qmtl_runtime/world.py], tests: [tests/runtime/test_services.py, contracts/fixtures/data_dag.json, tests/runtime/test_receipts.py, scripts/lifetime_checks.py, scripts/sdk_conformance.py, scripts/guest_trial.py, scripts/mode_checks.py, tests/runtime/test_snapshots.py, tests/runtime/test_policy.py, scripts/policy_cases.py]}
  - {concept_id: GRAPH-TAGQUERY, source_doc: computation.md, status: partial, code: [core/Qmtl/Discovery.hs, python/qmtl_runtime/runs.py, core/Qmtl/Production.hs, core/Qmtl/Subscription.hs, app/SubscriptionWire.hs, python/qmtl_runtime/subscriptions.py], tests: [test/Plan.hs, contracts/fixtures/tag_query.json, contracts/fixtures/subscription.json, tests/runtime/test_subscriptions.py]}
  - {concept_id: TIME-HISTORY-HANDOFF, source_doc: time.md, status: partial, code: [core/Qmtl/Stream.hs, python/qmtl_runtime/events.py, core/Qmtl/Publication.hs, python/qmtl_runtime/publication.py, python/qmtl_runtime/evidence.py], tests: [test/Time.hs, contracts/fixtures/first_run.json, scripts/sdk_conformance.py, contracts/fixtures/storage_handoff.json, tests/runtime/test_handoff.py, scripts/mode_checks.py]}
  - {concept_id: PRIN-LANGUAGE-GUARANTEES, source_doc: design_principles.md, status: partial, code: [core/Qmtl/Observation.hs, core/Qmtl/Bar/Eligibility.hs], tests: [scripts/check_language.sh, test/compile]}
  - {concept_id: CAP-OBSERVATION, source_doc: architecture.md, status: partial, code: [python/qmtl_runtime/evidence.py, python/qmtl_runtime/events.py], tests: [tests/runtime/test_handoff.py, scripts/mode_checks.py]}
  - {concept_id: CAP-FEATURE-EXTRACTION, source_doc: architecture.md, status: partial, code: [core/Qmtl/Strategy/Input.hs, core/Qmtl/Strategy/State.hs], tests: [tests/runtime/test_strategy.py]}
  - {concept_id: CAP-LABELING, source_doc: architecture.md, status: planned}
  - {concept_id: CAP-INFERENCE, source_doc: architecture.md, status: planned}
  - {concept_id: CAP-DECISION, source_doc: architecture.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: CAP-EXECUTION-PLANNING, source_doc: architecture.md, status: partial, code: [core/Qmtl/Execution/Planner.hs, core/Qmtl/Strategy/Replay.hs], tests: [tests/runtime/test_decisions.py, test/Execution.hs]}
  - {concept_id: CAP-EXECUTION-STATE, source_doc: architecture.md, status: partial, code: [core/Qmtl/Execution/Account.hs, core/Qmtl/Execution/Authority.hs, core/Qmtl/Execution/Dispatch.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/dispatch_recovery.json, test/Execution.hs, tests/runtime/test_dispatch.py, scripts/dispatch_trial.py, scripts/host_loss.py]}
  - {concept_id: CAP-EXECUTION-ADAPTERS, source_doc: architecture.md, status: partial, code: [core/Qmtl/Execution/Venue.hs, app/DispatchWire.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/latency_path.json, test/Execution.hs, tests/runtime/test_dispatch.py]}
  - {concept_id: CAP-RISK-POLICY, source_doc: architecture.md, status: partial, code: [core/Qmtl/Portfolio/Policy.hs, core/Qmtl/Portfolio/Limit.hs, app/RebalanceWire.hs], tests: [tests/runtime/test_rebalancing.py, contracts/fixtures/rebalancing.json]}
  - {concept_id: GRAPH-REUSE, source_doc: computation.md, status: partial, code: [core/Qmtl/Plan.hs, app/Protocol.hs, core/Qmtl/Placement/Identity.hs, core/Qmtl/Placement/Buffer.hs, core/Qmtl/Placement/Choice.hs, core/Qmtl/Placement/Pair.hs, core/Qmtl/Strategy/Features.hs, core/Qmtl/Production.hs, core/Qmtl/Subscription.hs, app/SubscriptionWire.hs, python/qmtl_runtime/subscriptions.py], tests: [test/Plan.hs, tests/runtime/test_services.py, test/Placement.hs, tests/runtime/test_placement.py, scripts/placement_trial.py, contracts/fixtures/placement.json, contracts/fixtures/subscription.json, tests/runtime/test_subscriptions.py]}
  - {concept_id: DEC-SCORE, source_doc: decision_algebra.md, status: planned}
  - {concept_id: DEC-DIRECTION, source_doc: decision_algebra.md, status: planned}
  - {concept_id: DEC-POSITION-TARGET, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: DEC-ORDER-INTENT, source_doc: decision_algebra.md, status: planned}
  - {concept_id: DEC-QUOTE-INTENT, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: PLAN-POSITION-PLANNER, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Execution/Planner.hs, core/Qmtl/Strategy/Replay.hs], tests: [tests/runtime/test_decisions.py, test/Execution.hs]}
  - {concept_id: PLAN-QUOTE-PLANNER, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Execution/Planner.hs, core/Qmtl/Strategy/Replay.hs], tests: [tests/runtime/test_decisions.py, test/Execution.hs]}
  - {concept_id: PRIN-CAPABILITY-FIRST, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-COMPOSITION-OVER-EXCEPTIONS, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-SEMANTIC-CONSTRAINTS, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-CORE-NEUTRALITY, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-EXPLICIT-BOUNDARIES, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-EXTENSION-ADDS-CONTRACTS, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-PROFILES-ARE-EXAMPLES, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-RESPONSIBILITY-BEFORE-COMPOSITION, source_doc: design_principles.md, status: normative-only}
  - {concept_id: EXEC-RESERVATION, source_doc: execution.md, status: partial, code: [core/Qmtl/Execution/Account.hs, core/Qmtl/Execution/Authority.hs, core/Qmtl/Execution/Dispatch.hs, python/qmtl_runtime/dispatch.py, core/Qmtl/Execution/Joint.hs, core/Qmtl/Portfolio/Quantity.hs, core/Qmtl/Portfolio/Allocation.hs, core/Qmtl/Portfolio/Budget.hs], tests: [contracts/fixtures/dispatch_recovery.json, test/Execution.hs, tests/runtime/test_dispatch.py, scripts/dispatch_trial.py, scripts/host_loss.py, test/Joint.hs, test/Allocation.hs, contracts/fixtures/joint_order.json, scripts/action_cases.py, scripts/action_trial.py, scripts/action_report.py, tests/runtime/test_account_actions.py, contracts/fixtures/account_actions.json, test/Budget.hs, contracts/fixtures/delegation.json, scripts/budget_trial.py, app/Probe/Budget.hs, app/Probe/BudgetOwner.hs, tests/runtime/test_delegation.py]}
  - {concept_id: PLAN-COMPUTE-PLACEMENT, source_doc: placement.md, status: partial, code: [core/Qmtl/Placement/Identity.hs, core/Qmtl/Placement/Buffer.hs, core/Qmtl/Placement/Choice.hs, core/Qmtl/Placement/Pair.hs, core/Qmtl/Strategy/Features.hs, app/Probe.hs, app/Probe/Channel.hs, app/Probe/Execution.hs, core/Qmtl/Placement/Feature.hs], tests: [test/Placement.hs, tests/runtime/test_placement.py, scripts/placement_trial.py, contracts/fixtures/placement.json, scripts/latency_run.py, scripts/latency_report.py, tests/runtime/test_latency.py, tests/runtime/test_latency_accounting.py, contracts/fixtures/strategy_load.json, tests/runtime/test_latency_archive.py, scripts/action_cases.py, scripts/action_trial.py, scripts/action_report.py, tests/runtime/test_account_actions.py, contracts/fixtures/account_actions.json]}
  - {concept_id: CTRL-WORLD-ALLOCATION-TWO-STEP, source_doc: portfolio.md, status: partial, code: [core/Qmtl/Portfolio/Comparison.hs, app/BookWire.hs, core/Qmtl/Portfolio/Policy.hs, core/Qmtl/Portfolio/Limit.hs, app/RebalanceWire.hs], tests: [tests/runtime/test_contribution.py, contracts/fixtures/contribution.json, tests/runtime/test_rebalancing.py, contracts/fixtures/rebalancing.json]}
  - {concept_id: CTRL-REBALANCING-SCHEMA-HANDSHAKE, source_doc: portfolio.md, status: partial, code: [core/Qmtl/Execution/Joint.hs, core/Qmtl/Portfolio/Quantity.hs, core/Qmtl/Portfolio/Allocation.hs, core/Qmtl/Portfolio/Budget.hs, core/Qmtl/Portfolio/Book.hs, core/Qmtl/Portfolio/Positions.hs, app/BookWire.hs, core/Qmtl/Portfolio/Policy.hs, core/Qmtl/Portfolio/Limit.hs, app/RebalanceWire.hs], tests: [test/Joint.hs, test/Allocation.hs, contracts/fixtures/joint_order.json, test/Budget.hs, contracts/fixtures/delegation.json, tests/runtime/test_world_book.py, contracts/fixtures/world_book.json, tests/runtime/test_rebalancing.py, contracts/fixtures/rebalancing.json]}
  - {concept_id: PORTFOLIO-CONTRIBUTION, source_doc: portfolio.md, status: partial, code: [core/Qmtl/Execution/Joint.hs, core/Qmtl/Portfolio/Quantity.hs, core/Qmtl/Portfolio/Allocation.hs, core/Qmtl/Portfolio/Budget.hs, core/Qmtl/Portfolio/Book.hs, core/Qmtl/Portfolio/Positions.hs, app/BookWire.hs, core/Qmtl/Portfolio/Comparison.hs], tests: [test/Joint.hs, test/Allocation.hs, contracts/fixtures/joint_order.json, test/Budget.hs, contracts/fixtures/delegation.json, tests/runtime/test_world_book.py, contracts/fixtures/world_book.json, tests/runtime/test_contribution.py, contracts/fixtures/contribution.json]}
  - {concept_id: SDK-STRATEGY-IR, source_doc: sdk.md, status: partial, code: [app/Protocol.hs, core/Qmtl/Plan.hs, python/qmtl/graph.py, rust/qmtl-sdk/src/graph.rs, app/StrategyWire.hs, python/qmtl/strategy.py, rust/qmtl-sdk/src/strategy.rs], tests: [contracts/fixtures/data_dag.json, tests/runtime/test_services.py, scripts/sdk_conformance.py, contracts/fixtures/strategy.json, scripts/paper_checks.py, tests/runtime/test_strategy.py]}
  - {concept_id: SEM-CAUSAL-STREAM, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Observation.hs, core/Qmtl/Stream.hs], tests: [test/Time.hs, test/compile/haskell/CoreMixed.hs, test/compile/haskell/CoreCoerce.hs]}
  - {concept_id: SEM-DELAYED-STREAM, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Strategy/Input.hs, core/Qmtl/Strategy/State.hs], tests: [tests/runtime/test_strategy.py]}
  - {concept_id: SEM-IMMUTABLE-ARTIFACT, source_doc: semantic_types.md, status: planned}
  - {concept_id: SEM-MUTABLE-EXECUTION-STATE, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Execution/Account.hs, core/Qmtl/Execution/Authority.hs, core/Qmtl/Execution/Dispatch.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/dispatch_recovery.json, test/Execution.hs, tests/runtime/test_dispatch.py, scripts/dispatch_trial.py, scripts/host_loss.py]}
  - {concept_id: SEM-DECISION-VALUE, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: SEM-COMMAND-VALUE, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Execution/Venue.hs, app/DispatchWire.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/latency_path.json, test/Execution.hs, tests/runtime/test_dispatch.py]}
  - {concept_id: TIME-OBSERVATION, source_doc: time.md, status: partial, code: [core/Qmtl/Bar.hs, core/Qmtl/Bar/Eligibility.hs, core/Qmtl/Observation.hs, rust/observations/source.rs, rust/observations/windows.rs, app/Probe.hs, app/Probe/Channel.hs, app/Probe/Execution.hs, core/Qmtl/Placement/Feature.hs, app/PolicyWire.hs, python/qmtl_runtime/world.py], tests: [test/Time.hs, scripts/check_d3.py, scripts/replay_history.py, contracts/fixtures/bar_selection.json, contracts/fixtures/d3_boundaries.json, contracts/fixtures/frozen_quote.json, tests/test_contract_fixtures.py, scripts/market_observations.py, tests/runtime/test_market_channels.py, contracts/fixtures/market_channels.json, scripts/latency_run.py, scripts/latency_report.py, tests/runtime/test_latency.py, tests/runtime/test_latency_accounting.py, contracts/fixtures/strategy_load.json, tests/runtime/test_policy.py, scripts/policy_cases.py]}
  - {concept_id: CONTRACT-CORE-LOOP-GOLDEN-PATH, source_doc: core_loop.md, status: partial, code: [python/qmtl_runtime/gateway.py, python/qmtl_runtime/world.py, python/qmtl_runtime/recording.py, python/qmtl_runtime/paper.py, python/qmtl_runtime/activation.py], tests: [tests/runtime/test_services.py, contracts/fixtures/recording_service.json, tests/runtime/test_paper.py, scripts/paper_checks.py]}
  - {concept_id: CONTRACT-WORLD-LIFECYCLE, source_doc: core_loop.md, status: partial, code: [python/qmtl_runtime/recording.py, python/qmtl_runtime/paper.py, python/qmtl_runtime/activation.py], tests: [contracts/fixtures/recording_service.json, tests/runtime/test_paper.py, scripts/paper_checks.py]}
  - {concept_id: CTRL-CAMPAIGN-TICK, source_doc: core_loop.md, status: planned}
  - {concept_id: CTRL-LIVE-PROMOTION-GOVERNANCE, source_doc: core_loop.md, status: partial, code: [core/Qmtl/Control/Review.hs, core/Qmtl/Execution/Authority.hs, app/PolicyWire.hs, python/qmtl_runtime/world.py], tests: [tests/runtime/test_policy.py, scripts/policy_cases.py]}
```

</details>
