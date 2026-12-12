---
title: "QMTL 문서 관리 기준"
tags: [architecture, documentation, design]
author: "QMTL 팀"
last_modified: 2026-12-13
---

# QMTL 문서 관리 기준

문서를 수정하는 기여자와 검토자는 먼저 변경할 내용의 기준 문서를 고른다. 한 계약의 정의는 한 곳에서 관리하고, 다른 문서에서는 그 계약이 해당 맥락에 미치는 영향만 설명하고 연결한다. 독자를 위한 전체 지도는 [아키텍처](README.md)에 있다.

## 변경할 내용에 따라 기준 문서 고르기

| 변경할 내용 | 수정할 문서 | 구분할 사항 |
| --- | --- | --- |
| 검토 중인 대안과 검증 계획 | [설계](../design/README.md) | 가정, 반례, 미결정 사항을 명시한다. |
| 기능을 어디에 둘지 판단하는 원칙 | [설계 원칙](design_principles.md)과 해당 의미 타입·기능·판단 규칙 | 구현 클래스와 배포 절차는 제외한다. |
| 서비스 책임, 상태 전이와 불변식 | [규범 아키텍처](architecture.md)와 계약을 소유한 모듈 문서 | 총괄 문서에는 경계를, 상세 문서에는 계산과 프로토콜을 둔다. |
| 사용자가 의존하는 입력과 결과 | [제품 계약](../contracts/README.md) | 운영 승인 절차와 분리한다. |
| 구현된 범위와 검증 근거 | [구현 추적성](implementation_traceability.md) | Concept ID별 상태와 대표 코드·테스트를 연결한다. |
| 배포, 승인, 장애 대응과 감사 | [운영](../operations/README.md) | 필요한 계약을 링크하고 실제 절차를 적는다. |
| 기존 사용자의 전환 | [마이그레이션 가이드](../guides/migration_bc_removal.md) | 이전 경로에는 새 위치와 전환 방법만 남긴다. |

예를 들어 노드 식별 규칙을 변경할 때 해시 입력은 [DAG Manager](dag-manager.md)에서만 정의한다. SDK 사용자의 전환 절차는 [NodeID 마이그레이션](../guides/migration_nodeid_blake3.md)에 두고, 변경의 영향과 회귀 테스트를 함께 검토한다.

## 제안부터 구현까지

1. 제안은 `design/`에 두고 관련 계약과 기존 Concept ID를 연결한다. 의도적으로 바꾸려는 동작과 보존할 동작을 구분한다.
2. 결정을 채택하면 해당 기준 문서에 반영한다. 구현과 테스트 근거가 생길 때 추적표의 상태를 갱신한다. 링크 검사는 실제 동작의 검증과 별개다.
3. 반영이 끝난 제안은 중복 본문을 제거한다. 결정 배경이 유용하면 `archive/`로 옮겨 `status: archived`를 표시한다. 보류한 아이디어는 [Icebox 인덱스](../design/icebox.md)를 통해 참고용으로만 안내한다.

## 발행 전 확인

한국어 원문과 [영문 미러](../guides/docs_internationalization.md)의 경로, 제목 구조, 상대 링크를 맞춘다. 주요 문서는 `mkdocs.yml`에 등록하고 개별 보류안과 번역 미완료 초안은 `not_in_nav`에 둔다.

- `uv run python scripts/check_design_drift.py`로 설계와 구현 근거의 연결을 확인한다.
- `uv run python scripts/check_docs_links.py`로 한국어 경로와 링크를 검사한다.
- `uv run python scripts/check_i18n_core_parity.py`로 핵심 문서의 언어별 구조를 비교한다.
- `uv run mkdocs build --strict`로 사이트를 빌드한다.
