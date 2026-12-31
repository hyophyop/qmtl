# 설계 대조 후 구현과 검증

[착수 판정](design_audit.md)과 [현재 추적표](../architecture/implementation_traceability.md)를 함께 읽는다. 통합 커밋과 CI 결과는 [검증 기록](progress.md)에 남긴다. 아래 실험은 고정 입력을 사용하고 실주문과 외부 실측을 생략한다.

## M47

[예측 입력](../contracts/forecast.md)의 첫 반례는 `bidRise@1`을 피처에 직접 넣은 경우다. [출처·위치](https://github.com/hyophyop/qmtl/issues/2248)를 요구한 6개 식 모두 기존 응답이 `noncausal_input`과 빈 문맥만 반환했다. 커널은 허용된 연산을 검사하는 순서대로 첫 위반 경로를 보존한다. Rust 명령행에서 문맥이 사라지던 지점도 고쳤다. 두 언어의 설치판 검사는 거절 6회 뒤 같은 키로 정상 식을 제출한다. 거절 중에는 접수증이 없고 수정 뒤 예측은 2/3이다.

[기존 동작 대조](https://github.com/hyophyop/qmtl/issues/2249)에서는 50ms 모형의 상승과 하락만 있는 표본에서 확률 1과 0, 목표 8과 0을 각각 얻는다. 분모·분자와 방향을 비교한다. 마지막 적용 직전의 라벨은 쓸 수 없다. 적용 후의 채점은 원래 판단을 바꾸지 않는다. 유지, 크기 누락, 다른 모형 판본, 정정 전 결과 재조회와 철회는 [예측 시험](forecast.md)에서 함께 확인한다.

| 경계 | 확인 방법과 범위 |
| --- | --- |
| 컴파일 | `CoreFeature.hs`에서 지연 식을 검증한 피처로 사용하는 코드를 GHC가 거부한다. 서로 다른 관측의 혼용은 `CoreMixed.hs`에서 검사한다. |
| 실행 | 깊이 8까지의 입력 경로 3,280개와 양쪽이 위반인 경우를 검사한다. 고정한 Q41의 늦은 순수 계산, 같은 값의 Q42, 독립 입력과 기한 동률은 `test/Time.hs`에서 대조한다. |
| 전달 | 같은 6건에 대해 전체 오류 문맥을 내부 파이프로 보내면 592바이트다. 닫힌 연산 집합에서 유도한 경로만 보내면 334바이트다. 줄바꿈을 포함한다. SDK가 보는 경로는 복원하며 정상 요청에 왕복을 추가하지 않는다. |

오류 경로는 거절 때만 만들고 첫 위반에서 끝낸다. 같은 시각의 다중 원천 적용 순서는 [M49](../roadmap.md#m49)에서 다룬다. 전송량 차이로 실제 처리 지연이나 대기열 개선을 추정하지 않는다.

```sh
cabal test all --test-show-details=direct
bash scripts/check_language.sh
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_forecast_ports.py tests/runtime/test_forecast.py tests/scripts/test_design_audit.py
bash scripts/check_install.sh
```

## M48

[수량과 직접 주문](https://github.com/hyophyop/qmtl/issues/2250)의 추가 매수 후보는 보유 3·미결 2와 보유 4·미결 1에서 모두 3이다. 체결 반영 위치를 한쪽만 바꾸면 대사한다. 매도와 음수 목표, 배분 1,000에서 −2,500bp를 로트당 60으로 환산한 목표 −4를 함께 검사한다.

[호가 편집](https://github.com/hyophyop/qmtl/issues/2251)은 [주문 계획](../architecture/decision_algebra.md)과 같은 조건에서 확인한다. 아래 입력의 `near`는 1을 보충하고 `far`는 1을 새로 제안한다. 철회나 조건 변경에서는 취소 대상 ID를 돌려준다. 전체 지문을 다시 보낼 때 여덟 판본 중 하나라도 바뀌면 거부한다. 읽기 권한 철회 뒤 결과를 내주지 않고 접수 원장은 비어 있다. 호출자가 제공한 가상 잔량과 권한 판본으로 실제 계정 권한을 얻을 수 없다.

여러 미결 사유의 우선순위를 한 번에 판정하도록 정리했다. 정리 전후 보유 3종 × 체결 일치 여부 2종 × 슬롯별 상태 5종씩 × 보충 허용 여부 2종 × 의도 12종의 3,600개 내부 응답이 바이트 단위로 일치했다. 같은 스냅샷에서 일부 편집을 따로 요청할 때와 한 번에 요청할 때의 정렬된 변경안을 대조했다. 두 슬롯은 2회 1,016바이트에서 1회 586바이트, 64개는 64회 45,804바이트에서 1회 5,169바이트로 줄었다. 커널 양방향 개행을 포함한다. 실제 처리 시간·큐 적체는 측정하지 않았다.

```python
from scripts.dispatch_cases import case

data, expected = case("order_plans")
snapshot = data["snapshot"] | data["partial"]
intent = data["intents"]["two"]
proposal = session.preview_orders(snapshot, intent)
assert proposal["plan"] == expected["two_after_fill"]["plan"]
assert session.preview_orders(snapshot, intent, previous=proposal["binding"]) == proposal
```

```sh
PYTHONPATH=python uv run --locked python -m pytest -q -s tests/runtime/test_order_plans.py
cargo test --locked --manifest-path rust/qmtl-sdk/Cargo.toml --lib order_preview
bash scripts/check_install.sh
```

## M49

[카탈로그 확장](https://github.com/hyophyop/qmtl/issues/2252)에서 기존 X@3의 끝 2와 새 구간의 X@3 시작 3, Y@2 시작 1을 확인했다. 새 후보의 스키마·단위·시점이 다르면 허용된 태그 일치에 한해 사유를 돌려준다. 조회 실패와 빈 결과는 구별하고, 의존성 순환이나 같은 판본의 재정의는 거부한다.

[원천별 인계](https://github.com/hyophyop/qmtl/issues/2253)는 DAG 소유자의 `subscription` 기록에서 실행한다. [관측 벡터](../architecture/time.md)의 이력 끝은 (2, 1)이다. 같은 시각에 X3을 수신한 뒤 첫 판단은 수신 (3, 1), 적용 (2, 1)로 X2·Y1을 선택한다. Y1을 정정한 Y2와 X3을 이어서 적용한 다음 판단에서만 X3·Y2를 사용한다. 수신 순번은 (4, 5), 적용 순번은 (5, 4)다.

정정의 원본 번호가 발행 기록에서 빠지면 정상적인 Y2가 충돌로 잘못 분류됐다. 발행과 수신의 순서를 바꾸고, 이력에서 시작하고, 넘친 버퍼를 다시 읽어도 Y2의 원본은 Y1이다. 원본 번호를 뺀 일반 발행은 격리했다. X2 다음에 X4를 먼저 발행하면 판단을 보류한다. 같은 세대에서 X2와 꼬리 값 [2, 4]를 확인한 뒤 X3·X4를 발행하고 복구하면 수신은 (4, 1), 적용은 (2, 1)이다. 두 모드에서 공백 직후와 복구 후 재시작했다. 소비자와 발행자를 같은 순서로 대조하도록 단순화한 전후 1,893개 이력에서 응답 1,828개와 거부 65개가 일치했다.

[공백과 보류](https://github.com/hyophyop/qmtl/issues/2254)는 빠진 위치를 구간으로 확인한다. 역순 수신, 버퍼 초과, 저장 이력 대조, 세대 변경, 시계·정책 불일치와 손상된 기록을 검사했다. 두 모드에서 미적용 입력이 남은 시점과 조회 실패 뒤에 DAG 소유자를 다시 시작했다. 이전 요청을 보내도 최신 권한에 맞는 결과만 반환했다.

같은 요청의 재시도에서 기록과 현재 결과가 일치하면 커널 계산을 재사용한다. 저널 검증과 내용 충돌 검사는 유지했다. 동일한 15개 사건 뒤 첫 요청의 재시도는 캐시가 없을 때 커널 1회 5,671바이트, 현재 결과가 남아 있을 때 0회 0바이트다. HTTP와 저장소 비용은 제외했다. 실제 지연과 적체는 측정하지 않았다.

```sh
PYTHONPATH=python uv run --locked python -m pytest -q -s tests/runtime/test_observation_vector.py tests/runtime/test_subscriptions.py
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_handoff.py
```

## M50

[배치 전환](https://github.com/hyophyop/qmtl/issues/2255)은 DAG 운영자의 `placement` 기록으로 재현한다. [기대값](../architecture/placement.md)에서 RR은 B의 40번이 13μs로 한도 12μs를 넘어서 비용 심사 전에 빠진다. LL의 비용은 (170, 170, 170), II는 (150, 152, 148)이다. 이득은 10 × 18 − 50 − 30 = 100이다. 유효한 기간이 네 창이면 전환하지 않는다.

[계산 재사용](https://github.com/hyophyop/qmtl/issues/2256)은 재계산·공유와 독립 읽기 권한을 나눠 대조한다. 생산자 인계와 창 복원, 읽기 철회 뒤 남은 구독을 확인한다. 변경할 소비자별로 직전 판단 전체를 대조하고 확정 전 발행을 막는다. 비교 중 42로 진행하면 다시 비교한다. 이전 세대의 42와 선행한 43은 적용하지 않는다. 출력이 없어도 새 세대의 42를 기록한다. 같은 판본의 같은 위치에서 내용이 바뀐 Y@2의 7번은 42를 적용하지 않고 발행을 중단한다. 중간 재시작과 철회 뒤 재시도는 두 모드에서 대조했다.

동일하게 고정된 권한과 입력 계보는 소비자별로 로컬 계산과 공유 읽기 심사를 한 번씩만 한다. 네 명과 64개 후보를 두 번 심사하는 커널 기록에서 이 판단은 512회에서 최대 8회로 줄어든다. 매번 소비자별 지연·누락·회복 근거는 다시 확인한다. 기존 동작을 유지할 1,037개 입력의 응답이 바이트 단위로 같았다. 새 지문 충돌은 별도 거부 사례다. 이는 합성 입력에서의 작업량이며 원격 배치의 실측 자격은 확인하지 않았다.

첫 심사에서 기존 배치의 유지시간이 1이고 최소값이 2이면 같은 창에서는 유지하고 다음 창에서 전환을 준비한다. 확정 시점에 남은 기간이 5개 창이면 II의 이득은 10이고, 4개 창이면 −8이어서 LL의 세대 3이 계속 발행한다. 기간이 끝나거나 LI가 이득 20으로 앞서면 예열한 II의 세대를 발급하지 않는다. 이 경우 새 심사가 필요하다. 같은 창에서 확정하면 이미 기록한 심사를 사용한다.

```sh
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_placement_handoff.py tests/runtime/test_placement.py tests/runtime/test_subscriptions.py
cabal test all
```

## M51

[공유 계정](https://github.com/hyophyop/qmtl/issues/2257)은 기존 기록 원장의 `resources` 설정으로 현금·재고·최대 수수료·누적 거래량을 함께 검사한다. [현물 대조군](../architecture/execution.md)에서 현금 100 중 X 매수 6개의 78과 Y 매도 2개의 수수료 2를 예약한다. 매도 수량은 Y에서만 차감한다. 두 주문의 부분 체결과 취소 확정 후 현금은 100, 지급은 24, 수취는 11, 가용은 76이다. 두 정산이 끝나면 현금 87, 재고 X 5개·Y 1개, 누적 체결 3개다. 명령 발행은 체결량을 바꾸지 않는다.

- 단가 13인 상충 통지 뒤에 누적 체결 0인 취소 확인을 보내면 처음에는 예약 78이 풀렸다. 이제 인계와 재시작 뒤에도 대사 전에는 계속 보류한다. 현 세대가 체결 2개를 확정하고 취소 잔량을 대사하면 가용 현금은 77이다. 실제 미체결을 확인하고 취소를 확정하면 100이다.
- [실행 경계](https://github.com/hyophyop/qmtl/issues/2258)의 최초 검증 분류 중 어댑터에는 구현도 필요했다. 알 수 없는 판본을 거부하던 경로에 신규·취소가 가능한 정정 미지원 제품을 구분했다. 정정 실패 뒤 원래 주문의 취소 권한은 별도로 확인한다. 격리 소켓에 12바이트만 쓴 매도는 재발행하지 않고 조회 뒤 늦은 체결과 정산을 한 번씩 반영했다.
- 정산 대기는 미해결 내역만 따로 보관한다. 한 주문을 40번 나눠 체결하고 매번 바로 정산하면 해당 목록을 만들기 위해 살피는 항목은 누적 1,640개에서 40개로 줄어든다. 충돌 없는 585개 이력 6,120개 단계에서 새 미해결 목록이 빈 값이고 기존 필드가 일치했다. 이는 구조와 계산량 대조이며 외부 거래소의 비용·결제·지연 실측은 생략했다.

주문과 재고가 같은 체결을 확인하기 전, `buy1`의 수수료가 1에서 0으로 바뀌고 새 체결 `buy2`가 도착하면 두 ID를 모두 대사한다. 어느 쪽이 먼저 반영했든 재시작 뒤 `buy1`을 한 번만 공개하며 예약은 52, 지급액은 23이다. 원래 `buy1`을 확인해도 추가 판단은 없다. `buy2`를 따로 확인한 뒤 예약은 39, 지급액은 36이며 이때 정산할 수 있다.

```sh
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_account_resources.py tests/runtime/test_dispatch.py tests/runtime/test_dispatch_ordering.py tests/runtime/test_dispatch_mock.py tests/runtime/test_dispatch_path.py tests/runtime/test_ready_dispatch.py tests/runtime/test_placement.py
cabal test all --test-show-details=direct
```

## M52

- [#2259](https://github.com/hyophyop/qmtl/issues/2259) 월드 운영자가 `portfolio`의 `allocation`에 계획·승인·적용을 순서대로 기록한다. 정책의 목표 총량, 계정 의무, 원천과 두 기준 버전을 대조한다. P를 적용해 한도를 6에서 3으로 줄여도 예약 4를 보존한다. 취소 중 1개가 체결되고 잔량 취소를 확정한 후 Q가 한도를 6으로 바꾼다. 과거 요청을 재시도하면 당시 증빙과 최신 계정 16을 구분한다. 두 모드에서 승인 직후 월드를 다시 시작했다. 손상된 저장 형식과 지문, 같은 요청의 다른 내용은 거부했다.
- [#2260](https://github.com/hyophyop/qmtl/issues/2260) 계획·승인·적용 각각에서 단위와 귀속 규칙 등 스키마 아홉 필드를 하나씩 바꿨다. 공동 주문의 잔여 6개에서 취소 대기 중 두 조각으로 도달할 수 있는 28가지 조합의 원래 귀속을 대조했다. 외부 미배분 수수료 정정 1은 순자산을 1만큼 줄이고 A·B와 공통 비용을 보존했다. 16가지 자본·지연·매도 가격에서 각각 다섯 경로의 손익, 낙폭, 초과 시간, 기회 누락과 한계 기여를 따로 검산했다.
- 승인된 계획을 불변 값으로 보관해 적용 때 계획과 승인을 재작성하지 않는다. 버전 재확인은 유지한다. 단순화 전후 4,955개 합성 이력의 성공·거절 응답이 바이트 단위로 일치했다. 11건의 기록에서 원래 입력과 결과를 대조한 뒤 같은 요청을 다시 읽으면 커널 왕복이 1회에서 0회로 줄었다. 이 사례의 전체 재생은 줄바꿈 포함 3,270 + 2,475바이트다. 운영자와 월드 사이의 전송 및 저장소 검사는 남는다. 이 실습은 계정 한 개와 두 전략의 유한 이력이며 외부 주문이나 실측이 없다.

### 최대분산과 기존 정책의 비교

[#2273](https://github.com/hyophyop/qmtl/issues/2273)의 [입력과 제약](../architecture/portfolio.md)은 월드 운영자가 고른다. `maximum_diversification.json`의 `input.sample`을 `portfolio`의 `diversification`에 보내면 계정을 바꾸지 않고 두 단계의 수치를 읽을 수 있다. `continuous`는 연속 해이고 `assigned`는 한도 단위로 반올림한 결과다. `allocation@2` 기록에서 승인 직후 월드를 재기동해 적용했다. 첫 전략의 한도가 350에서 270으로 줄었을 때 예약 320과 초과 50은 그대로 남았다. 15가 체결되고 취소가 확정된 뒤에만 미결 잔량이 사라졌다. 두 번째 계획을 적용한 뒤 첫 요청의 재시도는 당시 영수증을 돌려주고 최신 한도를 바꾸지 않았다.

[이전 비중 설계 초안](https://github.com/hyophyop/qmtl/blob/1fd37df7ac6ca0896abfd1a915040ff009acbb77/docs/ko/design/icebox/world_strategy_weighting_v1.5_design.md)의 추정기와 배분 규칙을 구분했다. 표본 공분산은 고정한 입력에서 직접 검산할 수 있다. EWMA와 Ledoit–Wolf는 각각 관측 가중치와 축소 대상을 달리하는 추정기 후보다. 위험 기여를 맞추는 정책과 군집 기반 배분은 별도 목표로 남겼다. 이번 정책은 분산비율만 최적화한다. 초안의 양방향 비중 변화량을 편도 단위로 바꿨고, 제약 검산 뒤 비중을 다시 평활하지 않는다.

- 서로 대칭인 12개 관측에서 비용 후 변동성 제곱은 모두 20/11이다. 같은 변동성에서 분산비율을 최대화하려면 분산을 최소화한다. A와 B의 비중을 각각 x, C를 1−2x로 두면 정규화한 분산은 `7x² − 3.6x + 1`이다. 해는 `(9/35, 9/35, 17/35)`이고 C를 40%로 제한하면 `(0.3, 0.3, 0.4)`다. 1/210 간격의 독립 탐색이 두 해와 일치했다. 별도로 제약 영역의 내부와 각 경계에서 최솟값을 직접 구한 384건에서 최적해 208개와 실행 불가 176개가 일치했다. 균등·역변동성은 각각 350단위씩 배정했고 최대분산은 270·270·510을 배정했다.
- 16개 독립 전략 중 절반의 상한이 동시에 걸린 경우, 모든 제약과 음수가 아닌 승수를 확인하면 탐색을 끝낸다. 10개에서 검토한 지점이 326개에서 6개로 줄었고 기존 한도 512개를 넘던 16개 사례는 9개로 풀렸다. 상한·회전·상관을 바꾼 1,800건에서 두 방식의 응답은 884,297바이트 모두 일치했다. 기존 두 전략 배분의 4,955개 이력도 그대로였다. 실제 네트워크 지연이나 적체를 측정하지 않았다.

[봉인한 후속 12구간](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/diversification_forward.json)에서는 A·C만 사용했다. 구간마다 1,060,500센트에서 시작해 양방향 비용을 총 252,000센트 차감했다. 두 정책의 최초 조정 이후 한도 변경은 0회였다.

| 정책 | A·C 한도 | 최초 이동량 | 비용 후 손익(센트) | 순손익 표본분산(센트²) | 최대 낙폭(센트) |
| --- | --- | --- | --- | --- | --- |
| 기존 우선순위 | 900·150 | 375 | +20,100 | 19,621,342,500/11 | 148,950 |
| 최대분산 | 525·525 | 0 | −13,650 | 20,401,670,625/11 | 190,050 |

이 경로에서 최대분산은 최초 이동량만 줄였고 손실과 더 큰 낙폭을 기록했다. 각 전략을 뺀 뒤 현금을 보존하거나 남은 전략에 재배정한 결과도 독립 합계와 일치했다. 후속 구간은 합성이며 손익은 기록 실습의 결과다. 기본 정책과 실제 운용 권한은 바뀌지 않는다.

### 운영자가 배치와 배분의 근거를 기록할 때

[#2277](https://github.com/hyophyop/qmtl/issues/2277)의 [독립 대조군](services.md)에서 배치 심사 20,491바이트와 16개 전략의 계획 11,211바이트(32구간)·86,829바이트(256구간)는 계산할 수 있었지만 운영자가 기록할 수 없었다. 제어 사건의 한도를 모든 근거에 적용한 것이 원인이었다. 두 모드에서 256구간 계획을 기록하고 월드를 재시작했다. 별도 승인 없이는 적용할 수 없었다. 승인 후에는 8개 전략에 50씩, 나머지에 150씩 배정하고 첫 전략의 초과분 270과 기존 예약 320을 보존했다. 재시도한 요청은 같은 영수증을 돌려줬다.

배치의 경우 DAG 소유자를 재시작한 뒤 적격 후보 64개 중 C의 적체가 남은 한 개만 제외했다. 소비자별 관측을 384개로 늘린 별도 심사 두 건은 각각 1,163,787바이트, 1,163,785바이트다. 두 번째 심사를 합쳐 재생하면 2 MiB를 넘는다. 요청 자체가 너무 클 때와 합친 뒤에만 클 때 모두 마지막 발행 상태가 유지됐고 같은 요청 키로 후보를 줄여 다시 기록할 수 있었다. 표본을 복사하지 않고 지문 계산에 순서대로 넘기도록 바꿨다. 기존 계산식과 대조한 264건의 저널 지문이 일치했다.

```sh
cabal test all --test-show-details=direct
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.diversification_comparison
uv run --locked python -m pytest -q -W error tests/runtime/test_diversification.py tests/runtime/test_diversification_optimum.py
uv run --locked python -m pytest -q -W error tests/runtime/test_allocation_series.py tests/runtime/test_world_book.py tests/runtime/test_contribution.py tests/runtime/test_portfolio_service.py tests/runtime/test_rebalancing.py tests/runtime/test_observation_vector.py tests/runtime/test_placement_handoff.py tests/runtime/test_subscriptions.py
```

## M53

- [#2261](https://github.com/hyophyop/qmtl/issues/2261) [거래·호가창을 재생](../contracts/market_data.md)하면 거래 7, 9, 8이 검사 순서로 남는다. 아래 입력은 처음 일곱 행에서 48번까지 연결한다. 호가 수량은 절대량이며 늦은 연결 범위는 원래 수신 위치를 유지한다. 다섯 구간의 모든 120가지 순서, 같은 끝의 다른 묶음, 스냅샷 재요청, 교차, 충돌과 복구 한도를 대조했다. 연결된 구간 밖의 깊이나 거래 이력의 연속성은 입증할 수 없다.
- [#2262](https://github.com/hyophyop/qmtl/issues/2262) DAG 운영자의 `path_handoff`는 [기록된 경로](../architecture/network.md)만 교체한다. 준비 중과 전환 직후에는 일곱 자리를 유지하고 5번이 닫히면 여섯 자리다. 최초 선택에서 빠진 7번의 1세대는 재사용할 수 없다. 2세대의 동일한 첫 유효본으로 경로가 바뀌어도 41번은 1,015µs에 만료된다. 두 모드에서 준비·전환·종료 직후 재시작했다. 실행기 원장은 불명확한 원주문의 수량 5개를 예약한 채 대사를 요구했고 재발행 없이 늦은 체결을 반영했다. 운영자 전용 명령 분류를 서비스와 처리기가 공유한다.
- 공백을 메울 때마다 후보 목록을 모두 훑던 처리를 범위 시작점 순서와 검사 순번 우선순위 큐로 바꿨다. 역순 1,024건에서 마지막 공백을 메울 때 기존 순차 검색은 후보 524,800건을 확인했다. 변경 후 각 구간을 한 번씩 큐에 넣고 꺼낸다. 큐 변경만으로는 재생 2,906건의 응답이 모두 같았다. 반복 초과 때의 복구 기준을 바로잡은 뒤에는 2,162건이 바이트 단위로 같고 744건의 1,304단계에서 복구 하한만 달라졌다. 52까지 손상된 뒤 45까지의 정보로 다시 넘쳐도 45와 51은 보류하고 52에서 재개한다. 빈 거래 입력의 사용 불가 판정은 별도로 검사했다. 시세와 경로 기록 모두 실제 연결, 외부 실측, 실주문 없이 확인했다.

[운영자 기록 한도](services.md)를 통합하며 경로 교체의 내부 재생도 검사했다. 각 8 KiB인 잘못된 호가 256건은 어느 것도 선택되지 않는다. 이때 설정을 합치면 한 전송 메시지를 넘지만, 이 경로는 커널 호출 없이 DAG 소유자가 처리한다. 256번째 기록에 `message_limit`이 발생하던 문제를 수정했다. 257번째는 `buffer_limit`으로 거절하고 재시작 뒤 256번째 상태를 복구했다.

```sh
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/runtime/test_market_recovery.py tests/runtime/test_path_handoff.py
uv run --locked python - <<'PY' | uv run --locked python -m qmtl_runtime.market_recovery
import json
from scripts.dispatch_cases import case
source, _ = case('market_recovery')
print(json.dumps(dict(**source['scope'], channel='depth', rows=source['depth'][:7])))
PY
```

## M54

- [#2263](https://github.com/hyophyop/qmtl/issues/2263) 두 SDK의 [입력별 정렬](../architecture/sdk.md)에서 X 호가가 판단을 시작한다. 같은 발생 시각의 Y가 없거나 X의 완료 봉이 늦으면 그 입력을 읽은 식만 보류한다. 전용 상태와 `buy`, 다섯 출력은 같은 이전 상태를 읽는다. 1행은 준비 중이고 X 42번이 3행에서 처음 유효하다. 5행에는 60,000ms 봉이 없고, 14행에는 취소가 진행 중이다. `basis`의 뺄셈만 바꾼 두 실행은 처음에 모든 차이 위치가 비어 있었다. 출력도 대조하도록 고쳐 두 SDK의 동기·비동기 조회가 3행의 3틱과 −3틱을 가리킨다. 전용 상태와 명령은 같다.
- [#2264](https://github.com/hyophyop/qmtl/issues/2264) [설치판 사례](../contracts/strategy_authoring.md)에서 두 언어의 선언, 11개 잘못된 연결의 거부 위치, 기능 누락 시 제출 보류, 로컬과 작업자 배치의 18행을 대조한다. 1행과 3행 뒤에 DAG를 각각 중단하고 다른 언어로 같은 영수증부터 복구했다. O8의 늦은 체결과 C9의 취소 확정으로 예약은 2→1→0이다. 같은 체결을 다시 받아도 수량은 줄지 않는다. 미준비 입력이 있는 심사는 평가 실패이고 준비된 변형은 후보에 그친다.
- 내부 입력 검사에서 같은 불변 식을 가리키는 쓰기와 출력은 한 번만 순회한다. 짝을 이룬 733개 입력의 정규 선언 또는 오류와 공개 순회 개수가 같았다. 아래 32개 쓰기와 32개 출력의 사례에서 내부 방문은 32,705회에서 512회로 줄었다. 공개 순회는 32,705회, 전송할 선언은 393,911바이트로 그대로다. 이는 작성 중 연산 수이며 실제 처리 기한의 근거로 쓰지 않는다.

[출력 선언](../architecture/sdk.md)은 복구와 두 실행의 비교에서도 같은 형식이어야 한다. `[이름, 단위, 식]` 배열의 자리에 키가 `basis`, `ticks`, `z`인 객체를 넣자 Python은 키를 차례로 읽어 두 검사에서 잘못 받아들였다. 선언의 형식을 확인한 뒤 두 언어 모두 잘못된 접수증을 거절한다. 원본은 그대로 읽는다. Python에서 1~32개 출력과 단위 세 가지를 순환한 정상 사례 96개를 대조했다. 각 위치를 한 번씩 객체로 바꾼 1,584건은 모두 거절됐다.

첫 판단 차이가 비면 두 SDK 모두 출력 선언 검사를 건너뛰었다. 비교 결과를 읽을 때 양쪽 접수증에서 출력 목록을 한 번씩 파싱한다. 빈 접두 구간, 같은 실행의 전체 결과, 다른 입력의 비교에서 왼쪽과 오른쪽에 각각 여섯 가지 잘못된 선언을 넣은 36건을 언어별로 거부했다. 차이가 있는 경우에도 선언을 다시 파싱하지 않는다.

출력 1~32개와 세 단위의 순환을 조합한 96가지에 첫 판단 차이가 있는 비교까지 네 가지 응답을 적용했다. Python에서 정상 384건은 유지됐다. 각 접수증에서 선언 하나를 같은 키 순서의 객체로 바꾼 12,672건 중 9,504건이 이전에 잘못 통과했고 수정 뒤 모두 거절됐다. 정상 응답 한 건당 출력 선언 검사는 최대 64개다. 재생이나 서비스 호출은 추가하지 않았다.

첫 판단이 없는 접수증은 비교를 시작하기 전에도 검사가 필요하다. 별도 세션에서 평가와 모사를 요청 ID로 조회했다. 접수 단계에 잘못된 목록을 여섯 가지로 바꾸자 네 경로에서 각각 12건을 잘못 허용했다. 조회와 복구가 같은 선언 검사를 쓰도록 바꿨다. 다른 판본과 연산 종류, 33개 출력도 추가해 접수 직후와 완료 뒤에 대조했다. Python과 Rust의 동기·비동기 조회에서 각각 잘못된 응답 40건을 거절하고 정상 응답 12건을 읽었다. 출력이 없는 이전 전략과 거절 직후의 재조회도 포함한다. 한 응답에서 행 수와 관계없이 출력 목록을 한 번 읽는다. Python에서 선언 1~32개와 세 단위의 순서를 바꾼 정상 접수증 192건도 모두 읽었다. 한 곳의 형식·이름·단위를 바꾼 19,008건과 이름을 중복시킨 3,162건은 거절했다.

등록한 `desk.half_edge`를 명명된 출력에만 쓰면 Rust가 계획에서 누락된 연산으로 취급했다. [연산을 확인하는 순서](../architecture/sdk.md#strategy-features)에 출력 식을 포함한 뒤 두 SDK 모두 `/decision/outputs/0/2`에서 명세를 한 번 결합한다. 3·5·11·14행의 3·−1·2·3틱은 1·−1·1·1틱이다. 미준비인 행에 호출이 없다. 선택되지 않은 가지의 등록 연산도 계획에서 확인하고 누락·순서 변경·중복을 거절한다.

```sh
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/test_aligned_outputs_contract.py tests/runtime/test_aligned_outputs.py
cargo test --locked --manifest-path rust/qmtl-sdk/Cargo.toml --lib -- equal_decisions_still_require pending_receipts_check bindings_follow_first_use
bash scripts/check_install.sh
uv run --locked python - <<'PY'
from qmtl import full, on, quote, state, ticks
x = quote("X")
g = x.bid >= ticks(4)
for _ in range(7):
    g = g & g
r = on(x)
for i in range(32):
    r = r.update(state("state" + str(i), False), g).observe("value" + str(i), g)
p = r.emit(full())
print(sum(1 for _ in p.expressions()), sum(1 for _ in p._walk(for_validation=True)), len(p.export()))
PY
```

## M55

- [#2265](https://github.com/hyophyop/qmtl/issues/2265) 기록 전용 [행동별 한도](../architecture/execution.md)를 같은 원장의 배정 7, 보유 2, 예약 3으로 확인했다. 남은 노출은 2다. 1개가 체결돼도 잔량은 2이고 취소가 확정되어야 3이 된다. 위험을 줄일 때는 원래 주문의 미결 수량을 확인한다. 각 행동의 마지막 시각과 그 직후, 승인 만료, 통신·선행 근거·복구 조건을 따로 바꿔 월드의 판단과 실행기의 최종 거부를 대조했다. 1,024번째 사건이 처리되면 추가 노출을 막는다. 그 뒤에도 중단·적용 확인·대사는 모두 가능하다.
- [#2266](https://github.com/hyophyop/qmtl/issues/2266) [재평가](campaign.md)에서 22개 좌표의 누락, 공백, 역할·정책·모델·계좌 변경과 롤백을 구분했다. 원래 정책을 복원하고 월드를 재기동해도 기존 승인은 되살아나지 않는다. 재승인·재검증·활성화 뒤 적용과 대사를 마쳐도 기존 주문을 다시 내지 않는다. 전략·계좌·월드 중단이 겹쳐도 실행별 미결 1은 적용과 대사 뒤까지 남고 F8 통지를 받아야 0이 된다.
- 고정 시각에 1·16·64개 사건을 누적해 상태·재전달·변경 거부·이전 순번 거부·최종 이력 지문을 대조했다. 330개 결과가 같았다. 64건 사례에서 마지막 새 사건의 커널 호출은 3회에서 2회, 요청·응답과 줄바꿈은 73,815바이트에서 49,470바이트로 줄었다. 매번 확인하는 과거 이력은 그대로 두고 이전 판정에 의존하지 않는 사전 조회를 생략했다. 외부 지연과 실거래는 확인하지 않았다.

- 양쪽 모드에서 활성화 전 공백·경로 부적격·미대사·권한 철회 중 승인을 요청했다. 조회와 거절 사유가 일치하고 판본과 근거는 그대로다. 처음에는 권한 철회가 두 모드 모두 `invalid_input`으로 가려졌다. 커널 응답에 `revoked`를 보존하고 새 관측과 재승인을 안내한다. 관측 복구와 재승인을 마쳐도 별도 활성화 전에는 노출하지 않는다.

연속성·경로 적격성·대사·권한의 16가지 조합을 적용하고 바로 다음 관측에서 모두 정상으로 돌렸다. 각 관측에서 네 행동, 시작·기한·기한 직후, 선행 입력·통신·복구의 여덟 조합을 확인했다. 3,072건 중 월드가 720건을 막았다. 허용된 2,352건 중 실행기가 2,028건을 더 막았고 324건이 두 검사를 통과했다. 권한 철회가 포함된 여덟 조합은 다음 관측이 정상이어도 재승인이 필요했다. 나머지 장애 일곱 조합은 재검증이 필요했다. 허용 결과는 기록용 판단이며 주문을 전송하지 않았다.

```sh
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/runtime/test_campaign{,_risk,_governance}.py
```

## M56

- [#2267](https://github.com/hyophyop/qmtl/issues/2267) [한 실행의 근거](../contracts/core_loop.md)를 자료 준비부터 중단 대사와 뒤늦은 체결까지 확인했다. 일곱 입력에서 이력 부족, 호가 공백, 규칙·빌드 변경, 재생만 허용된 경우를 구별한다. 모사에서 체결을 가정한 결과와 원장에 반영된 체결도 나눴다. 중단 대사 뒤 미결 주문 O8이 1개 남은 상태에서 F8을 받으면 보유는 1에서 2로 바뀌고 미결은 0이 된다.
- 처음에 Python 조회는 변형한 후보 근거 7개를 받아들였다. 이 문제를 고친 뒤에도 앞선 전달의 순서와 승인 대상을 바꾼 12개, 판정과 심사 범위가 다르거나 사건 당시 기한이 지난 12개를 각각 재현했다. 두 SDK가 앞선 결정의 적용·대사 순서, 재승인 한도, 심사 범위와 사건 시각을 확인한다. 중단은 승인 기한이 지나도 가능하다.
- 처음에는 Python과 Rust의 동기·비동기 조회가 각각 재기동 전후 상태 14개에서 만든 응답 97건 중 모순 51건을 거부했다. 정상 46건에는 요약이 없는 이전 형식과 승인 기한에 중단한 기록이 포함된다. 확인은 응답 안의 근거 사이에 모순이 있는지에 한정한다.
- M6과 M46의 보관 자료도 같은 SDK·모드·시나리오끼리 대조한다. 8개 조합 24개 실행의 판단 404행, 주문·상태가 같고 지연·철회 사례의 첫 차이는 22번째다. 이는 이전 빌드의 기록이며 새 빌드의 성능을 보증하지 않는다.
- [#2268](https://github.com/hyophyop/qmtl/issues/2268) 같은 정의와 요청 키로 로컬과 분산 모드에서 각각 두 프로젝트를 열었다. 제출 응답 마지막 바이트를 유실하고 게이트웨이를 재시작한 뒤 접수증을 다시 찾았다. 프로젝트 간 동시 조회, 분산 게스트 간 같은 실행 조회, 읽기 철회·복구, DAG·월드 재시작과 다른 언어에서 다시 열기까지 프로젝트당 접수 1건을 유지했다. 재제출·실주문은 0건이다.
- Python이 요약을 대조할 때 배열·객체·숫자·참거짓의 형식을 직접 확인한다. 아홉 단계와 값·필드 유무·키 순서를 바꾼 2,020건에서 기존 판정과 일치했다. 아홉 단계의 비교용 임시 JSON 인코딩은 18회 6,044바이트에서 0이 됐다. 실제 전송량, 시간, 처리 적체에 대한 측정은 포함하지 않는다.

- 새 조회에서 과거 승인·관측·전달과 실행 세대를 순서대로 한 번 읽는다. 관측 판본 역행, 철회 후 승인 생략, 시각과 역할 등 66건 중 처음에는 29건의 판정이 달랐다. 수정 후 정상 12건과 모순 54건을 구분했다. 커널 재호출이나 응답 필드 추가 없이 이력을 확인한다.
- 승인 전부터 대사 후까지 다섯 시점에 각 여섯 가지 관측을 두 번 넣었다. 정상 관측 추가 여부와 마지막 행동 일곱 가지를 조합한 2,520건에서 커널과 이력 검사가 일치했다. 사건 13,860개를 읽어 934건을 수용하고 1,586건을 거절했다. 1,024개 이후에는 중단과 그 적용·대사만 허용한다.
- 평가 결과와 요약을 함께 바꾼 모순 10건을 처음에는 모두 허용했다. 첫 수정에서 정상 호가 공백까지 읽지 못해, 이력 준비 후에도 평가가 중단될 수 있음을 [기대값](../contracts/core_loop.md)에 추가하고 고쳤다.

- 대사를 마친 실행의 마지막 관측에 보류가 있거나 일반 심사 이력이 가득 찼는데도 이전 활성 표시를 유지한 응답 9건을 두 SDK가 허용했다. 이제 기존 이력 순회에서 마지막 보류와 건수를 함께 확인한다. 관측 직후 360개 상태를 읽었고 그중 보류 상태 292개에서 활성 표시와 사유를 따로 바꾼 584건을 거부했다. 최종 설치판의 Python·Rust 동기·비동기 조회는 각각 162건에서 정상 62건을 읽고 모순 100건을 거부했다. 정상 범위에는 재검증·재승인을 각각 마친 기록과 일반 심사 사건 1,023개가 포함된다. 1,024개가 된 뒤에는 신규 노출을 허용하지 않으며 중단과 그 적용·대사는 가능하다.
- 같은 응답을 수정 전후 설치판에 보내자 각 경로에서 모순 9건만 거부로 바뀌고 나머지 153건의 판정은 유지됐다. 이 대조에서는 첫 재열기를 포함해 각각 조회 163회, 요청 9,143바이트와 응답 3,679,560바이트가 같았다. 별도 실행에서 생성한 응답의 크기는 달라질 수 있다.

- [#2280](https://github.com/hyophyop/qmtl/issues/2280) 두 언어에서 동시에 대조표를 바꿔도 과거의 규칙·분류·담당 이슈·설계·코드 경로가 원래 기록과 같아야 한다. 기존 검사에서 놓친 다섯 가지 변경과 오류를 확인하기 전 GitHub를 조회하던 경우를 재현해 고쳤다. [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_audit.json)로 순서와 문구만 바꿀 때, 단계와 로드맵을 함께 옮길 때, 보관본이 불완전할 때도 확인한다. Git 이력과 외부 명령이 없는 사본에서 원래 42건이 그대로 나왔다. 규칙을 교체하자 합계 출력 전에 거부했고 원복 후 같은 JSON을 받았다. 현재 상태는 보관본과 독립적으로 변할 수 있다.

- [#2267의 슬롯별 의무](../contracts/core_loop.md)에서 한 실행의 예약 키와 요약을 함께 바꾸면 원장에 남은 주문이 사라졌다. 두 SDK가 실행별 기록과 계좌의 연결을 기록 순서대로 대조한다. 활성화한 슬롯은 중단 후에도 남으며 대사가 끝나야 여유 배정량을 돌려준다. 네 슬롯이 같은 주문·체결·취소 이름을 쓰는 [두 단위 주문](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_lifecycle.json)에서 한 단위 체결 뒤에는 취소 확정 전까지 한 단위를 남긴다. 전량 체결 뒤 확정 통지를 받아도 수량을 다시 차감하지 않는다.
- 설치한 Python·Rust의 동기·비동기 경로마다 계좌 상태 18개에서 만든 응답 278건 중 정상 71건을 읽고 모순 207건을 거부했다. 원장·배정·기록을 바꾼 36종에 현재와 이전 요약을 각각 적용했다. 수정 전후에 같은 응답을 사용하면 경로마다 잘못 허용한 62건만 달라진다. 이때 재열기를 포함한 조회 296회와 요청 16,591바이트, 응답 4,467,684바이트는 같았고 기록을 바꾸거나 주문을 보내지 않았다.

```sh
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/runtime/test_campaign{,_sdk}.py tests/scripts/test_design_audit.py tests/scripts/test_campaign_evidence.py
uv run --locked python -m pytest -q -s -W error tests/runtime/test_campaign_risk.py tests/runtime/test_recording_summary.py
uv run --locked python -m scripts.roadmap_status --design-only --audit
bash scripts/check_install.sh
```
