# B1의 승인부터 중단·대사까지

[첫 두 DAG](../getting_started.md)로 접수와 이력 연결을 확인한 뒤 같은 설치에서 [기록 실습](../contracts/core_loop.md)을 실행한다. 작성자는 판단과 후보 선정 근거를 조회한다. 운영자는 승인과 중단을 결정한다. 두 역할 모두 실제 거래 권한이 없다.

## 작성자가 보는 평가

[설치 안내](../getting_started.md)에 따라 연구용 휠을 설치한 저장소 루트에서 시작한다. 새 임시 디렉터리의 절대 경로를 기록한다. 아래 예제는 한 번에 한 줄씩 JSON을 반환한다.

```sh
umask 077
root=$(mktemp -d /tmp/qmtl.XXXXXXXX)
echo "$root"
uv run --locked python -m scripts.campaign_trial prepare "$root/data"
.qmtl-sdk/bin/python examples/python/campaign.py local "$root/project" "$root/control" "$root/data" | tee "$root/author.jsonl"
```

Rust를 사용하려면 준비까지 같은 방법으로 하고 위 마지막 줄에 다음 명령을 사용한다. 두 언어를 비교할 때는 각각 새 경로를 만든다.

```sh
cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example campaign -- local "$root/project" "$root/control" "$root/data" | tee "$root/author.jsonl"
```

첫 응답의 `ready.available`과 빌드를 확인한 뒤 다음 줄을 차례로 입력한다. 이미 실행 중인 [외부 서비스](services.md)에서는 두 예제 모두 `local PROJECT CONTROL DATA` 위치에 `connect PROFILE DATA`를 사용한다. 운영자가 `serve`에 `--control`을 지정하고 그 장비에서만 검토 명령을 실행한다.

```text
submit A
submit warm
submit B
submit C
submit limit
submit host
lookup A
```

`A`는 B1 호가 20건과 시작 보유 1개를 사용한다. `progress.history`에 60개 봉 중 보충한 한 건이 있고 `progress.simulation`은 O8 주문과 F8 체결을 가정한다. `candidate`의 `orders`는 비어 있다. `warm`은 같은 입력과 준비된 실행기를 쓰는 새 요청이다. `B`는 별도 워커와 독립된 보유를 쓴다. `C`는 50ms까지의 과거 재생 전용이다. `limit`과 `host`는 각각 5ms와 호스트 유실 복구를 요구해 보류된다.

## 운영자의 승인과 활성화

다른 셸에서 같은 저장소를 열고 `root`를 위에 출력된 절대 경로로 설정한다. 이 예제의 소켓은 장애 주입도 허용하므로 소유자 전용 디렉터리에 둔다. 같은 장비의 두 셸은 서로 다른 실사용자 신원까지 입증하지 못한다. `lookup A` 응답을 확인한 다음 운영자가 요청 파일을 준비한다.

```sh
umask 077
tail -1 "$root/author.jsonl" > "$root/request.json"
.qmtl-sdk/bin/python examples/python/review_form.py "$root/request.json" approve_A approve --account desk --maximum 2 --seconds 300 > "$root/approval.json"
cat "$root/approval.json"
```

`receipt.run`, `progress.binding`의 입력·그래프·빌드·정책·계정, `proof`와 `decision.revision`을 확인한다. 승인 대상은 `desk`의 A 한 건, 상한 2개, 파일 생성 후 300초다. 승인 조건을 확인한 뒤 한 번 적용한다.

```sh
.qmtl-sdk/bin/qmtl-runtime review --control "$root/control" --file "$root/approval.json"
```

작성자 셸에 `lookup A`를 입력한다. 단계가 `approved`가 됐을 때 운영자 셸에서 새 버전으로 활성화를 준비한다.

```sh
tail -1 "$root/author.jsonl" > "$root/approved.json"
.qmtl-sdk/bin/python examples/python/review_form.py "$root/approved.json" activate_A activate > "$root/activation.json"
cat "$root/activation.json"
```

실행과 버전이 일치하면 운영자가 적용한다. 승인과 활성화 모두 응답이 유실되면 원래 파일을 그대로 재전송한다. ID를 재사용해 만료 시각이나 대상을 바꾸면 충돌한다.

```sh
.qmtl-sdk/bin/qmtl-runtime review --control "$root/control" --file "$root/activation.json"
```

작성자 셸에서 `lookup A`로 `committed`와 빈 주문 목록을 확인한다. `resume A` 후 `trace A`의 적용·대사·기록을 확인한다. B도 `lookup B`부터 새 ID와 별도 파일로 반복한다. `close`는 클라이언트를 닫는다. 중단은 최신 조회와 새 ID로 `approve --account desk --maximum 2 --seconds 300` 자리에 `stop --scope strategy`를 넣어 준비하고 같은 방식으로 적용한다. 계정·월드 중단에는 `account`·`world`를 지정하고 영향받은 실행별로 `resume`과 `trace`를 확인한다.

| 관측 | 판단과 후속 조치 |
| --- | --- |
| `missing_history` · `evaluation_failed` | 봉 시각·버전, 공백과 최초 미준비를 확인한다. 입력을 고치면 새 요청으로 평가한다. |
| `unqualified` | `support.scope`에서 빌드·모드·피드·시장·계정 공유·규칙·간격·집중도·장애 범위를 확인한다. 현재 행동 측정은 비어 있다. `support.reference`의 과거 전송 결과와 `revalidate`에 따라 다시 시험한다. |
| `recheck_required` | 같은 저장소를 복구한 뒤 `resume`으로 재생과 대사를 확인한다. 운영자는 최신 조회로 `recheck`를 적용하고 작성자가 다시 `resume`한다. 계정·시한·권한·빌드가 바뀌면 새 검토가 필요하다. |
| `stops`에 적용 시각 없음 | 새 기록을 차단한 채 미응답 실행기를 복구한다. 잔여 예약과 보유는 유지한다. O8만 기록한 경우 늦은 `notice --notice F8`을 원래 실행에 연결한다. 통지 이름이 겹치면 `notice --notice F8 --target O8`처럼 원래 명령을 지정한다. [통지 식별 규칙](../contracts/core_loop.md)을 따른다. |

### 재평가 사건을 따로 준비하기

현재 실행의 최신 조회를 `latest.json`으로 저장한다. [승인 범위](../contracts/core_loop.md)의 실제 관측값을 `observation.json`에 따로 준비한다. 이 실습에서는 공백 사례를 만들려면 `cut`을 직전보다 크게 지정하고 `scope`에 관측한 22개 좌표를 담는다. `continuous`는 거짓, `qualified`, `ledger`, `authority`는 참으로 둔다. 원래 승인값으로 불일치를 덮어쓰면 변경을 발견할 수 없다.

```sh
.qmtl-sdk/bin/python examples/python/review_form.py "$root/latest.json" evidence_A tick --observation "$root/observation.json" > "$root/tick.json"
```

이 명령은 파일만 만든다. 운영자가 `tick.json`을 검토해 월드에 적용하면 다시 조회해 `trace.events`와 `state`를 확인한다. `gap` 상태에서도 예약은 남는다. [한도 조회](../architecture/execution.md)는 요청 ID가 없는 읽기다. 같은 실행·근거·판본에 `attempt=["reduce","O8",1]`을 넣어 감축 가능 여부를 확인해도 취소나 체결이 기록되지 않는다.

## 같은 그래프에서 갈린 두 원장

[원시 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m6-campaign)의 `trials`에서 언어·모드·상황을 고른다. `reports`의 실행 ID와 근거 지문을 `world.members`와 `world.links`에 연결한다. 주문·체결 ID는 실행 안에서만 고유하다. 다음 표는 `world.summary` 순서다. 금액은 모두 USD 센트다.

| 조건 | 기록 | 체결 | 예약 | 현금 | 보유 | 비용 | 순손익 | NAV |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 정상 | 2 | 2 | 0 | 99,180 | 4 | 20 | −20 | 100,780 |
| 지연과 철회 | 1 | 1 | 0 | 99,590 | 3 | 10 | −10 | 100,790 |

지연 시 B에서 Q60의 적용 시각만 수신보다 51ms 늦췄다. [시간 규칙](../architecture/time.md)에 따라 22번째 판단이 Q60에서 Q59의 자동 만료로 바뀐다. 전체·증분 실행은 각 이력에서 일치한다. B는 적용·대사 뒤 첫 기록 전에 중단해 주문과 체결을 만들지 않았다. 처음부터 가진 1개는 남는다. 비용 10센트 차이는 이 중단에서 생겼다. 지연만으로 얻은 이익으로 해석할 수 없다.

다른 시험은 입력과 회계 단위별로 분리한다. [운영자 예제](https://github.com/hyophyop/qmtl/blob/next/scripts/portfolio_cases.py)의 사전을 JSON 파일로 저장하면 같은 `review` 명령으로 실행할 수 있다.

- `preview("book")`은 [원장 실습](../architecture/portfolio.md)이다. 실현 400, 미실현 600, 비용 100을 합친 900은 A 640, B 280, 공통 −20과 일치한다. 외부 입금 10,000은 별도다. `preview("rebalance")`에서 한도가 6에서 3으로 줄 때 기존 예약 4와 이후 체결 1을 보존한다. 취소 확정 뒤에만 2가 가용해진다.
- `statement_requests()`의 두 묶음을 차례로 가져오고 각 단계에서 `inspect_statement()`로 조회한다. 누적 수신 15→17건 중 고유 13→15건을 반영한다. `ops`의 J1로 비용과 미지급금 각 1센트 차이는 해소됐다. 미상 U0의 예약 1개와 미배분 보유 1개는 남는다. 합성 명세 대사는 실습 자본을 만들지 않는다.
- `preview("contribution")`은 [고정 가격의 별도 비교](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/contribution.json)다. 기한 내 가격·수량에서 체결을 가정한다. 아래의 한계값은 포함 손익에서 해당 전략을 제외한 손익을 뺀 값이다.

| 전략 | 단독 | 포함 귀속 | 현금 보유 시 한계 | 재배분 시 한계 |
| --- | ---: | ---: | ---: | ---: |
| A | 1,500 | 500 | 500 | 500 |
| B | 720 | 720 | 720 | −280 |

둘을 포함하면 순손익 1,220, 최대 낙폭 660, 자본 부족 1회·4개다. B를 빼고 A에 재배분하면 순손익 1,500, 낙폭 1,260이다. 손익과 위험이 함께 커져 자동 재배분은 보류한다. 지연으로 놓친 추정치 230은 어느 장부에도 더하지 않았다. 실제 체결 가능성이나 시장 충격은 식별할 수 없다.

## 첫 판단까지 걸린 시간

`9b6a62c2`에서 설치한 빌드 `186a18fe9c49`의 정상 사례 각 1회다. macOS arm64, GHC 9.14.1, Python 3.11.18, Rust 1.100.1에서 전체 검증과 함께 측정했다. 단위는 ms다. 선언·연결 준비·제출은 클라이언트가 선언을 만들기 시작한 때부터다. 데이터 준비·실행 가능·첫 판단은 A 제출 후, 예열 판단은 `warm` 제출 후다. 첫 유효 판단은 Q41까지의 실제 계산으로 확인했다.

| SDK | 모드 | 선언 | 연결 준비 | 제출 | 데이터 준비 | 실행 가능 | 첫 판단 | 예열 판단 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust | distributed | 12.405 | 171.367 | 171.739 | 30.340 | 30.345 | 32.013 | 91.870 |
| Rust | pseudo-distributed | 9.547 | 14831.047 | 14832.040 | 23.423 | 23.425 | 24.578 | 9.949 |
| Python | distributed | 3.125 | 23.587 | 24.917 | 72.480 | 72.481 | 72.936 | 38.012 |
| Python | pseudo-distributed | 3.765 | 12523.701 | 12524.116 | 17.663 | 17.667 | 20.339 | 5.604 |

로컬은 서비스 기동을 포함한다. 외부 모드는 기동된 서비스에 연결한다. 선언·준비·왕복은 단조 시계로 재고 같은 호스트의 시각으로 사건을 연결했다. 입력 작성자의 타이핑과 설치 시간은 빠져 있다. `warm`이 더 느린 경우도 있다. 부하를 통제한 속도 비교나 50ms 기한 검증으로 쓰지 않는다.

## 설계 가설별 판단

| [비교 기준](../design/README.md) | 검증 결과와 적용 범위 |
| --- | --- |
| 자동 공유 | 동일 이력에서 독립 계산 LL과 공유 II의 판단이 일치했다. 범위 계산 2→1회, 스프레드 42→22회다. 사적 보유는 따로 계산한다. 시점이 다른 B와 과거 C는 재사용하지 않는다. 자동 전환은 보류한다. |
| 계획 탐색 | [비용 대조](latency.md) 72건에서 전환 후보 36건 중 준비·탐색을 포함한 순절감은 없었다. 축소 탐색은 전수 최적을 보장하지 않는다. |
| 언어와 증명 | [D3 검증](progress.md)에서 경계 오류를 검출했다. 고정 순서 귀속의 단조성과 보존도 검사했다. 명세 자체와 외부 관측은 별도 반례가 필요하다. |
| 실행 계획 | B1의 전체·증분 결과와 복구를 대조했다. [행동별 기한](latency.md)과 [현재 요청 범위](../contracts/core_loop.md)를 분리하므로 5ms와 호스트 유실 요구는 보류한다. |
| 한도 예약 | [위임 사례](latency.md)의 추가 요청과 유휴량이 부하에 따라 달랐다. 본 실습은 한도 12의 중앙 장부를 쓴다. 7개 사용 중 추가 6개를 거부하고 중단 적용 뒤 남은 의무 2개를 유지한다. |
| 주문과 귀속 | [부분 철회와 추가 체결](../architecture/portfolio.md)을 재생했다. 분리 주문을 유지한다. 공동 주문의 실제 우선순위, 내부 상계 양측의 장애 복구는 검증 범위 밖이다. |

## 다시 검산하기

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비하고 `QMTL_QUESTDB_JAR`를 설치한 JAR의 절대 경로로 설정한다. 첫 명령은 저장된 입력·판단·원장과 요약을 대조한다. 다음 두 명령은 새 설치에서 정상과 지연 사례를 네 조합으로 실행하고 새 기록을 검산한다.

```sh
uv run --locked python -m scripts.campaign_trial verify verification/m6-campaign
out=$(mktemp -d /tmp/qmtl.XXXXXXXX)
bash scripts/check_install.sh --campaign-only "$out/evidence"
uv run --locked python -m scripts.campaign_trial verify "$out/evidence"
```

[서비스 시험](services.md)과 함께 확인한다. 이 사례의 외부 서비스는 같은 호스트의 TLS 연결이다. 외부 주문 전송은 0건이다. 실제 거래소의 주문 효력·체결, 별도 장비의 장애와 운용 승인은 이 결과에서 확인할 수 없다.
