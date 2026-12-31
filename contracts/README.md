# 계약 검증 자료

[결정 기록](../docs/ko/design/README.md)과 [구현 추적표](../docs/ko/architecture/implementation_traceability.md)가 각 규칙의 출처와 지원 상태를 안내합니다. [판본 목록](architecture.toml)은 한국어·영어 아키텍처 문서의 파일 이름과 `spec_version`을 대응시킵니다.

## 검산할 사례

| 결정과 계약 | 표본 | 비교할 결과 |
| --- | --- | --- |
| [설계 대조 복원](../docs/ko/verification/progress.md) | [양쪽 언어의 동일 변경](roadmap_audit.json) | 보관한 [M46 착수 분류](../verification/m46-design-audit/initial.json)를 기준으로 현재 지원 상태와 과거의 판정을 분리하고 규칙·단계·이슈·근거의 변경을 구분한다. |
| [작업 재개](../docs/ko/verification/progress.md) | [통합 이력](roadmap_history.json) | 각 단계의 통합 PR과 병합 커밋에 두 언어의 기록과 검증 문서를 대조한다. `included`는 각 끝점에서 확인한 병합 목록이고 `null`은 확인할 수 없는 이력이다. |
| [재개 시 리뷰 확인](../docs/ko/verification/progress.md) | [검토 상태와 링크](roadmap_reviews.json) | PR별 최초 미해결 리뷰를 순서대로 보존한다. 상세 응답의 순서가 바뀌거나 다른 PR을 가리키는 경우, 해결된 경우, 링크가 사라진 경우와 상태 조회 실패를 구분한다. |
| D1·D2 [두 DAG](../docs/ko/contracts/first_run.md) · [이력 연결](../docs/ko/architecture/time.md) | [first_run.json](fixtures/first_run.json) | 한 초 안의 호가 20건, [데이터 DAG](fixtures/data_dag.json), 이력과 구독의 중복 2건, 스프레드 20개와 평균 18개. 공백·충돌·복구를 별도 대조한다. |
| D2 [TagQuery](../docs/ko/architecture/computation.md) | [tag_query.json](fixtures/tag_query.json) | `any` 갱신 직후의 `all`, 후보 교체 뒤 고정과 변경 추종, 읽기 권한 철회, [구독의 윈도우와 생산권](fixtures/subscription.json) |
| [여러 원천의 이력 인계](../docs/ko/architecture/time.md) | [observation_vector.json](fixtures/observation_vector.json) | 카탈로그 확장과 조회 실패, 원천별 이력 끝, 수신·적용 순서와 정정 |
| [학습·판단·사후 평가](../docs/ko/contracts/forecast.md) | [forecast.json](fixtures/forecast.json) | 모형 완성·라벨 이용 시각, 지연 의존성 전파, 정정 전후의 점수·방향, 미결 잔량과 정확한 제곱 오차 |
| [지연 원천 위치](../docs/ko/contracts/forecast.md) | [forecast_ports.json](fixtures/forecast_ports.json) | 중첩된 최댓값·저장·변환 경로의 첫 위반과 허용한 피처, 상승 확률 양끝 |
| [주문 계획](../docs/ko/architecture/decision_algebra.md) | [order_plans.json](fixtures/order_plans.json) | 부호·비중, 직접 지정가, 부분 체결, 여러 관리 슬롯의 대사·변경안 |
| D3 [완료 봉](../docs/ko/architecture/time.md) | [bar_selection.json](fixtures/bar_selection.json) | [경계 검산](fixtures/d3_boundaries.json), 늦은 봉의 수신·적용·확정, 이전 봉을 허용한 경우의 나이 경계 |
| [멀티 웹소켓 수신](../docs/ko/contracts/market_data.md) | [market_data.json](fixtures/market_data.json) · [market_receiver.json](fixtures/market_receiver.json) | 연결 수와 그룹 배치, 최초 유효본·충돌·복구, 채널별 공백 판정과 구독 공유 |
| [고정한 입력과 계산 완료](../docs/ko/architecture/time.md) | [frozen_quote.json](fixtures/frozen_quote.json) | Q41로 계산한 값, 숫자가 같은 Q42의 값, 뒤늦게 온 외부 피처, 판단 기한과 전송 직전 무효화 |
| [논리 구독·명령과 물리 연결](../docs/ko/architecture/network.md) | [network_paths.json](fixtures/network_paths.json) | 선택·만료와 경로 세대, 전송 권한·미결 의무, 한도와 [기법별 순이득](../docs/ko/verification/network_cost.md) |
| [채널 대조](../docs/ko/contracts/market_data.md) · [경로 실험](../docs/ko/verification/network_cost.md) | [network_channels.json](fixtures/network_channels.json) · [path_experiments.json](fixtures/path_experiments.json) | 합성 호가 형식, 관측·신호·명령 차이, 앞 구간에서 고정한 조합과 뒤 구간의 비용, 적용 전 재검사 |
| D4 [실전 승인](../docs/ko/contracts/core_loop.md) · D5 [철회](../docs/ko/architecture/execution.md) | [authority.json](fixtures/authority.json) | 승인 주체와 계정 범위, 월드 확정·실행기 적용·만료 경계 |
| [예약과 복구](../docs/ko/architecture/execution.md) | [shared_account.json](fixtures/shared_account.json) | 취소 중 추가 체결·중복 통지, 응답 유실과 최종 대사, 두 시장이 마지막 한도를 두고 경쟁하는 순서 두 가지 |
| [저지연 실행](../docs/ko/verification/replay.md) | [latency_path.json](fixtures/latency_path.json) | 같은 시각의 수량·가격 변경, 외부 지연 예산, 기록 대기 뒤 철회·만료, 전송 중단과 정정 중 체결 |
| [위임과 회수](../docs/ko/verification/replay.md) | [delegation.json](fixtures/delegation.json) | 중앙 경합, 추가 위임, 유휴량, 기한·소유 세대와 두 계정의 상위 한도 |
| [전략 작성과 제출](../docs/ko/contracts/strategy_authoring.md) · [공통 IR](../docs/ko/architecture/sdk.md) | [전략 조합](fixtures/strategy_authoring.json) | 선언과 정규 요청의 동일성, 창·트리거·상태, 심사 적격성, 응답 유실과 교차 언어 복구 |
| [전략 작성 가이드](../docs/ko/contracts/strategy_authoring.md) | [처음부터 실행](fixtures/authoring_guide.json) | 첫 결과는 월드 제출의 첫 평가와 함께 읽는다. 공개 예제의 시장·초깃값·완료 봉별 목표와 등록 연산, 제출 횟수를 두 언어에서 확인한다. |
| [등록 연산](../docs/ko/architecture/sdk.md) | [등록과 응답](fixtures/operations.json) | 정수 내림, 같은 시각의 두 시장, 중복·잘못된 연결·기한과 최초 확정 |
| [등록 연산의 이름](../docs/ko/architecture/sdk.md) | [생성자와 계산](fixtures/operation_bindings.json) | 틱은 입력 순서대로 내림한다. 처리기는 이전 상태 거짓·참마다 현재 거짓·참과 선택형의 누락을 대입한다. 바꾼 생성자의 직접 결과와 등록에 사용할 수 있는 계산을 구분한다. |
| [기록용 전략 판본 3](../docs/ko/architecture/sdk.md) | [직접 선언과 거부 위치](fixtures/composition.json) | 포트·단위, 연속 구간과 결측, 엄격 평가와 선택 평가, 후속 상태의 판본과 최초 거부 위치 |
| [행별 명령 대조](../docs/ko/contracts/strategy_authoring.md) | [평가·모사 응답](fixtures/run_commands.json) | 명령이 나타난 행과 순서, 구간별 개수, 명령 목록과 행에 서로 다른 값이나 같은 형식 오류를 넣었을 때의 첫 차이 |
| [실행 결과의 모든 행](../docs/ko/contracts/strategy_authoring.md) | [사건·판단·전용 상태](fixtures/run_rows.json) | 수량·두 시장·완료 봉의 정상 행과 뒤쪽 행의 오류를 대조한다. 편집 하나는 입력 이름, 1부터 센 행, 점으로 구분한 필드 경로와 대체 값이다. 한 번에 한 필드만 바꾸고 원본에서 다시 시작한다. |
| [두 실행의 첫 차이](../docs/ko/contracts/strategy_authoring.md) | [행 번호와 전용 상태](fixtures/comparison_state.json) | 두 실행의 첫 상태 차이와 원본 이력을 각각 한 곳씩 바꾼다. reports의 경로는 첫 상태 차이부터, histories는 1부터 센 행의 전용 상태부터 읽는다. 빈 경로는 항목 전체다. late에서는 오른쪽 전략의 초기값만 late_initial로 바꾼다. |
| [실행 단계와 완료](../docs/ko/contracts/strategy_authoring.md) | [관측과 거절](fixtures/run_progress.json) | 각 행은 동작과 진행 필드이며 `decision`은 심사 결정, `phase`는 실패 시 마지막 확인 단계다. 두 선택 필드의 `null`은 필드 생략이다. `decision_columns`의 값은 그대로 쓴다. 같은 응답에서 요약까지 일치시켜 관측과 거부를 검산한다. `evidence`는 정상 사례 이름, 진행 정보 변경분, 요약 변경분 순이다. 배열의 표식은 수량과 소유 범위만 검사한다. |
| [재승인 중의 기록](../docs/ko/contracts/strategy_authoring.md) | [명령과 이전 대사](fixtures/rechecked_commands.json) | 이력 동작 순으로 판본을 부여하고 해당 수만큼 원장과 명령의 앞부분을 취한다. 취소 변형은 세 번째 행에 요청을 추가한다. 이전 기록의 보존과 새 권한을 구별한다. |
| [실행 대기의 기한](../docs/ko/contracts/strategy_authoring.md) | [단조 시계 사례](fixtures/wait_deadline.json) | 각 입력은 제한 시간·목표 단계·초기 배정 지연·응답 목록이다. 응답은 검증까지 걸린 시간과 결과다. 예상 결과와 조회 시작 시각 목록을 ms로 대조한다. `poll_gap`은 시험에 사용한 조회 간격이다. |
| [세션을 닫은 뒤](../docs/ko/contracts/strategy_authoring.md) | [실행 참조](fixtures/run_reference.json) | 접수증 대조, 현재 권한과 원래 실행, 읽기 한 번과 명시적 재개 |
| [접수된 실행](../docs/ko/contracts/strategy_authoring.md) | [기존 핸들과 새 접수](fixtures/accepted_run.json) | 접수한 실행 지정, 복구·재시작·읽기 철회와 재개 응답 유실 |
| [미확정 요청 복구](../docs/ko/contracts/strategy_authoring.md) | [같은 ID의 두 저장소](fixtures/request_recovery.json) | 조회 권한·접수 우선순위, 원래 해석과 다른 실행, 관련 없는 파일과 조회의 효과 |
| [월드 제출과 복구](../docs/ko/contracts/strategy_authoring.md) | [입력 선택과 참조](fixtures/world_submission.json) | 주체별 입력 이름·기본값, 첫 판단과 보류, 계획 변경과 발행 전 보존, 응답 유실과 조회 |
| [선택형 입력](../docs/ko/architecture/sdk.md) | [누락 관측](fixtures/optional_input.json) | 적합 여부와 누락 사유·위치, 호출 시점, 전용 상태와 철회 요청 |
| [첫 결과](../docs/ko/contracts/strategy_authoring.md) | [판단과 명령 보류](fixtures/first_result.json) | 첫 유효 판단, 입력 부족, 목표량·취소 계획 보류와 원기록의 위치 |
| [실행 요약](../docs/ko/contracts/strategy_authoring.md) | [첫 시도와 관측 구간](fixtures/summary_observations.json) | 입력은 두 선행 사례에서 가져온다. 행 번호는 1부터, 점으로 구분한 편집 경로의 목록 위치는 0부터 센다. 값이 없으면 필드를 삭제한다. both.width는 첫 시도의 폭과 그 요약을 함께 바꾼다. |
| [기록 심사](../docs/ko/contracts/strategy_authoring.md#recording-summary) | [기록 요약과 확정 귀속](fixtures/recording_summary.json) | 두 시장의 앞 7행과 전체 10행을 구분한다. 배열의 편집 위치는 0부터 센다. 값이 없으면 삭제한다. both는 요약과 원래 항목을 함께 바꾸고 repeat는 같은 근거를 다시 넣는다. |
| [실행 비교](../docs/ko/contracts/strategy_authoring.md) | [두 실행의 최초 차이](fixtures/trace_comparison.json) | 같은 자료의 판단·전용 상태·명령, 미완료와 관측 불일치, 권한 철회 |
| [기능별 최초 사용](../docs/ko/architecture/sdk.md) | [확인 순서](fixtures/feature_sites.json) | 정규 위치, 미선택 식과 명세, 편집 전후의 첫 미지원 기능과 거절 단계 |
| [전용 상태와 출력](../docs/ko/architecture/sdk.md) | [이름으로 상태 편집](fixtures/state_edit.json) | 추가·교체와 출력의 첫 판단 차이, 상태와 모의 명령 |
| [완료 분봉의 나이](../docs/ko/architecture/time.md) | [bar_age.json](fixtures/bar_age.json) | 상한 전후, 정정과 적용 순서, 중간 공백, 상태와 모의 명령 |
| [계산의 재사용](../docs/ko/architecture/computation.md) | [사건 안의 호출](fixtures/call_sharing.json) | 등록식·인자·선택·시점별 호출 수, 전용 상태, 중복과 미결 취소 |
| [이름으로 연산 연결](../docs/ko/architecture/sdk.md) | [이름과 매개변수](fixtures/named_inputs.json) | 입력 순서와 피연산자의 역할, 단위와 창 길이, 중복·오타·누락과 첫 판단 차이 |
| [호가·체결 판단과 만료](../docs/ko/architecture/sdk.md) | [사건별 상태](fixtures/reactions.json) | 체결 후 재고, 중복 제거, 지정 상태 초기화, 미결 예약과 동시각 순서 |
| [시장 역할을 바꾸는 선언](../docs/ko/contracts/strategy_authoring.md) | [입력 이름과 주문 귀속](fixtures/market_roles.json) | 이름만 함께 교체한 기록과 같은 기록에서 두 시장 역할만 교환한 경우의 첫 차이, 이전 상태와 사후 라벨의 위치 |
| [완료 봉과 두 시장의 출력](../docs/ko/contracts/strategy_authoring.md) | [기존 출력과 변경식](fixtures/event_outputs.json) | 기록 입력·수신 순서·기한에 따른 목표·부분 변경과 최초 명령, 정정 직후 취소 대기 수량 |
| [완료 봉과 두 시장의 식](../docs/ko/architecture/sdk.md) | [템플릿과 등록 식](fixtures/event_rules.json) | A·M의 확장·수정, 원래 전략 복구, 신호 유효 시각·관측 원천·개정과 수치 범위 |
| [전략과 실행](../docs/ko/architecture/sdk.md) | [전략](fixtures/strategy.json) · [모의 실행](fixtures/recording_service.json) · [공동 주문](fixtures/joint_order.json) | 작성자가 제출한 정의, 중단·철회·인계와 공동 주문 귀속 |
| [배치와 입력](../docs/ko/architecture/placement.md) | [배치](fixtures/placement.json) · [입력 채널](fixtures/market_channels.json) · [부하](fixtures/strategy_load.json) | 소비자별 적격성·비용, 채널 생존 시간, 필수 입력과 행동별 기한 |
| [소비자별 배치 전환](../docs/ko/architecture/placement.md) | [placement_handoff.json](fixtures/placement_handoff.json) | 허가와 입력·기한·회복·비용 심사, 예열부터 세대 인계까지 |
| [운영자 기록](../docs/ko/verification/services.md) | [operator_evidence.json](fixtures/operator_evidence.json) | 64개 배치 후보와 전략 16개의 배분 표본, 전체 크기 초과와 재시작 후 복구 |
| [전략 생애주기](../docs/ko/contracts/core_loop.md) | [campaign.json](fixtures/campaign.json) | 동일한 B1의 두 작성 슬롯과 과거 재생, 승인·적용·중단과 최초 차이 |
| [계정 평가와 운영 근거](../docs/ko/contracts/core_loop.md) | [campaign_consistency.json](fixtures/campaign_consistency.json) | A·B 재개 순서와 가격 경로별 귀속, 마지막 수신과 적용, 겹친 중단과 영수증 유실 |
| [운영 저널 전환](../docs/ko/verification/services.md) | [operator_upgrade.json](fixtures/operator_upgrade.json) | M7 저널의 전환 중단과 복구, 구버전 차단과 기존 의무 |
| [첫 분석의 연속 적용](../docs/ko/contracts/first_run.md) | [application_checkpoint.json](fixtures/application_checkpoint.json) | 중간·마지막 저장 누락, 확인 단절과 손상 후 재개 |
| [월드와 계정](../docs/ko/architecture/portfolio.md) | [배분](fixtures/rebalancing.json) · [원장](fixtures/world_book.json) · [기여도](fixtures/contribution.json) | 승인 범위와 한도 축소, 미결 의무와 정정, 같은 자본에서의 제외 재생 |
| [기록과 복구](../docs/ko/architecture/execution.md) | [계정 행동](fixtures/account_actions.json) · [전송](fixtures/dispatch_recovery.json) · [저장소](fixtures/storage_handoff.json) | 기록 설정별 동일 입력·전송, 장애 범위와 인계 후 미결 의무 |
| [호가 재동기화와 늦은 접수](../docs/ko/architecture/execution.md) | [순서와 만료](fixtures/dispatch_ordering.json) | 예약 뒤 재동기화·세션 교체·만료, 접수와 체결 순서에 따른 활성화·잔량·추가 발행 |
| [공유 자원 예약](../docs/ko/architecture/execution.md) | [account_resources.json](fixtures/account_resources.json) | 현금·시장별 재고·수수료와 체결별 미정산 의무, 취소와 정산 |
| [최대분산 선택](../docs/ko/architecture/portfolio.md) | [maximum_diversification.json](fixtures/maximum_diversification.json) · [고정 후속 구간](fixtures/diversification_forward.json) | 동일 기간 표본, 연속 해와 단위 배정, 제약·보류 및 후속 비교의 고정 조건 |
| [연속 배분과 원래 적용 결과](../docs/ko/architecture/portfolio.md) | [allocation_series.json](fixtures/allocation_series.json) | 목표 산출·상한 승인·기준 버전 재확인, 늦은 체결과 이전 계획 재시도 |
| [거래와 호가창 복구](../docs/ko/contracts/market_data.md) | [market_recovery.json](fixtures/market_recovery.json) | 거래 식별과 중복, 겹친 범위, 공백·스냅샷, 원래 수신 위치와 충돌 보류 |
| [격리 경로 교체와 복구](../docs/ko/architecture/network.md) | [path_handoff.json](fixtures/path_handoff.json) | 관측 기반 선택, 최초 유효본, 교체 전후 기록과 차감, 독립 전송 대사 |
| [두 시장의 입력별 정렬과 출력](../docs/ko/architecture/sdk.md) | [aligned_outputs.json](fixtures/aligned_outputs.json) | 분봉과 상대 가격의 독립 준비, 상태 전이, 보류와 늦은 체결·취소를 함께 확인한다. |
| [재평가와 재승인](../docs/ko/contracts/core_loop.md) | [campaign_governance.json](fixtures/campaign_governance.json) | 승인 좌표·공백·판본 복원과 실행기별 중단·잔여 의무를 구별한다. |
| [기록 월드 행동별 한도](../docs/ko/architecture/execution.md) | [campaign_risk.json](fixtures/campaign_risk.json) | 배정량·보유·미결 수량과 행동별 기한, 실행기의 추가 거부를 대조한다. |
| [월드 단계별 판정과 중단 의무](../docs/ko/contracts/core_loop.md) | [world_lifecycle.json](fixtures/world_lifecycle.json) | 재생 평가·후보·승인·적용·대사 판본, 재평가 순서와 역할·세대, 보류·한도와 활성 표시, 접수 복구와 남은 예약 |

## 읽는 법

[기록용 순서 사례](fixtures/dispatch_ordering.json)의 각 호가 사례는 최초 호가와 발행 권한, 예약에서 시작한다. 값은 변경 이력·발행 검사 시각·명령이 사용한 위치다. 단절에는 종류와 시각만 있다. 주문 통지 사례는 호가 만료만 `notice_expiry_us`로 바꾼 초기 상태에서 4μs에 신규 발행을 마친 뒤 별도로 적용한다. 단순 취소 권한은 별도다. 추가 발행에서 최초 신규는 제외한다.

각 JSON 파일은 추적표의 `concepts`, 고정한 `input`, 독립적으로 적은 `expected`로 구성한다. 같은 위치의 입력과 출력을 대응시킨다. `variants`의 각 변형은 원본에서 단독으로 실행한다. 필드 이름의 `_ms`와 `_us`는 밀리초와 마이크로초다. 수량과 가격은 정수 단위다.

- 호가는 `columns` 순서로 읽는다. `history`와 `live`는 같은 표본의 원천 번호를 가리킨다. 대조군은 첫 시각을 유지하고 간격만 바꾼다. 재시작은 13번까지 적용한 상태를 복원하고 구독 구간을 다시 받는다. 평균은 분자와 공통 분모로 비교하며 `null`은 미준비다. 50ms는 입력 간격이다.
- 멀티 웹소켓의 `single`은 첫 종목, `grouped`와 `invalid`는 전체 종목에 적용한다. `race`는 한 단조 시계에서 소유자가 검증을 확인한 순서로 읽으며 행 번호는 1부터 센다. 선택 행의 수신 시각으로 만료를 계산한다. 이득은 기준 경로에서 비교 경로의 수신 시각을 뺀 값이다. `restart`의 두 확정 위치는 각각 별도 실행이다. `channels`의 증분 범위는 복구 스냅샷 뒤에도 보존한다.
- 태그 목록은 집합으로 비교한다. `any`와 `all`은 복수 입력을 추종한다. `fixed_one`과 `following_one`은 각각 고정·변경 추종 방식으로 `all`의 단일 입력을 요구한다. 각 사건 직후, 재조회 전에 비교한다.
- 봉의 0은 10시 정각이다. 각 `cut`은 독립된 관측 상태이고 마지막 행은 미확정 변형이다. `null`은 선택할 봉이 없다는 뜻이다. Q41과 Q42의 스프레드는 같으므로 원천 번호도 비교한다.
- 기관 승인과 철회는 다른 전제가 충족된 독립 사례다. `pass`는 해당 검사 통과만 뜻한다. 철회 시각은 오차가 없는 합성 시계다. 적용과 검사가 동시이면 이 표본에서는 적용이 먼저다. `max_gap`이 0인 사례는 즉시 차단을 보장한다.
- 공유 계정은 추가 비용이 없다. 모든 주문 사건은 W1의 O에 속한다. `contender_fits`는 W2의 요청을 수용할 잔액만 검사한다. `after_final`의 각 시도와 각 경합은 최종 대사 직후부터 독립적으로 시작한다. 시장마다 같은 수량을 요청하고, 경합 순서는 원장에 도달한 순서다.
- 저지연 표본의 네 사례는 독립적이다. 호가 세 건은 모두 판단 대상이다. 외부 예산의 `null`은 미측정이다. 전송 검사는 다른 전제가 모두 유효하고 철회 적용이 같은 시각의 검사보다 앞선다. 소비 후 중단은 미전송 증거가 없는 세 경우 모두 `uncertain`을 적용한다. 정정은 수량을 유지하며 단위당 한도 1을 쓴다. 두 체결 통지는 같은 사건이며 잔량 취소가 최종 확인될 때까지 기존 주문은 유효하다.

다음 명령은 Python 바이트코드와 pytest 캐시를 남기지 않고 표본의 산술과 경계 조건을 검산한다.

```sh
uv run --locked python -B -m pytest -p no:cacheprovider -q tests/test_contract_fixtures.py tests/test_strategy_authoring_contract.py
```

향후 각 구현은 같은 입력을 받아 실제 결과를 기대값과 대조한다. 양 SDK에서의 서비스 기동, QuestDB 저장과 재시작, [실측과 증명](../docs/ko/verification/replay.md)은 별도 증거가 필요하다.

## D3 변경 영향 대조군

[경계 사례](fixtures/d3_boundaries.json)는 동일 주기·종목의 달력상 종료 목록과 입력 고정 직전의 증거를 제공한다. `max_age_ms`가 `null`이면 기본 정책이다. 수신하지 않은 미래 행은 관측 범위 밖이다. 선택 결과는 종료 시각이며 실패는 해당 행을 제외한 이유다. 상한을 미포함으로 **가정**했을 때 달라질 1부터 시작하는 사례 번호도 미리 적었다. 승인된 상한 포함 규칙은 그대로 유지한다.

[사전 검토 목록](d3-impact.json)은 [명세 변경 실험](../docs/ko/verification/assurance.md)의 비교 분모다. 한국어 정본과 시간 문서의 번역, 예정된 코드와 시험 경로를 포함한 제한된 파일 표본이다. 동일 표본에서 문서 직접 링크와 규칙별 추적 경로 각각의 누락과 과잉을 센다. 검토할 대상에 해당하는 것과 실제 수정할 필요가 있는 것은 구분한다.

## 데이터 DAG 제출

[기동 경계](fixtures/startup.json)의 관측 행은 대상·경과 밀리초·관측 상태·취소 순서다. [서비스 수명](../docs/ko/architecture/architecture.md)과 대조한다. [접수 근거](fixtures/receipt_confirmation.json)는 두 DAG의 실행 전후에 같은 정의와 접수 기록이 남았는지 확인한다.

[서비스 요청과 응답](fixtures/response_completion.json)에서 `request_announced`와 `announced`는 각각 요청과 응답의 예고된 본문 바이트 수다. `handled`는 요청별 처리 함수 호출 수다. `missing`은 완전한 JSON을 보낸 뒤 연결을 닫을 때까지 전송하지 않은 바이트 수다. 각 SDK 연산에 독립적으로 적용하며 `extra`는 접수 후 같은 ID로 조회했을 때 추가된 수다.

`confirmed`는 이미 확인한 세 결과를 세 연산으로 다시 읽을 때의 대조군이다. `grants`는 DAG 관리자가 매 호출마다 별도로 확인한 횟수다. `readers` 순서의 두 로컬 읽기 주체에서 `connect`의 1은 새 연결, 0은 이전 연결 사용을 뜻한다. `idle_limit`은 이 용도의 유휴 연결 상한이다.

[커널 송수신](fixtures/kernel_exchange.json)에서 `elapsed_ns`는 첫 쓰기 직전부터 경과한 시간이다. `remaining_ns`의 `null`은 기한이 끝났음을 뜻한다. `stalls`와 `broken`은 각각 지연시킨 지점과 중단 조건이다. `extra_writes`는 실패한 자식에게 보낸 후속 요청 수다. `recorded`는 [기록 경로](../docs/ko/verification/replay.md)에서 전송 직전 중단과 재개를 거친 저널의 사건 수와 발행 가능한 명령 수다.

[읽기 권한](fixtures/read_permission.json)은 주체별 설정 요청과 그 뒤의 허용 여부·판본을 나타낸다. `observed`는 접수 확인 전부터 응답 전까지 관측한 판본이며 `legacy`는 이전 저널의 주체별 마지막 설정이다. [월드가 확정하는 권한](../docs/ko/contracts/core_loop.md)과 대조한다.

[데이터 DAG](fixtures/data_dag.json)는 [D2 연산](../docs/ko/architecture/sdk.md)을 두 모드에서 같은 본문으로 제출하는 첫 전송 형식이다. `ports`의 각 변형은 분석의 뺄셈에 독립 적용하고 `same_graph`는 원래 분석 정의와 비교한다. `dependencies`는 다른 권한과 서비스가 준비된 경우의 실제 발행·분석 가능 조건이다. 재시도는 같은 ID로 최초 제출, 동일한 정규 요청 재접수, 다른 내용을 순서대로 보낸다. [접수 계약](../docs/ko/contracts/core_loop.md)과 [저장 경계](../docs/ko/architecture/time.md)를 함께 확인한다.

## 저장과 생산권 인계

[인계 사례](fixtures/storage_handoff.json)는 [원천별 증거와 인계 시험](../docs/ko/verification/services.md)의 독립 기대값이다. `writes`는 첫 실행의 호가 13개를 기록한 뒤 순서대로 적용한다. `append` 인자는 세대, 원천 번호, 원본 매도호가에 더할 틱 수다. `transfer`는 현재 세대를 지정한다. `recover`는 별도 실행이다. 시각 쌍은 같은 호스트에서 앞의 확인이 뒤보다 늦지 않아야 함을 뜻한다. 개별 행의 조회와 실시간 전달 사이에는 일괄 순서를 가정하지 않는다.

## 전략 작성과 제출

[전략 조합](fixtures/strategy_authoring.json)은 후속 설계용 사례다. `strategy.json#B`와 `#M`은 [기존 전략](fixtures/strategy.json)의 `input.definitions` 키를 가리킨다. 각 `variants`는 `base`에 한 번씩 덮어쓰고 생략한 값만 `defaults`로 채운다. 이 예제의 `auto`는 검증된 배치 중에서 계획기가 선택하도록 맡긴다. `forms`는 B를 만드는 독립 경로다. `expected.confirmed`는 비교할 논리 구조이며 [기록용 전송 사례](fixtures/composition.json)와 구분한다. `graph_classes`는 그래프가 같은 경우를 묶는다. 같은 요청 ID로 재시도할 수 있는 변형은 `same_request_as_base`다.

- 모든 봉은 첫 판단 전에 확정·적용됐다. `older_high`의 종료 위치에서만 고가를 교체한다. `missing_end_ms`는 별도 실행에서 첫 호가 전에 누락시킨다. `quotes`는 적용 순서다. `checkpoint_after_rows`건 뒤 복구해 나머지 행만 처리한다. `restored_bids`는 순번·가격·희망 잔량이다.
- `handler`는 `confirmed`의 마지막 상태 전이와 출력을 등록한 함수에 맡긴다. 두 그래프의 ID는 다르다. `calls`의 각 행은 중복을 제외한 한 사건의 논리 호출과 반환값이다. 누락 시험에서는 첫 호가를 처리할 때 필요한 이력이 없어 호출하지 않는다.
- `branch`는 관측한 값과 누락된 값에서 `choose(guard, present, missing)`와 `all(guard, missing >= 0)`을 비교한다. `operation`은 두 스프레드 차이의 절반을 음의 무한대 방향으로 내린다.
- `trigger_case`는 고가 교체 없이 시작한다. 첫 매수 의도로 만든 모의 주문에 같은 체결을 두 번 통지한 뒤 100ms까지 진행한다. 마지막 열은 만료 판단 유무다. `review`는 모의 월드별로 심사를 시작할 수 있는지만 판정한다.
- `pending`은 나머지 조건과 기한이 유효한 독립 대기 한 건에 대한 응답 순서다. 호출과 상태가 같아도 허용된 매수 슬롯을 벗어나면 격리한다. 최초로 일치한 행(1부터 시작)에서만 전이를 확정한다.
- `recovery`는 같은 프로젝트·주체·요청 ID로 처음에만 접수를 확정하고 응답을 잃는다. 마지막 조회 직전에 읽기 권한을 회수한다. `invalid`는 정상 선언에 위반을 하나씩 넣었을 때의 사유와 최초 위치다. 검산은 설치판의 컴파일·전송·실제 복구 증거와 구분한다.

[템플릿과 등록 식](fixtures/event_rules.json)은 `strategy.json`의 `bar`·`cross`·`standing`·`registered`와 같은 입력을 쓴다. `forms`가 공개 식의 전송 형태다. 각 편집은 하나씩 적용한다. 판단 차이와 중단 위치는 1부터 센다. 목표 주문은 호가를 먼저 적용한 뒤 지정한 봉까지 확인한다. 신호 시험의 호가는 `replay`의 가격이고 이력·재고는 동일하다. 두 극값과 오버플로는 최초 유효 신호를 각각 바꿔 따로 확인한다. `invalid`는 첫 거부 사유와 위치다. `duplicate_attempts`는 같은 요청에서 추가로 확정한 명령 수다.

[선택형 입력](fixtures/optional_input.json)은 `recording`의 11행에 두 연속 확인 처리기를 연결한다. `calls`는 1부터 센 행 번호와 인자·결과다. `other_missing`은 과거 봉 하나 또는 전체가 없는 첫 관측, `missing_price`는 가격까지 같은 미준비 창에 의존할 때의 판단·상태 판본·호출 수다. `invalid`는 관측값으로 거절할 인자이며 `registered`는 검산할 인자·결과 쌍이다.

[첫 결과](fixtures/first_result.json)의 `cases`는 같은 이름의 입력과 `columns` 순서의 기대값이다. `decision`은 원기록의 행·사건 종류·시장·순번·의도, `input`은 행·이유·누락 종가 시각, `command`는 행·이유다. `late`는 자동 만료 타이머 다음에 늦은 호가를 보내며 `start`는 상대 시장이 오기 전의 첫 행만 읽는다.

[최초 차이](fixtures/trace_comparison.json)의 `cases`는 입력과 왼쪽·오른쪽 전략이다. `day1`은 60봉 템플릿과 전개식·30봉, `gap`은 완료 봉 하나가 없는 별도 자료다. `edits`는 상태 편집의 15행, `bars`는 나이 상한의 11행이다. `late`는 체결 반응의 첫 6행 뒤에 43번 호가를 111ms에 적용한다. 한쪽만 만료 시간을 `late_ttl_ms`로 바꾼다. `prefixes`는 `both`에서 오른쪽 실행이 끝내지 못한 접두 구간의 길이다. 행은 1부터 세고 정렬이 멈춘 지점 이후는 비교하지 않는다.

[기능별 위치](fixtures/feature_sites.json)의 `forms`는 기존 파일의 `input` 아래 키를 순서대로 찾는다. `without_output`은 `mixed`의 출력을 `empty`로 교체한다. `constant_updates`는 같은 원본에서 공유를 해제하고 두 갱신값을 참으로 바꾸어 분봉 입력을 제거한다. `absent`에서 생략한 기능은 모두 지원한다. `first`에는 부족한 첫 기능의 단계·이름·위치를 적고, 부족하지 않으면 `null`로 둔다. `blocked`의 수치는 연결 확인 후 제출 시도가 일으킨 추가 효과다.

[단위를 가진 상태](fixtures/amount_state.json)는 체결과 만료 사례의 13개 사건 중 호가 42·44만 바꾼다. `states`와 `initial`은 판본과 이름순 값을 `columns`의 단위로 나타낸다. `trail`은 직전 `last`를 기억한다. `edit`로 갱신식을 교체하면 그 값에 1틱을 더한다. `missing_first`는 이력이 없는 첫 호가에 `unready`를 추가한 상태로, 끝 칸은 쓰지 못한 `spread`의 초기값이다. `overflow`로 바꾸면 두 번째 호가에서 최초 산술 오류가 난다. `compare`는 상태만 편집한 뒤 공통 구간의 상태, 행 수, 판단·전용 상태·명령·시간축 각각의 첫 차이다. 행 번호는 1부터 센다.

[전용 상태 편집](fixtures/state_edit.json)은 아래 완료 분봉의 11행 뒤에 호가 4개를 더한다. `more`는 순번과 시각(ms)이다. `narrow` 순번에서만 매도 호가를 6으로 낮춘다. `armed`는 사건 전 `previous`와 현재 폭 조건이 모두 참일 때만 참을 쓴다. `previous`의 새 갱신식에는 3틱 이상인 호가 차이를 추가한다. 원래 출력을 내려면 사건 전 `armed`가 필요하다. `first_change`와 중단 위치는 1부터 센다. 철회 요청 이후 취소가 확정되거나 주문이 체결된 행은 없다.

[완료 분봉 선택](fixtures/bar_age.json)의 기준 시각 0은 10시 정각이다. 봉은 종료·수신·적용 시각(ms), 판본, 확정 여부, 고가·저가·종가 순이다. 호가는 순번과 발생·적용 시각이다. 수신 시각은 적용 시각과 같다. 창의 폭이 8틱 이하일 때 참을 쓰고, 직전 값도 참이면 4틱 매수 1랏을 제안한다. 미준비와 중복은 상태를 보존한다. `outcomes`는 상태, 검토한 종료 시각, 판본, 나이, 폭, 누락 시각 순이다.

[사건 안의 호출](fixtures/call_sharing.json)은 이전과 현재의 호가에서 호가 차이에 1틱을 더해 절반으로 내린 값이 모두 3틱 이상이면 매수한다. 첫 번째 수신으로 상태를 쓴다. 전용 상태 갱신과 판단이 같은 식을 각각 사용한다. `alternative`는 판단에서만 바꾸는 인자 식이다. `nested`는 연산을 한 번 더 감싼 경우의 호출 인자를 나열한다. `skipped`는 호출이 없는 가지만 선택하고 `missing`은 필요한 완료 봉이 없다.

[이름과 매개변수](fixtures/named_inputs.json)는 이름, 연산, 입력 쌍, 매개변수 쌍 순서다. 앞 행의 결과는 이름으로, 시장 입력은 포트로, 상수는 단위와 값으로 참조한다. `signals`는 기본 30봉, `reversed`는 뺄셈의 입력 역할 교환, `long`은 60봉이다. `confirmed`는 직전에도 조건이 참일 때만 매수한다. `gap`은 30봉 중 첫 봉이 없는 경우다. 행 번호는 1부터 센다.

[호가와 체결의 분기](fixtures/reactions.json)는 X의 매수 슬롯 한 곳을 소유한다. 각 사건의 시각은 발생·수신·처리 시각(ms)으로 같고 대기 주문 없이 시작한다. 행 번호는 1부터 센다. 체결은 무조건 적용 가능한 부분 체결이고 확인은 누계 수량을 포함한다. 자동 만료 사례는 일곱째와 여덟째 입력을 빼고 다음 호가 시각을 늦춘다. 초기화를 선택하지 않은 대조군에서는 초기화 목록만 제거한다. 거부 사례는 완전한 선언에서 하나씩 바꾼다.

## 전략과 부하

[전략 표본](fixtures/strategy.json)의 정의·트리거와 등록 연산은 [SDK 계약](../docs/ko/architecture/sdk.md)을 따른다. `minimum_5.intents`의 처음 네 결과는 Q41, F8, 중복 F8, Q42다. `orders`는 `updates`의 0부터 시작하는 행 번호다. 각 변형은 같은 B1 선언에서 하나씩 바꾼다. `tie`는 유효기간 100ms인 Q41 한 건에 대한 별도 동시각 사례다. `signal_ticks`는 재고 1과 같은 호가에서 각각 독립적으로 확인한다.

[합성 부하](fixtures/strategy_load.json)는 [재생 시험](../docs/ko/verification/replay.md)의 시간·큐·복구·배치 조건이다. 기한이나 분위수는 측정 결과를 보고 사후에 맞추지 않는다.

## 기록 전용 실행과 철회

[단계별 중단](fixtures/recording_service.json)은 [기록 전용 제출](../docs/ko/contracts/core_loop.md)과 B1의 기본 이력을 사용한다. 각 중단은 독립 실행이며 명령 수는 `simulate`의 영속 기록 수다. 평가의 가정 명령은 제외한다. `mixed_fill`의 두 버전 중 한쪽만 진행된 두 경우에는 신규 수량을 정하지 않는다.

## 수신·전송 경로

`network_paths.json`은 M11~M13의 설계 사례다. 수신은 `market_data.json`의 동일한 원본을 재사용한다. 추가 입력은 처리 순서대로 적용한다. 전송 사례는 같은 명령에 대해 독립적으로 시작한다. 비용은 동일 길이 구간의 합성 단위다. `apply`에 관측 비용이 포함되므로 전환 비용과 여유만 별도로 차감한다.

```bash
uv run --locked python -B -m pytest -p no:cacheprovider -q tests/test_network_contract.py
```

## 전송과 채널 대조

[전송 중단](fixtures/dispatch_recovery.json)은 같은 예약 직후 기록 대기와 재검사 사이에 전제 하나를 변경한다. 각 조건은 독립적이다. 호스트 유실과 프로세스 중단은 필요 기록의 보존 위치가 다르다. [실행 계약](../docs/ko/architecture/execution.md)을 따른다.

[기록 재사용](fixtures/recording_continuation.json)은 같은 주문을 기록하기 직전 반영 실패, 재시도, 중복, 재시작을 차례로 비교한다. 손상은 별도 복사에서 한 항목씩 주입한다. 비용 비교는 기존 네 행동 경로에서 전송처와 내구 설정을 고정한다.

[행동 기록](fixtures/account_actions.json)은 [행동별 시간 예산](../docs/ko/verification/replay.md)의 개별 계정 대조군이다. 배열 순서는 주문 ID·시장·수량·가격이다. 철회 변형을 제외한 세 경로와 전체 네 경로의 명령 수를 구분한다.

[도착한 입력의 확정](fixtures/ready_dispatch.json)에서 `taken`은 입력 목록의 앞에서 이번 호출로 확정할 건수다. 중단 지점별 수치는 이미 알고 있는 앞부분을 제외한 신규 행 수, 같은 입력을 순서대로 다시 제시할 때 새 전송을 얻는지, 재개 직전 예약량이다. `paths`의 두 키는 동시에 준비된 묶음의 첫 키와 마지막 키(포함)다. `commits`는 각 묶음 안에서 허용된 연속 사건을 함께 확정한 횟수이고 전송 수와 구분한다. [기록 전송 경계](../docs/ko/architecture/execution.md)와 [부하 검증](../docs/ko/verification/latency.md)에서 적용 범위를 확인한다.

[두 채널](fixtures/market_channels.json)은 [관측 구간 비교](../docs/ko/verification/replay.md)의 입력 지문과 독립 산출물을 고정한다. `rows`와 `peak_utc_ms` 쌍은 Binance Futures, Bybit 순이다. 표본 경로는 `https://datasets.tardis.dev/v1/{venue}/{channel}/2026/{month}/01/BTCUSDT.csv.gz`다. 원본은 외부에 두고 지문이 일치할 때만 검증한다. 관측 구간은 체결 성과를 뜻하지 않는다.

## 공유 경계와 철회

[배치](fixtures/placement.json)는 적격 후보, 누락 후보, 전환 추정과 소비자별 복구를 [배치 제안](../docs/ko/architecture/placement.md)에 맞춰 검산한다. [공동 주문](fixtures/joint_order.json)은 [철회 경합](../docs/ko/architecture/execution.md)의 세 가지 시장 경로를 독립적으로 비교한다. 비용은 최소 단위 정수다.

## 운영과 원장

[시장별 심사](fixtures/market_review.json)에서 준비 행과 최초 판단의 위치는 1부터 센다. 명령과 정정은 X 주문 소유자, 시세와 체결은 원래 시장으로 대조한다. 계정 열과 가격·비용 단위는 [생애주기](fixtures/campaign.json)를 따른다. 최초 수신과 적용, 원천 시각과 중복 도착 시각을 나눠 검산한다.

[생애주기](fixtures/campaign.json)는 B1의 원래 60봉 중 한 건을 보충 목록으로 옮긴다. `actions`의 `apply`는 해당 세대의 실행기 적용, `reconcile`은 대사다. 두 시점의 새 노출 가능 여부를 구분한다. A·B·C는 이 사례의 작성 슬롯이다. 전략 표본의 연산 이름과 독립적이다. 각 실행이 한 번 기록한 명령은 실행 ID와 합쳐서 식별한다. 계정 열의 금액은 센트다. 지연 사례는 B의 마지막 호가 적용이 51ms 늦고 B에 중단이 먼저 적용된다. 비교하는 C의 입력은 50ms까지다.

[배분](fixtures/rebalancing.json)의 전략 우선순위와 한도 적용은 별도 검산이다. `short_cash`는 현금 3,000, `poor_A`는 A 성과 0, `independent`는 상관 7,499bp, `opposite`는 B 목표 −4다. [원장](fixtures/world_book.json)의 주문 순서는 지정한 요청 순서, 화폐는 센트다. `statement`의 차이는 외부에서 내부를 뺀 현금·재고·비용·받을 돈·지급할 돈이다. [제외 재생](fixtures/contribution.json)은 별도 가격 이력이다. 유동성·수수료·자본·재배분 가정을 바꾸면 별도로 재계산한다.

[한도 경로](fixtures/campaign.json)의 순서는 A 활성화, B 활성화 거절, A의 첫 기록 뒤 중단 확정, 중단 적용과 대사, B 활성화 재시도, A의 늦은 체결이다. [명세 가져오기](fixtures/world_book.json)는 `events` 다음에 `unassigned`를 이어서 `end_offsets`의 누적 행 수까지 차례로 반영한다. 수신된 행 수와 중복을 제거한 사건 수를 분리한다.

[부분 반영과 완료 확인](fixtures/confirmation_failures.json)은 쓰기 오류 없이 일부만 반영된 경우 어느 소유자의 기록이 남아야 하는지, 같은 영수증 또는 키로 재개한 뒤 명령과 연구 결과가 몇 건이어야 하는지 비교한다.

[후속 결과의 저장](fixtures/study_append.json)은 학습부터 예측·평가까지 같은 판본의 누적 건수다. `point`는 보존할 학습 호가의 순번이고 `dag`와 `gateway`는 저장을 중단한 소유자다. `receipts`는 접수, `confirmations`는 결과 확인, `results`와 `points`는 각각 DAG 관리자의 연구 결과와 순번별 검증 기록이다. `repeat`은 같은 ID와 같은 정의를 다시 제출한다.

[연구 계보 복구](fixtures/study_lineage.json)의 `dependencies`는 근거가 손상된 앞 단계와 그에 의존하는 단계다. 정상 세 단계를 먼저 완료한다. 같은 입력에 다른 요청 ID를 붙여 제출할 때 손상 직후를 기준으로 늘어난 영수증·확인·결과·원천 검증 기록의 수를 센다. 원본을 복원한 뒤에도 이미 확인한 호가는 늘지 않는다. `change_result`는 결과의 저장 검증값만 바꾼다. `replace_result`는 `replacement`가 지목한 결과 시각을 `delta_ms`만큼 옮기고 그 결과에 맞는 참조와 저장 검증값도 함께 넣는다. Gateway에는 처음 받은 확인값을 남긴다.
