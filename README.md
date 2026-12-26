# QMTL

전략을 한 번 정의하고, 같은 판단을 재생과 실행에서 확인하고, 여러 전략이 함께 사용한 자본과 성과를 추적하는 프레임워크를 설계합니다.

**[한국어 설계 지도](docs/ko/index.md) · [English design map](docs/en/index.md)**

[설치하고 첫 평균 확인하기](docs/ko/getting_started.md) · [Getting started](docs/en/getting_started.md)

[구현과 검증 기록](docs/ko/verification/progress.md) · [구현 로드맵](docs/ko/roadmap.md) · [Implementation roadmap](docs/en/roadmap.md) · [GitHub 마일스톤](https://github.com/hyophyop/qmtl/milestones)

[설계 판본 `v2.0`](docs/ko/design/README.md)에서 D1~D5를 확정했습니다. 첫 구현은 Haskell 코어와 LiquidHaskell 검증을 주력으로 삼고, 첫 공개 SDK 언어를 Python과 Rust로 잠정 고정합니다. 구현과 부하 시험의 진행 상태는 [구현 추적표](docs/ko/architecture/implementation_traceability.md)에서 구분합니다.

- [첫 두 번의 DAG 제출](docs/ko/contracts/first_run.md)은 호가를 QuestDB에 기록하고 TagQuery로 찾아 이력과 새 호가를 이어서 계산합니다. 양 SDK에서 실제 로컬 서비스로 이 경로를 실행하고 장애 후 복구하는 것이 첫 완료 기준입니다.
- [두 실행 모드](docs/ko/architecture/architecture.md)는 같은 서비스를 사용합니다. 전략의 평가와 실행 권한은 [제품 계약](docs/ko/contracts/core_loop.md)에서 확인합니다.
- 로컬 계산과 공유의 선택은 [실행 배치](docs/ko/architecture/placement.md)에서 소비자별 기한과 전체 비용을 함께 비교합니다.
- [설계 결정과 미결 사항](docs/ko/design/README.md)에서 확정한 계약과 검증할 가설을 구별하고 [기여 방법](CONTRIBUTING.md)에 따라 문서와 검증 사례를 함께 수정합니다.

## 구현 시작점

`next-implementation-baseline`에는 승인된 설계와 [언어 중립 검증 사례](contracts/README.md)가 있습니다. Haskell 코어의 시간·관측 모듈과 [실제 서비스](docs/ko/verification/services.md)의 두 DAG를 독립 기대값과 대조했습니다. SDK, 서비스와 성능의 검증 범위는 단계별 기록에서 확인합니다.

[빌드 도구](CONTRIBUTING.md)를 준비한 뒤 `bash scripts/run_ci_local.sh`로 기준선을 검사합니다. 이전 구현은 `legacy/python`과 `legacy-python-baseline`에서, 승인 당시 설계는 `next-design-v1`에서 확인할 수 있습니다.
