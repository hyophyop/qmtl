# 구현과 검증 기록

[로드맵](../roadmap.md)은 완료 조건, [추적표](../architecture/implementation_traceability.md)는 규칙별 코드와 시험을 안내한다. 아래 결과는 각 단계에서 확인한 범위다. 실제 통합 여부는 [next 대상 PR](https://github.com/hyophyop/qmtl/pulls?q=is%3Apr+base%3Anext)에서 확인한다.

## 작업 재개

```sh
git fetch origin next codex/next-core
git log --left-right --oneline origin/next...origin/codex/next-core
gh pr list --base next --state all --limit 10
gh issue list --state open --limit 100 --json number,title,milestone
gh run list --branch codex/next-core --limit 5
bash scripts/run_ci_local.sh
```

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 먼저 준비한다. 이전 실행의 결과를 새 빌드의 보장으로 쓰지 않는다.

## M1 · 코어와 시간

입력과 [변경 영향 표본](https://github.com/hyophyop/qmtl/blob/6d1d4fb6/contracts/d3-impact.json)을 6d1d4fb6에 고정했다. 코어 fbc3276a의 [시간 선택](../architecture/time.md)과 관측 타입을 시험했다. D3 승인은 [결정 기록](../design/README.md), 계산 재사용과 SDK 영향은 [그래프](../architecture/computation.md)와 [전략 선언](../architecture/sdk.md)에서 추적한다.

| 실행 | 관측 결과와 한계 |
| --- | --- |
| `cabal test contracts --test-show-details=direct` | 50ms와 1초 표본 각각 20/20. 7번 공백·역전·중복, 재시작, 12·13 중첩, 14번 누락과 내용 충돌을 구분했다. 고정한 Q41에 Q42의 같은 5틱을 붙이면 거부한다. 전송 전 검사는 거부 조건만 확인했다. |
| D3 | 6개 고정 시점 × 두 정책, 추가 13개 사례와 시드 2125의 속성 시험 2 × 2,500건이 통과했다. 수신 누락과 미확정은 별도 사유다. 휴장은 주어진 달력으로 시험했다. 실제 달력 공급자의 정확성은 범위 밖이다. |
| `uv run --locked python scripts/replay_history.py` | Git 전체 이력이 필요하다. 1fd37df7의 Kafka 시각 변환·캐시·skip 분기를 분리 실행했다. 시각 1700000000000ms에 1번을 적용한 뒤 50ms 후 2번에서 처음 갈렸다. 이전 분기 1/20, 현재 20/20. 1초 간격은 양쪽 20/20이다. 매 사건 판단에 초 단위 결측 규칙을 쓰지 않기로 한 의도적 변경이다. |
| `bash scripts/check_language.sh` | [언어 대조군](assurance.md)을 GHC·Rust에서 다시 컴파일했다. 정상 코어 입력은 허용하고 다른 입력 표지를 직접 또는 `coerce`로 혼합한 두 사례는 거부했다. 외부에서 온 결과는 실행 중 원천·내용·빌드·포트·버전을 확인한다. |

### 검증 수단의 비용과 발견한 반례

2026-12-26 macOS arm64, GHC 9.14.1, LiquidHaskell 0.9.14.1.2, Z3 5.5.0, rustc 1.100.1에서 실행했다. `uv run --locked python scripts/check_d3.py`는 원본 소스를 임시 경로에 복사해 명세와 구현을 각각 변형한다. 각 검사에 30초를 부여하고 시간 초과와 진단 불일치는 검사 실패로 남긴다.

| 구분 | 첫 시도 | 피드백 반영 |
| --- | --- | --- |
| Python과 같은 입력의 Haskell 속성 대조 | 1,066개 입력에서 각각 4/5 검출, 잘못된 통과 1/5. 수신 무시·미적용 허용·상한 미포함·항상 거부를 검출했다. | 86,400,000ms에서만 거부하는 삽입 오류의 반례를 한 건 더 주면 5/5다. 두 언어의 후보 함수는 다르다. |
| 같은 Haskell 함수에 정제 조건 추가 | GHC가 허용한 위 구현 오류 5/5를 거부했다. 정상 함수는 통과했다. | 적격 조건의 양방향 함의와 두 후보의 최댓값 검사를 유지한다. 달력 구성·입력 변환·목록 순회·외부 사실·실행 시간은 이 증명에 포함되지 않는다. |
| 약한 명세와 공허한 전제 | 잘못된 두 명세 모두 정상 구현에서 `SAFE`였다. 함수 내부 검사만으로 놓친 비율은 2/2다. | 호출부에서 62,001ms의 만료와 62,000ms의 허용을 독립적으로 요구한다. 정상 명세는 통과하고 두 변형은 거부된다. |

첫 실행 8개 빌드의 합계는 Python 후보 계산 0.0017초, GHC 빌드 8.42초, Haskell 프로세스 실행·입출력 3.85초, 플러그인 재검사 48.21초였다. 서로 다른 구간이라 언어별 처리량 비교에 쓰지 않는다. 도구는 이미 설치돼 있었고 초기 적격·최댓값 명세는 첫 검사에서 통과했다. 이후 호출부 증인 두 개를 추가했다. 컴파일 진단 도구의 빈 표준 출력 처리 한 건도 수정했다. 의존성 설치와 사람의 작성·검토 시간은 따로 측정하지 않았다. 이 결과로 전체 코어에 증명을 확대하지 않는다.

### 변경 영향과 문서 이동

`uv run --locked python -m scripts.check_d3_impact`는 미리 고정한 재검토 14개와 대조군 10개에서 상한 미포함을 가정한다. 직접 링크는 누락 10·과잉 2(0.71ms), 규칙의 코드·시험과 번역을 더하면 누락 2·과잉 4(10.3ms)였다. SDK와 검증 방법의 영향은 수동으로 보완했다. 같은 작성자가 고정한 표본이고 사람의 검토 속도나 독립 검토자 간 일치도를 측정하지 않았다. 첫 차이는 추가 사례 2번이다. 직전 사례는 같은 시각의 기본 미준비다. 62초 대체에서 실제 코어와 승인 조건은 A, 미포함 변형은 미준비다. 달라지는 사례는 2·9·13이다.

과거 NodeID 산식과 정렬한 의존성만으로 명명된 포트와 입력 권한을 복원할 수 없다. 기존 DAG·NodeID 안내는 [계산의 다섯 식별 기준](../architecture/computation.md)으로, 자동화와 워크플로 안내는 [제품 생애주기](../contracts/core_loop.md)로 연결한다. 초안·보관 경로와 이전 완료 표시를 지원 근거에서 제외한다. [체결의 두 반영 경로](../architecture/architecture.md)에서 수수료 정정은 [원장과 귀속](../architecture/portfolio.md)을, 시장 간 동시각 순서 변경은 관측과 전략 전이·[재생 추적](replay.md)을 다시 확인한다.

## M2 · 데이터 서비스와 두 모드

[서비스 시험과 설정](services.md)은 독립 입력 c621071d와 구현 624f32e1에서 출발한다. [#2107](https://github.com/hyophyop/qmtl/issues/2107)과 [#2109](https://github.com/hyophyop/qmtl/issues/2109)는 동일 호스트의 두 모드에서 검증했다. macOS arm64, Python 3.11, JDK 26, QuestDB 9.4.3에서 서비스 시험 5개가 통과했다. 저장 12번 지연 중 발행 13·연속 11, 보충 뒤 고정 이력 13, 중첩 2, 스프레드 20·평균 18을 관측했다. 응답을 읽지 않고 연결을 끊은 뒤 Gateway를 강제 재시작해 같은 접수와 구독 한 건을 확인했다. 접근 거부, 이벤트·월드·저장 중단, 기동 실패의 정리도 검사했다.

M3은 새 설치와 양 SDK에서 같은 경로를 확인한다. [#2124](https://github.com/hyophyop/qmtl/issues/2124)의 공유 결과와 전송 경계는 M5까지 이어진다.
