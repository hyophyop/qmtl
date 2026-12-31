# 구현 로드맵

전략을 한 번 작성해 연구와 실행에서 같은 판단을 재현하고, 여러 전략이 사용한 자본과 성과를 설명하는 것이 목표다. 첫 사용자 검증은 **M3의 두 DAG 제출과 복구**다. 이후 같은 제출물을 분산 환경과 주문 모사로 확장하고, M7에서 설치부터 월드 원장까지 다시 확인한다.

[실행 환경 #2106](https://github.com/hyophyop/qmtl/issues/2106)과 [도메인 설계 #2121](https://github.com/hyophyop/qmtl/issues/2121)을 함께 진행한다. [결정 기록](design/README.md)의 D1~D5를 유지하고 여섯 가설은 비교 결과로 판단한다. [구현 추적표](architecture/implementation_traceability.md)에서 실제 지원 근거를 확인한다.

[구현과 검증 기록](verification/progress.md)에서 재개 명령과 단계별 실행 결과를 확인한다.

## 진행 방법

[GitHub 마일스톤](https://github.com/hyophyop/qmtl/milestones)은 **이슈의 전체 완료 기준을 확인할 단계**를 나타낸다. 각 단계의 제목을 따라가면 배정된 이슈를 볼 수 있다. 앞 단계에서 시작할 부분은 본문에 연결했다. 예를 들어 [#2124](https://github.com/hyophyop/qmtl/issues/2124)의 입력 선택은 M1에서 구현하고 공유 결과와 전송 경계까지 검증하는 M5에 이슈를 배정한다.

1. 재개할 때는 두 브랜치의 변경, 진행 중인 PR, 이슈의 남은 기준과 추적표를 대조한다. 다음 단계의 선행 조건을 충족하는 가장 작은 사용자 동작을 고른다. 외부 자원이나 결정이 필요하면 의존하지 않는 작업을 먼저 진행한다.
2. [독립 기대값](https://github.com/hyophyop/qmtl/tree/next/contracts)으로 정상·거부·복구를 비교한다. 실제 구현의 빌드와 시험을 CI에 연결하고, 최초 불일치와 검증하지 못한 조건을 남긴다. 지연과 적체는 측정할 수 있는 경로가 생길 때부터 기록한다.
3. 이슈에 검증한 기준, 커밋 또는 PR, 재현 방법과 다음 미완료 동작을 남긴다. 추적표에는 해당 Concept ID에 구현과 시험을 연결한다. 통합 중 드러난 공백은 관련 이슈를 보완하거나 별도 이슈로 연결한다.
4. [브랜치 운영 지침](https://github.com/hyophyop/qmtl/blob/next/AGENTS.md)에 따라 설계 변경은 `next`에서 확정하고 구현은 `codex/next-core`에서 검증한다. 단계별 결과와 배정 이슈의 완료 근거를 확인한 뒤 `next` 대상 PR로 통합한다. 다음 단계에 걸친 이슈는 남은 기준을 보존하고 계속 진행한다.

[설계 대조표](verification/design_audit.md)에서 M47~M56의 구현 누락과 검증 과제를 구분한다.

## M1

**[코어와 시간 계약](https://github.com/hyophyop/qmtl/milestone/6)** · [#2122](https://github.com/hyophyop/qmtl/issues/2122) · [#2125](https://github.com/hyophyop/qmtl/issues/2125)

첫 작업은 [#2124](https://github.com/hyophyop/qmtl/issues/2124)·[#2125](https://github.com/hyophyop/qmtl/issues/2125)의 Haskell 패키지와 시험이다. GHC 9.14.1로 같은 초에 들어온 호가 20건을 순서대로 한 번씩 적용하고 1초 간격 대조군과 비교한다. 이어 [D3 완료 봉과 입력 고정](architecture/time.md)을 `bar_selection.json`과 `frozen_quote.json`으로 검증한다.

정상 입력을 허용하고 늦은 봉과 Q41·Q42 혼합을 검출한다. 같은 함수에서 타입, 속성 시험과 [LiquidHaskell 검증](verification/assurance.md)이 각각 찾아낸 오류와 비용을 기록한다. [#2122](https://github.com/hyophyop/qmtl/issues/2122)에서 이 결정을 정본부터 시험까지 추적한다.

## M2

**[전략 정의와 공통 실행 환경](https://github.com/hyophyop/qmtl/milestone/7)** · [#2107](https://github.com/hyophyop/qmtl/issues/2107) · [#2109](https://github.com/hyophyop/qmtl/issues/2109)

M1의 시간 규칙을 [#2126](https://github.com/hyophyop/qmtl/issues/2126)의 [버전 지정 내장 연산](architecture/sdk.md)과 [#2123](https://github.com/hyophyop/qmtl/issues/2123)의 명명된 포트·고정 TagQuery에 연결한다. [#2108](https://github.com/hyophyop/qmtl/issues/2108)의 데이터 제출과 [#2110](https://github.com/hyophyop/qmtl/issues/2110)의 공통 비교 시험을 시작한다.

두 모드에서 같은 DAG를 읽고 실제 서비스의 기동·준비·종료를 확인한다. 응답 유실 뒤 같은 요청은 원래 실행을 찾고 내용이 다르면 거부한다. 저장 지연과 기능 누락을 구분하고 지원하지 않는 동작의 이유를 표시한다.

## M3

**[두 DAG로 첫 실행과 복구](https://github.com/hyophyop/qmtl/milestone/8)** · [#2111](https://github.com/hyophyop/qmtl/issues/2111) · [#2112](https://github.com/hyophyop/qmtl/issues/2112) · [#2113](https://github.com/hyophyop/qmtl/issues/2113) · [#2114](https://github.com/hyophyop/qmtl/issues/2114) · [#2120](https://github.com/hyophyop/qmtl/issues/2120)

M2의 서비스와 [#2115](https://github.com/hyophyop/qmtl/issues/2115)의 연속 조회 위치를 사용한다. 깨끗한 설치에서 Python과 Rust SDK 각각으로 [두 DAG](contracts/first_run.md)를 실제 `pseudo-distributed` 환경에 제출한다. QuestDB 저장과 고정 구독을 자동으로 준비한다.

이력과 구독의 중복 2건을 제거해 스프레드 20개와 평균 18개를 얻는다. 저장 지연, 응답 유실과 재시작 뒤 같은 실행과 구독을 복구한다. [#2129](https://github.com/hyophyop/qmtl/issues/2129)의 첫 결과와 오류 진단을 확인하고 연구용 실행에서 주문과 승격을 차단한다.

## M4

**[저장·복구와 분산 운영](https://github.com/hyophyop/qmtl/milestone/9)** · [#2110](https://github.com/hyophyop/qmtl/issues/2110) · [#2115](https://github.com/hyophyop/qmtl/issues/2115) · [#2116](https://github.com/hyophyop/qmtl/issues/2116) · [#2118](https://github.com/hyophyop/qmtl/issues/2118)

M3의 표본을 [두 모드](architecture/architecture.md)와 두 SDK의 네 조합에 적용한다. 실제 저장·전달·적용 위치와 재시작 결과를 대조한다. 원격 연결 실패 시 로컬로 전환하지 않고 종료 후에도 외부 자원을 보존한다.

[#2117](https://github.com/hyophyop/qmtl/issues/2117)·[#2119](https://github.com/hyophyop/qmtl/issues/2119)의 중단, 세대 교체와 이전 절차를 데이터 경로부터 시험한다. 단일 호스트와 다중 호스트에서 확인한 범위를 나눈다. 전송 중단과 미확정 주문의 인계는 M5의 실행기에서 검증한다.

## M5

**[전략 실행과 저지연 검증](https://github.com/hyophyop/qmtl/milestone/10)** · [#2106](https://github.com/hyophyop/qmtl/issues/2106) · [#2108](https://github.com/hyophyop/qmtl/issues/2108) · [#2117](https://github.com/hyophyop/qmtl/issues/2117) · [#2119](https://github.com/hyophyop/qmtl/issues/2119) · [#2123](https://github.com/hyophyop/qmtl/issues/2123) · [#2124](https://github.com/hyophyop/qmtl/issues/2124) · [#2126](https://github.com/hyophyop/qmtl/issues/2126) · [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2128](https://github.com/hyophyop/qmtl/issues/2128)

M1~M4를 연결해 완료 봉, 상태 보유 호가, 다중 시장 전략과 등록한 사용자 연산을 시험한다. 양 SDK에서 작성한 B1을 수동 재작성 없이 [재생과 기록용 전송](verification/replay.md)에 사용한다. [로컬 증분 계산과 공유](architecture/placement.md)의 결과·격리·기한을 먼저 확인한 뒤 전체 비용을 비교한다.

[권한과 예약](architecture/execution.md)을 전송 직전에 확인하고 프로세스 중단과 호스트 유실 뒤 중복 전송 없이 대사한다. 필수 사건 누락·중복, 적체·회복, 행동별 기한을 별도로 판정한다. 50ms는 입력 간격이다. 기한을 지정하지 않은 측정은 탐색 결과로 남긴다. [#2106](https://github.com/hyophyop/qmtl/issues/2106)에서 환경별 지원 근거를 종합한다.

## M6

**[전략 생애주기와 포트폴리오 운용](https://github.com/hyophyop/qmtl/milestone/11)** · [#2121](https://github.com/hyophyop/qmtl/issues/2121) · [#2129](https://github.com/hyophyop/qmtl/issues/2129) · [#2130](https://github.com/hyophyop/qmtl/issues/2130)

M5의 지원 근거를 [평가·모의 실행·승인·중단](contracts/core_loop.md)에 연결한다. 승인 범위, 실행기 적용, 철회 뒤 남은 의무와 재개 조건을 작성자와 운영자가 확인할 수 있게 한다.

[월드 원장](architecture/portfolio.md)에서 배분·예약·부분 체결·비용·미배분 잔액을 대사한다. 전략별 확정 귀속과 전략 제외 재생의 추정 효과를 구별한다. [#2121](https://github.com/hyophyop/qmtl/issues/2121)에서 각 가설의 채택·보류·기각 근거를 기록한다.

## M7

**[제품 완결성 검토](https://github.com/hyophyop/qmtl/milestone/12)** · [#2139](https://github.com/hyophyop/qmtl/issues/2139) · [#2137](https://github.com/hyophyop/qmtl/issues/2137) · [#2140](https://github.com/hyophyop/qmtl/issues/2140) · [#2141](https://github.com/hyophyop/qmtl/issues/2141) · [#2142](https://github.com/hyophyop/qmtl/issues/2142) · [#2143](https://github.com/hyophyop/qmtl/issues/2143) · [#2144](https://github.com/hyophyop/qmtl/issues/2144) · [#2145](https://github.com/hyophyop/qmtl/issues/2145) · [#2146](https://github.com/hyophyop/qmtl/issues/2146) · [#2147](https://github.com/hyophyop/qmtl/issues/2147) · [#2148](https://github.com/hyophyop/qmtl/issues/2148) · [#2149](https://github.com/hyophyop/qmtl/issues/2149) · [#2150](https://github.com/hyophyop/qmtl/issues/2150) · [#2131](https://github.com/hyophyop/qmtl/issues/2131)

이전 검토에서 남은 [세션과 저장소 수명](architecture/architecture.md), [공유 계산 시점](architecture/time.md), [호가 순번과 만료](architecture/sdk.md)의 경계를 재현하고 수정한다.

추적표에 남은 [학습·판단·사후 평가](contracts/forecast.md)를 연결한다. 점수와 방향, 주문 의도와 변경안을 검증하고 외부 명령을 만들지 않는다. 다른 요청 ID로 이미 고정한 판본을 바꾸거나, 나누어 제출한 구간 사이에서 시각을 옮길 수 없는지 확인한다.

[#2142](https://github.com/hyophyop/qmtl/issues/2142)에서 같은 입력과 동기화 조건으로 사건별 응답 시간, 전송 바이트, 마지막 처리까지의 지연을 비교한다. 중단·복구와 보류 사유의 일치를 먼저 확인한다. [#2143](https://github.com/hyophyop/qmtl/issues/2143)에서 기록이 일부만 남은 경우의 완료 표시와 재개 위치를 검증한다. [#2144](https://github.com/hyophyop/qmtl/issues/2144)에서 [접수한 계획](contracts/core_loop.md)과 실행할 정의가 일치하는지 확인한다. [#2145](https://github.com/hyophyop/qmtl/issues/2145)에서 [기동](architecture/architecture.md) 실패의 원인과 준비 시점을 확인하고 같은 경로를 다시 연다. [#2146](https://github.com/hyophyop/qmtl/issues/2146)에서 [읽기 권한](contracts/core_loop.md)의 변경·복구와 이전 승인의 만료를 확인한다. [#2147](https://github.com/hyophyop/qmtl/issues/2147)에서 요청이나 응답 일부만 받은 경우와 연결을 이어 쓸 때의 복구를 확인한다. [#2148](https://github.com/hyophyop/qmtl/issues/2148)에서 커널에 쓰는 중이나 응답 도중에 중단돼도 늦은 결과가 다른 판단에 섞이지 않는지 확인한다. [#2149](https://github.com/hyophyop/qmtl/issues/2149)에서 [다음 결과를 저장할 때](contracts/forecast.md) 이전 관측과 확인 근거가 보존되는지 검사한다.

[#2150](https://github.com/hyophyop/qmtl/issues/2150)에서 [앞선 결과의 근거](contracts/forecast.md)가 사라졌을 때 기존 조회와 새 예측·평가를 같은 ID로 복구한다.

[#2131](https://github.com/hyophyop/qmtl/issues/2131)에서 M1~M6의 결과를 같은 빌드로 다시 확인한다. 새 사용자는 설치부터 첫 결과와 장애 복구까지, 운영자는 같은 전략의 입력부터 판단·권한·성과 대사까지 따라갈 수 있어야 한다.

두 에픽 사이에서 빠진 동작을 이슈로 연결하고 필수 경로의 결함은 수정 후 재검증한다. 실제 지원 범위, 제약과 재검증 조건을 양 언어로 공개한다. 시험은 실제 주문 없이 수행하며 실전 승인은 별도다.

## M8

**[계정 평가와 복구 일관성](https://github.com/hyophyop/qmtl/milestone/13)** · [#2153](https://github.com/hyophyop/qmtl/issues/2153) · [#2154](https://github.com/hyophyop/qmtl/issues/2154) · [#2155](https://github.com/hyophyop/qmtl/issues/2155) · [#2156](https://github.com/hyophyop/qmtl/issues/2156) · [#2163](https://github.com/hyophyop/qmtl/issues/2163)

[기록 실습](contracts/core_loop.md)에서 마지막 수신과 실제 적용, 계정이 평가에 사용한 시세를 구분한다. 전략별 재개 순서를 바꿔 중단·늦은 체결 뒤의 평가와 귀속을 대조한다. 겹치는 중단과 승인 영수증, [첫 분석](contracts/first_run.md)의 적용 결과가 일부 사라질 때 잘못된 완료와 권한 확대를 막고 같은 요청을 복구한다. [구버전 저널](verification/services.md)의 전환을 중단하고 재개해도 신규 권한과 중복 주문이 생기지 않는지 확인한다.

[검증 결과와 재현](verification/consistency.md)에서 이전 전후의 승인 근거와 두 모드의 비용을 확인한다.

## M9

**[전송 지연 조사와 개선](https://github.com/hyophyop/qmtl/milestone/14)** · [#2152](https://github.com/hyophyop/qmtl/issues/2152) · [#2157](https://github.com/hyophyop/qmtl/issues/2157)

[필수 전송 판단](verification/latency.md)의 최초 기한 초과를 대기·판단·권한 확인·내구 기록·송신 구간에서 찾는다. 같은 부하에서 한 조건씩 바꿔 반복 측정한다. 권한·예약과 전송 전 확정, 장애 후 대사를 보존하는 변경을 적용하고 로그를 포함한 지연과 전송량, 적체·회복을 비교한다. SDK 조회는 별도 표본으로 검증한다.

[조사 결과](verification/dispatch.md)는 실제 기한을 넘긴 조건과 적용할 수 있는 개선을 구분한다.

## M10

**[멀티 웹소켓 시장 데이터 수신과 저지연 검증](https://github.com/hyophyop/qmtl/milestone/15)** · [#2158](https://github.com/hyophyop/qmtl/issues/2158) · [#2159](https://github.com/hyophyop/qmtl/issues/2159) · [#2160](https://github.com/hyophyop/qmtl/issues/2160) · [#2161](https://github.com/hyophyop/qmtl/issues/2161) · [#2162](https://github.com/hyophyop/qmtl/issues/2162) · [#2174](https://github.com/hyophyop/qmtl/issues/2174)

[멀티 웹소켓 수신](contracts/market_data.md)을 Python과 Rust에서 같은 설정으로 선언한다. Binance Spot 공개 최우선 호가부터 최초 유효본과 채널별 순서를 검증한다. 연결 교체와 재시작 뒤 같은 판단을 재생하고 종목 분산·구독 공유 전후에 소비자별 관측을 대조한다.

M10에서 측정한 수신·처리 비용을 후속 경로 실험의 기준으로 삼는다. 새 설치판의 수신 결과와 이전 판본의 검증 기록을 구분한다.

## M11

**[수신·전송의 논리와 물리 경로 분리 및 처리 비용 절감](https://github.com/hyophyop/qmtl/milestone/16)** · [#2167](https://github.com/hyophyop/qmtl/issues/2167) · [#2168](https://github.com/hyophyop/qmtl/issues/2168) · [#2169](https://github.com/hyophyop/qmtl/issues/2169)

[논리 구독·명령](architecture/network.md)의 선택·권한 이력과 물리 연결을 구분한다. 최초 기한 초과를 찾아 내구성을 지키며 줄인다. [기법별 비용](verification/network_cost.md)을 끔·관찰·적용으로 나누고 원복까지 확인한다.

## M12

**[주문 전송 경로와 장애 대사](https://github.com/hyophyop/qmtl/milestone/17)** · [#2170](https://github.com/hyophyop/qmtl/issues/2170) · [#2171](https://github.com/hyophyop/qmtl/issues/2171)

[전송 전 복구](architecture/execution.md)를 모의 거래소에서 검증한다. 풀 분리·예열·경로 선택 전후의 첫 신규·긴급 취소·전량 갱신과 늦은 체결을 대조한다.

## M13

**[거래소와 실행 환경별 경로 검증](https://github.com/hyophyop/qmtl/milestone/18)** · [#2172](https://github.com/hyophyop/qmtl/issues/2172) · [#2173](https://github.com/hyophyop/qmtl/issues/2173)

[채널별 관측](contracts/market_data.md)을 대조하고 구독 수·주소·호스트별 [비용과 한계](verification/network_cost.md)를 판정할 수 있게 한다. 이번 범위는 구현과 독립 입력을 사용한 기능 검증까지다. 거래소 동시 수집, 도쿄 6경로를 포함한 실제 연결 수·호스트·OS 변경 실측은 생략한다. 고정 기록의 부분집합과 합성 결과로 실환경 성능을 판정하지 않는다.

## M14

**[재동기화와 늦은 통지 후 발행·대사 일관성](https://github.com/hyophyop/qmtl/milestone/19)** · [#2178](https://github.com/hyophyop/qmtl/issues/2178) · [#2179](https://github.com/hyophyop/qmtl/issues/2179)

기록용 [발행 직전 검사](architecture/execution.md)에서 단절·재시작 전후의 호가 세션과 원래 만료를 확인한다. 접수와 체결 순서를 바꾸고 미완료 체결에서 재시작해도 잔량과 사용량이 맞는지 검산한다. 정정·취소와 재발행 여부를 각각 확인한다.

## M15

**[두 SDK의 월드 제출과 요청 복구](https://github.com/hyophyop/qmtl/milestone/20)** · [#2180](https://github.com/hyophyop/qmtl/issues/2180) · [#2181](https://github.com/hyophyop/qmtl/issues/2181)

기존 전략으로 [월드 제출](contracts/strategy_authoring.md)을 시작한다. 두 언어와 두 모드에서 입력 판본·기본 동작·배치와 첫 판단 또는 보류 사유를 확인한다. 전송 전에 확정한 참조로 응답 유실 뒤 다른 언어에서 원래 실행을 찾는다. 조회·재개·철회를 구분한다.

## M16

**[조합 가능한 전략과 전용 상태 재생](https://github.com/hyophyop/qmtl/milestone/21)** · [#2182](https://github.com/hyophyop/qmtl/issues/2182) · [#2183](https://github.com/hyophyop/qmtl/issues/2183)

[공통 선언](architecture/sdk.md)으로 템플릿과 직접 작성한 전략을 같은 경계에서 검사한다. 60봉·30봉과 선택한 가지, 이전 상태와 다음 상태, 호가·체결·만료의 첫 차이를 대조한다. 서로 다른 SDK와 재시작에서도 상태와 판단을 한 번씩 확정한다.

## M17

**[등록 연산과 사건 처리기](https://github.com/hyophyop/qmtl/milestone/22)** · [#2184](https://github.com/hyophyop/qmtl/issues/2184)

두 SDK에서 [등록한 계산](contracts/strategy_authoring.md)의 의미와 허용 빌드를 구분한다. 음수 내림, 처리기 상태·출력과 결측 입력을 검산한다. 원래 호출과 기한·상태·관리 범위가 일치하는 최초 응답만 적용하고 중단 뒤에도 다시 적용하지 않는다.

## M18

**[월드 기능별 심사와 두 SDK 통합 검증](https://github.com/hyophyop/qmtl/milestone/23)** · [#2185](https://github.com/hyophyop/qmtl/issues/2185)

여러 시장을 다루는 전략을 [월드 심사](contracts/core_loop.md)에 연결한다. 허용 기능이 빠지면 첫 사용 위치와 이유를 밝힌다. 설치한 양 SDK로 평가·기록 모사·심사·복구와 [부하별 검증](verification/replay.md)을 끝까지 대조한다. 실전 권한을 부여하지 않는다.

## M19

**[템플릿 확장과 기존 전략의 무손실 편집](https://github.com/hyophyop/qmtl/milestone/24)** · [#2190](https://github.com/hyophyop/qmtl/issues/2190) · [#2191](https://github.com/hyophyop/qmtl/issues/2191)

두 SDK에서 [목표 수량과 두 시장 부분 호가](architecture/sdk.md)를 펼쳐 직접 작성한 규칙과 비교한다. [신호를 사용하는 기존 식](contracts/strategy_authoring.md)의 입력·순서와 연산 판본을 보존한다. 다른 언어에서 수정한 뒤 같은 선언의 복구, 변경한 선언의 첫 차이, 지원하지 않는 입력의 거부 위치와 비용을 확인한다.

## M20

**[호가·체결 판단과 만료 시 상태 복구](https://github.com/hyophyop/qmtl/milestone/25)** · [#2194](https://github.com/hyophyop/qmtl/issues/2194)

두 SDK에서 [호가와 체결을 가르는 식](architecture/sdk.md)을 작성하고 만료 시 초기화할 상태를 고른다. 중복 체결과 교체된 타이머, 같은 시각의 입력 순서를 바꿔 [미결 수량과 전용 상태](contracts/strategy_authoring.md)를 확인한다. 다른 언어의 설치판으로 재개해 판단과 명령을 대조한다.

## M21

**[이름 있는 입력과 매개변수로 전략 조합](https://github.com/hyophyop/qmtl/milestone/26)** · [#2195](https://github.com/hyophyop/qmtl/issues/2195)

두 SDK에서 [이름 있는 입력](architecture/sdk.md)으로 연산을 연결하고 매개변수를 바꾼다. [작성 예제](contracts/strategy_authoring.md)의 호가 차이, 완료 봉 폭과 재고 한도를 직접 만든 선언과 대조한다. 연결 순서와 입력의 역할을 구분하고 재시도·거부 위치와 비용을 확인한다.

## M22

**[한 사건 안에서 같은 등록 계산 공유](https://github.com/hyophyop/qmtl/milestone/27)** · [#2197](https://github.com/hyophyop/qmtl/issues/2197)

전략 작성자가 [같은 사건 안의 호출 공유](architecture/sdk.md)를 선택한다. 한 번 고정한 입력에서 상태 갱신과 판단이 요구하는 등록 계산을 대조하고, 같은 수를 내는 서로 다른 식과 선택하지 않은 가지를 구분한다. 두 언어의 [재시도와 재개](contracts/strategy_authoring.md)에서 호출·주문·저장량과 처리 비용을 검증한다.

## M23

**[허용한 나이 안에서 완료 봉 선택](https://github.com/hyophyop/qmtl/milestone/28)** · [#2199](https://github.com/hyophyop/qmtl/issues/2199)

두 SDK에서 [완료 봉 선택](architecture/time.md)의 기본 정책과 최대 나이를 지정한 대체 정책을 비교한다. [연속 창](architecture/sdk.md)의 누락·정정과 나이 상한 앞뒤의 선택 근거를 검산하고, 같은 상태와 모의 명령을 양방향에서 복구한다.

## M24

**[저장한 전략의 전용 상태와 출력 편집](https://github.com/hyophyop/qmtl/milestone/29)** · [#2201](https://github.com/hyophyop/qmtl/issues/2201)

[다른 언어의 선언](contracts/strategy_authoring.md)에서 전용 상태의 이전 값과 갱신식, 전체 매수 판단을 가져와 편집한다. [조합 규칙](architecture/sdk.md)에 따라 상태 추가와 교체를 구분하고, 다른 입력·기존 실행·만료 동작을 확인한다.

## M25

**[전략에 필요한 기능과 최초 사용 위치](https://github.com/hyophyop/qmtl/milestone/30)** · [#2202](https://github.com/hyophyop/qmtl/issues/2202)

[작성한 전략](contracts/strategy_authoring.md)의 각 기능을 요구하는 첫 위치를 두 SDK에서 확인한다. [기능 확인](architecture/sdk.md)을 오프라인 설명과 접수 전 검사에서 대조하고 미지원 월드의 첫 거절과 부작용 여부를 검증한다.

## M26

**[같은 기록에서 두 실행의 최초 차이 확인](https://github.com/hyophyop/qmtl/milestone/31)** · [#2204](https://github.com/hyophyop/qmtl/issues/2204)

같은 입력으로 [전략을 실행한 뒤](contracts/strategy_authoring.md) 판단·전용 상태·명령 각각의 첫 차이를 찾는다. 현재 권한으로 읽을 수 있는 구간을 대조하고, 중단·사건 불일치·입력 변경을 구별한다. 평가 가정과 모의 명령은 별도로 표시한다.

## M27

**[누락 사유를 받는 선택형 입력](https://github.com/hyophyop/qmtl/milestone/32)** · [#2206](https://github.com/hyophyop/qmtl/issues/2206)

같은 [처리기 입력](contracts/strategy_authoring.md)을 필수로 둘 때와 누락을 허용할 때의 호출, 전용 상태와 판단을 대조한다. [등록한 연산](architecture/sdk.md)에 전달한 사유와 누락 위치, 배치 변경 후 재개와 모의 명령을 확인한다.

## M28

**[전략 입력과 명령 보류를 구분하는 첫 결과](https://github.com/hyophyop/qmtl/milestone/33)** · [#2208](https://github.com/hyophyop/qmtl/issues/2208)

같은 [실행의 요약](contracts/strategy_authoring.md)과 원기록에서 첫 유효 판단, 첫 입력 누락과 명령 보류를 따로 확인한다. [월드의 진행 상태](contracts/core_loop.md)를 보존하고 취소 확인 대기와 자료 보충을 구분한다.

## M29

**[원래 요청과 일치하는 접수증 복구](https://github.com/hyophyop/qmtl/milestone/34)** · [#2209](https://github.com/hyophyop/qmtl/issues/2209)

두 SDK에서 [원래 제출 해석](contracts/strategy_authoring.md)과 접수증을 대조해 미확정 요청을 복구한다. [월드](contracts/core_loop.md)의 현재 권한을 우선하고 미접수, 저장 기록 손상, 같은 ID의 다른 실행을 구분한다.

## M30

**[접수한 실행에 한정한 조회와 재개](https://github.com/hyophyop/qmtl/milestone/35)** · [#2211](https://github.com/hyophyop/qmtl/issues/2211)

[기존 핸들](contracts/strategy_authoring.md)이 접수증에 있는 실행만 읽고 재개한다. 복구 뒤 같은 ID로 같은 계획이 다시 접수돼도 다른 실행은 진행시키지 않는다.

## M31

**[세션을 닫은 뒤 원래 실행 다시 열기](https://github.com/hyophyop/qmtl/milestone/36)** · [#2212](https://github.com/hyophyop/qmtl/issues/2212)

세션을 닫은 뒤 [한 실행 참조](contracts/strategy_authoring.md)로 원래 접수증과 최신 상태를 확인한다. 양 SDK가 참조를 주고받고 현재 권한으로 읽기만 수행한다.

## M32

**[설치한 클라이언트의 전략 작성과 복구 검증](https://github.com/hyophyop/qmtl/milestone/37)** · [#2213](https://github.com/hyophyop/qmtl/issues/2213)

실행 서비스가 없는 설치 환경에서 [전략 작성 사용자 시험](contracts/strategy_authoring.md)의 첫 실행, 언어 간 교환, 거절 위치, 재개와 결과 대조를 확인한다. 이미 정한 [독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json)과 대조하고 별도 근거가 필요한 심사와 처리 기한을 구분한다.

## M33

**[단위가 있는 전략 전용 상태](https://github.com/hyophyop/qmtl/milestone/38)** · [#2215](https://github.com/hyophyop/qmtl/issues/2215)

[두 SDK](contracts/strategy_authoring.md)에서 직전 가격과 수량을 저장·교환한다. [상태의 단위](architecture/sdk.md)를 편집·복구할 때 유지하고, 같은 사건의 갱신과 출력, 입력 누락, 만료 시 초기화와 명령을 검산한다.

## M34

**[실행 대기의 기한과 조회 범위](https://github.com/hyophyop/qmtl/milestone/39)** · [#2217](https://github.com/hyophyop/qmtl/issues/2217)

[두 SDK의 대기](contracts/strategy_authoring.md)에 조회와 응답 검증을 포함한다. 늦은 완료와 단계 도달, 한 번 확인과 기한 만료를 구분하고 취소 후에도 같은 실행만 읽는지 확인한다.

## M35

**[실행 단계와 완료 상태의 일관성](https://github.com/hyophyop/qmtl/milestone/40)** · [#2218](https://github.com/hyophyop/qmtl/issues/2218)

[두 SDK의 실행 상태](contracts/strategy_authoring.md)를 대조한다. 접수와 대사가 섞인 응답을 거절하고, 정상 보류·월드 심사의 기록 권한·기록 완료·중단 대사를 구분한다. 거절 뒤 원래 실행을 다시 읽는다.

## M36

**[완료 봉과 두 시장 전략의 출력 재사용](https://github.com/hyophyop/qmtl/milestone/41)** · [#2220](https://github.com/hyophyop/qmtl/issues/2220)

[완료 봉과 두 시장의 판단](contracts/strategy_authoring.md)을 다른 언어에서 다시 사용한다. 기존 출력의 보존, 바뀐 입력·시장 역할·수신 기한과 첫 명령, 중단 뒤 재개를 확인한다.

## M37

**[전략의 시장 입력 교체와 왕복](https://github.com/hyophyop/qmtl/milestone/42)** · [#2221](https://github.com/hyophyop/qmtl/issues/2221)

[전략의 시장 입력](contracts/strategy_authoring.md)을 다른 언어에서 바꾸고 다시 읽는다. 역할과 시세의 동시 변경, 같은 시세에서 역할만 바꾼 경우의 첫 차이, 원본 실행과 재개를 확인한다.

## M38

**[평가와 모사의 행별 명령 대조](https://github.com/hyophyop/qmtl/milestone/43)** · [#2222](https://github.com/hyophyop/qmtl/issues/2222)

[실행 결과](contracts/strategy_authoring.md)의 가상 명령과 모사 명령을 각각 원래의 행 순서와 대조한다. 두 SDK에서 내용과 형식이 어긋난 응답을 거절하고 같은 실행을 다시 확인한다.

## M39

**[전략 작성 가이드를 처음부터 실행하기](https://github.com/hyophyop/qmtl/milestone/44)** · [#2223](https://github.com/hyophyop/qmtl/issues/2223)

새 프로젝트에서 [전략 작성 가이드](contracts/strategy_authoring.md)의 첫 평가부터 입력·상태 편집과 등록 연산까지 순서대로 실행한다. 두 언어의 내보내기와 독립 기대값을 대조하고 예제와 문서가 달라지면 검증에서 찾는다.

## M40

**[작업 재개 시 통합 이력 대조](https://github.com/hyophyop/qmtl/milestone/45)** · [#2232](https://github.com/hyophyop/qmtl/issues/2232)

[재개 명령](verification/progress.md)에서 두 언어의 검증 기록을 GitHub의 실제 병합과 대조한다. 확인한 커밋이 현재 체크아웃과 원격 두 브랜치에 각각 포함되는지 확인한다. 누락된 기록과 확인할 수 없는 이력을 구별한다.

## M41

**[등록 연산의 이름과 계산 의미 대조](https://github.com/hyophyop/qmtl/milestone/46)** · [#2234](https://github.com/hyophyop/qmtl/issues/2234)

[등록 연산](architecture/sdk.md)을 만들 때 같은 이름으로 다른 대상을 가리켜 계산이 바뀌는 경우를 두 SDK에서 거절한다. 정상 계산의 기존 판본과 검산값을 유지하고 같은 이름으로 다시 선언할 수 있어야 한다.

## M42

**[로드맵 조회 비용과 미해결 리뷰 복구](https://github.com/hyophyop/qmtl/milestone/47)** · [#2238](https://github.com/hyophyop/qmtl/issues/2238)

[재개 명령](verification/progress.md)에서 상태를 한 번에 읽고 미해결 리뷰의 링크만 가져온다. 추가 조회 중 검토 상태가 바뀌거나 연결이 끊겨도 원래의 검토 대상과 남은 수를 보존한다. 조회 비용과 오류 후 복구를 검증한다.

## M43

**[실행 결과의 모든 행과 전용 상태 대조](https://github.com/hyophyop/qmtl/milestone/48)** · [#2239](https://github.com/hyophyop/qmtl/issues/2239)

[실행 결과](contracts/strategy_authoring.md)의 첫 판단 뒤에도 모든 사건과 판단, 전용 상태를 확인한다. 두 설치판에서 잘못된 응답을 거절한 뒤 원래 접수증으로 같은 실행을 조회하고, 부분 기록과 긴 구간의 처리 비용을 대조한다.

## M44

**[기록 비교에서 전용 상태의 판본과 초기값 확인](https://github.com/hyophyop/qmtl/milestone/49)** · [#2241](https://github.com/hyophyop/qmtl/issues/2241)

[실행 비교](contracts/strategy_authoring.md)에서 첫 차이를 설명할 때 양쪽의 선언과 전용 상태가 일치하는지 확인한다. 전체 관측 이력에서 확인할 사실과 첫 차이의 행 번호와 값만으로 거절할 수 있는 모순을 나눠 검증한다.

## M45

**[실행 요약의 첫 시도와 관측 구간 대조](https://github.com/hyophyop/qmtl/milestone/50)** · [#2243](https://github.com/hyophyop/qmtl/issues/2243)

[실행 요약](contracts/strategy_authoring.md#summary-observations)에서 요청한 배치와 선택한 배치, 첫 시도와 첫 유효 판단을 구별한다. 수신 구간과 준비 행이 원본에 맞는지 확인하고 거절 뒤 같은 실행을 다시 읽는다.

## M46

**[기록 심사 요약과 계정 원장 대조](https://github.com/hyophyop/qmtl/milestone/51)** · [#2246](https://github.com/hyophyop/qmtl/issues/2246)

[기록 심사](contracts/strategy_authoring.md#recording-summary)에서 모사와 기록, 취소 요청과 확인을 구분한다. 다른 전략의 예약이 남아 있을 때와 대사한 뒤의 슬롯별 귀속을 같은 실행에서 확인한다. [두 슬롯 사례](verification/recording_summary.md)에서 계정 합계와 각 실행의 귀속을 대조한다.

## M47

**[예측 입력과 판단의 인과성](https://github.com/hyophyop/qmtl/milestone/52)** · [#2248](https://github.com/hyophyop/qmtl/issues/2248) · [#2249](https://github.com/hyophyop/qmtl/issues/2249)

예측식의 지연 원천을 찾고, 고정한 관측에서 학습·추론·판단까지 같은 시점과 계보를 보존한다.

## M48

**[부호 있는 목표와 슬롯별 주문 계획](https://github.com/hyophyop/qmtl/milestone/53)** · [#2250](https://github.com/hyophyop/qmtl/issues/2250) · [#2251](https://github.com/hyophyop/qmtl/issues/2251)

수량·비중·직접 주문·호가 집합을 같은 관측에 대조해 예약 전의 계획과 대사 조건을 반환한다.

## M49

**[동적 입력과 여러 원천의 이력 인계](https://github.com/hyophyop/qmtl/milestone/54)** · [#2252](https://github.com/hyophyop/qmtl/issues/2252) · [#2253](https://github.com/hyophyop/qmtl/issues/2253) · [#2254](https://github.com/hyophyop/qmtl/issues/2254)

입력 교체의 경계와 수신·적용 순서를 기록해 이력 끝부터 같은 관측을 재현한다.

## M50

**[소비자별 계산 공유와 배치 전환](https://github.com/hyophyop/qmtl/milestone/55)** · [#2255](https://github.com/hyophyop/qmtl/issues/2255) · [#2256](https://github.com/hyophyop/qmtl/issues/2256)

소비자별 권한·기한·연속성과 전환 비용을 확인한 뒤 준비한 배치를 적용하거나 보류한다.

## M51

**[계정 자원 예약과 실행 경계](https://github.com/hyophyop/qmtl/milestone/56)** · [#2257](https://github.com/hyophyop/qmtl/issues/2257) · [#2258](https://github.com/hyophyop/qmtl/issues/2258)

현금·매도 가능 재고·위험 한도에 미결 의무를 한 번씩 반영하고 발행과 체결을 분리한다.

## M52

**[연속 배분과 전략별 성과 대사](https://github.com/hyophyop/qmtl/milestone/57)** · [#2259](https://github.com/hyophyop/qmtl/issues/2259) · [#2260](https://github.com/hyophyop/qmtl/issues/2260) · [#2273](https://github.com/hyophyop/qmtl/issues/2273) · [#2277](https://github.com/hyophyop/qmtl/issues/2277)

계획·승인·적용의 이력을 계정에 연결하고 확정 귀속과 제외 재생을 검산한다. 선택형 [최대분산 정책](architecture/portfolio.md)의 수학적 해와 별도로 고정한 후속 구간도 대조한다.

## M53

**[거래·증분 호가 복구와 경로 교체](https://github.com/hyophyop/qmtl/milestone/58)** · [#2261](https://github.com/hyophyop/qmtl/issues/2261) · [#2262](https://github.com/hyophyop/qmtl/issues/2262)

격리된 입력에서 거래와 증분 호가의 순서를 복원하고 세대 전환 중 중복과 공백을 처리한다.

## M54

**[두 시장의 완료 봉과 조합 전략](https://github.com/hyophyop/qmtl/milestone/59)** · [#2263](https://github.com/hyophyop/qmtl/issues/2263) · [#2264](https://github.com/hyophyop/qmtl/issues/2264)

두 SDK에서 시점이 다른 입력과 전용 상태·출력을 조합해 같은 전략을 제출하고 재개한다.

## M55

**[월드 재평가와 승인 범위](https://github.com/hyophyop/qmtl/milestone/60)** · [#2265](https://github.com/hyophyop/qmtl/issues/2265) · [#2266](https://github.com/hyophyop/qmtl/issues/2266)

근거가 변경되면 다시 심사하고 승인 범위·행동별 한도·실행기별 중단 상태를 확인한다.

## M56

**[월드 전 과정과 설치판 복구 검증](https://github.com/hyophyop/qmtl/milestone/61)** · [#2267](https://github.com/hyophyop/qmtl/issues/2267) · [#2268](https://github.com/hyophyop/qmtl/issues/2268) · [#2280](https://github.com/hyophyop/qmtl/issues/2280)

같은 실행에서 평가·후보·모사·승인·중단의 근거를 확인하고 두 모드에서 전체 경로를 복원한다.

M46의 설계 대조 42건은 보관한 최초 판정과 현재 추적표를 따로 확인한다.

## M10 이후의 공통 수신 검증

같은 사건을 1·2·4·8개 경로에서 수신한 결과와 실제 처리 부하를 나눠 비교한다. 수신부터 판단과 기록 전송까지의 이득·비용, 악화와 보류 조건을 공개한다.

[공개 수신과 기록 재생](verification/receiver.md)에서 기한과 부하별 측정 결과를 확인한다.
