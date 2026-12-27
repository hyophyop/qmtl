# 단절과 늦은 접수 뒤 주문 대사

[M14](../roadmap.md#m14)는 [기록용 발행 경계](../architecture/execution.md)를 검증한다. **같은 위치를 다시 보내 유효기간을 늘릴 수 없다. 체결을 확인한 주문은 늦은 접수로 다시 대기하지 않는다.** 거래소·호스트 실측과 주문 전송은 포함하지 않는다.

## 같은 입력을 세 경로로 재생하기

[독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/dispatch_ordering.json)은 한도 6, 매수 예약 5에서 시작한다. [산술 검산](https://github.com/hyophyop/qmtl/blob/next/tests/test_dispatch_ordering_contract.py)은 커널과 저널을 호출하지 않는다. [경계 시험](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_dispatch_ordering.py)은 커널 전체 재생, 저널 건별 확정, 이미 도착한 입력의 허용 묶음과 재시작을 비교한다. 매 단계 응답·귀속·예약·발행 바이트를 대조하고 앞서 확정한 키는 다시 제시한다. 중복 명령의 새 발행은 0건이다.

수정 전에는 호가 사례 18개 중 12개와 통지 사례 7개 전부에서 차이가 있었다. 아래 시각은 합성 입력의 μs다. 수정 뒤 25개가 모두 일치했다.

| 입력 | 최초 차이와 이후 영향 | 수정 뒤 |
| --- | --- | --- |
| 1번의 원래 만료 10, 11에 같은 위치를 만료 20으로 재동기화 | 만료 변경을 저장하고 12에 발행 | `quote_conflict` 후 `gap`, 발행 0바이트, 예약 5 유지 |
| 2번까지 진행한 뒤 1번으로 재동기화 | 과거로 이동해 1번 근거로 발행 | `stale_quote`, 2번 유지. 공백 중 더 높은 순번을 봤다면 그 위치도 보존 |
| 5에 F 1랏, 8에 보통 접수, 9부터 F 중복·변경과 G 2랏 | 9부터 `not_active`, G 미반영, 사용 1 | 중복·충돌을 분리, F·G 한 번씩 적용, 사용 3·예약 2·가용 1 |
| 5에 보통 접수, 24와 25에 정정 | 24에 발행하고 25에 이미 소비한 정정으로 거부 | 24에 `not_active`, 25에 한 번 발행, 대기 중 2랏 체결 후 정정 거절 시 예약 3 유지 |

- 원천 세션을 명시적으로 교체하면 퇴역 세션이 현 위치를 되돌릴 수 없다. 다른 시장과 별도 허가의 위험 감축은 계속 검사한다. 공백·충돌을 중복으로 해소하지 않는다.
- 주문·재고 중 한쪽만 적용한 두 경우 모두 대사가 끝나야 판단을 재개한다. 취소 대기 중 체결, 늦은 접수와 접수 조건 충돌, 전량 체결과 확정 거절, 취소 권한 철회를 따로 검산했다.
- 현재 위치를 별도로 저장한 뒤 단순화 전후에 변경 9가지의 연속 세 사건과 명령의 원천 위치 5가지를 조합했다. 3,645개 이력에서 모든 프레임이 일치했다. 이 비교는 구현 간 회귀 검사다.

## 복구 직후 같은 이력을 다시 읽는 비용

[반복 대사](https://github.com/hyophyop/qmtl/blob/next/scripts/dispatch_view.py)는 재시작해 전체 8행을 검증한 뒤 4회 조회를 32쌍 비교한다. 순서를 번갈아 실행했다. 매번 같은 SQLite 스냅샷을 읽고 전체 결과의 일치를 검산한다. 행·끝 위치·설정과 커널 생존을 확인한다. 추가 확정 후 첫 조회에서는 전체를 재생한다. 재생이 완료된 동일 이력에서만 불변 기록으로 호출자별 새 결과를 만든다. 행 변조·다른 작성자의 추가·반환값 변경·커널 종료를 시험했다.

| 경로 | 한 번 p50 / p95 (ms) | 네 번 p50 / p95 (ms) | 커널 요청 / 응답 바이트 합계 |
| --- | ---: | ---: | ---: |
| 매번 전체 재생 | 1.200 / 3.905 | 6.064 / 11.478 | 134,784 / 246,016 |
| 검증한 동일 이력 | 0.078 / 0.382 | 0.368 / 1.269 | 0 / 0 |

macOS 26.5.2 arm64, Python 3.11.18, GHC 9.14.1, 로컬 프로세스와 WAL, 다른 검사 동시 실행 중 한 표본이다. 조회 시계에는 저장 행 읽기·검사·역직렬화·커널 왕복과 바이트 계측을 포함한다. 네 번의 합계에는 결과 비교와 계측 기록도 포함한다. 기동, 최초 복구와 최종 보고서 출력은 제외한다. 0은 프로세스 간 추가 전송량이다. 저장장치 읽기와 메모리 비용은 남는다. 주문 기한이나 실전 지연을 판정하지 않는다.

## 재현

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 실행한다. 시각 표본은 실행마다 달라진다.

```sh
cabal build all
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python:$PWD"
uv run --locked python -m pytest -q tests/test_dispatch_ordering_contract.py tests/runtime/test_dispatch*.py tests/runtime/test_ready_dispatch.py
uv run --locked python -m scripts.dispatch_view
```
