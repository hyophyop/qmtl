# QMTL

전략을 한 번 정의하고, 같은 판단을 재생과 실행에서 확인하고, 여러 전략이 함께 사용한 자본과 성과를 추적하는 프레임워크를 설계합니다.

**[한국어 설계 지도](docs/ko/index.md) · [English design map](docs/en/index.md)**

현재 설계 초안은 Haskell 코어와 LiquidHaskell 검증을 주력으로 삼고, 첫 공개 SDK 언어를 Python과 Rust로 잠정 고정합니다. 구현과 부하 시험의 진행 상태는 [구현 추적표](docs/ko/architecture/implementation_traceability.md)에서 구분합니다.

- [첫 두 번의 DAG 제출](docs/ko/contracts/first_run.md)은 호가를 QuestDB에 기록하고 TagQuery로 찾아 이력과 새 호가를 이어서 계산하는 설계 목표입니다.
- [두 실행 모드](docs/ko/architecture/architecture.md)는 같은 서비스를 사용합니다. 전략의 평가와 실행 권한은 [제품 계약](docs/ko/contracts/core_loop.md)에서 확인합니다.
- 로컬 계산과 공유의 선택은 [실행 배치](docs/ko/architecture/placement.md)에서 소비자별 기한과 전체 비용을 함께 비교합니다.
- [설계 결정과 미결 사항](docs/ko/design/README.md)에서 검증할 질문을 고르고 [기여 방법](CONTRIBUTING.md)에 따라 문서와 검증 사례를 함께 수정합니다.
