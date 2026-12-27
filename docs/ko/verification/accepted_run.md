# 접수증이 지정한 실행을 조회하고 재개하기

[접수증 규칙](../contracts/strategy_authoring.md) · [독립 복구 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/accepted_run.json) · [M30 #2211](https://github.com/hyophyop/qmtl/issues/2211)

## 같은 요청 ID에 실행이 둘인 경우

같은 프로젝트와 사용자를 유지한 채 `q7` 접수 전 상태를 복사했다. 기존 서비스가 `day1@7`에 대한 모사 요청을 접수한 뒤, 같은 주소에서 접수 전 사본으로 다시 시작해 같은 계획과 요청 ID를 접수했다. 두 접수의 실행 ID가 달랐다.

기존 설치판에서는 예전 핸들의 상태 확인과 재개가 모두 `invalid_response`를 반환했다. 상태 확인은 새 실행을 진행시키지 않았다. **재개는 응답을 거부하기 전에 새 실행을 `accepted`에서 `reconciled`로 진행시켰다.** 이 예제는 모의 명령이 0건이라 명령 수로만 보면 차이를 놓친다.

## 네 클라이언트로 확인한 전이

별도 폴더에 휠과 크레이트를 설치하고 Python·Rust 동기·비동기 클라이언트의 핸들을 유지했다. 표의 읽기는 `status`, `result`, `trace`, `wait` 네 가지다. 재개는 별도 호출이다.

| 조건 | 읽기 | 재개 응답 | 서비스에 남은 단계 |
| --- | --- | --- | --- |
| 접수 후 서비스 재시작 | 접수 | 대사 완료 | 원래 실행 대사 완료 |
| 접수 전으로 복구 | `not_found` | `not_found` | 실행 없음 |
| 같은 요청 ID·계획의 새 접수 | `not_found` | `not_found` | 새 실행 접수 |
| 새 접수 후 읽기 철회 | `read_revoked` | `read_revoked` | 새 실행 접수 |
| 원래 실행 재개 후 응답 끝 유실 | 접수 | `outcome_unknown`과 원래 요청 ID | 원래 실행 대사 완료 |

복구한 프로젝트의 접수 원장에는 새 실행 하나만 남았고 작업·기록 행·명령은 모두 0건이었다. 다른 철회 요청과 처리 중인 모사 작업도 없었다. 읽기를 다시 허용하고 새 핸들로 재개하자 대사가 끝났다. 응답을 끊은 네 경우 모두 재개는 한 번씩만 도착했다. 다른 기기에서 요청 ID로 처음 조회할 때 적용할 규칙은 [미확정 요청 복구](request_recovery.md)를 따른다.

## 같은 접수증을 반복 확인하는 비용

[원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m30-accepted-run)의 `final`은 macOS arm64, Python 3.11.18, 로컬의 두 설치판과 동일한 커널을 썼다. 6행과 96행에서 세 경로의 순열 6개를 순환해 12묶음을 예열하고 1,020묶음을 확인했다. 2회차에는 순열을 거꾸로 돌렸다. 요청 생성부터 접수증·결과 대조, 실행 ID 검사와 임시 파일에 로그를 쓰고 `flush`하는 시간까지 잰다. HTTP 전송량은 계측용 별도 요청에서 헤더와 본문을 양방향으로 합산했고 TCP와 TLS 비용은 제외했다.

- **요청 ID**는 기존의 조회 방법이다. 응답 뒤에 기존 접수증과 대조한다.
- **실행 ID와 범위**는 실행 ID로 요청하되 첫 조회용 참조 범위도 반환하는 이전 서버를 쓴다.
- **실행 ID**는 새 서버에서 실행 ID로 조회한다. SDK는 최초에 검사한 접수증과 응답이 일치할 때만 검증한 그래프를 재사용한다.

모두 HTTP 요청 1건이다. 6행은 순서대로 7,004 / 7,027 / 6,942B, 96행은 68,388 / 68,407 / 68,322B다. 실행 ID가 요청 ID보다 길지만 중복 범위 85B를 덜어 총 62B와 66B를 줄였다.

| 회차 | 행 | 요청 ID | 실행 ID와 범위 | 실행 ID | SDK 재검산 | SDK 재사용 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 6 | 5.670 / 37.337 | 5.657 / 36.277 | 5.669 / 35.035 | 49.041 / 263.625 | 36.125 / 185.334 |
| 1 | 96 | 13.965 / 46.496 | 13.805 / 48.296 | 14.027 / 44.892 | 75.917 / 401.542 | 59.958 / 344.583 |
| 2 | 6 | 4.500 / 15.510 | 4.469 / 17.222 | 4.621 / 15.283 | 48.084 / 150.000 | 35.375 / 93.959 |
| 2 | 96 | 12.276 / 34.351 | 12.196 / 33.581 | 12.506 / 32.254 | 77.375 / 450.750 | 60.791 / 308.042 |

각 칸은 p50 / p99다. 앞 세 열은 전체 요청(ms)이고 끝 두 열은 이미 해석한 동일 응답에 대해 SDK 검증과 로그만 비교한 값(µs)이다. 재검산은 이전 접수증을 다시 읽고 계획의 그래프를 재계산한다. 재사용은 정규 바이트가 같을 때만 그 계산을 생략한다. Python의 일반 비교로 같은 `1`과 `true`를 구별한다.

두 번의 최종 비교에서 SDK 검증과 전체 요청 p99는 요청 ID 방식보다 줄었다. 전체 p50은 네 경우 중 세 번 늘었다. 1분 부하 평균은 측정 종료 시 23.6~30.8이었다. 이전 시도도 보관했다. `pilot`은 그래프 재사용 전, `reused`와 `build`는 재사용 도입과 두 설치판 재구성 후로 각각 510묶음이다. `validators`는 SDK 비용을 분리한 1,020묶음이다. 첫 시도 6행 전체 p99는 13.588→17.096ms로 늘었다. 부하와 순서에 따라 악화도 있어 일관된 속도 향상이나 실제 거래소 지연을 뜻하지 않는다. 실제 주문과 외부 실측은 생략했다.

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 아래를 실행한다. 최초 변경 전 부모와 검증 도구가 포함된 판본을 대조한다.

```sh
accepted=8a2d4c75bc674d7e91556c9756afd9ca193dfa8b
probe=86c271e1732997d46d46765fdfbe553ebdbf84e2
validated=37e04608dd76d08f465ad68caf8320c9d76e7914
checks=1a705fc84093ae40760d810bb8d7e837fc87fbec
git show "${probe}:scripts/request_recovery_probe.py"
git show "${validated}:python/qmtl/world.py"
git worktree add --detach ../qmtl-accepted "$checks"
cd ../qmtl-accepted
bash scripts/compare_request_recovery.sh "$accepted^" "$checks" --handles --groups 1020
bash scripts/compare_request_recovery.sh "$accepted^" "$checks" --handles --groups 1020 --reverse
bash scripts/check_install.sh
```
