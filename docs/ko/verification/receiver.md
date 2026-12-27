# M10 공개 시세 수신과 판단 지연

[여러 웹소켓 수신 계약](../contracts/market_data.md)을 Binance Spot 공개 `bookTicker`의 최신 스냅샷에 적용했다. **기본값은 경로 1개다.** 같은 사건을 여러 번 받으면 더 빨리 볼 기회가 생긴다. 판단을 기록하는 시간은 부하와 소비자에 따라 늘기도 한다. 자동 교체와 실전 주문은 제공하지 않는다.

## 두 SDK에서 시작하고 종료하기

[Python 예제](https://github.com/hyophyop/qmtl/blob/next/examples/python/market_data.py)와 [Rust 예제](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/market_data.rs)는 오프라인으로 실행할 수 있다. 설치한 패키지의 `local`과 `connect` 네 조합에서 단일 종목의 생략·1·4, 세 종목의 생략·1·4 × 3그룹을 차례로 접수했다. 요청 연결 수는 1·1·4·1·1·12, 활성 수는 모두 0이었다. 같은 종목과 판단에는 같은 그래프 ID를 얻고, 계획만 달리해 같은 요청 ID를 쓰면 충돌했다.

아래는 연 세션에서 공개 연결을 요청하는 부분이다. `resume` 직후 활성 수는 아직 0일 수 있다. `lookup`에서 그룹별 `paths`의 세대와 미달 사유, 각 종목의 `observable`과 만료를 확인한다. 읽기 권한, 유효 시세와 주문 권한은 따로 판단한다.

```python
from qmtl import Binance

plan = Binance.book_ticker("BTCUSDT", connections=2).latest(1_000_000, 1)
session.register_market(plan, request_id="btc-read")
try:
    session.resume("btc-read")
    status = session.lookup("btc-read")["progress"]
finally:
    session.unsubscribe("btc-read")
page = session.market_history("btc-read", symbol="BTCUSDT")["progress"]["trace"]["page"]
```

```rust
use qmtl::{Binance, Id, Reference};

let id = Id::parse("btc-read")?;
let by = Reference::Request(&id);
let plan = Binance::book_ticker("BTCUSDT").connections(2)?.latest(1_000_000, 1)?;
session.register_market(&id, &plan)?;
let status = session.resume(by).and_then(|_| session.lookup(by));
session.unsubscribe(by)?;
let _latest = status?;
let history = session.market_history(by, "BTCUSDT", 64, None)?;
let page = &history.value()["progress"]["trace"]["page"];
```

두 예제를 같은 프로젝트에서 차례로 시험하려면 새 요청 ID를 쓴다. 의미 있는 관측을 기다릴 때는 [설치판 수신 시험](https://github.com/hyophyop/qmtl/blob/next/scripts/market_smoke.py)처럼 대기 시간을 제한한다. 실제 2경로 시험에서 1,764바이트, 선택 6건, 중복 4건, 옛 ID 2건을 보았다. 종료한 뒤 프로젝트를 다시 열어 첫 두 행에서 이어서 같은 지문의 12행을 읽었다. 다른 수집에서는 2경로 1,029바이트에서 선택 4건, 중복 3건을 받았다. 종료 후 Python과 Rust가 같은 프로젝트를 차례로 다시 열었다. Rust로 두 행씩 네 페이지를 읽어 Python이 받은 8행의 내용·순서·지문과 대조했다. 종료한 요청은 다시 연결되지 않았다.

## 관측의 경계와 복구

- [공개 스트림](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md)의 종목과 갱신 ID를 가격·수량과 함께 검사한다. 검증을 마친 첫 복사본이 이긴다. 늦은 사본은 수명을 연장하지 않는다. 원천 시각이 없는 호가에서는 거래소 발생 시각이나 전송 지연을 역산하지 않는다. 거래와 증분 호가는 [채널별 독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_data.json)까지 시험했다. 실시간 `trade`·`depth`와 `bookTicker`의 매 변경 판단 요청은 거부한다.
- 그룹은 종목·복제 수·기한·공개 읽기 권한 세대가 일치할 때 공유한다. 판단의 기준값, 확정 위치와 큐는 소비자별이다. 권한을 재검사하며 철회한 소비자만 떼어 낸다. 과거 접근 권한은 새 조회의 권한을 대신할 수 없다. 같은 IP의 다른 프로세스를 포함한 연결 예산은 운영자가 확인해야 한다. 한 프로젝트는 300초 동안 최대 240회 접속을 시도한다. 수용량은 존재하는 거래 종목의 보장이 아니다.
- 소켓 읽기가 끝나면 종료 응답 전에도 경로를 퇴역시킨다. 전부 끊기면 더 새로운 독립 스냅샷까지 보류한다. 256개 대기 한도에 도달하면 실제로 생략한 범위와 수를 보존한다. [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_receiver.json)에서 47·49·52번을 생략한 뒤 57번으로 다시 관측한다. 내용 충돌과 원천 세션 변경은 자동으로 풀지 않는다. 이미 적용된 판단은 유지한다.
- DAG 소유자가 SQLite WAL과 FULL 동기화로 선택과 적용의 확정 경계를 나눈다. 추가 입력을 기다리지 않고 대기 중인 선택을 한 번에 최대 64개씩 처리한다. 선택만 확정된 경우 남은 입력을 원래의 수신 시각과 만료로 적용한다. 적용도 확정된 경우 다시 판단하지 않는다. 손상·누락·등록 유실은 `recovery_required`로 보류한다. 저장 장치와 독립 근거를 함께 잃은 경우는 시험 밖이다.
- `market_history`의 `rows`는 `pick`·`apply`·`hold` 행이다. `next`를 다음 호출의 `cursor`로 넘겨 같은 끝 순번과 지문까지 읽는다. 페이지로 읽은 행은 실행 중 원본 경쟁을 반복하지 않는다. `lookup`은 현재 위치, `trace`는 최근 근거를 확인하는 별도 조회다. 긴 이력에서 전체 재생은 길이에 비례한다. 6만 행이 확정된 임시 프로젝트의 64행 조회 세 번은 서비스 내부에서 766.8·761.0·769.6ms에서 1.10·0.71·0.99ms로 줄었다. 같은 내용 지문에서 측정한 단일 호스트 사례다. 전체 검증을 수반한 `trace`는 약 803ms였다.

### 저장 장애 뒤 확인할 순서

1. `lookup`에서 종목의 `state`·`hold`·`pending`을 확인한다. 수신기가 쓰기 실패를 보고한 상태에서 `resume`·`unsubscribe`를 부르면 해당 소비자의 연결만 분리하고 `recovery_required`와 종목·미확인 시작 위치를 반환한다. 끝이 비어 있으면 미확인 건수를 추측하지 않는다. `market_history`에서 실제로 남은 행을 확인한다.
2. 장애를 해소한 뒤 `resume` 또는 `unsubscribe`를 다시 요청한다. 이미 확정한 선택은 같은 실행 아티팩트와 현재 읽기 권한을 확인해 남은 적용만 마친다. 저장에 실패한 원본은 재구성할 수 없다. 재개 시 같은 원천의 새 스냅샷을 기다린다. 아직 적용되지 않은 선택이나 손상된 근거를 남긴 채 종료 성공으로 기록하지 않는다.
3. [저장과 종료 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_market_host.py)에서 41번을 적용하고 42번 선택 뒤 중단했다. 재시작 후 바로 종료해도 적용 순서는 41·42다. [이력 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_market_store.py)에서는 52번까지 생략한 뒤 연결 단절·재시작·권한 변경이 와도 47·49·52번은 재적용할 수 없다. 마지막 보류 사유와 생략 끝 위치는 독립적이다.

## 공개 경로 8개 동시 수신

[사전 조건](https://github.com/hyophyop/qmtl/blob/0f5012b40fef323ca530956c2b3e6ece93275b84/verification/m10-receiver/protocol.json)대로 2026-12-27 04:59:40~05:02:40 UTC에 동일 호스트에서 5초 준비 후 180초간 수집했다. Darwin 25.5.0 arm64, 논리 CPU 10개, Python 3.11.18, SQLite 3.55.0을 썼다. 코어 고정은 하지 않았다. [원본](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/public.json.gz)에는 113,616프레임, 애플리케이션 16,619,496바이트가 있다. 14,202건 모두 8경로에 도착했다. BTCUSDT 8,128건, ETHUSDT 4,379건, SOLUSDT 1,695건이다. 한쪽만 도착하거나 충돌한 사건, 단절은 없었다. 이 세션 밖의 가용성은 알 수 없다.

1번 경로의 수신에서 각 집합의 채택본 수신을 뺀 값이다. 양수가 빠른 수신이다. 이 표본에서는 최초 유효 수신과 채택본 수신이 일치했다. 합성 Q41에서는 각각 0과 −2μs로 달라진다. 기록한 처리 순서를 유지하고 뒤 번호 경로만 하나씩 제외했다. 시간은 모두 μs다.

| 경로 | 앞선 수신 건수 | 수신 이득 p50 / p99 / p99.9 | 검증 완료까지 뺀 이득 p50 | 검증 후 음수 건수 |
| --- | ---: | ---: | ---: | ---: |
| 1 | 0 | 0 / 0 / 0 | −9 | 14,202 |
| 1~2 | 10,792 | 70 / 3,522 / 4,705 | 54 | 3,410 |
| 1~4 | 11,939 | 113 / 5,796 / 9,008 | 97 | 2,263 |
| 1~8 | 13,495 | 1,078 / 8,884 / 14,928 | 1,057 | 707 |

[경로별 결과](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/public.json)에서 6번이 6,232건을 이겼다. 복제 수 효과에는 이 경로를 포함한 효과도 들어간다. 프레임이 프로세스에 전달된 직후의 단조 시계를 썼다. NIC·TLS 비용과 경로별 호스트 처리 비용을 이 비교로 분리할 수 없다.

## 수신기 개선 전후

[아홉 번의 실행](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/iterations.json.gz)은 초기판, 연결 풀, 열 순서로 저장, 같은 바이트의 파싱 재사용, 단일 쓰기 연결을 차례로 시험한 뒤 마지막·초기·초기·마지막 순으로 두 번씩 추가한 기록이다. 각 실행은 정상·집중 × 1·8경로다. 중간 세 후보는 한 번씩만 시험했다. 최초와 마지막의 세 번씩을 합쳤다. 단위는 ms이며 CPU와 본문 바이트는 3회 합계다.

| 조건 | 기록 p50 | 기록 p99 | 기록 5ms 초과 | 호스트 CPU | 저장 본문 바이트 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 정상 1 | 3.247→2.440 | 10.828→14.665 | 117→71 / 600 | 739→483 | 240,639→131,439 |
| 정상 8 | 2.184→1.651 | 9.576→13.782 | 47→21 / 600 | 990→588 | 241,143→131,943 |
| 집중 1 | 14.851→9.068 | 48.078→24.836 | 272→273 / 420 | 310→202 | 168,366→91,926 |
| 집중 8 | 16.309→13.650 | 49.962→27.075 | 248→240 / 420 | 388→248 | 168,603→92,163 |

[초기판](https://github.com/hyophyop/qmtl/commit/fa21ccd0977c9a170936fa3080e9e2542f40439e)과 [선정판](https://github.com/hyophyop/qmtl/commit/32f63655)에서 동일 조건의 수신 바이트와 판단 파일 크기는 같았다. 정상 1경로의 세 번 합계는 각각 87,714와 23,724바이트다. 저장할 때만 반복되는 필드명을 생략하고 기존 형식도 읽는다. 복수 경로의 동일 바이트는 다시 파싱하지 않아도 세대·세션·순서를 매번 확인한다. 한 쓰기 연결에서 DB 갱신과 확정만 직렬화한다. CPU, 본문 크기와 중앙값이 줄어 이 구성을 유지했다. 정상 p99와 집중 1경로의 기한 초과는 악화됐다. 이 대조를 뒤의 전체 행렬과 합산하지 않는다.

## 처리 시험과 판정 기준

[처리판 cb3242c9](https://github.com/hyophyop/qmtl/commit/cb3242c9ba716613d22cde59273e9fbd22bf4da5)에서 같은 호스트와 입력으로 3회씩 순서를 바꿔 재생했다. 공개 수신에서 8개 경로에 공통인 첫 증가 ID들을 골라 세 종목을 번갈아 제시했다. 최초 수신에 대한 복사본별 지연과 경로별 FIFO를 유지했다. 연결은 모사하고 경로 수만큼 실제 파싱·선택·기록을 수행했다. [원래 부하](replay.md)의 50ms 간격 200건, 80건 동시 유입 후 정상률 60건을 사용했다. 단절은 정상 부하에서 0부터 세어 40~59번의 1번 경로와 120~124번의 모든 경로를 제외했다. 다시 여는 슬롯은 세대를 바꾼다.

- 1·2·4·8경로의 순서는 1248, 8421, 4182다. 종목 분산, 두 소비자의 공유, 고정 대비 교체를 별도 대조했다. BTC 집중 대조에서는 첫 80건 중 26번에 ETH, 53번에 SOL, 나머지 78건에 BTC를 넣었다. 이후 각 종목의 다음 ID부터 정상률을 재개했다.
- [교체 시험을 정정한 이유](https://github.com/hyophyop/qmtl/blob/6b312f52579944ea6bad55a005b2ffb4baf6eb7d/verification/m10-receiver/replay-v2.json)는 첫 설계가 미구독 경로의 수신 시각을 점수에 섞었고, 동시 유입에서 처음 40쌍을 보기 전에 경로를 교체했기 때문이다. [이전 행렬](https://github.com/hyophyop/qmtl/tree/a66e8935/verification/m10-receiver)은 채택 근거에서 제외했다. 새 비교는 1·2번만으로 각 쌍의 빠른 수신부터 잰 지연의 중앙값 55·0μs를 얻었다. 둘 다 처음 40건을 본 뒤 1번을 퇴역시킨다. 동시 유입에서 가장 이른 교체는 3,647μs다. 미리 정한 3번의 관측 개통 시간 321,745μs를 기다린 뒤 새 입력만 받는다. 이 재생으로 미래 경로의 품질을 예측할 수는 없다.
- 공통 기준 시점은 각 입력의 원래 예정 시각이다. 대기 지연을 숨기지 않고 실제 수신, 선택, 적용, 판단 완료, 확정과 파일 쓰기를 분리했다. TTL은 1초, 기준은 1bp다. 판단은 `spreadBps@1`이고 기록은 매번 버퍼 없이 파일에 쓴다. [기준](replay.md)의 5ms를 판단 완료와 파일 기록에 각각 대조했다. 선택부터 적용까지 5ms, 정상률 복귀 후 집중 입력의 마지막 기록까지 1초를 따로 검사했다. 대기에는 선택의 영속 기록 비용이 들어간다. 분류당 10,000건 미만에서는 p99.9를 싣지 않는다.
- **모의 명령은 별도 비용 대조다.** A의 입력 중 0번부터 매 20번째 가용 대상에서 판단 파일 쓰기 직후 [M9](dispatch.md) 합성 X 계정의 사전 승인된 고정 사례를 실행했다. 시세 적용·예약·신규 시도와 331바이트 파일 쓰기까지 잰다. 공개 호가의 매매 의사나 계정 권한을 만들지 않는다. 원래 예정 시각부터 최종 파일 쓰기까지 5ms를 검사한다. 실제 주문·체결·거래소 응답은 없다.
- CPU는 호스트 프로세스의 스레드를 포함하며 별도 Haskell 프로세스는 제외한다. 기록과 계측은 포함하고 시작 준비와 종료 후 재검산은 제외했다. 바이트 수는 애플리케이션 본문이며 디스크 파일 크기나 회선 사용량과 다르다. 동일 장비에서 순차 실행했다. 실행 간 스케줄링·디스크 변동과 다른 부하는 완전히 통제할 수 없다.

## 기한과 경로 수

2026-12-27 05:30:57~05:39:22 UTC에 22조건을 66회 실행했다. [전체 집계](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/observed.json)의 `matrix.cohorts`에서 종목별 대기, 단계별 소요와 누적 지연을 확인할 수 있다. 아래는 단일 독자, 한 그룹이다. 시간은 ms, CPU와 수신 바이트는 세 번의 합계다. 각 p99의 원인이 되는 사건은 다를 수 있다.

| 부하와 경로 | 수신 / 선택 / 적용 / 판단 p99 | 기록 p50 / p99 | 기록 초과 / 필수 | 대기 초과 | 모의 명령 p99 | CPU | 수신 바이트 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 정상 1 | 5.802 / 5.849 / 8.301 / 8.315 | 2.528 / 8.666 | 61 / 600 | 4 | 28.526 | 625 | 87,714 |
| 정상 2 | 4.987 / 5.045 / 6.991 / 7.006 | 1.981 / 9.883 | 36 / 600 | 6 | 19.708 | 519 | 175,428 |
| 정상 4 | 4.633 / 4.728 / 6.711 / 6.736 | 2.155 / 8.014 | 39 / 600 | 3 | 17.971 | 643 | 350,856 |
| 정상 8 | 2.891 / 3.020 / 6.474 / 6.504 | 1.662 / 7.443 | 10 / 600 | 5 | 16.132 | 613 | 701,712 |
| 집중 1 | 5.075 / 5.168 / 21.116 / 21.117 | 11.503 / 24.015 | 255 / 420 | 88 | 39.955 | 274 | 61,443 |
| 집중 2 | 5.200 / 5.469 / 13.485 / 13.485 | 12.004 / 22.234 | 255 / 420 | 150 | 43.952 | 263 | 122,886 |
| 집중 4 | 10.104 / 10.214 / 14.307 / 14.308 | 13.686 / 16.811 | 278 / 420 | 146 | 32.588 | 368 | 245,772 |
| 집중 8 | 4.499 / 4.506 / 68.093 / 68.096 | 9.753 / 73.572 | 229 / 420 | 211 | 90.422 | 322 | 491,544 |
| 단절 1 | 6.084 / 6.143 / 7.223 / 7.234 | 2.604 / 7.594 | 54 / 525 | 0 | 17.344 | 623 | 76,749 |
| 단절 2 | 5.397 / 5.444 / 6.202 / 6.224 | 2.053 / 6.806 | 25 / 585 | 3 | 16.266 | 498 | 162,267 |
| 단절 4 | 4.633 / 4.692 / 5.586 / 5.600 | 2.390 / 6.784 | 32 / 585 | 0 | 25.314 | 680 | 333,303 |
| 단절 8 | 2.136 / 2.335 / 4.176 / 4.191 | 1.720 / 5.118 | 6 / 585 | 0 | 13.786 | 788 | 675,375 |

- **정합성** — 분산·공유 등 대조군까지 예정 13,440건에서 단절로 수신 불가한 120건을 뺐다. 13,320건을 한 번씩 기록했다. 누락·중복·만료는 0건이다. 한 경로의 수신 불가 75건은 복수 경로에서 각각 15건으로 줄었다. 이 결과로 모든 원천 변경의 연속성을 판단할 수 없다.
- **적체** — 선택부터 적용까지 1,871건이 5ms를 넘었다. 모든 큐가 비었고 집중 입력은 정상률 복귀 후 최장 23.597ms 안에 기록됐다. 1초 회복 기준을 넘긴 경우는 없었다.
- **기한** — 판단 3,210건, 기록 3,535건이 각각 5ms를 넘었다. 별도 모의 명령은 예정 570건 중 15건이 수신 불가였다. 555건을 한 번씩 썼고 모두 늦었다. 정상 8경로도 기록에서 10번 늦었다. 기한 초과 허용률이 0이면 모든 구성에서 지원을 보류한다.
- **최초 차이** — `matrix.comparisons.normal-1-2.first_new_late`에서 첫 반복 0번은 2경로가 2,439μs에 수신해 1경로의 2,658μs보다 빨랐다. 적용은 4,526 대 4,045μs, 파일 기록은 5,745 대 4,369μs로 뒤집혔다. 집중 1·8경로의 첫 역전은 첫 반복 3번이었다. 8경로가 688μs에 받아 58,722μs에 적용했다. 1경로는 2,812μs에 받아 5,078μs에 적용했다. 이 관측만으로 디스크와 스케줄링의 기여를 분리할 수 없다.

## 분산·공유·교체 선택

- **분산** — 4경로를 한 그룹에서 세 그룹으로 늘리면 연결은 4→12개다. 종목별로 여전히 네 복사본을 받는다. 집중 부하의 기록 기한 초과는 278→256건이었다. BTC 집중의 큐 정점은 두 구성 모두 BTC 78, ETH 1, SOL 1이었다. 최대 대기는 각각 10.108→9.923, 2.568→3.494, 4.418→3.132ms였다. 정상률 복귀 전 세 종목 모두 집중분을 기록했지만 BTC의 기록 p99는 15.583→20.116ms로 늘었다. 종목을 나눠도 같은 호스트와 저장 장치를 쓴다. 수용 한도를 만족하는 최소 그룹을 기본으로 둔다.
- **공유** — 두 독자의 정상 수신은 701,712→350,856바이트, CPU는 805→799ms였다. 양쪽 필수 입력 합계 1,200건 중 기록 초과는 65→75건이었다. 집중 수신은 491,544→245,772바이트로 줄었다. 기록 초과는 530→517건이지만 p99는 24.825→26.127ms였다. 일치하는 구독은 중복 수신 비용을 줄이기 위해 공유한다. 공유로 기한이 확보된다고 가정하지 않는다.
- **교체** — 점수 계산과 퇴역은 정상·집중에서 최대 57·39μs, 한 슬롯이 비는 시간은 최대 321.902·321.955ms였다. 고정 두 경로 대비 같은 사건의 기록 이득 중앙값은 정상 −44μs, 집중 +90μs였다. 정상 초과는 36→23건, 집중 초과는 255→267건이다. 모의 명령은 양쪽 모두 늦었다. 고정 경로를 유지하고 자동 교체를 채택하지 않았다.
- **경로 수** — 정상 8경로가 1경로보다 600건 중 470건을 더 일찍 기록했고 130건은 늦었다. 집중 8경로는 중앙값이 줄고 p99가 24.015→73.572ms로 늘었다. 같은 환경에서도 목적에 따라 선택이 달라진다. 사용자가 복제 수를 지정하지 않으면 1개로 시작하고, 특정 부하에서의 중앙값과 단절 중 가용성 이득을 위해 수신 비용을 감당할 때 명시적으로 늘린다.

## 설치판과 과거 기록의 검산

[새 설치판 검증](https://github.com/hyophyop/qmtl/issues/2174)은 [기존 제품 검증](product.md)의 실행 순서를 따른다. 보존한 형식 1은 그때의 설치 시험만 요구한다. 형식 2는 아래 결과와 함께 평가·수신 기대값 두 파일 및 양쪽 수신 예제의 지문을 요구한다. 필수 결과가 하나라도 없거나 같은 조합으로 중복되면 검산을 중지한다.

- Python과 Rust 각각에서 로컬과 접속으로 실행한다. 재생에 적용한 X 42번과 계정 평가에 사용한 X 60번을 구분한다. 평가 출처·잔고와 [평가 독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign_consistency.json)를 대조한다.
- 네 조합에 서버 모듈이 없는 Python 클라이언트 접속을 더한다. 각각 여섯 계획의 요청 수는 1·1·4·1·1·12다. 논리 그래프·활성 수·종료 결과를 대조하고 접속 세션 종료 후 기존 서비스 상태가 유지되는지 확인한다. 이 시험은 공개 시세를 구독하지 않는다.

[3e83e22f](https://github.com/hyophyop/qmtl/commit/3e83e22f99e8408ed749f298aee25e6395198119)의 [설치 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m10-receiver/installation)에는 단계별 기록 80개와 최초 실행 두 건이 있다. 설치판 네 조합과 캠페인 여덟 조합을 검산했다. 회복과 소유권 이전을 포함하며 실제 주문은 없다.

깨끗한 커밋에서 별도 경로에 새 기록을 만든다. 앞서 보존한 형식 1의 측정값은 갱신하지 않는다. 서로 다른 판본의 지연을 합치지 않는다.

```sh
uv run --locked python -m scripts.product_trial verify verification/m7-product
uv run --locked python -m scripts.product_trial verify verification/m10-receiver/installation
trial="$(mktemp -d)"
uv run --locked python -m scripts.product_trial capture "$trial/current"
uv run --locked python -m scripts.product_trial verify "$trial/current"
```

## 복구 수정 후 재측정

[복구 수정판](https://github.com/hyophyop/qmtl/commit/c6c5046e3aaf90ecfd087eae2c30d91fbdb1d988)에서도 같은 공개 입력과 교체 기준으로 22조건을 각 세 번 실행했다. [concurrent](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/concurrent.json.gz)는 같은 호스트의 다른 빌드와 겹쳤다. [confirmation](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/confirmation.json.gz)은 해당 빌드가 끝난 뒤에 따로 실행했다. 앞 표의 `matrix`와 합치지 않았다. 세 실행 모두 2026-12-27 UTC다.

| 실행과 시각 | 대기 초과 | 판단 초과 | 기록 초과 | 모의 명령 초과 / 555 | 최장 회복 ms | 정상 기록 p50 ms 1 / 8경로 | 집중 기록 p99 ms 1 / 8경로 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `matrix` 05:30:57–05:39:22 | 1,871 | 3,210 | 3,535 | 555 | 23.597 | 2.528 / 1.662 | 24.015 / 73.572 |
| `concurrent` 06:00:13–06:08:40 | 2,025 | 3,505 | 3,845 | 555 | 246.636 | 2.933 / 1.717 | 296.599 / 33.444 |
| `confirmation` 06:12:50–06:21:14 | 2,012 | 3,903 | 4,358 | 555 | 0.000 | 3.307 / 2.590 | 16.147 / 18.725 |

각 실행에서 예정 13,440건 중 단절 미수신은 120건, 필수 13,320건의 누락·중복·만료는 각각 0건이었다. 모든 큐가 비었고 1초 회복 기준을 지켰다. 모든 구성에서 기록 기한을 넘긴 사건은 있었다. 배경 부하를 강제로 통제하거나 CPU를 고정하지 않았으므로 실행 간 차이를 코드 한 곳의 효과로 단정할 수 없다.

동시 부하에서 집중 1경로의 두 번째 반복 77번은 4.634ms에 수신하고 4.641ms에 선택했다. 적용 190.904ms, 판단 190.905ms, 확정 271.700ms, 기록 296.636ms였다. 가장 긴 구간은 선택부터 적용까지 186.263ms였다. 첫 번째와 세 번째 반복의 최장 기록은 각각 14.891ms, 14.849ms였다. 다른 빌드 종료 뒤 같은 반복의 77번은 4.585ms에 선택하고 12.710ms에 적용해 14.426ms에 기록했다.

[SDK 응답 검사](https://github.com/hyophyop/qmtl/commit/23e099657315a69262b93a94cd7ddf0f3bb0a7d9)는 각 종목의 연결 그룹과 관측 가능 여부, 만료 정책·권한 판본과 이력 행을 대조한다. 활성 경로가 없는 종목에 다른 그룹의 관측을 붙이거나 내용이 빈 적용 행을 보내면 두 SDK가 거부한다. 설치판으로 공개 2경로에서 받은 호가 4건을 종료 뒤 두 SDK에서 8행으로 다시 읽었다. 위 처리 시험에는 SDK 조회 시간을 포함하지 않는다.

## 재현과 한계

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 다음을 실행한다. 첫 검사는 보존한 원본과 [기대값 및 요약](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/observed.json)을 대조한다. `market_paging`은 같은 6만 행과 지문으로 세 페이지와 전체 조회의 비용을 다시 잰다. 시험 모음은 수명 주기·채널·권한·저장 손상과 결과 변조를 검사한다. 마지막은 임시 경로에 [처리 기록](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/processing.json.gz)을 새로 만든다. 같은 사건과 기한 판정 절차를 재현할 수 있다. 환경에 따라 실제 시간은 달라진다.

```bash
cabal build all
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.market_report
uv run --locked python -m scripts.market_paging
uv run --locked python -m pytest -W error tests/runtime/test_market_*.py
trial_dir="$(mktemp -d)"
uv run --locked python -m scripts.market_trial verification/m10-receiver/public.json.gz "$trial_dir/processing.json.gz" --mode matrix
cp verification/m10-receiver/iterations.json.gz verification/m10-receiver/public.json.gz verification/m10-receiver/public.json "$trial_dir/"
uv run --locked python -m scripts.market_report --folder "$trial_dir" --write
```

공개망 접속이 가능한 별도 시험에서만 `uv run --locked python -m scripts.market_capture "$trial_dir/public.json.gz"`를 실행한다. 새 수집은 다른 표본이다. 설치판 확인에는 저장소 밖에서 연구용 wheel의 Python으로 `python -I /path/to/scripts/market_smoke.py --rust /path/to/qmtl-market`를 실행한다. CI는 외부 시세와 실제 주문을 사용하지 않는다.
