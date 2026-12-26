# 연구와 기록용 실행의 검증 범위

[로드맵 M7](../roadmap.md#m7)에서 **Python과 Rust의 두 DAG, 관측 시점을 고정한 학습, B1의 승인·기록·철회와 대사**를 확인했다. 로컬 프로젝트와 외부 서비스에서 같은 선언을 썼다. 실제 거래소 전송은 0건이다. 실전 승인, 처리 기한 보장과 물리 호스트 유실 복구는 이 결과로 허용하지 않는다.

- [첫 평균 실습](../getting_started.md) → [학습과 사후 평가](forecast.md) → [전략과 월드 대사](campaign.md) 순서로 따라간다. 각각 입력과 권한을 따로 갖는다. 첫 실습에서 얻은 평균이 B1의 거래 신호로 사용되지는 않는다.
- [저장한 검증 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product)에서 `index.json`은 측정한 소스와 보고서 목록, `observed.json`은 설치와 인계 결과다. `raw.json.gz`에는 설치 단계와 실행 이력이 있다. [진행 기록](progress.md)에서 이슈·PR과 그 이후 상태를 조회한다.

## 저장한 결과를 검산한다

[검증 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비한 체크아웃에서 실행한다. 첫 명령은 보존한 원시 자료로 결과를 다시 계산하고 현재 소스도 대조한다. 다른 커밋에서 과거 결과만 검산하려면 `--compare-source`를 뺀다. 설치·시세 다운로드나 실행기 재기동은 없다.

```sh
(
  export UV_PYTHON=3.11 PYTHONPATH="$PWD/python"
  uv run --locked python -m scripts.verify_product --compare-source --summary
  uv run --locked python -m scripts.latency_report verification/m7-product/load/first
  uv run --locked python -m scripts.action_report verification/m7-product/load/actions.json.gz
  uv run --locked python -m scripts.action_report verification/m7-product/load/paired.json.gz
  uv run --locked python -m scripts.budget_trial verification/m7-product/load/capacity
)
```

아래에서 `pairs[].startup` 같은 표기는 `observed.json`의 `pairs`에서 SDK와 모드를 고른 뒤 읽을 필드다. 예를 들어 `pairs["qmtl-rs/distributed"]["startup"]`에서 외부 서비스에 접속하는 Rust의 기동 실패를 확인한다. 원본인 `raw.json.gz`의 `matrix`는 배열이다. `stage`가 `matrix`인 항목 중 `sdk`와 `mode`가 같은 기록을 찾는다.

검증기는 파일 경로와 각 내용의 SHA-256을 정렬된 JSON으로 직렬화한 뒤 그 지문을 `6262a706ef0c…`와 대조한다. Git 이력이 없는 환경에서도 목록 자체의 변경을 확인한다.

`--compare-source`는 설치본, 측정 도구, 시세 추출기와 독립 집계, 입력 계약, 두 언어의 설치 안내 등 256개 파일을 현재 체크아웃과 대조한다. 검사 경로의 삭제·수정과 Git이 무시하지 않는 새 파일을 보고한다. 측정 후 만든 `scripts/verify_product.py` 자체와 설명 문서의 편집은 이 목록에 넣지 않는다.

측정 대상은 [c4da3415](https://github.com/hyophyop/qmtl/commit/c4da3415)이다. macOS 26.5.2 arm64, Apple M1 Max 10코어, GHC 9.14.1, Cabal 3.18.2.0, Python 3.11.18, Rust 1.100.1, JDK 25.0.2와 QuestDB 9.4.3을 썼다. 실행 빌드 `d48d4b47696f`, 커널 `6ae4b90f5cbe`, 호스트 휠 `c31bd3d9b0b9`, crate `76ab6919318b`의 전체 지문은 `observed.json`의 `version`에 있다. 이 지문으로 같은 설치본을 사용했는지 확인한다. 다시 빌드한 파일의 바이트가 항상 같다는 보장은 없다.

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
| Python | 0.725 | 5.861 | 5.864 |
| Rust | 20.314 | 27.713 | 27.716 |

다음 표는 별도의 설치 조합별 측정이며 단위는 ms다. 기동은 세션 시작부터 준비 응답까지다. 첫 평균은 준비를 확인한 세션에서 두 번째 `ready` 호출을 시작한 시점부터 두 제출과 조회를 거쳐 3번의 평균 2틱을 처음 읽을 때까지다. 재개는 다시 열어 기존 실행과 추적을 대조할 때까지, 확인 복구는 13건 적용 후 확인 0에서 관리자를 중단해 20건 확인까지다. 경계는 연속 입력에서 이력이 끝난 순번이다.

| SDK | 모드 | 기동 | 첫 평균 | 재개 | 확인 복구 | 경계 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Python | `pseudo-distributed` | 4,906.84 | 343.64 | 3,512.40 | 467.10 | 4 |
| Python | `distributed` | 3,647.20 | 258.21 | 3,239.14 | 405.55 | 5 |
| Rust | `pseudo-distributed` | 4,864.97 | 119.48 | 2,995.90 | 345.69 | 5 |
| Rust | `distributed` | 3,139.40 | 139.45 | 4,696.55 | 299.99 | 7 |

네 조합 모두 [독립 표본](../contracts/first_run.md)의 이력 1~13과 구독 12~20에서 12·13을 한 번씩만 반영했다. 스프레드 20개와 평균 18개, 누락과 중복 효과 0건이다. 저장 단계의 12번 공백, 구독의 14번 공백과 13번 충돌은 정상 완료를 막았다. 응답 유실과 재시작 이후에도 실행과 구독이 하나씩 남았다. 안내형 이력·구독의 최대 미적용 및 미확인 수는 각각 14건과 14건이었다. 같은 시각에는 유입을 먼저 세는 상한이다. 첫 실습에는 처리 기한을 지정하지 않았다.

별도 새 체크아웃에서 [설치 안내](../getting_started.md)의 소스 빌드부터 다시 진행했다. 이 설치의 커널·휠·실행 빌드 지문이 위 세 값과 모두 같았다. 두 언어에서 14번 평균 3틱과 재개 영수증이 일치했고 한 프로젝트에서 제출한 학습·예측·평가의 추적 내용까지 같았다. [기록 실습](campaign.md) 순서로 A 체결 뒤 B를 활성화해도 두 실행의 주문과 귀속은 각각 유지됐다. [회귀 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_campaign.py)은 B가 참여하기 전과 중단한 뒤의 계정을 대조한다. 이 추가 실행의 시간은 위 표에 합치지 않았다.

[외부 접속 절차](../getting_started.md)도 이 추가 설치본에서 확인했다. Python의 `demo`를 Rust에서 조회하고 클라이언트 전용 Python 휠로 추적했다. 20번까지 적용과 확인이 끝난 뒤 운영자를 종료했다. 다시 기동해 Rust로 원래 실행을 재개했다. 두 번의 `Ctrl+C` 모두 이 운영자가 만든 비공개 프로필을 지웠다.

### 준비 중 실패하면

[#2145](https://github.com/hyophyop/qmtl/issues/2145)의 [첫 실패](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095529817)에서 저장 서비스의 준비는 45초를 넘겼다. 별도로 [설치 시험이 준비 전 저널을 조회한 경우](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8095872694)는 시험에서 `ready`를 먼저 확인해 수정했다. [기동 계약](../architecture/architecture.md)과 [판정 표본](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/startup.json)에 따라 주소 점유, 실행 불가, 자식 종료, 부분 응답과 늦은 응답을 구별한다. 호스트 부하에 따른 [JVM 설정 비교](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095807576)에서 양쪽 모두 8회 중 2회가 기한을 넘겼다. 기본 설정과 기한을 유지했다.

[같은 빌드의 JDK 26.0.1 실행](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8098591492)도 SDK별로 새 프로젝트에서 한 번씩 확인했다. 1분 부하 평균 40.1과 43.4에서 `demo`의 시작부터 종료까지 Python 6.350초, Rust 6.315초였다. 각각 호가 20건을 반영했다. 이 시간에는 서비스 준비 외에 제출과 종료가 포함된다.

`pairs[].startup`은 설치한 네 조합에서 저장 자식만 조기 종료시킨 결과다. 로컬은 각 SDK가, 분산은 외부 운영자가 `questdb / startup_exited`를 보고했다. 새 경로와 기존 프로젝트 모두 이전 접수 수를 보존했다. 같은 경로를 다시 열어 새 프로젝트에서는 최초 접수를, 기존 프로젝트에서는 같은 실행과 추적을 확인했다. [복구 절차](services.md)를 따른다. 이 설치본의 로컬 소유자 감독은 POSIX에서 확인했다. 부하가 높을 때 기동 성공이나 Windows의 로컬 기동은 보장하지 않는다.

## 같은 판본을 다시 읽는다

[학습과 평가](../contracts/forecast.md)에서는 호가 10건에서 라벨 9건을 만들었다. 마지막 적용 575ms, 모형 완성 600ms, 판단 610ms, 대상 650ms, 사후 값 확인 655ms다. 1틱 차이에서 상승 2/3, 보유 3개에서 목표 8개까지 의도 5개, 미결 2개를 뺀 변경안 3개, 제곱 오차 1/9이다. 새 판본은 1/3과 4/9다. 실제 주문이나 예측 성능을 이 사례에서 추정하지 않는다.

[최초 반례](https://github.com/hyophyop/qmtl/issues/2140#issuecomment-8092328707)는 2번 호가의 검증 기록이 없을 때 다른 ID로 같은 판본을 바꾼 경우다. 설치한 네 조합에서 검증 기록 유실·변경과 결과 유실을 각각 주입했다. 각 손상에서 동일·정정·연장·충돌 혼합 요청 4건을 보류했다. 새 원천과 주문은 0건이고 영향받지 않은 부분 이력은 조회됐다. 근거 복구 후 같은 실행에서 원래 값을 읽고 정정 요청은 `source_conflict`로 구분했다. 원본과 검증 기록을 모두 잃은 경우를 판별하려면 별도 백업이 필요하다.

[구간을 나누어 제출한 반례 #2141](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8092870807)에서는 다른 요청이 11번을 650ms로 고정해 원래의 600ms 판단을 막았다. `pairs[].source_windows`에서 각 조합별로 재시작 뒤 올바른 세 순서와 양쪽의 시각 충돌 여섯 가지를 대조한다. 별도로 650ms 제출을 거부한 뒤 같은 판본에서 600ms 입력으로 점수 2/3과 오차 1/9를 얻었다. 경계 자료의 복구와 이전 설치에서 충돌한 판본의 격리는 [서비스 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_forecast.py)에서 확인한다.

## 한 프로젝트를 인계한다

Python 로컬 프로젝트를 백업하고 이전한 뒤 원래 경로의 재사용을 차단했다. Rust는 외부 서비스에 TLS로 연결해 같은 데이터 실행과 20개 효과를 조회했다. 기록용 명령 O8 이후 DAG 관리자와 월드 서비스를 차례로 중단한 시험에서는 각각 재검증과 새 운영자 확인까지 새 기록을 차단했다. 중단부터 재확인·재개까지 각각 0.524초와 0.524초가 걸렸다. 백업 시작부터 이전과 인증서 준비를 거쳐 Rust에서 대조하기까지는 4.749초였다. 저장소 인계 뒤에는 원래 승인으로 재개할 수 없다.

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
| M4 [31d0532a](https://github.com/hyophyop/qmtl/commit/31d0532a3ed8647a9562b51bcfce3cab38d46f32) | 2 | 2.421 | 2.780 |
| M5 [276cfb1a](https://github.com/hyophyop/qmtl/commit/276cfb1a03346feee1f628afe948bfa2067c6011) | 3 | 2.550 | 2.690 |
| M6 [b69f8f60](https://github.com/hyophyop/qmtl/commit/b69f8f60875bac2e01b169100a133881ac3c5920) | 4 | 4.483 | 3.566 |
| V5 [b2cfeedc](https://github.com/hyophyop/qmtl/commit/b2cfeedcb7efde355c6133b972e3efcc0f0e5c96) | 5 | 2.632 | 2.643 |
| V6 [31697ff2](https://github.com/hyophyop/qmtl/commit/31697ff2b5304291f29f6c0d9687ea1fdc7da334) | 6 | 4.879 | 3.504 |

각 출발점에서 이전 주체의 철회 2를 유지했고 같은 설정을 반복해도 2였다. 다시 허용한 뒤 3으로 조회했다. 이전 런타임이 제시하는 지문은 모두 거부했다. [커널만 교체하는 대조](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8096513182)에서는 V5·V6의 커널이 현재 것과 바이트까지 같아 같은 서비스 코드로 기동됐다. 다른 커널은 거부됐다. `upgrade/`의 각 파일에서 `mixed_build`, `kernel_replacement`, `permission`을 따로 확인한다.

M5·M6·V5·V6의 기존 기록은 빌드 불일치로 새 명령이 차단되고 예약 1개가 유지됐다. M6·V5·V6에서는 계정 중단과 뒤늦은 체결, 명세 정정 후 U0도 다시 확인했다. V5·V6의 학습·예측·평가는 영수증 3건과 결과 참조, 점수 2/3과 오차 1/9를 유지했다. 연구 주문은 0건이었다. 이 시험은 모든 과거 버전에서의 이전이나 구버전으로의 복귀를 보장하지 않는다.

Docker Desktop의 Linux 7.0.14 aarch64 게스트에서 두 SDK의 TLS 재접속은 각각 373.16ms와 283.52ms였다. 외부 서비스 5개와 예측 결과가 유지됐다. 별도 송신 시험에서 독립 저널을 보존하고 송신기와 임시 저장소를 제거했다. 전송 절차 시작부터 교체 송신기의 지문 확인까지 0.559초였다. 이전 세대를 거부하고 예약 10개, 가용 0개, 재전송 0건으로 대사했다. 독립 기록이 없는 대조군은 `recovery_required`였다. 같은 물리 장비의 커널 두 개를 사용했다.

## 부하별 지원 판정

**5ms 이내 처리와 호스트 장애 복구를 각각 요구한 두 계획은 네 조합의 정상·장애 시험에서 모두 보류됐다.** 같은 B1과 계정의 `limit` 요청은 `unmatched_scope`, `host`는 여기에 `unverified_host`가 추가됐다. 아래 별도 부하 시험을 진행 중인 프로젝트의 권한으로 사용하지 않는다.

### 커널과 대기열

[사전 기준](replay.md)과 [M5의 입력·명령·판단](latency.md)을 대조했다. `-O1`, `+RTS -T -N2`, 같은 호스트의 단조 시계로 계측·기록을 포함해 측정했다. 전용 장비가 아니며 정순·역순·연산 시험 시작 시점의 1 / 5 / 15분 호스트 부하 평균은 차례로 50.5 / 41.8 / 64.8 · 25.4 / 38.4 / 53.6 · 9.8 / 18.2 / 37.7다. `direct`는 사전 정의를, `python`·`rust`는 해당 SDK에서 준비 중에 읽은 선언을 쓴다. 모두 같은 Haskell 커널에서 사건을 처리한다. 이 차이로 언어나 배치의 우열을 정하지 않는다.

[부하 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product/load)의 61회에서 입력 37,434건과 예상 기록 명령 4,637건이 일치했다. 같은 이력을 여러 번 재생한 합계다. 수신·인계·완료 건수와 순서가 맞고 최초 불일치, 명령 누락·중복은 없었다. 다중 소비자는 역할별로 따로 판정한다. B1은 큐 대기와 단일 행동 각각 5ms, 교체 8ms, 허용 초과 0건이다. 집중 입력의 회복 한도는 정상 유입 재개 후 1초다. 미판정에는 유입만 있는 시험, 시장 파일의 B와 등록 연산이 포함된다.

| 묶음 | 회차 | 입력 | 명령 | 내부 통과 / 실패 / 미판정 | 대기 초과 건 | 최대 대기 건 | 회복 성공 / 시험 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `first` | 36 | 27,743 | 4,570 | 9 / 22 / 5 | 7,296 | 1,013 | 6 / 6 |
| `reverse` | 17 | 8,083 | 59 | 6 / 10 / 1 | 30 | 2 | — |
| `operation` | 8 | 1,608 | 8 | 4 / 0 / 4 | 0 | 2 | — |

정순에서 선택한 경로다. 타이머는 만료 예정 시각, 다른 행동은 입력 수신부터 판단 또는 명령의 마지막 바이트까지 잰다. 마지막 열은 마지막 수신부터 전체 완료까지다. 송신은 기한 초과 / 필요 건수다. 일반 부하는 50ms 간격으로 200건, `stress-commands`는 1ms 간격의 2,000건 중 행동 1,500건이다.

| 경로 | 행동 수 | p99 ms | 초과 | 송신 | 대기 초과 | 최대 대기 건 | 잔여 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `normal-direct` | 200 | 1.917 | 0 | 0 / 1 | 0 | 1 | 0.145 |
| `normal-python` | 200 | 1.434 | 2 | 0 / 1 | 1 | 1 | 0.119 |
| `normal-rust` | 200 | 0.361 | 0 | 0 / 1 | 0 | 1 | 0.129 |
| `stress-queue-150000` | 140 | 178.913 | 83 | 1 / 1 | 82 | 82 | 0.144 |
| `stress-ring-150000` | 140 | 157.285 | 84 | 1 / 1 | 83 | 82 | 3.095 |
| `stress-commands` | 1,500 | 12.126 | 37 | 37 / 1,500 | 41 | 25 | 0.312 |
| `market-peak.book_ticker.0` | 11,197 | 154.560 | 6,371 | 0 / 0 | 6,350 | 1,013 | 12.826 |

- 동시 80건과 후속 60건에서 소비자를 150ms 멈추면 큐·링의 회복 시간은 각각 129.206ms와 105.021ms였다. 대기 초과는 회복 후에도 초과로 센다.
- [10초짜리 네 입력 파일](https://github.com/hyophyop/qmtl/blob/next/verification/m7-market.json)은 11,197·354·308·261행으로 따로 재생했다. 재고 상한이라 명령은 없다. 가장 큰 파일의 p99.9는 159.364ms다. 이 비교선은 실거래 기한이 아니다. 10,000건 미만에서 p99.9를 산출하지 않았다.
- 두 소비자의 각 배치는 60초 1,200건이다. 정순과 역순의 모의 선택 72건 중 유지 36건, 전환 후보 0건, 보류 36건이었다. 이후 구간에서 추가 준비와 탐색 비용을 뺀 순절감이 양수인 경우는 0건이다. 운영 배치를 바꾸지 않았다.

[누락 반례](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8098904727)를 반영해 이력 길이 3개, 평가 길이 2개, 급등 수 3개, 추정 방식 2개의 모든 조합을 정순과 역순에서 한 번씩 확인했다. `index.json`의 `evidence.placements`에서 `late`는 선택한 배치로 두 소비자가 함께 남는 후속 구간의 기한 초과다. 소비자 A·B 또는 대기열에서 초과가 하나라도 있으면 해당 조합을 한 번 센다. 보류한 경우는 분모에서 제외한다. 같은 입력을 공유하는 여러 정책을 비교했으므로 독립적인 장애 발생률로 사용할 수 없다.

| 경로 | 유지 | 전환 후보 | 보류 | 후속 기한 초과 / 평가 | 순절감 양수 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `first` | 12 | 0 | 24 | 12 / 12 | 0 |
| `reverse` | 24 | 0 | 12 | 0 / 24 | 0 |

### 처음 늦어진 입력

`reverse`는 시험 경로의 순서를 뒤집었다. 매 회차의 입력 순서는 같다. 다음 표는 일반 부하 B1에서 5ms를 처음 넘긴 행동과 그 회차의 전체 초과 건수다. 입력 번호는 0부터 센다. 읽기·판단·완료는 모두 해당 입력 수신부터의 누적 ms다. `O8`은 신규 명령의 마지막 바이트를 썼을 때, `none`은 발행할 명령이 없어 판단을 마쳤을 때 완료된다. 각 원시 기록은 `load/{묶음}/normal-{경로}.json.gz` 파일의 `samples`에서 찾을 수 있다.

| 묶음과 경로 | 초과 / 전체 | 첫 입력 번호 | 명령 | 읽기 | 판단 | 완료 |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| `first/normal-direct` | 0 / 200 | — | — | — | — | — |
| `first/normal-python` | 2 / 200 | 104 | `none` | 4.325 | 7.736 | 7.736 |
| `first/normal-rust` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-direct` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-python` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-rust` | 0 / 200 | — | — | — | — | — |

정순 Python 경로의 104번은 작업자가 4.325ms에 읽었고 디코딩을 마칠 때 이미 7.714ms였다. 판단은 7.736ms에 끝났다. 이어진 105번은 읽을 때 이미 7.519ms, 판단까지 7.601ms가 걸렸다. 명령은 두 건 모두 없었다. 역순의 같은 입력은 각각 0.082ms와 0.088ms에 판단했다. 이 차이는 기한을 넘긴 구간을 보여 준다. 호스트 경합·스케줄링·호출 비용의 개별 영향은 분리하지 않았다. 표에서 첫 초과가 없으면 `—`로 표시했다.

### 관측 기록을 마치는 데 걸린 시간

명령 없는 입력도 계측과 관측 기록을 남긴다. 같은 1,200건을 수신부터 각 소비자의 `end`까지 다시 세면 5ms 초과가 **66건**이다. 이 구간은 기록을 쓰고 필요한 송신을 끝낼 때까지다. 작업자 통계 출력은 그 뒤에 실행된다. 행동 기한 초과는 2건이다. 마지막 두 열은 서로 겹치므로 합치지 않는다. 이 차이는 명령이 없는 입력에서도 기록이 다음 처리에 영향을 줄 수 있음을 보여 준다. 저장소의 동기화와 장애 복구는 아래 계정 시험에서 따로 다룬다.

| 묶음과 경로 | 소비자 종료 p99 ms | 최대 ms | 종료 5ms 초과 | 행동 기한 초과 |
| --- | ---: | ---: | ---: | ---: |
| `first/normal-direct` | 5.431 | 6.580 | 3 / 200 | 0 / 200 |
| `first/normal-python` | 7.719 | 9.712 | 6 / 200 | 2 / 200 |
| `first/normal-rust` | 4.834 | 6.209 | 1 / 200 | 0 / 200 |
| `reverse/normal-direct` | 6.482 | 8.767 | 11 / 200 | 0 / 200 |
| `reverse/normal-python` | 9.808 | 11.325 | 18 / 200 | 0 / 200 |
| `reverse/normal-rust` | 17.175 | 28.440 | 27 / 200 | 0 / 200 |

### 계정 기록과 전송 중단

네 합성 경로를 전송처별로 각 128회 실행했다. 권한 소비·원장·기록 동기화까지 포함하는 별도 직렬 측정이다. 기본 설정에서 파일과 로컬 소켓 각각 필수 전송 판단 1,408건과 명령 1,664건에 누락·미완료·추가 전송은 0건이었다. 단위는 ms다. 교체의 두 하위 유형과 거부 중 예약 충돌은 중복 합산하지 않는다. 철회는 전송을 차단해야 하는 사례다.

| 행동 | 전송처별 건수 | 파일 p50 / p99 | 초과 | 소켓 p50 / p99 | 초과 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 필수 전송 | 1,408 | 15.023 / 46.111 | 1,355 | 14.982 / 47.921 | 1,374 |
| 신규 | 512 | 15.579 / 32.863 | 512 | 15.526 / 34.043 | 512 |
| 정정 | 256 | 10.387 / 25.263 | 256 | 10.262 / 19.368 | 256 |
| 취소 | 256 | 5.209 / 13.969 | 203 | 5.292 / 10.134 | 222 |
| 교체 | 256 | 38.991 / 56.718 | 256 | 39.077 / 59.797 | 256 |
| 확정 후 교체 | 128 | 41.090 / 80.530 | 128 | 41.028 / 74.958 | 128 |
| 동시 의무 교체 | 128 | 20.833 / 41.433 | 128 | 20.891 / 42.052 | 128 |
| 헤지 | 128 | 15.448 / 25.932 | 128 | 15.508 / 26.293 | 128 |
| 주문 없음 | 512 | 5.133 / 9.676 | 387 | 5.158 / 10.614 | 410 |
| 거부 | 640 | 10.566 / 30.546 | 640 | 10.439 / 25.167 | 640 |
| 예약 충돌 | 512 | 5.207 / 10.312 | 416 | 5.208 / 9.455 | 415 |
| 철회로 차단 | 128 | 20.099 / 36.947 | 128 | 20.134 / 42.359 | 128 |

기본 동기화와 프로세스 장애 한정 후보를 사전 순서로 교차한 32회는 별도 표본이다. 기한을 검사하는 분모는 필수 전송 판단이다.

| 전송처 | 정책 | 초과 / 필수 | p50 ms | p99 ms |
| --- | --- | ---: | ---: | ---: |
| `record` | `full` | 688 / 704 | 15.792 | 47.979 |
| `record` | `process_wal` | 1 / 704 | 0.663 | 2.359 |
| `socket` | `full` | 693 / 704 | 15.687 | 47.134 |
| `socket` | `process_wal` | 1 / 704 | 0.627 | 2.431 |

기본 설정을 유지했다. 첫 바이트 전, 일부 기록 후, 접수 뒤 응답 유실에서 송신 프로세스를 중단해도 재전송은 0건이었다. 준비 대기 중 재검사에서 11건은 발행을 보류하고 변경 없는 한 건만 진행했다. 별도 한도 시험 3,072회에서 마지막 여유를 놓고 경쟁한 위임 방식은 256회에 한 건씩 허용·거부했다. 유휴 위임에서는 다른 주체가 쓸 수 없던 잔량의 합이 1,280단위였다. 모의 한도 반환 시간에 실제 거래소 효력과 체결은 포함되지 않는다.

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

## 같은 기록을 더 적게 전송한다

[#2142](https://github.com/hyophyop/qmtl/issues/2142)의 A는 [75c377d1](https://github.com/hyophyop/qmtl/commit/75c377d1), B는 [c4da3415](https://github.com/hyophyop/qmtl/commit/c4da3415)다. [비교 순서](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_continuation.json)는 경로마다 A·B·B·A를 8회 반복했다. 전송은 파일과 로컬 소켓에서 같은 네 경로와 기본 `FULL` 동기화를 썼다. 연구는 로컬 모드에서 Python 세션으로 학습·예측·평가를 마친 뒤 조회·재개·추적을 각각 세 실행에 적용했다. `cost/raw.json.gz`와 `cost/observed.json`에서 시각·근거·바이트를 검산한다.

- A는 전송 저널을 사건마다 두 번 재생했다. B는 최종 위치와 모든 기록이 직전 확정본과 같을 때 한 사건을 이어서 계산한다. 변경·재시작·실패 뒤에는 다시 재생한다. 권한과 예약 검사를 유지했다.
- 연구에서 B는 확인한 실행의 식별자와 지문으로 기존 결과를 읽는다. Gateway는 원래 제출과 다시 대조하며 추적을 구성한다. 현재 주체와 정책, 원천과 상위 실행의 근거를 매번 확인한다.

아래는 시간 측정과 분리해 센 내부 전송량이다. 커널은 79개 사건을 한 번씩 처리하며 줄바꿈을 포함한 파이프 양방향을 셌다. 준비와 검산은 제외했다. 연구는 9회 호출의 Gateway–DAG 요청·응답 본문이다. HTTP 헤더, TLS와 다른 연결은 제외했다.

| 경계 | 빌드 | 왕복 | 요청 B | 응답 B | 합계 B |
| --- | --- | ---: | ---: | ---: | ---: |
| 커널 파이프 | A | 158 | 245,693 | 352,334 | 598,027 |
| 커널 파이프 | B | 79 | 14,165 | 23,162 | 37,327 |
| 연구 본문 | A | 9 | 7,569 | 6,913 | 14,482 |
| 연구 본문 | B | 9 | 1,773 | 4,287 | 6,060 |
| 권한 HTTP | A | 36 | 14,290 | 9,610 | 23,900 |
| 권한 HTTP | B | 36 | 14,290 | 8,278 | 22,568 |

[권한 확인](../architecture/architecture.md)은 두 내부 독자가 사용하는 순서대로 별도로 측정했다. 9회 호출에 대응하는 36회 확인마다 같은 주체와 동작을 대조했다. HTTP 요청 줄, 상태 줄, 헤더와 본문을 포함하고 TCP 헤더와 연결 수립 패킷은 제외했다. 유휴 자리가 비어 있으면 A에서 36개, B에서 2개가 연결됐다. 두 자리를 사용 중인 B에 같은 요청을 추가로 보내면 각각 독립 연결로 끝났다. 응답 본문이나 허가 판단을 재사용하지 않았다.

[두 가지 전송 실험](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098437957)을 거쳐 응답 버퍼링은 제외하고 JSON 응답에서 서버 버전 헤더만 뺐다. 요청 로그와 날짜·본문 유형·길이는 유지했다. 표의 차이는 응답마다 37바이트, 총 1,332바이트다.

지연은 `perf_counter_ns`로 잰 ms다. 마지막 열은 회차별 중앙값이 B에서 작았던 횟수다. 측정 시작 시 1분 부하 평균 범위는 전송 35.7–44.2, 연구 33.8–33.8였다. 공유 호스트에서 순서 차이를 줄인 관측이며 각 변경의 효과를 따로 추정하지 않았다.

| 구간 | 빌드당 표본 | A p50 / p99 | B p50 / p99 | B 중앙값 감소 |
| --- | ---: | ---: | ---: | ---: |
| 저널 사건 | 2,528 | 5.991 / 16.677 | 5.072 / 11.884 | 8 / 8 |
| 구간 마지막 처리 | 128 | 122.608 / 382.132 | 103.088 / 164.366 | 8 / 8 |
| 준비·검산 포함 | 128 | 183.477 / 443.649 | 162.968 / 265.083 | 8 / 8 |
| SDK 호출 | 144 | 3.980 / 8.196 | 2.955 / 6.510 | 8 / 8 |
| SDK 9회 | 16 | 36.216 / 47.967 | 27.974 / 33.809 | 8 / 8 |

사건별 시간은 진입부터 커밋 또는 명령의 마지막 바이트까지, 구간은 준비 직후부터 최종 사건 처리까지다. 준비·검산에는 저널 생성, 전송처 읽기, 재생과 중복 키 검사도 넣었다. SDK는 호출부터 결과 반환까지와 첫 호출부터 아홉 번째 반환까지다. 16묶음의 p99는 관측 최댓값이다.

양쪽의 입력과 모든 판단, 전송처의 416개 명령 139,072바이트가 일치했다. 이 표본에서 B의 사건과 구간은 p50과 p99가 모두 줄었다. 단일 사건 최댓값은 163.145ms에서 43.167ms로 줄었다. 다음 표에서 각 전송처의 필수 판단을 별도로 비교했다. 수신과 완료를 확인한 경우도 기한을 넘길 수 있다.

| 빌드 | 전송처 | 필수 | 미발행 | 미완료 | 기한 초과 |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 176 | 0 | 0 | 176 |
| A | socket | 176 | 0 | 0 | 176 |
| B | record | 176 | 0 | 0 | 169 |
| B | socket | 176 | 0 | 0 | 168 |

### 별도 SDK 세션 비교

[이전 후보의 결과와 추가 측정 계획](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8095299082)에서 SDK 호출의 p99가 늘었다. 이 조건을 다시 확인하려고 위 첫 비교와 별도로 양쪽을 각각 새 프로젝트에서 8번 더 기동했다. 각 세션 쌍에서 같은 A·B·B·A 8회와 호출 순서를 유지했다. `cost/repeat.json.gz`의 프로젝트 식별자와 측정 시각이 겹치지 않는지 검산한다. SDK 호출은 기한 미지정이며 기동·준비는 구간 밖이다.

1분 부하 평균은 32.5–39.1였다. `call_ns`는 전체 호출, `drain_ns`는 아홉 호출을 끝낼 때까지이며 각 행의 단위는 ms다. 마지막 열은 8개 세션 쌍에서 B의 p50과 p99가 각각 더 낮았던 쌍의 수다. 표의 분위수는 각 쌍의 표본을 모두 모아 산출했다.

| 구간 | 빌드당 표본 | A p50 / p99 | B p50 / p99 | B 감소 쌍 p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `call_ns` | 1,152 | 5.194 / 15.870 | 3.832 / 10.056 | 8 / 6 |
| `drain_ns` | 128 | 50.254 / 99.020 | 37.276 / 82.823 | 8 / 7 |
| `lookup` | 384 | 5.255 / 15.677 | 3.918 / 10.567 | 8 / 6 |
| `resume` | 384 | 5.107 / 21.111 | 3.757 / 9.264 | 8 / 8 |
| `trace` | 384 | 5.194 / 16.065 | 3.882 / 9.856 | 8 / 6 |

추가 세션에서 SDK 호출과 아홉 호출 묶음의 중앙값은 8개 쌍 모두 줄었다. p99는 각각 6개와 7개 쌍에서 줄었다. 조회·재개·추적별로 합친 p99도 줄었다. [이전 후보](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098056336)에서는 세션에 따라 방향이 바뀌었다. 이 비교만으로 다른 환경의 개선 폭이나 처리 기한을 보장할 수 없다.

### 별도 전송 구간 비교

이전 후보의 첫 비교에서 [구간 p99가 늘어](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098281292) 같은 순서와 동기화로 8쌍을 더 측정했다. `cost/dispatch.json.gz`의 모든 구간은 첫 비교 뒤에 새로 시작했다. 각 쌍의 입력·판단·전송 바이트와 동기화가 같은지 검사한 뒤 원래 시각을 모아 분위수를 구했다. 1분 부하 평균 범위는 7.4–67.1였다. p50과 p99의 단위는 ms다. 마지막 열은 각 분위수가 줄어든 쌍의 수다.

| 구간 | 빌드당 표본 | A p50 / p99 | B p50 / p99 | B 감소 쌍 p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `drain_ns` | 1,024 | 153.546 / 337.555 | 144.282 / 320.675 | 8 / 5 |
| `event_ns` | 20,224 | 7.715 / 23.706 | 6.465 / 20.756 | 8 / 5 |
| `verified_ns` | 1,024 | 225.102 / 478.015 | 212.033 / 430.748 | 8 / 5 |

| 빌드 | 전송처 | 필수 | 미발행 | 미완료 | 기한 초과 |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 1408 | 0 | 0 | 1407 |
| A | socket | 1408 | 0 | 0 | 1407 |
| B | record | 1408 | 0 | 0 | 1381 |
| B | socket | 1408 | 0 | 0 | 1384 |

전체 표본에서 세 구간 모두 B의 중앙값과 p99가 줄었다. 하지만 개별 사건의 최댓값은 78.981ms에서 197.818ms로 늘었다. B의 최댓값은 `cost/dispatch.json.gz`의 0부터 센 세션 1, 블록 14, `withdrawn`, `socket`에서 다섯 번째 사건인 X 호가에 해당한다. 명령 송신이 없었고 시작부터 기록 확인까지 걸린 시간이다. 대기 원인은 이 표본만으로 특정할 수 없다. A의 구간 최댓값은 798.849ms, B는 531.570ms였다. 필수 판단 2,816건 중 B도 2,765건이 기한을 넘겼다. 이 조건에서 5ms 처리를 요구하는 계획은 계속 보류한다.

[별도 진단](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098580216)에서는 호출자 측 `Journal.apply`의 총 경과 중 후보의 DB 트랜잭션 종료가 80.76%, 커널 호출이 14.70%, 저장된 전체 기록 대조가 1.33%였다. 트랜잭션 종료에는 대기 시간이 포함된다. 전송을 허용하기 전에 동기화와 모든 기록 대조를 유지했다. 이 계측을 더한 128구간은 위 집계와 분리했다.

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
git worktree add --detach "$out/source" c4da3415fc9f5cce23ae3113a7011127cc19606b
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
