# QMTL 기여 방법

[개발 지침](AGENTS.md)과 [설계 지도](docs/ko/index.md)를 먼저 읽습니다. 설계 변경은 관측 가능한 차이를 한 가지 사례로 설명합니다. 영향을 받는 소비자, 변경 전후 입력과 기대 결과, 실패 후 복구 조건을 명시합니다.

## 문서 변경

1. [결정 기록](docs/ko/design/README.md)에서 제안, 채택 범위, 아직 검증할 질문을 구분합니다. 공개 동작의 정본 한 곳을 수정하고 다른 문서에서는 상대 링크로 참조합니다.
2. 같은 경로의 영어 번역과 [탐색 목록](mkdocs.yml)을 맞춥니다. 제목 구조와 링크 대상을 유지합니다. 운영 자료와 테스트 데이터는 문서 트리 밖에서 관리합니다.
3. 규칙을 옮길 때는 기존 Concept ID를 유지하고 [구현 추적표](docs/ko/architecture/implementation_traceability.md)의 출처를 바꿉니다. 설계 판본을 변경할 때는 [버전 목록](contracts/architecture.toml)을 함께 갱신합니다. 구현과 시험의 증거가 생기면 실제 경로를 연결합니다.

## 로컬 확인

문서 도구는 Python 3.11 환경에서 실행합니다. 새 환경에서는 `uv venv --python 3.11`과 `uv pip install -e '.[dev]'`로 준비합니다.

```sh
uv run mkdocs build --strict
uv run python scripts/check_docs_links.py
uv run python scripts/check_design_drift.py
uv run python scripts/check_i18n_core_parity.py
```

빌드는 양언어 사이트를 만들고 나머지 검사는 상대 경로, 규칙의 출처와 구현 근거, 번역의 구조를 각각 확인합니다. 성능이나 구현 동등성은 [실행 시험](docs/ko/verification/replay.md)에서 별도로 확인합니다. 검토 요청에는 실행한 검사와 확인하지 못한 범위를 밝힙니다.
