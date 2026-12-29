# 실행 대기의 기한과 조회 범위

[실행 핸들의 대기](../contracts/strategy_authoring.md)에서 20ms 동안 기다리던 호출이 0ms와 20ms에 두 번 읽고 두 번째 응답을 성공으로 반환하는 경우를 재현했다. 수정 뒤에는 20ms에 두 번째 조회가 없었다. [독립 시계 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/wait_deadline.json)에서 검증을 마친 시각이 19ms이면 반환했고 20ms 이상이면 원래 요청과 실행을 가리키는 시간 초과였다.

## 느린 응답과 다른 실행

설치한 Python과 Rust의 동기·비동기 경로에 같은 두 접수증을 주었다. 로컬 HTTP 시험 서버에서 A의 완료를 먼저 보인 뒤 접수 상태를 돌려줬다. 매번 새로 확인해 0초 대기에서는 시간 초과, 접수 단계 지정에서는 접수, 이후 읽기 권한 철회에서는 `read_revoked`를 확인했다.

다음 A의 응답은 B 조회가 들어올 때까지 보류했다. 750ms 대기 후 Python 동기·비동기 751.914·750.646ms, Rust 동기·비동기 751.094·752.412ms에 호출이 끝났다. 네 경로 모두 B를 읽고 원래 A를 다시 확인했다. 두 비동기 경로에서는 별도로 A 대기를 취소하고 같은 절차를 반복했다. 제출·재개·주문·참조 쓰기는 없었다.

- 경로마다 상태 확인 한 번 외에 동기는 조회 8건, 비동기는 11건이었다. 상태 확인을 포함한 요청과 바로 반환한 응답의 본문은 각각 463·30,510B와 631·43,568B였다. 지연시킨 본문은 6,529B와 13,058B였다. 이는 준비한 크기이고 연결 종료 뒤 배달된 양은 모른다.
- Python은 세션 단위로 대기용 작업 스레드를 재사용한다. 만료된 대기열의 작업은 조회하지 않는다. 이미 시작한 전송은 끝날 때까지 작업자를 점유할 수 있다. Rust는 비동기 조회 전체에 같은 기한을 적용한다. 두 구현 모두 검증을 끝낸 뒤 시각을 다시 대조한다. 일반 연구 세션의 대기와 실거래 기한은 이 시험 범위 밖이다.

## 같은 실행을 한 번 읽는 비용

Darwin 25.5.0 arm64, Python 3.11.18에서 설치한 로컬 기록 서버 하나와 완료된 실행을 사용했다. 각 크기에서 세 경로의 여섯 순서를 순환했다. 12회 예열 뒤 경로별 384회, 다음 회차는 순서를 뒤집었다. 한 번의 조회부터 응답 검증, 실행 ID 확인, 로그 쓰기와 flush까지의 p50 / p95 / p99를 ms로 표시한다.

| 회차 | 행 | 직접 조회 | 매번 작업자 생성 | 세션에서 재사용 |
| --- | --- | --- | --- | --- |
| 1 | 6 | 7.923 / 22.104 / 45.160 | 8.292 / 27.222 / 77.106 | 8.008 / 25.150 / 62.482 |
| 1 | 96 | 16.722 / 47.354 / 75.621 | 17.145 / 54.030 / 79.064 | 16.609 / 43.445 / 61.931 |
| 2 | 6 | 7.924 / 18.941 / 51.545 | 8.332 / 25.260 / 48.880 | 8.342 / 22.438 / 67.747 |
| 2 | 96 | 17.052 / 51.644 / 121.728 | 17.529 / 46.980 / 94.861 | 17.670 / 39.613 / 59.482 |

세 경로가 모두 조회 한 번에 요청 본문 56B, 헤더를 포함한 HTTP 합계 6,942B 또는 68,322B를 썼다. 별도로 예열 후 연속 12회 조회에서 새로 시작한 스레드는 매번 생성하면 12개, 재사용하면 0개였다. 96행 p99는 두 번 모두 줄었다. 6행 p99는 두 번째에 늘었고 두 번째 p50은 두 크기 모두 소폭 늘었다. 부하가 큰 공유 환경에서 모든 대기가 빨라졌다고 판단할 수 없다.

[비교 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m34-wait-deadline)의 `session`은 위 표, `installed`는 응답 보류 시험이다. `sample`은 매번 작업자를 만든 뒤 세션 재사용으로 바꾼 초기 192회 비교로 직접 조회와 0초 확인을 포함한다. `exploration`은 요약을 다시 읽던 재사용 판본을 비교한 세 회차다. 이때 96행 p99가 세 번 모두 늘었다. 최종 판본은 대기 판단에 이미 검증한 진행 정보를 쓴다.

## 재현

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 실행한다. 표는 M33 설치 서버를 고정했고 아래는 같은 서버·코어 소스를 다시 설치한다. 절대 시간은 실행 환경에 따라 달라진다.

```sh
first=10923e64d9e0eb33ac8c284978f1c214dd4f19c8
drivers=93d3ca695038ed43bd2ade697262e65db3e13509
session=751cbb564ba58e72967895a64d0a9d0a1d6148dc
paired=08f8b4e297661051d2ca7a5cfd59e80234ac7580
git show "${first}:python/qmtl/waiting.py"
git diff "$drivers" "$session" -- python/qmtl
tmp=$(mktemp -d)
git worktree add --detach "$tmp/checked" "$paired"
git archive "$drivers" python/qmtl | tar -x -C "$tmp"
cd "$tmp/checked"
bash scripts/check_install.sh
uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
uv venv --python 3.11 "$tmp/runtime"
uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
export PYTHONPATH="$PWD/python"
for order in '' '--reverse'
do
  uv run --locked python -m scripts.wait_deadline_probe --tools "$tmp/runtime/bin" \
      --before "$tmp/python/qmtl" --groups 384 $order
done
```
