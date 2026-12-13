# QMTL 변경 기록

## 구현 기준선 · 2026-12-13

`next-implementation-baseline`에서 Python 런타임, 배포 설정과 전용 검사를 제거했습니다. [판본 목록](contracts/architecture.toml)과 [계약 사례](contracts/README.md)는 런타임 없이 검사합니다. 승인한 설계와 실제 구현의 상태는 그대로입니다. 이전 구현은 `legacy-python-baseline`에서 확인할 수 있습니다.

## 설계 판본 v2.0 · 2026-12-13

[Phase 2 결정 기록](docs/ko/design/README.md)에 D1~D5를 확정했습니다. 양 SDK의 첫 연구용 실행과 연산 범위, 완료 봉 선택, 실전 승인과 철회 효력을 정하고 검증 사례를 연결했습니다. 구현과 성능의 근거는 [구현 추적표](docs/ko/architecture/implementation_traceability.md)에서 관리합니다.

### 초안에서 이어받은 설계

전략 제출, 계산 재사용과 배치, 실행 권한, 자본 배분 및 검증 근거를 하나의 설계 체계로 정리했습니다. 이 판본은 새 구현을 준비하기 위한 문서 개정입니다.
