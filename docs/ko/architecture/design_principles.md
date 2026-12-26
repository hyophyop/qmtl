---
spec_version: v2.0
---

# 설계 원칙

전략의 계산 위치, 구현 언어와 실행 환경이 달라져도 작성자에게 같은 판단을 설명할 수 있어야 한다. 다음 원칙은 [기능과 상태의 소유자](architecture.md)를 정하거나 변경할 때 쓰는 기준이다. 구체적인 선택과 유효 범위는 [결정 기록](../design/README.md)에서 구분한다.

## 전략의 의미를 보존한다

| 원칙 | 변경을 검토할 때 묻는 질문 |
| --- | --- |
| 기능부터 선언 · Concept ID: `PRIN-CAPABILITY-FIRST` | 특정 프로세스 이름 없이도 필요한 관측, 계산과 실행 기능을 표현할 수 있는가? |
| 예외 대신 조합 · Concept ID: `PRIN-COMPOSITION-OVER-EXCEPTIONS` | 같은 호가를 매번 처리하는 소비자와 봉으로 집계하는 소비자가 각자의 시간 계약을 조합할 수 있는가? |
| 의미로 연결 제한 · Concept ID: `PRIN-SEMANTIC-CONSTRAINTS` | 포트가 같은 숫자형이어도 미래 라벨, 다른 단위, 무권한 상태를 최초 경계에서 거부하는가? |
| 코어의 중립성 · Concept ID: `PRIN-CORE-NEUTRALITY` | 시장별 변환과 전략 고유의 매매 규칙이 재사용할 계산의 의미를 바꾸지 않는가? |

## 책임을 명시한 다음 조합한다

| 원칙 | 변경을 검토할 때 묻는 질문 |
| --- | --- |
| 언어의 강제성 · Concept ID: `PRIN-LANGUAGE-GUARANTEES` | 공개 타입을 유지한 채 잘못된 구현을 넣으면 무엇이 기본적으로 거부되는가? [타입 설계·추가 설정·증명·실행 검사](../verification/assurance.md#haskell-rust-elixir-roc)의 책임을 구분했는가? |
| 명시적 경계 · Concept ID: `PRIN-EXPLICIT-BOUNDARIES` | 시각·입력·상태를 명시하면 순수 함수의 결정을 재생할 수 있는가? 외부 효과와 실패는 누가 처리하는가? |
| 확장에는 계약 추가 · Concept ID: `PRIN-EXTENSION-ADDS-CONTRACTS` | 새 연산이나 시장이 지원 범위, 거부 사유, 버전과 독립 기대값을 제공하는가? |
| 예시의 범위 · Concept ID: `PRIN-PROFILES-ARE-EXAMPLES` | 예시 수치와 특정 부하의 측정값을 기본값이나 모든 사용자에 대한 보장으로 오해할 여지가 있는가? |
| 책임 우선 · Concept ID: `PRIN-RESPONSIBILITY-BEFORE-COMPOSITION` | 계산을 합치거나 나눠도 누가 게시하고, 누가 예약하며, 누가 보낼 수 있는지 유일하게 결정되는가? |

예를 들어 두 전략의 피처를 공유하자는 변경은 [재사용 자격](computation.md), [소비자별 비용과 기한](placement.md), [주문 상태와 권한](execution.md)의 세 관점에서 검토한다. 한 곳에서 계산해도 되며 비용이 줄어드는 경우에도 각 전략의 독립된 거부 사유가 사라지면 채택할 수 없다.
