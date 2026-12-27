# 조합한 전략의 첫 판단과 상태 복구

[M16](../roadmap.md#m16)에서 같은 전략을 [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/composition.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/composition.rs)로 작성했다. [작성 예제](../contracts/strategy_authoring.md)의 `maker.window(30)`은 두 언어에서 직접 조합한 선언과 같다. 60봉으로 되돌리면 `B`의 원래 그래프와 요청을 재사용한다. 창의 길이를 바꾸면 필요한 입력과 그래프가 함께 달라진다.

## 첫 차이 읽기

| `day1@7`의 입력 순서 | 41 | 41 재전달 | 42 | 43 | 44 | 45 |
| --- | --- | --- | --: | --: | --: | --- |
| 60봉, 범위 13틱 | 비움 | 중복 | 비움 | 비움 | 비움 | 비움 |
| 30봉, 범위 12틱 | 매수 | 중복 | 매수 | 비움 | 매수 | 매수 |
| 30봉, 이전에도 적합 | 비움 | 중복 | 매수 | 비움 | 비움 | 매수 |
| 마지막 규칙의 다음 `previous` | 참 | 참 | 참 | 거짓 | 참 | 참 |
| 상태 판본 | 1 | 1 | 2 | 3 | 4 | 5 |

- `gap@7`에서 종료 시각 −1,740,000ms의 봉이 없으면 그 봉이 필요한 식은 미준비다. 빈 전체 집합과 달리 철회를 요청하지 않는다. 선택하지 않은 가지의 입력은 읽지 않는다. 거짓인 조건에 `&`로 연결한 나머지 입력은 필요하다. 별개로 준비된 갱신은 유지한다.
- 마지막 규칙은 42번에서 신규 명령을, 43번에서 취소 요청을 기록한다. 45번의 매수 의도는 이전 명령의 대사가 필요해 새 주문을 만들지 않는다. 이 사례의 체결은 0건이다. 평가의 `hypothetical`과 기록 모사의 `orders`를 구분한다.
- 정정된 봉을 적용한 순간과 분 경계를 각각 확인했다. 만료 시각의 새 호가와 시계 전진을 서로 바꾸면 먼저 처리한 사건에 따라 철회 여부가 달라진다. 체결 도착과 중복, 만료의 [별도 사례](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_composition.py)도 기준 계산과 증분 계산에서 행별로 일치한다.

## 파일과 확정 상태

[기록용 선언](../architecture/sdk.md)의 `strategy@3`을 전송 전 확인한다. `export()`로 저장한 바이트는 Python의 `read_strategy(payload)` 또는 Rust의 `Strategy::read(&payload)?`로 연다. `Program.read`는 3판 전용이다. 2판의 A·B·B1·M을 읽는다. M16은 B와 B1의 `expand()`를 검증했다. [M19](event_rules.md)에서 A와 M도 펼치고 외부 신호를 사용하는 2판 필터도 같은 판본에서 편집한다. 이 필터의 3판 확장은 `filter`에서 거부한다. [독립 입력과 결과](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/composition.json)의 거부 12건은 잘못된 가지가 선택되지 않아도 코드와 위치를 비교한다.

[설치 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/composition_checks.py)에서 B·30봉·이전 상태 선언의 크기는 각 302·540·813바이트다. 두 방향에서 상대 SDK가 읽고 다시 저장한 선언과 그래프를 대조한다. 41번 직후 소유 서비스를 종료하고 다시 시작한다. 원래 요청을 찾아 명시적으로 재개한 뒤 상대 언어에서도 재개해 같은 결과를 확인한다.

- DAG Manager는 기록 행과 해당 명령을 한 트랜잭션으로 저장한다. 미완료 실행은 처음부터 순수 계산을 반복하고 확정한 앞부분을 대조한 뒤 나머지만 기록한다. 계산 호출 횟수와 확정 횟수를 구분한다.
- 프로그램·입력·빌드·실행에 연결한 앞부분과 최종 상태의 손상, 잘못된 판본, 다른 프로그램의 최종 기록을 검사한다. 읽기 권한은 월드에서 다시 확인한다. 보존한 지문은 손상과 혼입을 검출한다. 권한의 근거는 월드다.

## 분봉 계산 비용

macOS 26.5.2 arm64, Python 3.11.18, GHC 9.14.1로 같은 분의 호가 96개와 연속 확인 규칙을 두 로컬 커널에서 비교했다. 각 7회 준비 후 [512쌍을 교대로 실행](https://github.com/hyophyop/qmtl/blob/next/scripts/composition_probe.py)했다. JSON 인코딩·파이프·계산·응답 해석·결과 대조·시계·로그 쓰기와 flush를 포함한다. 전체 검사가 동시에 진행됐다. HTTP·영속화·외부 시세 수신은 제외한다.

| 96건 왕복 | p50 | p95 | p99 | 누적 | 요청 + 응답 바이트 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 매 참조에 다시 계산 | 7.493ms | 22.842ms | 40.569ms | 5.097s | 7,160,320 + 22,692,352 |
| 소비자·분·창별 재사용 | 4.721ms | 15.990ms | 28.157ms | 3.322s | 7,160,320 + 22,692,352 |

두 계산의 모든 출력이 같다. 증분 계산은 한 실행 안에서 같은 분과 길이의 요구된 범위만 재사용하고, 완료 봉이 바뀌면 폐기한다. `PYTHONPATH=python uv run --locked python -m scripts.composition_probe "$(cabal list-bin exe:qmtl-kernel)"`은 현재 기준·증분 계산을 비교한다. `--before`에는 변경 전의 커널 경로를 지정한다. 위 표는 두 빌드 모두 증분 모드다. 실전 기한은 판단하지 않는다.
