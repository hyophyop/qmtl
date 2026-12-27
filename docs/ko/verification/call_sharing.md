# 한 사건 안에서 같은 등록 계산 공유

[Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/operations.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/operations.rs)의 `repeated`는 호가 차이에 1틱을 더해 절반을 내림한다. 전용 상태와 주문 판단이 각각 이 결과를 읽는다. 두 사용처의 [호출을 합치려면](../architecture/sdk.md) Python에서 `repeated().share_calls()`, Rust에서 `repeated()?.share_calls()?`를 쓴다. `separate_calls`로 원래 선언을 복원한다.

## 호출과 명령의 첫 차이

[독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/call_sharing.json)의 중복 41번은 건너뛴다. 등록 계산은 첫 41번부터 두 번에서 한 번으로 줄었다. 같은 입력 6을 다시 받는 42번은 새 사건이므로 새 키를 쓴다. 식의 구조나 연산 판본만 바꿔도 두 호출을 유지한다. 두 겹으로 중첩한 식은 41번에서 인자 6과 3을 차례로 요구한다. 미선택 가지와 결측 창에 의존한 바깥 연산은 호출하지 않는다.

| 행 | 호가 | 인자 → 결과 | 직전 → 확정 판본 | 의도 | 모의 명령 |
| --- | --- | --- | --- | --- | --- |
| 1 | 41 | 6 → 3 | 0 → 1 | 비움 | 없음 |
| 2 | 41 | — | 1 → 1 | 중복 | 없음 |
| 3 | 42 | 6 → 3 | 1 → 2 | 매수 | O8 신규 요청 |
| 4 | 43 | 5 → 2 | 2 → 3 | 비움 | C9 취소 요청 |
| 5 | 44 | 6 → 3 | 3 → 4 | 비움 | 없음 |
| 6 | 45 | 6 → 3 | 4 → 5 | 매수 | 취소 확인 대기 |

[설치판 검증](https://github.com/hyophyop/qmtl/blob/next/scripts/sharing_checks.py)은 작성·편집 언어를 바꿔 원래 10건과 공유 후 5건을 확인한다. 첫 응답 전과 확정 직후의 중단을 양방향에서 복구했다. 네 번 모두 호출 5건, 모의 명령 2건이며 재개를 반복해도 접수증이 같았다. 두 설치판은 잘못된 정책 14건을 거부하고 파일을 보존했다. [응답 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_call_sharing.py)은 다른 실행의 응답과 1ms 늦은 응답을 제외하고 원래 기한에 받은 첫 일치 결과만 확정한다.

## 로컬 비용

[비교 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m22-sharing)의 A는 `d5d63f89394b5d19107bc47f7b5ed6a035bfa380`, B는 `1d0a3396502185dbf5be394048894407043140ef`다. 각 1은 기존 선언을 이전 구현과 비교했다. A1에서는 커널만 교체했을 때 p99가 증가했다. 저장된 응답을 검사할 때 전체 요청을 다시 조립하던 비용을 확인했다. B1에서는 이전 커널과 소유자 양쪽을 교체했다. 복구 시 이전 상태에서 다시 계산한 키로 연산·인자·결과·수신 시각을 대조한다. 모든 응답과 저장한 행·명령은 그대로였다. 각 2는 그 구현에서 호출 공유를 끄고 켠 비교다. 모든 판단과 상태·명령은 유지됐다.

| 96 × 256 | p50 / p95 / p99 (ms) | MAX (ms) | Σ (ms) |
| --- | --- | --- | --- |
| A1 | 36.788 / 39.787 / 41.095 → 36.850 / 39.746 / 43.077 | 44.195 → 45.194 | 9,493 → 9,516 |
| A2 | 36.951 / 39.842 / 42.451 → 25.388 / 27.484 / 28.570 | 43.328 → 29.666 | 9,534 → 6,533 |
| B1 | 38.427 / 41.837 / 43.128 → 32.302 / 35.682 / 37.477 | 44.392 → 38.717 | 9,929 → 8,354 |
| B2 | 32.791 / 36.502 / 40.944 → 23.298 / 26.961 / 28.371 | 54.377 → 35.778 | 8,492 → 6,081 |

공유 선택으로 96개 호가당 호출은 192→96건, 커널 요청은 14,351→14,407B, 응답은 60,431→53,191B, 실행 결과는 77,526→61,888B였다. 저장한 행 본문은 74,814→59,176B다. 권한 조회·확정 98회와 SQLite 변경 389건은 같았다. 커널 전송량과 결과·저장 크기는 관측 경계가 달라 합산하지 않는다.

## 재현

macOS 26.5.2 arm64와 Python 3.11.18에서 각 구현을 빌드한다. `OLD_KERNEL`과 `OLD_RUNTIME`은 직전 단계의 실행 파일과 신뢰하는 `python/qmtl_runtime` 경로다. A1에서는 `--before`를 생략한다. 각 방식의 기준값과 세 번의 준비를 마친 뒤 256쌍을 번갈아 실행한다.

```sh
export PYTHONPATH=python
kernel="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.operation_probe "$kernel" --pairs 256 --events 96 \
    --previous-kernel "$OLD_KERNEL" --before "$OLD_RUNTIME"
uv run --locked python -m scripts.operation_probe "$kernel" --pairs 256 --events 96 --sharing
```

구간은 요청 준비 후부터 커널 파이프, 메모리 원장·권한 확인, 확정·재검사, 결과 대조와 임시 로그 비우기까지다. 가상 시계는 응답 지연 0ms다. 실제 디스크 영속화, HTTP, 네트워크·거래소 지연과 실전 주문은 시험하지 않았다. 이 수치로 5ms 기한 충족을 판정할 수 없다.
