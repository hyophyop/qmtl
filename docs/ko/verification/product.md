# 연구와 기록용 실행의 검증 범위

M47~M56에서 보완한 동작과 회귀 시험은 [설계 대조표](design_audit.md)와 [단계별 결과](design_results.md)에서 확인한다. 아래의 이전 측정값은 해당 빌드와 부하에 한정된다.

[로드맵 M7](../roadmap.md#m7)에서 **Python과 Rust의 두 DAG, 관측 시점을 고정한 학습, B1의 승인·기록·철회와 대사**를 확인했다. 로컬 프로젝트와 외부 서비스에서 같은 선언을 썼다. 실제 거래소 전송은 0건이다. 실전 승인, 처리 기한 보장과 물리 호스트 유실 복구는 이 결과로 허용하지 않는다.

- [첫 평균 실습](../getting_started.md) → [학습과 사후 평가](forecast.md) → [전략과 월드 대사](campaign.md) 순서로 따라간다. 각각 입력과 권한을 따로 갖는다. 첫 실습에서 얻은 평균이 B1의 거래 신호로 사용되지는 않는다.
- [저장한 검증 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product)에서 `index.json`은 측정한 소스와 보고서 목록, `observed.json`은 설치와 인계 결과다. `raw.json.gz`에는 설치 단계와 실행 이력이 있다. [진행 기록](progress.md)에서 이슈·PR과 그 이후 상태를 조회한다.

## 저장한 결과를 검산한다

[검증 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비하고 저장소 루트에서 실행한다. 아래 명령은 보존한 M7 자료로 결과를 다시 계산한다. Git 이력이 없는 압축본에서도 실행할 수 있다. 새 설치나 시세 다운로드, 실행기 재기동은 없다.

```sh
(
  set -eu
  export UV_PYTHON=3.11 PYTHONPATH="$PWD/python"
  uv run --locked python -m scripts.verify_product --summary
  uv run --locked python -m scripts.latency_report verification/m7-product/load/first
  uv run --locked python -m scripts.action_report verification/m7-product/load/actions.json.gz
  uv run --locked python -m scripts.action_report verification/m7-product/load/paired.json.gz
  uv run --locked python -m scripts.budget_trial verification/m7-product/load/capacity
)
```

아래에서 `pairs[].startup` 같은 표기는 `observed.json`의 `pairs`에서 SDK와 모드를 고른 뒤 읽을 필드다. 예를 들어 `pairs["qmtl-rs/distributed"]["startup"]`에서 외부 서비스에 접속하는 Rust의 기동 실패를 확인한다. 원본인 `raw.json.gz`의 `matrix`는 배열이다. `stage`가 `matrix`인 항목 중 `sdk`와 `mode`가 같은 기록을 찾는다.

검증기는 파일 경로와 각 내용의 SHA-256을 정렬된 JSON으로 직렬화한 뒤 그 지문을 `f28bf0c73c4e…`와 대조한다. Git 이력이 없는 환경에서도 목록 자체의 변경을 확인한다. `index.json`의 필드 중복과 값의 자료형 변경도 거부한다. 실전 허용 여부 `false`와 외부 주문 수 `0`은 구별한다.

[기대 수량과 관측 수량을 함께 바꾼 반례](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8100679252)를 막기 위해 검산기는 [M5의 고정 이력](https://github.com/hyophyop/qmtl/tree/next/verification/m5-latency) 61건을 열어 상대 도착 시각·소비자·명령·거부와 최종 상태를 대조한다. M7의 입력 처리 순서를 확인하고 명령과 계측 행을 다시 직렬화해 바이트 수와 지문을 비교한다. 전체 관측 로그는 수집 때 대조하고 그 지문을 보존했다.

측정 대상은 [2a6bd65b](https://github.com/hyophyop/qmtl/commit/2a6bd65b)이다. macOS 26.5.2 arm64, Apple M1 Max 10코어, GHC 9.14.1, Cabal 3.18.2.0, Python 3.11.18, Rust 1.100.1, JDK 25.0.2와 QuestDB 9.4.3을 썼다. 실행 빌드 `ed6d4d4191df`, 커널 `6ae4b90f5cbe`, 호스트 휠 `c0563c2dbe09`, crate `4bb24869c8d0`의 전체 지문은 `observed.json`의 `version`에 있다. 이 지문으로 같은 설치본을 사용했는지 확인한다. 다시 빌드한 파일의 바이트가 항상 같다는 보장은 없다.

### M7 소스 대조

[M7 병합 커밋](https://github.com/hyophyop/qmtl/commit/fc497900a21e7e6b2b736f8ee44f324ef6ab45ac)의 깨끗한 작업 트리에서 다음 검사를 통과했다. 이후 판본에서는 대상 파일이 달라지면 `Inputs differ from M7`과 경로를 출력하고 실패한다. 보존 결과의 검산이 통과해도 현재 빌드를 검증하려면 [전체 검사](progress.md)를 다시 실행한다.

```sh
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.verify_product --compare-source --summary
```

소스 대조에는 QMTL의 Git 작업 트리가 필요하다. 다른 저장소 안에 압축을 풀었어도 해당 저장소의 제외 규칙을 사용하지 않는다. 압축본에서는 위의 보존 결과만 검산한다.

`--compare-source`는 설치본, 측정 도구, 시세 추출기와 독립 집계, 입력 계약, 두 언어의 설치 안내 등 259개 파일을 현재 체크아웃과 대조한다. 검사 경로의 삭제·수정과 Git이 무시하지 않는 새 파일을 보고한다. 측정 후 만든 `scripts/verify_product.py` 자체와 설명 문서의 편집은 이 목록에 넣지 않는다.

## 이전 단계와 대조한 범위

[설계 결정 D1~D5](../design/README.md)와 [구현 추적표](../architecture/implementation_traceability.md)를 함께 읽는다. 앞 단계의 과거 수치는 당시 환경에만 적용한다.

| 단계 | 같은 설치본에서 비교한 대상 | 실패를 구분하는 기록 |
| --- | --- | --- |
| [M1](../roadmap.md#m1) | 각 조합에서 완료 봉 등 D3 25건, D4 4건, D5 6건 | `raw.json.gz`의 `operator_checks`와 [독립 기대값](https://github.com/hyophyop/qmtl/blob/next/scripts/policy_cases.py). [정제 타입 검증](assurance.md)은 빌드와 따로 확인한다. |
| [M2](../roadmap.md#m2) | 같은 정의의 접수와 요청 충돌, 승격 거부, 기능 누락과 연결 실패 | `external_errors`의 두 SDK에서 오류 7건씩, 대체 로컬 소유자 0개 |
| [M3](../roadmap.md#m3) | 두 제출의 구독 고정, 저장 지연과 확인 재개 | `recovery`의 네 조합과 전용 저장소 두 건. 아래의 첫 결과와 재개 시각은 별도로 잰다. |
| [M4](../roadmap.md#m4) | 프로젝트 소유자 교체, 외부 서비스 보존, 배포판 이전 | `guest.json`, `upgrade/`와 [경계 사례 #2139](https://github.com/hyophyop/qmtl/issues/2139). 중단된 복사와 취소한 세션을 다시 연다. |
| [M5](../roadmap.md#m5) | A·B·B1·M과 등록 연산, 같은 B1의 평가·직접 계산·워커·재개·철회 | `strategy`와 `typed_paper`로 정의·상태·기록을 대조한다. 부하별 계산 지연과 계정 저널 지연은 따로 측정했다. |
| [M6](../roadmap.md#m6) | 승인·활성화·중단, 늦은 체결, 성과 귀속과 제외 재생 | `campaign/raw.json.gz`에 네 조합의 정상·장애와 보류 근거가 있다. `flow`는 한 프로젝트의 인계다. |

이전 검토의 [여섯 반례](https://github.com/hyophyop/qmtl/commit/d27a7b58)와 [원천 복구 #2140](https://github.com/hyophyop/qmtl/issues/2140)을 별도로 시험했다. 생산자는 고정된 입력과 계산 순서, 각 소비자는 자신의 적용 이력과 실제 전달을 확인한다. 오래된 새 순번은 관측을 갱신할 수 없고 같은 시각의 만료가 미결 주문 철회를 한 번 일으킨다. 서비스 소유자가 종료와 복사를 맡고, 기록용 전송의 미확정 상태는 계정 원장에 남긴다.

## 처음 사용하는 두 SDK

설치 안내의 공통 준비는 POSIX 셸, 컴파일러와 의존성, Java 실행 파일과 고정한 QuestDB 모듈이다. 로컬은 비어 있는 프로젝트 경로를 지정한다. 외부 모드는 운영자가 발급한 비공개 프로필과 신뢰할 인증서가 필요하다. 연결 실패 시 로컬 서비스로 전환하지 않는다. 한·영 문서의 셸 예제가 같은지 대조하고 공통 명령 `demo`, `lookup`, `resume`, `trace`와 양 SDK의 동기·비동기 예제를 실행했다.

아래는 새 환경 생성을 시작한 뒤의 **누적 초**다. 언어별 한 번씩 쟀다. 호스트 휠과 crate를 준비한 뒤 캐시된 의존성으로 오프라인 설치했다. Rust에는 공통 런타임 설치와 디버그 빌드가 포함된다. 진단은 `research` 승격 거부의 단계 `admit`와 이유 `forbidden`을 읽을 때까지다.

| SDK | 설치 | 첫 평균 | 거부 진단 |
| --- | ---: | ---: | ---: |
| Python | 0.255 | 3.592 | 3.593 |
| Rust | 13.158 | 17.271 | 17.272 |

다음 표는 별도의 설치 조합별 측정이며 단위는 ms다. 기동은 세션 시작부터 준비 응답까지다. 첫 평균은 준비를 확인한 세션에서 두 번째 `ready` 호출을 시작한 시점부터 두 제출과 조회를 거쳐 3번의 평균 2틱을 처음 읽을 때까지다. 재개는 다시 열어 기존 실행과 추적을 대조할 때까지, 확인 복구는 13건 적용 후 확인 0에서 관리자를 중단해 20건 확인까지다. 경계는 연속 입력에서 이력이 끝난 순번이다.

| SDK | 모드 | 기동 | 첫 평균 | 재개 | 확인 복구 | 경계 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Python | `pseudo-distributed` | 3,616.30 | 79.64 | 2,696.84 | 361.69 | 4 |
| Python | `distributed` | 2,660.41 | 94.92 | 2,671.85 | 336.02 | 5 |
| Rust | `pseudo-distributed` | 3,100.09 | 72.07 | 2,505.23 | 340.59 | 5 |
| Rust | `distributed` | 2,821.92 | 83.44 | 2,491.81 | 360.17 | 5 |

네 조합 모두 [독립 표본](../contracts/first_run.md)의 이력 1~13과 구독 12~20에서 12·13을 한 번씩만 반영했다. 스프레드 20개와 평균 18개, 누락과 중복 효과 0건이다. 저장 단계의 12번 공백, 구독의 14번 공백과 13번 충돌은 정상 완료를 막았다. 응답 유실과 재시작 이후에도 실행과 구독이 하나씩 남았다. 안내형 이력·구독의 최대 미적용 및 미확인 수는 각각 14건과 14건이었다. 같은 시각에는 유입을 먼저 세는 상한이다. 첫 실습에는 처리 기한을 지정하지 않았다.

별도 새 체크아웃에서 [설치 안내](../getting_started.md)의 소스 빌드부터 다시 진행했다. 이 설치의 커널·휠·실행 빌드 지문이 위 세 값과 모두 같았다. 두 언어에서 14번 평균 3틱과 재개 영수증이 일치했고 한 프로젝트에서 제출한 학습·예측·평가의 추적 내용까지 같았다. [기록 실습](campaign.md) 순서로 A 체결 뒤 B를 활성화해도 두 실행의 주문과 귀속은 각각 유지됐다. [회귀 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_campaign.py)은 B가 참여하기 전과 중단한 뒤의 계정을 대조한다. 이 추가 실행의 시간은 위 표에 합치지 않았다.

[복구 실습](forecast.md)에서 임시 프로젝트의 서비스가 멈춘 뒤 학습 결과에 대한 Gateway 확인 한 건만 제거했다. 평가 조회는 같은 접수로 `recovery_required`를 반환했고 결과와 참조를 비웠다. Python에서 같은 학습을 재개하고 Rust에서 예측을 추적한 뒤 Python에서 평가를 재개했다. 처음 세 참조가 모두 유지됐다.

[외부 접속 절차](../getting_started.md)도 이 추가 설치본에서 확인했다. Python의 `demo`를 Rust에서 조회하고 클라이언트 전용 Python 휠로 추적했다. 20번까지 적용과 확인이 끝난 뒤 운영자를 종료했다. 다시 기동해 Rust로 원래 실행을 재개했다. 두 번의 `Ctrl+C` 모두 이 운영자가 만든 비공개 프로필을 지웠다.

### 준비 중 실패하면

[#2145](https://github.com/hyophyop/qmtl/issues/2145)의 [첫 실패](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095529817)에서 저장 서비스의 준비는 45초를 넘겼다. 별도로 [설치 시험이 준비 전 저널을 조회한 경우](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8095872694)는 시험에서 `ready`를 먼저 확인해 수정했다. [기동 계약](../architecture/architecture.md)과 [판정 표본](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/startup.json)에 따라 주소 점유, 실행 불가, 자식 종료, 부분 응답과 늦은 응답을 구별한다. 호스트 부하에 따른 [JVM 설정 비교](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095807576)에서 양쪽 모두 8회 중 2회가 기한을 넘겼다. 기본 설정과 기한을 유지했다.

[JDK 26.0.1 추가 시험](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8100219717)은 새 프로젝트에서 `demo`의 시작부터 종료까지 측정했다. 기동과 제출, 종료를 합쳐 Python 7.423초와 3.585초, Rust 3.948초였다. 시작 때의 1분 부하 평균은 차례로 10.21, 9.57, 9.61이었다. 처음에 별도 검사에서 `applied`를 건수로 해석해 실패했다. 순번 배열과 확인 위치를 각각 대조해 원래 응답을 포함한 세 실행에서 모두 20건을 확인했다.

`pairs[].startup`은 설치한 네 조합에서 저장 자식만 조기 종료시킨 결과다. 로컬은 각 SDK가, 분산은 외부 운영자가 `questdb / startup_exited`를 보고했다. 새 경로와 기존 프로젝트 모두 이전 접수 수를 보존했다. 같은 경로를 다시 열어 새 프로젝트에서는 최초 접수를, 기존 프로젝트에서는 같은 실행과 추적을 확인했다. [복구 절차](services.md)를 따른다. 이 설치본의 로컬 소유자 감독은 POSIX에서 확인했다. 부하가 높을 때 기동 성공이나 Windows의 로컬 기동은 보장하지 않는다.

## 같은 판본을 다시 읽는다

[학습과 평가](../contracts/forecast.md)에서는 호가 10건에서 라벨 9건을 만들었다. 마지막 적용 575ms, 모형 완성 600ms, 판단 610ms, 대상 650ms, 사후 값 확인 655ms다. 1틱 차이에서 상승 2/3, 보유 3개에서 목표 8개까지 의도 5개, 미결 2개를 뺀 변경안 3개, 제곱 오차 1/9이다. 새 판본은 1/3과 4/9다. 실제 주문이나 예측 성능을 이 사례에서 추정하지 않는다.

[최초 반례](https://github.com/hyophyop/qmtl/issues/2140#issuecomment-8092328707)는 2번 호가의 검증 기록이 없을 때 다른 ID로 같은 판본을 바꾼 경우다. 설치한 네 조합에서 검증 기록 유실·변경과 결과 유실을 각각 주입했다. 각 손상에서 동일·정정·연장·충돌 혼합 요청 4건을 보류했다. 새 원천과 주문은 0건이고 영향받지 않은 부분 이력은 조회됐다. 근거 복구 후 같은 실행에서 원래 값을 읽고 정정 요청은 `source_conflict`로 구분했다. 원본과 검증 기록을 모두 잃은 경우를 판별하려면 별도 백업이 필요하다.

[구간을 나누어 제출한 반례 #2141](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8092870807)에서는 다른 요청이 11번을 650ms로 고정해 원래의 600ms 판단을 막았다. `pairs[].source_windows`에서 각 조합별로 재시작 뒤 올바른 세 순서와 양쪽의 시각 충돌 여섯 가지를 대조한다. 별도로 650ms 제출을 거부한 뒤 같은 판본에서 600ms 입력으로 점수 2/3과 오차 1/9를 얻었다. 경계 자료의 복구와 이전 설치에서 충돌한 판본의 격리는 [서비스 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_forecast.py)에서 확인한다.

## 한 프로젝트를 인계한다

Python 로컬 프로젝트를 백업하고 이전한 뒤 원래 경로의 재사용을 차단했다. Rust는 외부 서비스에 TLS로 연결해 같은 데이터 실행과 20개 효과를 조회했다. 기록용 명령 O8 이후 DAG 관리자와 월드 서비스를 차례로 중단한 시험에서는 각각 재검증과 새 운영자 확인까지 새 기록을 차단했다. 중단부터 재확인·재개까지 각각 0.480초와 0.464초가 걸렸다. 백업 시작부터 이전과 인증서 준비를 거쳐 Rust에서 대조하기까지는 3.599초였다. 저장소 인계 뒤에는 원래 승인으로 재개할 수 없다.

| 한 실행의 상태 | 기록 | 체결 | 예약 | 현금 | 보유 | 비용 | 평가액 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| O8 기록과 중단 후 | 1 | 0 | 1 | 100,000 | 1 | 0 | 100,400 |
| 늦은 F8 반영 후 | 1 | 1 | 0 | 99,590 | 2 | 10 | 100,390 |

금액은 USD 센트다. 중단만으로 예약을 해제하지 않았다. 이 한 실행과 별개로 [두 전략의 월드](campaign.md)를 네 조합에서 정상·장애로 한 번씩 비교했다. B의 Q60 적용이 수신보다 51ms 늦을 때 22번째 판단이 Q59 만료로 바뀌었다. B를 첫 기록 전에 중단해 월드의 기록과 체결이 각각 2건에서 1건으로 줄었다. 정상 평가액 100,780과 장애 시 100,790의 차이는 비용 10센트다. 지연만의 효과로 돌릴 수 없다.

합성 외부 명세의 잔액 차이를 정정해도 소유자가 없는 U0의 예약 1개가 남아 새 예약은 불가했다. 고정 가격을 가정한 제외 재생에서 B의 귀속은 720센트이고 한계값은 현금 보유 시 720, 재배분 시 −280이다. 이 추정량은 기록용 월드의 실현 손익과 별도로 해석한다.

## 중단과 이전의 범위

[서비스 운영](services.md)에 따라 복구 가능한 백업을 먼저 만든다. 표는 M4~M6 병합 커밋과 스키마 5·6의 사전 검증본(V5·V6)에서 만든 프로젝트를 저널 7로 이전한 한 회차다. 월드·이벤트 저널만 바뀌었을 때 중단한 뒤 다시 열었다. 구버전 쓰기와 혼합 빌드 연결을 거부했다. 기존 영수증과 20개 사건·적용·확인이 일치했고 생산 세대는 1에서 3으로 바뀌었다.

| 출발점 | 이전 저널 | 중단까지 초 | 재개 측정 초 |
| --- | ---: | ---: | ---: |
| M4 [31d0532a](https://github.com/hyophyop/qmtl/commit/31d0532a3ed8647a9562b51bcfce3cab38d46f32) | 2 | 2.732 | 2.878 |
| M5 [276cfb1a](https://github.com/hyophyop/qmtl/commit/276cfb1a03346feee1f628afe948bfa2067c6011) | 3 | 2.176 | 2.377 |
| M6 [b69f8f60](https://github.com/hyophyop/qmtl/commit/b69f8f60875bac2e01b169100a133881ac3c5920) | 4 | 2.194 | 2.388 |
| V5 [b2cfeedc](https://github.com/hyophyop/qmtl/commit/b2cfeedcb7efde355c6133b972e3efcc0f0e5c96) | 5 | 2.163 | 2.463 |
| V6 [31697ff2](https://github.com/hyophyop/qmtl/commit/31697ff2b5304291f29f6c0d9687ea1fdc7da334) | 6 | 2.176 | 2.505 |

각 출발점에서 이전 주체의 철회 2를 유지했고 같은 설정을 반복해도 2였다. 다시 허용한 뒤 3으로 조회했다. 이전 런타임이 제시하는 지문은 모두 거부했다. [커널만 교체하는 대조](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8096513182)에서는 V5·V6의 커널이 현재 것과 바이트까지 같아 같은 서비스 코드로 기동됐다. 다른 커널은 거부됐다. `upgrade/`의 각 파일에서 `mixed_build`, `kernel_replacement`, `permission`을 따로 확인한다.

M5·M6·V5·V6의 기존 기록은 빌드 불일치로 새 명령이 차단되고 예약 1개가 유지됐다. M6·V5·V6에서는 계정 중단과 뒤늦은 체결, 명세 정정 후 U0도 다시 확인했다. V5·V6의 학습·예측·평가는 영수증 3건과 결과 참조, 점수 2/3과 오차 1/9를 유지했다. 연구 주문은 0건이었다. 이 시험은 모든 과거 버전에서의 이전이나 구버전으로의 복귀를 보장하지 않는다.

Docker Desktop의 Linux 7.0.14 aarch64 게스트에서 두 SDK의 TLS 재접속은 각각 235.92ms와 206.28ms였다. 외부 서비스 5개와 예측 결과가 유지됐다. 별도 송신 시험에서 독립 저널을 보존하고 송신기와 임시 저장소를 제거했다. 전송 절차 시작부터 교체 송신기의 지문 확인까지 0.440초였다. 이전 세대를 거부하고 예약 10개, 가용 0개, 재전송 0건으로 대사했다. 독립 기록이 없는 대조군은 `recovery_required`였다. 같은 물리 장비의 커널 두 개를 사용했다.

## 부하별 지원 판정

**5ms 이내 처리와 호스트 장애 복구를 각각 요구한 두 계획은 네 조합의 정상·장애 시험에서 모두 보류됐다.** 같은 B1과 계정의 `limit` 요청은 `unmatched_scope`, `host`는 여기에 `unverified_host`가 추가됐다. 아래 별도 부하 시험을 진행 중인 프로젝트의 권한으로 사용하지 않는다.

### 커널과 대기열

[사전 기준](replay.md)과 [M5의 입력·명령·판단](latency.md)을 대조했다. `-O1`, `+RTS -T -N2`, 같은 호스트의 단조 시계로 계측·기록을 포함해 측정했다. 전용 장비가 아니며 정순·역순·연산 시험 시작 시점의 1 / 5 / 15분 호스트 부하 평균은 차례로 7.9 / 9.0 / 9.7 · 9.2 / 8.0 / 8.6 · 11.5 / 11.8 / 10.7이었다. `direct`는 사전 정의를, `python`·`rust`는 해당 SDK에서 준비 중에 읽은 선언을 쓴다. 모두 같은 Haskell 커널에서 사건을 처리한다. 이 차이로 언어나 배치의 우열을 정하지 않는다.

[부하 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product/load)의 61회에서 입력 37,434건과 예상 기록 명령 4,637건이 일치했다. 같은 이력을 여러 번 재생한 합계다. 수신·인계·완료 건수와 순서가 맞고 최초 불일치, 명령 누락·중복은 없었다. 다중 소비자는 역할별로 따로 판정한다. B1은 큐 대기와 단일 행동 각각 5ms, 교체 8ms, 허용 초과 0건이다. 집중 입력의 회복 한도는 정상 유입 재개 후 1초다. 미판정에는 유입만 있는 시험, 시장 파일의 B와 등록 연산이 포함된다.

| 묶음 | 회차 | 입력 | 명령 | 내부 통과 / 실패 / 미판정 | 대기 초과 건 | 최대 대기 건 | 회복 성공 / 시험 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `first` | 36 | 27,743 | 4,570 | 14 / 17 / 5 | 2,504 | 473 | 6 / 6 |
| `reverse` | 17 | 8,083 | 59 | 10 / 6 / 1 | 67 | 1 | — |
| `operation` | 8 | 1,608 | 8 | 2 / 2 / 4 | 1 | 2 | — |

정순에서 선택한 경로다. 타이머는 만료 예정 시각, 다른 행동은 입력 수신부터 판단 또는 명령의 마지막 바이트까지 잰다. 마지막 열은 마지막 수신부터 전체 완료까지다. 송신은 기한 초과 / 필요 건수다. 일반 부하는 50ms 간격으로 200건, `stress-commands`는 1ms 간격의 2,000건 중 행동 1,500건이다.

| 경로 | 행동 수 | p99 ms | 초과 | 송신 | 대기 초과 | 최대 대기 건 | 잔여 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `normal-direct` | 200 | 1.271 | 1 | 0 / 1 | 1 | 1 | 0.408 |
| `normal-python` | 200 | 1.353 | 0 | 0 / 1 | 0 | 1 | 0.721 |
| `normal-rust` | 200 | 1.016 | 0 | 0 / 1 | 0 | 1 | 0.144 |
| `stress-queue-150000` | 140 | 155.817 | 83 | 1 / 1 | 82 | 82 | 0.150 |
| `stress-ring-150000` | 140 | 156.177 | 82 | 1 / 1 | 81 | 82 | 0.188 |
| `stress-commands` | 1,500 | 1.217 | 0 | 0 / 1,500 | 0 | 12 | 0.033 |
| `market-peak.book_ticker.0` | 11,197 | 20.566 | 2,250 | 0 / 0 | 2,246 | 473 | 0.208 |

- 동시 80건과 후속 60건에서 소비자를 150ms 멈추면 큐·링의 회복 시간은 각각 105.135ms와 105.849ms였다. 대기 초과는 회복 후에도 초과로 센다.
- [10초짜리 네 입력 파일](https://github.com/hyophyop/qmtl/blob/next/verification/m7-market.json)은 11,197·354·308·261행으로 따로 재생했다. 재고 상한이라 명령은 없다. 가장 큰 파일의 p99.9는 24.295ms다. 이 비교선은 실거래 기한이 아니다. 10,000건 미만에서 p99.9를 산출하지 않았다.
- 두 소비자의 각 배치에 60초 동안 1,200건을 입력했다. 정순과 역순에서 모의로 선택한 72건 중 유지 60건, 전환 후보 0건, 보류 12건이었다. 후속 구간에서 추가 준비와 탐색 비용을 뺀 순절감이 양수인 경우는 0건이다. 운영 배치를 바꾸지 않았다.

[누락 반례](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8098904727)를 반영해 이력 길이 3개, 평가 길이 2개, 급등 수 3개, 추정 방식 2개의 모든 조합을 정순과 역순에서 한 번씩 확인했다. `index.json`의 `evidence.placements`에서 `late`는 선택한 배치로 두 소비자가 함께 남는 후속 구간의 기한 초과다. 소비자 A·B 또는 대기열에서 초과가 하나라도 있으면 해당 조합을 한 번 센다. 보류한 경우는 분모에서 제외한다. 같은 입력을 공유하는 여러 정책을 비교했으므로 독립적인 장애 발생률로 사용할 수 없다.

[탐색 시간을 −1ns로 바꾼 반례](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8100515826)에서 이전 집계는 배치를 유지해도 절감이 있었다고 보고했다. 검산기는 같은 구간에서 두 배치의 비용 차이를 다시 계산하고 전환에 든 추가 준비 비용과 탐색 시간을 뺀다. 탐색 시간은 0 이상의 정수여야 한다. 보류한 선택에는 후속 구간의 비용이나 대기 초과를 붙일 수 없다.

| 경로 | 유지 | 전환 후보 | 보류 | 후속 기한 초과 / 평가 | 순절감 양수 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `first` | 24 | 0 | 12 | 0 / 24 | 0 |
| `reverse` | 36 | 0 | 0 | 0 / 36 | 0 |

### 시장 입력에서 처음 5ms를 넘긴 단계

네 구간의 모든 호가에 대해 수신부터 각 단계까지 5ms를 넘긴 건수를 셌다. `dequeue`는 대기열에서 꺼낸 시점, `reading`은 작업자가 읽기 시작한 시점이다. `decision`은 주문 없이 판단을 마친 시점이고 `end`는 기록까지 마친 시점이다. **각 열은 누적값이므로 합산하지 않는다.**

| 정순 경로 | 호가 | 대기열 인출 | 읽기 시작 | 해석 완료 | 판단 | 기록 완료 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `market-peak.book_ticker.0` | 11,197 | 2,246 | 2,247 | 2,250 | 2,250 | 2,262 |
| `market-peak.book_ticker.1` | 354 | 0 | 0 | 0 | 0 | 0 |
| `market-peak.quotes.0` | 308 | 0 | 0 | 0 | 0 | 0 |
| `market-peak.quotes.1` | 261 | 0 | 0 | 0 | 0 | 0 |

가장 큰 파일에서 판단 기한을 넘긴 2,250건 중 2,246건은 대기열에서 꺼낼 때 이미 늦었다. 12건은 판단까지 5ms 이내였고 기록을 마칠 때 초과했다. `load/first/market-peak.book_ticker.0.json.gz`의 `samples`에서 기록을 포함해 처음 늦은 입력과 다음 입력을 비교했다. 입력 번호는 0부터 세며 시각은 각각 수신부터 누적 ms다.

| 입력 번호 | 대기열 인출 | 읽기 시작 | 해석 완료 | 판단 | 기록 완료 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 249 | 4.978 | 4.979 | 4.991 | 4.993 | 5.020 |
| 250 | 5.039 | 5.041 | 5.053 | 5.056 | 5.076 |

이 기록은 지연이 나타난 단계를 보여 준다. 앞선 기록이 다음 대기를 얼마나 늘렸는지는 따로 측정하지 않았다.

### 처음 늦어진 입력

`reverse`는 시험 경로의 순서를 뒤집었다. 매 회차의 입력 순서는 같다. 다음 표는 일반 부하 B1에서 5ms를 처음 넘긴 행동과 그 회차의 전체 초과 건수다. 입력 번호는 0부터 센다. 읽기·판단·완료는 모두 해당 입력 수신부터의 누적 ms다. `O8`은 신규 명령의 마지막 바이트를 썼을 때, `none`은 발행할 명령이 없어 판단을 마쳤을 때 완료된다. 각 원시 기록은 `load/{묶음}/normal-{경로}.json.gz` 파일의 `samples`에서 찾을 수 있다.

| 묶음과 경로 | 초과 / 전체 | 첫 입력 번호 | 명령 | 읽기 | 판단 | 완료 |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| `first/normal-direct` | 1 / 200 | 30 | `none` | 5.767 | 5.920 | 5.920 |
| `first/normal-python` | 0 / 200 | — | — | — | — | — |
| `first/normal-rust` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-direct` | 25 / 200 | 5 | `none` | 1.359 | 7.316 | 7.316 |
| `reverse/normal-python` | 9 / 200 | 25 | `none` | 4.928 | 5.012 | 5.012 |
| `reverse/normal-rust` | 0 / 200 | — | — | — | — | — |

정순 `direct`의 30번 입력은 대기열에서 꺼낼 때 이미 5.735ms가 걸렸다. 작업자가 5.767ms에 읽어 5.878ms에 해석을 마쳤고, 판단은 5.920ms, 기록까지는 6.094ms에 끝났다. 역순에서 같은 입력을 꺼내기까지 0.626ms, 판단까지 0.700ms, 기록까지 0.779ms가 걸렸다. 두 번 모두 명령은 없었다. 호스트 경합과 스케줄링이 각각 얼마나 영향을 줬는지는 분리하지 않았다. 초과가 없는 회차는 `—`로 표시했다.

### 관측 기록을 마치는 데 걸린 시간

명령 없는 입력도 계측과 관측 기록을 남긴다. 같은 1,200건 중 수신부터 각 소비자의 `end`까지 5ms를 넘긴 입력은 **38건**이다. 이 구간은 관측 기록과 필요한 송신을 끝낼 때까지다. 작업자 통계 출력은 그 뒤에 실행된다. 행동 기한을 넘긴 35건이 여기에 포함되므로 마지막 두 열은 합치지 않는다. 저장소 동기화와 장애 복구는 아래 계정 시험에서 따로 다룬다.

| 묶음과 경로 | 소비자 종료 p99 ms | 최대 ms | 종료 5ms 초과 | 행동 기한 초과 |
| --- | ---: | ---: | ---: | ---: |
| `first/normal-direct` | 1.579 | 6.094 | 1 / 200 | 1 / 200 |
| `first/normal-python` | 2.228 | 3.671 | 0 / 200 | 0 / 200 |
| `first/normal-rust` | 2.188 | 3.243 | 0 / 200 | 0 / 200 |
| `reverse/normal-direct` | 10.892 | 19.003 | 27 / 200 | 25 / 200 |
| `reverse/normal-python` | 11.820 | 20.110 | 10 / 200 | 9 / 200 |
| `reverse/normal-rust` | 1.940 | 4.018 | 0 / 200 | 0 / 200 |

### 계정 기록과 전송 중단

네 합성 경로를 전송처별로 각 128회 실행했다. 권한 소비·원장·기록 동기화까지 포함하는 별도 직렬 측정이다. 기본 설정에서 파일과 로컬 소켓 각각 필수 전송 판단 1,408건과 명령 1,664건에 누락·미완료·추가 전송은 0건이었다. 단위는 ms다. 교체의 두 하위 유형과 거부 중 예약 충돌은 중복 합산하지 않는다. 철회는 전송을 차단해야 하는 사례다.

교체는 8ms, 다른 필수 전송 판단은 5ms가 기한이다. 파일과 소켓을 합쳐 2,816건 중 2,708건이 기한을 넘겼다. 이 표는 현재 설치에서 기본 동기화를 검증한 결과다. 뒤에 나오는 이전 빌드와의 8쌍 비교에서는 별도로 2,758건이 늦었다.

| 행동 | 전송처별 건수 | 파일 p50 / p99 | 초과 | 소켓 p50 / p99 | 초과 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 필수 전송 | 1,408 | 14.978 / 49.285 | 1,357 | 14.908 / 49.183 | 1,351 |
| 신규 | 512 | 15.676 / 22.128 | 512 | 15.720 / 25.197 | 512 |
| 정정 | 256 | 10.374 / 19.322 | 256 | 10.379 / 17.378 | 256 |
| 취소 | 256 | 5.238 / 8.925 | 205 | 5.166 / 10.336 | 199 |
| 교체 | 256 | 32.052 / 64.688 | 256 | 35.069 / 57.256 | 256 |
| 확정 후 교체 | 128 | 42.155 / 65.240 | 128 | 43.037 / 64.141 | 128 |
| 동시 의무 교체 | 128 | 21.025 / 29.540 | 128 | 21.041 / 35.069 | 128 |
| 헤지 | 128 | 15.624 / 21.805 | 128 | 15.723 / 23.416 | 128 |
| 주문 없음 | 512 | 5.129 / 9.579 | 372 | 5.122 / 8.435 | 364 |
| 거부 | 640 | 10.779 / 24.681 | 640 | 10.598 / 25.984 | 640 |
| 예약 충돌 | 512 | 5.148 / 10.158 | 381 | 5.162 / 7.815 | 383 |
| 철회로 차단 | 128 | 21.024 / 30.035 | 128 | 21.107 / 37.931 | 128 |

기본 동기화와 프로세스 장애 한정 후보를 사전 순서로 교차한 32회는 별도 표본이다. 기한을 검사하는 분모는 필수 전송 판단이다.

| 전송처 | 정책 | 초과 / 필수 | p50 ms | p99 ms |
| --- | --- | ---: | ---: | ---: |
| `record` | `full` | 691 / 704 | 15.935 | 61.022 |
| `record` | `process_wal` | 26 / 704 | 0.875 | 17.729 |
| `socket` | `full` | 687 / 704 | 15.873 | 53.972 |
| `socket` | `process_wal` | 21 / 704 | 0.879 | 8.683 |

기본 설정을 유지했다. 첫 바이트 전, 일부 기록 후, 접수 뒤 응답 유실에서 송신 프로세스를 중단해도 재전송은 0건이었다. 준비 대기 중 재검사에서 11건은 발행을 보류하고 변경 없는 한 건만 진행했다. 별도 한도 시험 3,072회에서 마지막 여유를 놓고 경쟁한 위임 방식은 256회에 한 건씩 허용·거부했다. 유휴 위임에서는 다른 주체가 쓸 수 없던 잔량의 합이 1,280단위였다. 모의 한도 반환 시간에 실제 거래소 효력과 체결은 포함되지 않는다.

### 필수 전송 판단이 기한을 넘긴 시점

한 판단에 여러 사건이 있어도 시작 시각은 한 번만 잡는다. 예를 들어 교체는 취소와 새 명령을 같은 구간에서 잰다. [사례별 시작·종료 사건](https://github.com/hyophyop/qmtl/blob/next/scripts/action_cases.py)을 기준으로 마지막 사건의 `Journal.apply` 호출 직전, 반환 직후, 마지막 명령의 첫 바이트와 끝 바이트를 쓴 직후까지 초과한 건수를 셌다. 각 열은 누적값이다. 반환까지 걸린 시간에는 앞선 사건과 계산, 기록 확인, 동기화가 포함된다.

| 표본 | 설정 | 전송처 | 필수 | 호출 전 | 반환 후 | 첫 바이트 | 끝 바이트 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `actions` | `full` | `record` | 1,408 | 1,083 | 1,347 | 1,354 | 1,357 |
| `actions` | `full` | `socket` | 1,408 | 1,068 | 1,348 | 1,351 | 1,351 |
| `paired` | `full` | `record` | 704 | 558 | 691 | 691 | 691 |
| `paired` | `full` | `socket` | 704 | 553 | 686 | 687 | 687 |
| `paired` | `process_wal` | `record` | 704 | 16 | 26 | 26 | 26 |
| `paired` | `process_wal` | `socket` | 704 | 9 | 21 | 21 | 21 |
| `dispatch` | A | `record` | 1,408 | 1,152 | 1,408 | 1,408 | 1,408 |
| `dispatch` | A | `socket` | 1,408 | 1,150 | 1,408 | 1,408 | 1,408 |
| `dispatch` | B | `record` | 1,408 | 1,113 | 1,371 | 1,378 | 1,378 |
| `dispatch` | B | `socket` | 1,408 | 1,107 | 1,377 | 1,379 | 1,380 |

`load/actions.json.gz`의 2,708건 중 2,695건은 반환 때 이미 늦었다. 이후에 초과한 13건은 모두 취소였다. `load/paired.json.gz`에서 프로세스 장애에 한정한 설정도 초과 47건 전부가 반환 때 이미 늦었다. `cost/dispatch.json.gz`의 8쌍 비교에서는 이전 빌드 A와 검토 빌드 B의 반환 시점 초과가 각각 2,816건과 2,748건이었다. B에서 이후 초과한 10건도 모두 취소였다. 마지막 쓰기만 줄여도 반환 전에 발생한 초과는 남는다.

## 응답을 받기 전에 연결이 끊기면

[두 SDK와 두 배포 모드](services.md)의 각 조합에서 [유효한 JSON이 먼저 도착하는 경우](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/response_completion.json)를 시험했다. 전체 길이에서 4바이트가 모자란 채로 연결이 닫혔다. [전송 경계](../architecture/architecture.md)의 판정은 `observed.json`의 `pairs`에서 `responses`로 확인한다.

- `ready`, `lookup`, `trace`의 12건은 `transport / connection_failed`였다. `submit`, `resume`의 8건은 `gateway / outcome_unknown`이었다. 서버가 각 호출을 한 번만 처리했다.
- 각 프로젝트에서 원래 요청 ID로 접수와 같은 실행을 찾았고 1–20번 적용과 결과가 일치했다. 자동 재시도, 추가 접수·적용·기록용 명령은 모두 0건이었다.
- [서비스 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_services.py)은 반대 방향으로 발행 요청을 자른다. 접수·실행 0건을 확인한 뒤 같은 요청을 온전히 보내면 한 번 접수된다. [연결 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_responses.py)은 읽기 권한 변경의 일부만 도착했을 때도 이전 버전이 유지되는지 확인한다.

### 커널의 판단을 받지 못하면

[서비스 내부의 한 차례 송수신](../architecture/architecture.md)도 끝까지 확인한다. [첫 반례](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097642959)에서 읽기 실패 뒤의 호출이 앞선 판단을 받았다. [경계 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_kernel_exchange.py)에서는 쓰기 적체, 나뉜 응답과 늦은 줄바꿈, 읽기 중단과 취소 뒤 해당 파이프에 새 요청을 보내지 않았다. 온전한 도메인 거부 뒤에는 다음 요청을 처리했다.

[실제 기록 커널의 시험](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097855429)에서는 다음 판단을 읽을 수 있게 된 직후 읽기를 중단했다. 저널의 세 사건이 남았다. 소유자를 다시 열어 원래 요청을 재개했을 때 한 사건과 기록용 명령 하나가 추가됐다. 반복해도 네 사건이었고 명령은 추가되지 않았다. 이 검사는 부하 측정과 별도로 실행한다.

```sh
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -p no:cacheprovider -q -W error \
  tests/runtime/test_kernel_exchange.py tests/runtime/test_recording_continuation.py
```

## 철회한 뒤 같은 요청을 읽는다

[#2146의 반례](https://github.com/hyophyop/qmtl/issues/2146#issuecomment-8096259577)에서는 철회를 기록한 설정이 없어지자 이전 승인이 다시 유효해질 수 있었다. [읽기 권한 계약](../contracts/core_loop.md)과 [독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/read_permission.json)을 기준으로 네 설치 조합에서 같은 순서를 확인했다. `observed.json`의 `pairs`에서 각 조합의 `permissions`를 읽는다.

| 조작 | 관측한 결과 |
| --- | --- |
| 허용 반복 → 철회 → 철회 반복 → 재허용 → 재허용 반복 | 판본 1 → 2 → 2 → 3 → 3. 중간에 월드 서비스를 다시 시작했다. |
| 변경 중 쓰기 5종 중단 | 최초 설정이 유지됐다. 일부만 확정된 변경은 0건이다. |
| 변경 후 기록 6종 손상 | 조회·재개·추적·제출, 기록용 재개와 권한 변경을 모두 보류했다. 원본 복구 후 철회를 유지했다. |
| 재허용 후 동일 ID 재개 | 기존 분석 결과는 그대로 읽었다. 첫 명령을 쓰기 전에 멈춘 B1은 이전 승인으로 진행하지 못했다. 추가 접수·실행·명령은 0건이다. |

응답 전 판본 전환은 [서비스 단위 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_read_permission.py)에서 처리 단계 사이의 판본을 고정해 검증했다. 설치 시험은 실제 저널의 중단과 복구를 다룬다. 두 원본의 동시 유실이나 전체 볼륨의 과거 시점 복원은 별도 백업과 대사가 필요하다.

## 접수한 계획으로만 실행한다

[접수 근거 #2144](https://github.com/hyophyop/qmtl/issues/2144)의 [첫 반례](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8094881459)에서는 발행 근거가 하나도 없는데 분석까지 진행됐다. 제출 뒤 저장된 매수와 매도 포트를 바꾸자 스프레드는 −1, −2, −3으로 시작했고 첫 평균은 −2틱이었다.

수정 후 `pairs[].receipts`와 [독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/receipt_confirmation.json)을 대조했다. 각 조합에서 처음 저장할 때의 누락·변경·실패 7건은 모두 접수와 실행 증가가 0건이었다. 확정 뒤에는 실행할 정의 변경, 접수 근거 유실, 검사용 지문 유실을 각각 주입했다. 조회·재개·재제출 모두 `receipt` 단계의 `recovery_required`로 멈췄다. 근거를 되돌린 뒤 같은 실행의 첫 세 스프레드는 1, 2, 3이고 평균은 2틱이었다. 추가 실행과 적용은 없었다.

커밋 관측 시각만 빠진 경우에는 `durable_ns`를 미측정으로 남겼다. 태그 순서를 바꾸고 Gateway를 재시작해도 같은 실행을 조회했다. 소유 세대가 빠진 기록용 전송은 [별도 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_paper.py)에서 확인했다. 접수와 검증 기록을 함께 지우거나 원본과 지문을 동시에 바꾼 경우는 범위 밖이다.

## 미확정 쓰기에서 재개한다

[부분 기록 #2143](https://github.com/hyophyop/qmtl/issues/2143)의 [첫 반례](https://github.com/hyophyop/qmtl/issues/2143#issuecomment-8094523044)에서는 오류가 없어도 원천 10건 중 0건을 기록한 실행이 완료로 표시됐다. 설치본의 전용 시험 프로젝트에서 쓰기 오류를 반환하지 않고 기록을 건너뛰거나 일부를 바꿨다. 네 조합의 `pairs[].confirmations`와 [독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/confirmation_failures.json)을 대조했다.

| 변경한 기록 | 조합당 사례 | 최초 실행 / 원천 / 확인 | 같은 접수로 재개·조회·재기동 후 |
| --- | ---: | --- | --- |
| DAG 결과 또는 원천 관측 | 4 | 0 / 0 / 0 | 1 / 10 / 1 |
| Gateway 확인 | 2 | 1 / 10 / 0 | 1 / 10 / 1 |

최초 응답은 모두 `recovery_required`였다. 같은 실행의 결과 지문은 최초로 기록된 뒤 유지됐다. 전송은 [실행 계약](../architecture/execution.md)에 따라 `load/confirmed.json`에서 별도로 확인했다. 본문·위치 누락, 최종 기록 삭제, 전송 내용 변경에서 예약 10개와 기존 기록 3건을 유지했다. 실패 직후, 복구 뒤 같은 요청, 반복, 재시작 후 반복의 명령 수는 각각 0·1·0·0건이었다. [예외와 커밋 실패](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_recording_continuation.py)도 분리해 시험했다. 커밋 뒤 모든 원본과 검증 근거가 함께 사라진 경우는 검증하지 않았다.

[후속 결과의 저장 #2149](https://github.com/hyophyop/qmtl/issues/2149)에서는 [11번을 저장하며 6번을 잃은 사례](https://github.com/hyophyop/qmtl/issues/2149#issuecomment-8098015232)를 출발점으로 삼았다. 예측과 평가에서 기존 관측·부모 결과·Gateway 확인을 각각 삭제하거나 바꿨다. 네 조합에 12건씩 발생한 장애는 모두 `research_journal`에서 결과 공개를 보류했다. [소유자별 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/study_append.json)을 `pairs[].lineage`와 대조한다.

- DAG 저장 실패 시 이전 10개 또는 11개 관측과 부모 결과가 유지됐다. Gateway 확인만 실패한 경우에는 새 관측과 DAG 결과까지 남았다.
- 기존 부모를 다시 읽고 다른 판본도 완료했다. 장애를 제거하고 같은 ID로 재개·반복·조회한 뒤 두 서비스를 다시 열어도 원래 영수증과 결과 참조가 일치했다. 주문은 0건이었다.

[조상 실행의 확인 #2150](https://github.com/hyophyop/qmtl/issues/2150)에서는 학습→예측, 예측→평가와 학습→평가를 각각 검사했다. [두 소유자가 서로 다른 정상 형식의 결과를 가진 반례](https://github.com/hyophyop/qmtl/issues/2150#issuecomment-8099699170)를 포함한다. [세 관계와 일곱 장애](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/study_lineage.json)의 조합을 네 설치 환경에 적용해 `pairs[].parents`의 84건을 확인했다.

- 각 경우 기존 결과의 조회·추적·재개·재제출과 새 요청의 제출·재개·재제출 모두 `research_journal / recovery_required`가 됐다. 새 요청의 접수 한 건만 추가되고 원천·결과·확인·주문은 추가되지 않았다. 별도 판본은 완료됐다.
- 원본을 복구한 뒤 새 요청의 같은 ID로 재개하면 결과와 확인이 한 건씩 늘었다. 재제출과 두 소유자 재시작 뒤에도 참조가 유지됐다. 앞선 실행도 같은 결과였다. 알려지지 않은 참조와 다른 주체의 거부는 [계약](../contracts/forecast.md)과 [서비스 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_forecast.py)에서 따로 확인한다.

## 같은 기록을 더 적게 전송한다

[#2142](https://github.com/hyophyop/qmtl/issues/2142)의 A는 [75c377d1](https://github.com/hyophyop/qmtl/commit/75c377d1), B는 [2a6bd65b](https://github.com/hyophyop/qmtl/commit/2a6bd65b)다. [비교 순서](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_continuation.json)는 경로마다 A·B·B·A를 8회 반복했다. 전송은 파일과 로컬 소켓에서 같은 네 경로와 기본 `FULL` 동기화를 썼다. 연구는 로컬 모드에서 Python 세션으로 학습·예측·평가를 마친 뒤 조회·재개·추적을 각각 세 실행에 적용했다. `cost/raw.json.gz`와 `cost/observed.json`에서 시각·근거·바이트를 검산한다.

[반복 측정 중단과 재개](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099881343) 때 첫 비교와 추가 SDK 8쌍의 파일 세 개를 보존했다. A의 휠에서 커널을 복구해 양쪽의 커널과 실행 지문이 일치하는지 대조했다. 저장이 끝나지 않은 전송 측정은 별도로 8쌍 모두 다시 실행했다.

- A는 전송 저널을 사건마다 두 번 재생했다. B는 최종 위치와 모든 기록이 직전 확정본과 같을 때 한 사건을 이어서 계산한다. 변경·재시작·실패 뒤에는 다시 재생한다. 권한과 예약 검사를 유지했다.
- 연구에서 B는 두 소유자의 접수와 결과 지문을 확인한다. Gateway는 회신에 담긴 결과와 원래 제출로 참조와 추적을 다시 구성한다. 주체·권한, 원천과 상위 실행의 근거를 호출마다 확인한다.

내부 전송량은 시간 측정과 분리해 셌다. 커널은 79개 사건을 한 번씩 처리하며 줄바꿈을 포함한 파이프 양방향을 셌다. 준비와 검산은 제외했다. 연구 본문은 9회 호출의 Gateway–DAG JSON 요청과 응답이고, 연구 HTTP는 이 본문을 포함한다. 두 행은 합산하지 않는다. HTTP는 요청 줄·상태 줄·헤더·본문을 포함하고 TCP·TLS 비용을 제외한다.

| 경계 | 빌드 | 왕복 | 요청 B | 응답 B | 합계 B |
| --- | --- | ---: | ---: | ---: | ---: |
| 커널 파이프 | A | 158 | 245,693 | 352,334 | 598,027 |
| 커널 파이프 | B | 79 | 14,165 | 23,162 | 37,327 |
| 연구 본문 | A | 9 | 7,569 | 6,913 | 14,482 |
| 연구 본문 | B | 9 | 2,235 | 2,541 | 4,776 |
| 연구 HTTP | A | 9 | 10,488 | 8,230 | 18,718 |
| 연구 HTTP | B | 9 | 5,151 | 3,522 | 8,673 |
| 권한 HTTP | A | 36 | 14,290 | 9,610 | 23,900 |
| 권한 HTTP | B | 36 | 14,290 | 8,278 | 22,568 |

재사용할 자리가 비었을 때 연구 HTTP의 새 연결은 A 9개, B 1개였다. [권한 확인](../architecture/architecture.md)은 두 내부 독자의 순서에 따라 같은 주체와 동작으로 36번 대조했다. 새 연결은 A 36개, B 2개였다. B에서 각 자리를 사용 중이면 연구 9회와 권한 확인 36회 모두 개별 연결로 끝났다. 모든 요청은 새 권한 판단과 응답을 받았다.

[두 가지 전송 실험](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098437957)을 거쳐 응답 버퍼링은 제외하고 JSON 응답에서 서버 버전 헤더만 뺐다. 요청 로그와 날짜·본문 유형·길이는 유지했다. 권한 HTTP에서 줄어든 양은 응답마다 37바이트, 총 1,332바이트다.

지연은 `perf_counter_ns`로 잰 ms다. 마지막 열은 회차별 중앙값이 B에서 작았던 횟수다. 측정 시작 시 1분 부하 평균 범위는 전송 11.31–15.55, 연구 14.99–15.42였다. 공유 호스트에서 순서 차이를 줄인 관측이며 각 변경의 효과를 따로 추정하지 않았다.

| 구간 | 빌드당 표본 | A p50 / p99 | B p50 / p99 | B 중앙값 감소 |
| --- | ---: | ---: | ---: | ---: |
| 저널 사건 | 2,528 | 6.330 / 12.076 | 5.686 / 11.078 | 8 / 8 |
| 구간 마지막 처리 | 128 | 133.475 / 190.719 | 118.717 / 191.961 | 8 / 8 |
| 준비·검산 포함 | 128 | 196.408 / 282.705 | 179.545 / 278.730 | 8 / 8 |
| SDK 호출 | 144 | 3.793 / 6.044 | 2.826 / 4.467 | 8 / 8 |
| SDK 9회 | 16 | 34.459 / 39.168 | 25.876 / 28.818 | 8 / 8 |

사건별 시간은 진입부터 커밋 또는 명령의 마지막 바이트까지, 구간은 준비 직후부터 최종 사건 처리까지다. 준비·검산에는 저널 생성, 전송처 읽기, 재생과 중복 키 검사도 넣었다. SDK는 호출부터 결과 반환까지와 첫 호출부터 아홉 번째 반환까지다. 16묶음의 p99는 관측 최댓값이다.

입력, 모든 판단과 전송처의 416개 명령 139,072바이트가 일치했다. B에서 사건과 구간의 중앙값은 줄었고 구간 p99는 190.719ms에서 191.961ms로 늘었다. 개별 사건의 최댓값은 38.045→77.483ms, 구간 최댓값은 214.211→308.350ms였다. 전송을 완료해도 기한을 넘길 수 있다.

| 빌드 | 전송처 | 필수 | 미발행 | 미완료 | 기한 초과 |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 176 | 0 | 0 | 176 |
| A | socket | 176 | 0 | 0 | 176 |
| B | record | 176 | 0 | 0 | 176 |
| B | socket | 176 | 0 | 0 | 174 |

### 별도 SDK 세션 비교

[이전 후보의 결과와 추가 측정 계획](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8095299082)에서 SDK 호출의 p99가 늘었다. 이 조건을 다시 확인하려고 위 첫 비교와 별도로 양쪽을 각각 새 프로젝트에서 8번 더 기동했다. 각 세션 쌍에서 같은 A·B·B·A 8회와 호출 순서를 유지했다. `cost/repeat.json.gz`의 프로젝트 식별자와 측정 시각이 겹치지 않는지 검산한다. SDK 호출은 기한 미지정이며 기동·준비는 구간 밖이다.

1분 부하 평균은 14.51–16.95였다. `call_ns`는 전체 호출, `drain_ns`는 아홉 호출을 끝낼 때까지이며 각 행의 단위는 ms다. 마지막 열은 8개 세션 쌍에서 B의 p50과 p99가 각각 더 낮았던 쌍의 수다. 표의 분위수는 각 쌍의 표본을 모두 모아 산출했다.

| 구간 | 빌드당 표본 | A p50 / p99 | B p50 / p99 | B 감소 쌍 p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `call_ns` | 1,152 | 3.914 / 6.253 | 2.887 / 5.430 | 8 / 7 |
| `drain_ns` | 128 | 35.464 / 49.725 | 26.092 / 72.677 | 8 / 7 |
| `lookup` | 384 | 3.961 / 6.896 | 2.921 / 6.477 | 8 / 7 |
| `resume` | 384 | 3.884 / 7.033 | 2.806 / 5.560 | 8 / 7 |
| `trace` | 384 | 3.912 / 5.640 | 2.911 / 4.649 | 8 / 8 |

추가 8쌍에서 SDK 호출과 아홉 호출 묶음의 중앙값은 모든 쌍, p99는 각각 7쌍에서 낮아졌다. 묶음 전체의 p99는 B에서 더 컸다. 일곱 번째 쌍에서 연속한 두 묶음이 209.405ms와 72.677ms 걸렸다. 긴 묶음의 첫 세 조회에 79.074ms, 64.465ms, 41.834ms가 걸렸다. 정체 원인은 확인하지 못했다.

### SDK 32쌍의 긴 지연 확인

[추가 측정 계획](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099675371)에 따라 같은 두 빌드로 32쌍을 더 열었다. `cost/tail.json.gz`의 64개 프로젝트는 서로 다르고 앞의 18개와도 다르다. 각 쌍에서 같은 순서와 확인을 유지했다. 앞 두 표본과 구분해 4,608회와 512묶음의 응답과 시각을 모두 검산했다. 호스트의 1분 부하 범위는 6.52–9.13였다. 단위는 ms다.

| 구간 | 빌드당 표본 | A p50 / p99 / 최대 | B p50 / p99 / 최대 | B 감소 쌍 p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `call_ns` | 4,608 | 2.988 / 5.393 / 22.421 | 2.227 / 3.778 / 10.599 | 32 / 29 |
| `drain_ns` | 512 | 27.183 / 48.355 / 75.481 | 20.192 / 33.445 / 41.953 | 32 / 31 |
| `lookup` | 1,536 | 3.074 / 6.541 / 20.058 | 2.278 / 3.830 / 9.657 | 32 / 26 |
| `resume` | 1,536 | 2.942 / 5.464 / 22.421 | 2.181 / 3.651 / 10.599 | 32 / 29 |
| `trace` | 1,536 | 2.961 / 5.145 / 14.699 | 2.229 / 3.868 / 9.090 | 32 / 26 |

모든 쌍에서 호출과 묶음의 중앙값이 줄었다. p99는 호출 29쌍, 묶음 31쌍에서 줄었다. 8쌍을 측정할 때보다 호스트 부하가 낮았다. 이 구간에서는 다른 빌드나 검증을 시작하지 않았고 호스트의 다른 작업은 통제하지 않았다. 앞선 지연의 원인과 다른 환경의 개선 폭을 이 결과로 판단할 수 없다.

### 별도 전송 구간 비교

이전 후보의 첫 비교에서 [구간 p99가 늘어](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098281292) 같은 순서와 동기화로 8쌍을 더 측정했다. `cost/dispatch.json.gz`의 모든 구간은 첫 비교 뒤에 새로 시작했다. 각 쌍의 입력·판단·전송 바이트와 동기화가 같은지 검사한 뒤 원래 시각을 모아 분위수를 구했다. 1분 부하 평균 범위는 5.18–12.27이었다. p50과 p99의 단위는 ms다. 마지막 열은 각 분위수가 줄어든 쌍의 수다.

| 구간 | 빌드당 표본 | A p50 / p99 | B p50 / p99 | B 감소 쌍 p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `drain_ns` | 1,024 | 127.303 / 173.595 | 113.570 / 154.563 | 8 / 7 |
| `event_ns` | 20,224 | 6.128 / 11.063 | 5.422 / 10.145 | 8 / 8 |
| `verified_ns` | 1,024 | 187.151 / 238.360 | 171.614 / 218.597 | 8 / 7 |

| 빌드 | 전송처 | 필수 | 미발행 | 미완료 | 기한 초과 |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 1,408 | 0 | 0 | 1,408 |
| A | socket | 1,408 | 0 | 0 | 1,408 |
| B | record | 1,408 | 0 | 0 | 1,378 |
| B | socket | 1,408 | 0 | 0 | 1,380 |

세 구간 모두 합산 p50과 p99가 줄었다. 단일 사건의 최댓값은 56.358→22.716ms, 구간은 241.128→180.694ms였다. 8쌍 중 1쌍은 구간의 p99가 늘었다. B도 필수 판단 2,816건 중 2,758건이 기한을 넘겼다. 이 조건에서 5ms 처리를 요구하는 계획은 계속 보류한다.

[별도 진단](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098580216)에서는 호출자 측 `Journal.apply`의 총 경과 중 후보의 DB 트랜잭션 종료가 80.76%, 커널 호출이 14.70%, 저장된 전체 기록 대조가 1.33%였다. 트랜잭션 종료에는 대기 시간이 포함된다. 전송을 허용하기 전에 동기화와 모든 기록 대조를 유지했다. 이 계측을 더한 128구간은 위 집계와 분리했다.

### 구간을 모두 처리하는 데 든 시간

각 행에서 전송은 준비 직후부터 마지막 사건까지, SDK는 첫 호출부터 아홉 번째 응답까지를 합산했다. 설치나 구간 사이의 대기는 제외했다. 별도 표본을 합치지 않았으며 첫 두 종류의 원본은 `cost/raw.json.gz`에 있다. 나머지 행의 이름은 `cost/` 아래 파일에서 확장자를 뺀 값이다.

| 원본 | 빌드당 구간 | A 합계 초 | B 합계 초 |
| --- | ---: | ---: | ---: |
| `raw/recording` | 128 | 17.101 | 15.589 |
| `dispatch` | 1,024 | 129.517 | 116.137 |
| `raw/study` | 16 | 0.559 | 0.417 |
| `repeat` | 128 | 4.617 | 3.619 |
| `tail` | 512 | 14.288 | 10.629 |

## 새 실행으로 재검증한다

기존 결과를 덮어쓰지 않는다. 전체 Git 이력과 [빌드 도구](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md), Docker Desktop, 시세 파일을 받을 네트워크가 필요하다. 외부 서비스의 자격 증명이나 패키지를 공개하지 않는다. 아래 명령은 새 작업 트리에서 측정하고 원래 체크아웃에서 검산한다. 임시 경로 `$out`에 작업 트리와 전용 패키지를 보존한다.

```sh
(
set -eu
umask 077
export UV_PYTHON=3.11
export QMTL_JAVA="${QMTL_JAVA:-$(command -v java)}"
"$QMTL_JAVA" -version
out=$(mktemp -d /tmp/qmtl-m7.XXXXXXXX)
git worktree add --detach "$out/source" 2a6bd65b98c34c6dfc2ad8209e11af9447f3781b
git worktree add --detach "$out/base" 75c377d17b898d6634ac5a919e39c936ee3d5701
(
  cd "$out/source"
  bash scripts/install_questdb.sh "$out/questdb"
  export QMTL_QUESTDB_JAR="$out/questdb/questdb.jar"
  cabal update
  cabal build exe:qmtl-kernel
  (cd "$out/base" && cabal build exe:qmtl-kernel)
  run="$out/product"
  PYTHONPATH="$PWD/python" uv run --locked python -m scripts.recording_cost "$out/cost" --base "$out/base"
  PYTHONPATH="$PWD/python" uv run --locked python -m scripts.repeat_cost "$out/cost" --base "$out/base"
  PYTHONPATH="$PWD/python" uv run --locked python - "$out/base" "$out/cost/tail.json.gz" <<'PY'
import gzip
import json
from pathlib import Path
import sys

from scripts.recording_cost import capture

base, archive = map(Path, sys.argv[1:])
if archive.exists():
    raise SystemExit("choose a new capture")
sessions = [capture(base, "study_probe.py") for _ in range(32)]
data = json.dumps(sessions, separators=(",", ":")).encode()
with archive.open("xb") as stream:
    stream.write(gzip.compress(data, mtime=0))
PY
  uv run --locked python -m scripts.product_trial capture "$run" --retain-packages "$out/packages"
  mv "$out/cost" "$run/cost"
  uv run --locked python -m scripts.check_guest --packages "$out/packages" --report "$run/guest.json"
  mkdir "$run/upgrade"
  for stage in M4 M5 M6 V5 V6
  do
    PYTHONPATH="$PWD/python" QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" \
      uv run --locked python -m scripts.upgrade_trial --from-stage "$stage" > "$run/upgrade/$stage.json"
  done
  uv run --locked python -m scripts.market_observations "$out/market" --fetch \
    --capture 12 1796119551752000 1796119561752000 peak
  uv run --locked python -m scripts.product_load "$run/load" --packages "$out/packages" --market "$out/market"
)
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.verify_product "$out/product" --seal --summary
printf '%s\n' "$out"
)
```

빌드·SDK·데이터 판본·시계·부하·기한·동기화·배치·장애 범위가 바뀌면 해당 연산과 경계를 다시 측정한다. `--seal`은 지정한 측정 커밋에서 새 기록의 색인을 한 번 만든다. 제품 코드까지 바뀐 경우 별도 판본으로 결과와 검산기를 함께 관리한다. 이전 결과로 새 환경의 처리 기한이나 권한을 승인하지 않는다.
