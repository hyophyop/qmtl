# 실행 서비스 없는 클라이언트에서 전략을 주고받기

[전략 작성 계약](../contracts/strategy_authoring.md)의 네 사용자 시험을 설치판과 대조했다. 기존 월드에 연결하는 Python 클라이언트에 기록 저장이나 실행 서비스를 설치할 필요가 있는지 확인했다. [#2204](https://github.com/hyophyop/qmtl/issues/2204) 검증 중에는 이 패키지에서 비교 응답을 읽다가 실행 서비스 모듈을 불러오는 오류가 있었다. 이번에는 두 SDK의 전략을 실제로 제출하고 읽는 흐름을 설치 시험에 넣었다.

## 같은 월드에서 다른 언어로 이어가기

[원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m32-portable-authoring)의 `installed`는 원장을 확인한 두 회차다. 저장소 밖에서 기존 게이트웨이에 연결했다. Python은 전용 휠만 설치한 환경에서 `-I`로 실행했다. Rust는 배포한 크레이트에서 빌드한 실행 파일을 썼다. 실행 서비스는 별도 환경에서 떠 있었고 시험 전후 프로세스가 같았다.

1. [독립 거부 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json) 중 앞 여섯 가지와 [조합 선언의 추가 경계](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/composition.json) 여섯 가지를 읽었다. 두 언어 모두 단위·시점·권한·상태 등의 오류 코드와 최초 위치가 기대값과 같았다. 원본도 그대로였다. 마지막 미등록 연산은 월드에서 `no_artifact`와 `edge`로 거부했다. 합계 26건에서 접수·작업·행·명령의 증가분이 모두 0이었다.
2. Rust가 내보낸 연속 확인 규칙으로 Python이 모사를 요청했다. 접수 뒤 멈췄다. Rust 비동기 호출로 요청을 조회하고 같은 참조로 다시 열어 `accepted`를 확인했다. 명시적으로 재개한 다음 다시 열어 `reconciled`를 확인했다.
3. 새 Python 세션에서 같은 실행의 접수증을 대조했다. 첫 전략은 `day1`에서 6행 중 유효 판단 5건, `gap`에서 첫 행부터 `closed.minute` 누락(끝 시각 −1,740,000ms)이었다. 별도 평가에서는 연속 확인 규칙의 6행·최종 상태가 모사와 같았다. 가정한 명령 2건과 모의 명령 2건이 대응했다. Python·Rust 비교 결과에서 판단·전용 상태·명령·사건 순서의 첫 차이는 모두 없었다.
4. 게이트웨이와 DAG의 읽기 전용 원장으로 접수 4건, 작업 4건, 24행, 모의 명령 2건의 증가를 확인했다. 두 번 더 조회하거나 다시 연다고 새 실행을 시작하지 않았다. 실제 주문은 0건이다.

## 네 사용자 시험의 근거

| 사용자 동작 | 이번 시험과 함께 확인할 기록 | 해석 범위 |
| --- | --- | --- |
| 첫 전략과 첫 보류를 직접 확인한다 | [첫 제출](world_submission.md), [첫 판단과 보류](first_result.md) | 작성자 예제는 요청 ID를 자동으로 받는다. 장애 주입과 서비스 제어는 별도 검증 도구가 맡는다. |
| 다른 SDK에서 전략을 읽고 수정한다 | [선언 교환](composition.md), [사건 변경](event_rules.md), [상태 편집](state_edit.md), [연산 등록](operations.md) | 선언에 포함된 단위와 시점, 정해진 연산 형태를 확인했다. 이 판본의 조합 가능한 전용 상태는 불리언이다. |
| 재생·모사와 월드 심사를 구분한다 | [첫 차이](trace_comparison.md), [기능 위치](feature_sites.md), [두 시장 심사와 부하 시험](market_review.md) | 심사 권한과 처리 기한은 별도 시험이다. 집중 유입 때 적체가 해소돼도 5ms를 넘는 사례가 있다. |
| 응답을 잃은 후 같은 실행을 확인한다 | [요청 복구](request_recovery.md), [접수증](accepted_run.md), [실행 참조](run_reference.md), [남은 의무](campaign.md) | 같은 요청의 재제출과 새 실행, 읽기 철회와 남은 의무를 구별한다. 실계좌 주문·외부 서버 실측은 생략했다. |

## 설치 시험의 실행 비용

`paired`는 macOS arm64, Python 3.11.18에서 72,125B 휠로 같은 파일 12개(5,160B)를 읽은 두 회차다. 매회 두 쌍을 예열한 뒤 16쌍에서 방법의 순서를 바꿨다. Python 시작부터 파일 읽기·오류 응답 해석·독립 대조·로그 기록과 flush까지 쟀다. 설치 시간은 제외했다.

| 회차 | 파일마다 실행, 중앙값 / 최댓값(ms) | 한 번에 실행, 중앙값 / 최댓값(ms) |
| --- | --- | --- |
| 1 | 1,024.604 / 1,114.541 | 83.958 / 92.321 |
| 2 | 1,014.413 / 1,092.380 | 84.169 / 101.663 |

개별 오류 객체 12개를 순서가 있는 쌍의 목록으로 바꾸면서 표준 출력은 524→369B로 줄었다. 두 방법 모두 오프라인 읽기다. 이 수치로 전략 처리량이나 네트워크 지연을 추정할 수 없다.

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 다음을 실행한다.

```sh
interop=4a0d3be1304bccccba8e97191e15c053893d0c26
ledger=9a3690b1c90c68bf02a0004545bdc21e0e62c587
probe=50450937d17b1d50bc28e02978a41afc4958bcbc
git show "${interop}:scripts/installed_portable.py"
git show "${ledger}:scripts/portable_authoring_checks.py"
git worktree add --detach ../qmtl-portable "$probe"
cd ../qmtl-portable
uv run --locked python -m scripts.portable_probe
bash scripts/check_install.sh
```
