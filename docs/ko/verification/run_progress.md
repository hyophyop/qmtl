# 실행 단계와 완료 상태의 일관성

[실행 단계 계약](../contracts/strategy_authoring.md)을 [독립 응답](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_progress.json)과 대조했다. 접수된 실행에서 `state=accepted`, `stage=reconciled`, `complete=false`를 진행 정보와 요약에 똑같이 넣었다. 두 SDK의 이전 판은 대사 도달을 기다리는 호출을 성공으로 돌려줬다. 이 응답을 처음 열 때와 기다릴 때 모두 `invalid_response`로 거절하도록 했다.

## 설치판에서의 판정

- [원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m35-run-progress)의 `installed`는 설치한 Python과 Rust의 동기·비동기 네 경로다. 로컬 월드에서 평가·모사·철회·심사 접수증을 각각 얻었다. 별도 HTTP 시험 서버는 접수증과 읽기 권한을 고정한 채 진행 정보와 요약을 바꿨다.
- 각 경로는 정상 22건에서 원래 실행, 상태, 단계, 완료 여부를 확인하고 단계 모순 29건과 기록 주체·목록·개수 오류 15건을 거절했다. 대사 후 기록이 남아 있는 심사, 기록을 마친 뒤의 권한 변경, 중단 전 명령과 철회 실행 자체의 명령을 구별했다.
- 실행마다 모순된 응답으로 다시 열기와 대사 대기를 한 번씩 더 시도해 8건을 거절했다. 정상 열기 4건과 마지막 재조회 4건을 더하면 경로마다 조회 82건이다. 상태 확인 한 번을 포함한 요청·응답 본문은 4,607B와 217,192B였다. 시험 서버가 받은 변경 요청과 새 참조 파일은 없었다. 실계좌 주문과 외부 실측은 생략했다.

## 같은 실행을 다시 읽는 비용

macOS arm64, Python 3.11.18에서 로컬 월드 한 곳에 연결했다. `q7`과 `window`는 6행과 96행, `review`는 후보 심사 6행이다. 요청과 응답의 HTTP 합계는 양쪽 모두 한 번 연결해 각각 6,942B, 68,322B, 11,829B였다. 접수증과 요약이 같은지 먼저 대조했다. 호출부터 실행 ID 확인, 로그 기록과 flush까지 벽시계로 쟀다. 두 회차에서 시작 순서를 바꿨고 한 회차에서도 쌍마다 순서를 뒤집었다. 각 구간은 12쌍 예열 후 측정했다. 측정 전 1분 부하 평균은 55.6~68.0이었다.

`checks`는 단계 대조만 추가한 두 회차와 개수까지 확인한 세 번째 회차다. 세 번째 회차에서 검증 중앙값이 0.375~0.584µs 늘었다. 접수증 인코더 설정을 재사용하고 중첩 필드를 비교할 때마다 만들던 생성기를 없앴다. `paired`는 이전 판과 이 최종 판을 짝지었다.

디코딩한 동일 응답으로 검증·핸들 생성을 4,096쌍씩 반복했다. 합계는 ms, 나머지 시간은 µs다.

| 회차 | 입력 | p50 | p95 | p99 | 최대 | 합계 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | q7 | 40.583→38.583 | 219.750→231.542 | 4217.917→4124.208 | 124897.709→98873.792 | 950.904→836.004 |
| 1 | window | 64.875→62.958 | 222.875→223.666 | 805.792→729.458 | 125841.417→120257.667 | 1212.764→1241.862 |
| 1 | review | 44.875→43.333 | 131.333→129.625 | 275.375→271.875 | 160219.834→97525.000 | 943.658→583.056 |
| 2 | q7 | 37.791→35.875 | 58.375→56.042 | 454.834→268.666 | 67814.750→89202.125 | 614.631→636.680 |
| 2 | window | 64.667→62.584 | 128.083→129.750 | 453.250→382.917 | 136826.208→108540.750 | 1007.441→958.256 |
| 2 | review | 43.875→42.166 | 80.667→76.583 | 214.667→202.584 | 122937.208→98344.833 | 837.956→620.552 |

서버 조회를 포함한 384쌍의 시간은 모두 ms다.

| 회차 | 입력 | p50 | p95 | p99 | 최대 | 합계 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | q7 | 4.488→4.518 | 35.248→12.848 | 75.770→58.761 | 158.998→75.145 | 3119.100→2512.424 |
| 1 | window | 13.223→12.632 | 60.700→66.988 | 94.477→137.965 | 179.890→285.409 | 7793.765→8532.052 |
| 1 | review | 5.349→5.217 | 12.148→15.768 | 39.430→75.809 | 60.333→132.261 | 2643.259→2938.666 |
| 2 | q7 | 4.269→3.974 | 26.451→13.732 | 67.652→62.186 | 286.885→92.265 | 3423.849→2461.327 |
| 2 | window | 11.204→10.921 | 50.760→58.600 | 93.731→94.032 | 111.489→129.358 | 6427.330→6898.245 |
| 2 | review | 4.768→4.890 | 13.905→15.071 | 60.691→66.225 | 79.065→100.221 | 2672.608→2777.880 |

검증 p50·p99는 모든 조합에서 줄었다. 왕복 p99는 두 회차 모두 `q7`에서 줄고 `window`와 `review`에서 늘었다. 검증 비용만으로 서버 왕복의 변화를 설명할 수 없다. Rust 시간과 외부 서비스 지연은 비교하지 않았다.

## 재승인 직전의 원장과 새 기록 권한

[두 시장 심사](market_review.md) 회귀 시험에서 처음에는 재시작 뒤 재승인을 받은 실행을 Rust가 `invalid_response`로 거절했다. 첫 대사 후 원장에는 2행의 `O8` 한 건과 예약 1로트가 남았다. 재승인으로 현재 단계가 다시 `committed`가 되어도 이 기록을 잃어서는 안 된다. [Python](https://github.com/hyophyop/qmtl/blob/next/python/qmtl/rechecked_commands.py)과 [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/src/session/run_progress/rechecked.rs)에서 과거 대사와 새 지시를 구분한 뒤 DAG와 월드 중 한 곳씩 다시 시작했다. 두 번 모두 10개 입력에 원래 기록 명령 3건, 모의 체결 1건으로 마쳤다. 새 지시를 대사하기 전에는 새 기록을 허용하지 않았다.

[재승인 입력](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/rechecked_commands.json)을 설치판 네 경로에서 각각 28회 조회했다. 앞선 기록 4건을 유지하고 모순 20건을 거절했다. 잘못된 참조 열기와 대기를 한 번씩 더 거절한 뒤 원래 실행을 다시 읽었다. 상태 확인을 포함해 경로당 본문은 요청 1,583B, 응답 370,568B였다. `rechecked.jsonl`에 이 시험과 두 시장 복구, 위 82회 시험의 재실행을 남겼다. 82회 응답의 합계는 이번에 217,190B였다. 서비스별 시간값이 들어가므로 길이는 달라질 수 있다.

같은 명령을 두 번 파싱하는 대신 행과 원장의 숫자 타입을 대조했다. `retained.jsonl`은 검증 가능한 네 입력을 매회 4,096쌍씩 두 번 비교한 결과다. 이미 읽은 입력 822~1,066B로 검사, 판정 기록과 flush를 재고 추가 HTTP는 없었다. p50은 7.750~11.959µs에서 7.042~10.083µs로 줄고 p99도 여덟 비교 모두 줄었다. 합계는 다섯 번 줄고 세 번 늘었다. 실제 서버의 권한을 결정하거나 외부 지연을 추정하는 시험은 아니다.

## 원장에 명령이 있는데 요약이 0인 경우

재승인 뒤 2행에 `O8`과 1로트가 남아 있었다. `orders`를 비우고 요약의 명령 수도 0으로 바꿨을 때 두 SDK가 원장 확인을 건너뛰었다. [명령 수가 0인 사례](https://github.com/hyophyop/qmtl/commit/18f84442)에서 Python의 기존 판은 110건 중 10건, Rust는 빈 목록 검사가 실패했다. 이제 심사 응답에 원장이 있으면 먼저 행의 명령·원장·목록을 대조한다. 시세 표시만 있는 원장은 명령이 0건인 채로 읽을 수 있다. 평가용 모사에만 있는 행을 새 기록으로 세지 않는다.

`journal-installed.jsonl`에서 코드를 다시 설치한 뒤 네 경로마다 진행 확인 85회와 재승인 확인 32회를 실행했다. 전자는 상태 확인을 포함해 요청·응답 본문이 4,775B·226,394B, 후자는 1,807B·423,587B였다. 재승인의 정상 6건과 모순 22건, 잘못된 열기와 대기 후 원래 실행의 재조회를 확인했다. 변경 요청은 없었다. 두 시장의 DAG와 월드 재시작 후에도 각각 입력 10건, 기록 명령 3건, 모의 체결 1건이 일치했다.

`journal-empty.jsonl`은 첫 수정판과 빈 목록의 별도 처리를 비교했다. `journal-fields.jsonl`은 첫 수정판과 Python이 원장 항목별로 임시 목록을 만들지 않고 필드를 대조한 최종 판의 비교다. Mac arm64, Python 3.11.18에서 1분 부하 평균은 각각 14.59와 16.60이었다. 여섯 입력(771~1,066B)에 16쌍 예열 후 각 4,096쌍씩 순서를 바꿔 두 번 쟀다. 판정 기록과 flush를 포함하고 추가 HTTP는 없었다. 최종 판에서 검증 p50은 열두 비교 모두, p99는 일곱 번, 합계는 열 번 줄었다. 빈 원장의 p50은 4.208→4.042µs와 4.292→4.125µs였다. 두 번째 회차에서 빈 원장과 시세만 있는 원장의 합계는 늘었다. Rust의 원장 검사 시간과 실계좌 효과는 이 비교에서 확인하지 않았다.

## 대사 후 기록이 실패한 경우

[기록 보류 사례](https://github.com/hyophyop/qmtl/commit/a59c5127)를 추가했다. 로컬 월드의 승인과 대사를 마친 뒤 마지막 재생의 재고만 바꾸자 서버가 `different_result`와 복구 안내를 반환했다. 첫 판의 SDK는 활성 결정과 이번 시도의 기록 허용이 다르다는 이유로 이를 거절했다. 같은 지점에서 운영자가 먼저 중단을 확정하면 서버가 `version_conflict`로 최신 결정을 가렸다. 수정 전 Python 5건과 Rust 1건이 실패했다.

이제 기록 시도가 실패하면 다시 읽은 결정에서 완료·권한 변경·중단을 우선한다. 여전히 기록할 수 있으면 이번 시도만 보류하고 복구 안내를 요약과 대조한다. 두 시험 모두 실패 지점의 기록 명령은 0건이었다. 같은 실행을 재개하자 재생 오류를 없앤 경우에는 1건, 중단한 경우에는 0건이 남았다. 한 번 더 재개해도 원장은 같았다. 관련 Python 133건과 Rust 라이브러리 36건이 통과했다.

`recording-holds.jsonl`에서 설치한 네 경로는 각각 정상 24건과 단계·권한 모순 41건, 증거 오류 19건을 판별했다. 다시 열기와 대기, 복구 대조를 합쳐 진행 조회 100건(상태 확인을 포함한 요청 5,615B, 응답 272,107B)과 재승인 조회 32건을 보냈다. 시험 서버에 변경을 요청하지 않았다.

`hold-checks.jsonl`은 첫 수정판과 권한을 한 번 읽고 기록 보류일 때만 복구 안내를 대조하는 판을 비교한다. macOS arm64와 Python 3.11.18에서 후보, 기록 허용, 두 보류, 중단의 디코딩된 입력을 썼다. 각 16쌍 예열 뒤 4,096쌍씩 두 회차에 걸쳐 순서를 바꿔 가며 검증과 결과 기록·flush 시간을 쟀다. 열 비교 중 p50은 여섯 번 줄고 두 번 같았으며 두 번 늘었다. p99와 총시간은 각각 여덟 번 줄고 두 번 늘었다. 추가 HTTP는 0B였다. 이 비교는 Python의 로컬 처리만 다룬다.

## 재현

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/AGENTS.md)을 준비한다. 처음 왕복을 잴 때는 두 클라이언트가 M33 서버를 공유했다. 각 검증 시점의 코드를 따로 준비한다.

```sh
stages=bacc7e079347d71fea9524f406539aed8c594ad8
drivers=3317d6c99130bb9764b87b0a878dd9fc744a30d8
counts=fc4137ac3d30216bb626a627332b2a7c3a0be71d
paired=00f3ad14a036dd4c6d2cc21acf3976c369a7eadc
git diff "$drivers" "$counts" -- python/qmtl/run_progress.py
tmp=$(mktemp -d)
git worktree add --detach "$tmp/checked" "$paired"
git archive "$stages^" python | tar -x -C "$tmp"
cd "$tmp/checked"
bash scripts/check_install.sh
uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
uv venv --python 3.11 "$tmp/runtime"
uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
export PYTHONPATH="$PWD/python"
for order in '' '--reverse'
do
  uv run --locked python -m scripts.run_progress_probe --tools "$tmp/runtime/bin" \
      --before "$tmp/python/qmtl" --groups 384 --replays 4096 $order
done
```

다른 셸에서 재승인 변경을 확인한다.

```sh
first_check=215c2072ad8b316716e4bedeec87acf2bed2c300
typed_check=4000b20535cfcb8da86e9c6614734dddfc5b3cbe
tmp=$(mktemp -d)
git worktree add --detach "$tmp/typed" "$typed_check"
git show "${first_check}:python/qmtl/rechecked_commands.py" > "$tmp/prior.py"
cd "$tmp/typed"
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.rechecked_command_probe --prior "$tmp/prior.py"
bash scripts/check_install.sh
```

새 셸에서 첫 수정판과 두 변경을 각각 비교하고 설치판을 확인한다.

```sh
first=dd57bfcc8a5481b31e2398c5eb1783b887267341
empty=93d8fd2405ba4ab4ca7f0b3ca17531429d9422f7
fields=490403ef2e7469e5757241672ac2f5728cd6954e
tmp=$(mktemp -d)
git show "${first}:python/qmtl/rechecked_commands.py" > "$tmp/prior.py"
for revision in "$empty" "$fields"
do
  git worktree add --detach "$tmp/$revision" "$revision"
  (
    cd "$tmp/$revision"
    PYTHONPATH="$PWD/python" uv run --locked python -m scripts.rechecked_command_probe --prior "$tmp/prior.py"
  )
done
cd "$tmp/$fields"
bash scripts/check_install.sh
```

새 셸에서 기록 보류와 중단의 우선순위를 확인한다.

```sh
first=d1db23c14faee46adef998c77e12b1bb9021c112
checked=33e29488701b03453488fd3179297900f078bd7d
tmp=$(mktemp -d)
git show "${first}:python/qmtl/run_progress.py" > "$tmp/prior.py"
git worktree add --detach "$tmp/checked" "$checked"
cd "$tmp/checked"
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.rechecked_command_probe --reviews --prior "$tmp/prior.py"
uv run --locked python -m pytest -q -W error tests/runtime/test_run_progress.py \
    tests/runtime/test_rechecked_commands.py tests/test_run_progress_contract.py \
    tests/runtime/test_campaign.py::test_failed_recording_observes_the_latest_decision
cargo test --locked --manifest-path rust/qmtl-sdk/Cargo.toml --lib
bash scripts/check_install.sh
```
