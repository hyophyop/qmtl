# 누락 사유를 받는 선택형 입력

[두 언어의 선언](../contracts/strategy_authoring.md)을 같은 [11행](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/optional_input.json)에 적용했다. `watch`가 선택형으로 받은 것은 매수 조건이다. 두 경우 모두 가격이 없으면 호출하지 않는다.

| 사건 | 기존 `confirm_bid` | `confirm_observed` |
| --- | --- | --- |
| 1·2행, 41·42번 호가 | 두 번 연속 참, 2행 O8 | 동일 |
| 3행, 43번 호가 | 미준비, 상태 2판 유지 | `["missing","closed.minute",60000]`, 상태 3판 거짓, 빈 집합, O8에 C9 |
| 5행, 44번 호가 | 미준비, 상태 2판 유지 | 같은 시각의 봉 누락, 상태 4판 거짓, 추가 취소 없음 |
| 7행, 45번 호가 | 거짓, 상태 3판, O8에 C9 | `["ready",false]`, 상태 5판 거짓 |
| 8행 중복, 9행 정정 | 호출 없음 | 호출 없음 |
| 10·11행, 46·47번 호가 | 두 번 연속 참, 마지막 상태 5판 | 두 번 연속 참, 마지막 상태 7판 |

[두 실행을 비교](trace_comparison.md)하면 판단·상태·명령의 첫 차이는 모두 3행이다. 당시 허용 나이를 1ms 넘었다. O8은 X의 4틱 매수 1랏 요청이고 C9는 취소 요청이다. 취소 확인과 체결은 없었다. 과거 봉 한 개와 전체가 각각 없는 별도 기록의 첫 누락 위치는 −60,000ms와 60,000ms였다. 필수 가격 누락·계산 실패와 두 시장의 정렬 규칙은 선택형 처리의 범위 밖이다.

## 설치판 검산

[Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/optional_input.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/optional_input.rs)가 `lab.watch` 1판을 각각 등록했다. [설치 검사](https://github.com/hyophyop/qmtl/blob/next/scripts/optional_input_checks.py)는 상대 언어에서 같은 빌드와 요구 위치를 읽고 요청 충돌을 거절한다. 과거 봉이 없는 기록에서 첫 호출 대기와 첫 응답 적용 직후에 서비스를 중단했다. 양방향 네 번 모두 시작할 때 0·1행이었고 재개 후에는 호출 7건, 발행 명령 0건이었다. 중단 없는 모사에 대응하는 평가와 행·명령이 일치했다.

기본 연산과 선택형 기능이 모두 없는 경우 등록 2건, 선택형 기능만 없는 경우 등록 2건과 동기·비동기 제출 4건을 거절했다. 연결 확인 외에 요청과 참조를 남기지 않았다. [추가 회귀](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_optional_input.py)는 기능 7개의 지원 조합 128가지, 잘못된 인자 12개, 결과는 같고 사유·위치가 다른 응답과 지역 이름 가리기를 검사한다.

## 호출과 전송 비용

[비교 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m27-optional-input)의 A는 최초 구현, B는 검산한 응답을 바이트로 고정한 판본, C는 이미 적용한 결과를 대조할 때 발송용 요청 직렬화까지 생략한 판본이다. 동일 처리기의 세 판본에서 모든 결과·프레임·명령·바이트 수가 같았다. 처리기가 다르면 비용과 판단이 모두 달라진다.

| 11행당 | 호출 | 커널 송신 / 수신 B | 결과 B | 저장한 행 B | 월드 호출 | SQLite 변경 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `confirm_bid` | 5 | 2,200 / 7,343 | 8,693 | 6,765 | 13 | 43 |
| `confirm_observed` | 7 | 2,196 / 7,605 | 9,137 | 7,211 | 13 | 45 |

[로컬 비교](https://github.com/hyophyop/qmtl/blob/next/scripts/operation_probe.py)는 같은 커널에 기록 소유자를 번갈아 붙였다. macOS arm64, Python 3.11.18에서 경로별 3회 준비 뒤 메모리 SQLite의 생성·실행·복구 검사와 판단 대조, 계측·로그 쓰기와 버퍼 비우기까지 포함했다. a·c·e는 앞 판본부터, b·d·f는 뒤 판본부터 시작했다. 각 쌍마다 순서를 바꿨다. 수치는 p50 / p95 / p99 / 최대이고 합계까지 단위는 ms다.

| 자료 | 쌍 | 변경 | 입력 | 변경 전 | 변경 후 | 합계 |
| --- | ---: | --- | --- | --- | --- | ---: |
| a | 512 | A→B | `confirm_bid` | 2.520 / 2.994 / 3.258 / 4.825 | 2.486 / 2.965 / 3.147 / 3.353 | 1329.2→1311.9 |
| a | 512 | A→B | `confirm_observed` | 2.902 / 3.268 / 3.546 / 4.725 | 2.876 / 3.245 / 3.457 / 3.872 | 1517.3→1501.0 |
| b | 512 | A→B | `confirm_bid` | 2.962 / 5.517 / 6.700 / 8.124 | 2.937 / 5.477 / 6.220 / 7.368 | 1857.9→1854.6 |
| b | 512 | A→B | `confirm_observed` | 3.213 / 5.066 / 5.562 / 7.085 | 3.174 / 5.146 / 6.722 / 7.532 | 1736.2→1731.5 |
| c | 768 | B→C | `confirm_bid` | 2.840 / 3.202 / 3.399 / 4.174 | 2.794 / 3.134 / 3.395 / 4.112 | 2187.7→2147.0 |
| c | 768 | B→C | `confirm_observed` | 3.100 / 3.494 / 3.623 / 4.587 | 3.045 / 3.425 / 3.635 / 5.676 | 2398.4→2361.2 |
| d | 768 | B→C | `confirm_bid` | 2.795 / 3.131 / 3.337 / 6.738 | 2.753 / 3.097 / 3.746 / 6.229 | 2152.6→2131.9 |
| d | 768 | B→C | `confirm_observed` | 3.150 / 3.545 / 3.691 / 3.891 | 3.067 / 3.491 / 3.664 / 6.519 | 2420.8→2375.5 |
| e | 1536 | A→C | `confirm_bid` | 2.910 / 5.737 / 10.915 / 14.101 | 2.822 / 5.627 / 9.277 / 14.989 | 5357.2→5193.0 |
| e | 1536 | A→C | `confirm_observed` | 3.314 / 3.838 / 4.617 / 33.130 | 3.218 / 3.679 / 4.228 / 16.292 | 5208.2→4989.6 |
| f | 1536 | A→C | `confirm_bid` | 2.895 / 3.255 / 3.528 / 6.413 | 2.814 / 3.175 / 3.490 / 7.686 | 4465.8→4346.1 |
| f | 1536 | A→C | `confirm_observed` | 3.232 / 3.674 / 4.375 / 8.964 | 3.131 / 3.564 / 4.054 / 7.338 | 5013.0→4852.8 |

최종 두 회차에서 p99와 합계가 감소했다. 필수 입력의 최대는 두 번 모두 늘었다. 중간 b의 선택형 p99와 d의 필수 입력 p99도 악화됐다. 다른 회차의 로컬 CI가 일부 겹쳤다. 권한 서비스는 메모리 대역을 썼고 HTTP·영속 디스크·거래소 실측과 실제 주문은 제외했다. 이 시간으로 전략 기한 충족을 판정할 수 없다.

## 재현

[서비스 개발 환경](services.md)에서 같은 커널로 비교한다. 전체 설치 검사는 `bash scripts/run_ci_local.sh`에 포함된다.

```sh
root=$(mktemp -d)
git worktree add --detach "$root/a" 4272927eb96f3b74ad268f20fbcf55afe361568f
git worktree add --detach "$root/b" e9f112850b745ad5d0ac5e44c50c9a718802b9ab
git worktree add --detach "$root/c" 213e761bc0e335386c40d99c72036ecc837a50c1
cd "$root/c"
cabal build exe:qmtl-kernel
kernel=$(cabal list-bin exe:qmtl-kernel)
for trial in a-b-512 b-c-768 a-c-1536
do
  before=${trial%%-*}
  after=${trial#*-}
  for order in '' --reverse
  do
    for mode in required observed
    do
      (cd "$root/${after%-*}" &&
        PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/python:$PWD" \
        uv run --locked python -m scripts.operation_probe "$kernel" \
          --eligibility "$mode" --before "$root/$before/python/qmtl_runtime" \
          --pairs "${trial##*-}" $order)
    done
  done
done
```
