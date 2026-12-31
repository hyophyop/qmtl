# QMTL

QMTL은 전략을 한 번 정의해 재생과 기록용 실행의 판단을 비교하고, 여러 전략이 함께 사용한 자본과 성과를 추적하는 연구용 프레임워크입니다.

**[한국어 설계 지도](docs/ko/index.md) · [English design map](docs/en/index.md)**

[설치하고 첫 평균 확인하기](docs/ko/getting_started.md) · [Getting started](docs/en/getting_started.md)

[Python·Rust로 전략 작성하기](docs/ko/contracts/strategy_authoring.md) · [Author a strategy in Python or Rust](docs/en/contracts/strategy_authoring.md)

[검증된 범위와 제약](docs/ko/verification/product.md) · [Verified scope and limitations](docs/en/verification/product.md)

[구현과 검증 기록](docs/ko/verification/progress.md) · [구현 로드맵](docs/ko/roadmap.md) · [Implementation roadmap](docs/en/roadmap.md) · [GitHub 마일스톤](https://github.com/hyophyop/qmtl/milestones)

## 무엇을 실행할 수 있나요?

- [호가 수집과 분석](docs/ko/contracts/first_run.md)에서는 Python 또는 Rust로 두 DAG를 제출합니다. QuestDB의 이력과 구독을 이어 스프레드 20개와 평균 18개를 확인하고, 중단 후 같은 실행을 다시 엽니다.
- [학습과 사후 평가](docs/ko/verification/forecast.md)에서는 고정한 표본으로 당시 사용 가능한 피처만 선택하고, 모형에서 주문 변경안과 사후 오차까지 추적합니다.
- [전략의 판단과 상태 확인하기](docs/ko/verification/run_rows.md)에서는 두 시장의 입력과 주문 대상을 구분하고 명령 없는 판단, 중복 사건, 상태 변화와 오류 후 재조회를 확인합니다.
- [두 실행의 첫 상태 차이 읽기](docs/ko/verification/comparison_state.md)에서는 서로 다른 초기값에서 출발해 같은 값에 이른 전략이 다시 달라지는 행을 확인합니다.
- [실행 요약 읽기](docs/ko/verification/summary_observations.md)에서는 첫 시도의 순번과 첫 유효 판단의 순번이 다른 이유를 예로 확인합니다.
- [기록 심사 요약](docs/ko/verification/recording_summary.md)에서 체결, 취소 대기와 두 전략의 귀속액을 각각 확인합니다.
- [B1 전략 실습](docs/ko/verification/campaign.md)에서는 한 전략의 재생과 기록용 전송을 비교합니다. 승인·활성화·철회, 잔량과 뒤늦은 체결, 전략별 성과와 미배분 의무를 따로 확인합니다.

이 구현은 실계정에 주문을 보내지 않습니다. [처리 기한과 장애 복구](docs/ko/verification/product.md)는 시험한 빌드·부하·환경별로 확인하세요. [설계 판본 `v2.0`](docs/ko/design/README.md)의 더 넓은 목표와 구현 범위는 [추적표](docs/ko/architecture/implementation_traceability.md)에 구분했습니다.

## 검증과 개발 재개

차세대 기준 브랜치는 `next`입니다. [기여 방법](CONTRIBUTING.md)에 따라 도구를 준비한 뒤 저장소 루트에서 실행하세요. 첫 명령은 M7에 보존한 결과를 원자료로 다시 계산합니다. 둘째 명령은 `gh`로 이슈·PR·마일스톤을 조회하고 [검증 기록과 병합 이력](docs/ko/verification/roadmap_history.md)을 현재 체크아웃과 두 원격 브랜치별로 대조합니다. [미해결 리뷰 확인과 조회 복구](docs/ko/verification/roadmap_reviews.md)에서 일부 링크를 확인하지 못했을 때의 처리 방법을 볼 수 있습니다. [M7 소스 대조](docs/ko/verification/product.md#m7-소스-대조)에서 당시 측정한 파일과의 차이를 별도로 확인할 수 있습니다.

```sh
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.verify_product --summary
uv run --locked python -m scripts.roadmap_status --audit
```

[설계 대조표](docs/ko/verification/design_audit.md) · [Design audit](docs/en/verification/design_audit.md)

M46에서 `partial`이던 42개 규칙은 `--audit`로 처음 판정과 상세 검토 결과, 현재 구현 상태를 비교할 수 있습니다. GitHub에 연결하지 않고 저장소에 남은 근거만 확인하려면 `uv run --locked python -m scripts.roadmap_status --design-only --audit`를 실행하세요.

## 기준선과 이력

`next-implementation-baseline`에는 승인된 설계와 [언어 중립 검증 사례](contracts/README.md)가 있습니다. Haskell 코어의 시간·관측 모듈과 [실제 서비스](docs/ko/verification/services.md)의 두 DAG를 독립 기대값과 대조했습니다. SDK, 서비스와 성능의 검증 범위는 단계별 기록에서 확인합니다.

[빌드 도구](CONTRIBUTING.md)를 준비한 뒤 `bash scripts/run_ci_local.sh`로 현재 체크아웃 전체를 검사합니다. 이전 구현은 `legacy/python`과 `legacy-python-baseline`에서, 승인 당시 설계는 `next-design-v1`에서 확인할 수 있습니다.
