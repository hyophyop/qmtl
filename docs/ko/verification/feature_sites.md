# 전략에 필요한 기능과 최초 사용 위치

[전략 작성](../contracts/strategy_authoring.md) 중 Python은 `explain(maker)["required_features"]`, Rust는 `maker.explain()["required_features"]`로 필요한 기능과 [선언에서의 첫 위치](../architecture/sdk.md)를 읽는다. 연결, 월드 접근 권한, 입력 준비, 연산 빌드와 실제 접수는 별도로 확인한다.

## 편집으로 달라지는 위치

[독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/feature_sites.json)의 `mixed`는 두 전용 상태를 갱신하고 출력에서 사용하지 않는 가지에도 연산을 둔다. 두 SDK의 설명은 다음과 같았다.

| 기능 | 최초 위치 |
| --- | --- |
| `strategy@3` | `/ir` |
| `strategy-reactions@1` | `/decision/output/2/1` |
| `operations@1` | `/decision/updates/1/2/1` |
| `strategy-call-sharing@1` | `/decision/share_calls` |
| `strategy-bar-age@1` | `/decision/updates/0/2/1` |

매수 출력을 비우면 체결 반응만 사라진다. 원래 출력은 유지하고 공유를 해제한 뒤 두 갱신식을 상수로 바꾸자 최초 연산이 `/decision/output/2/2/2`로 옮겨갔다. 필요한 이력은 2봉에서 0봉으로 줄었다. 포트와 상태 배열을 거꾸로 읽혀도 정규화한 결과가 같았다. 상태 이름으로만 쓴 `is_fill`과 `op`는 해당 기능을 요구하지 않았다.

## 월드에 제출하기 전

[설치판 검사](https://github.com/hyophyop/qmtl/blob/next/scripts/feature_sites_checks.py)에서 두 언어가 템플릿, 두 시장, 처리기 등 9개 선언을 그대로 설명했다. Python은 6개 기능의 지원 조합 64개를 모든 사례에서 설명·제출 양쪽으로 검사했다. 체결 반응과 연산이 함께 빠지면 체결 반응을 먼저 지목했다. 심사 기능과 3판이 함께 빠진 경우 심사를 먼저 거절했다. 이전 요청에 같은 ID를 써서 실패한 뒤에도 원래 접수증을 다시 얻었다.

두 언어와 동기·비동기에서 각각 8회씩 거절했다. 격리한 로컬 시험 서버가 관측한 32개 메시지는 모두 연결 확인이었다. 합산 HTTP 본문은 요청 480B와 응답 9,356B였다. 새 참조, 연산 호출, 제출과 모의 명령은 없었다. 이때 프로세스 시작부터 응답 대조까지 Python 동기 113.4~123.0ms, 비동기 115.0~122.7ms, Rust 동기 7.5~8.8ms, 비동기 7.2~8.2ms였다. 지원하는 서비스에서는 네 경로가 한 요청의 같은 접수증을 얻었다.

## 설명 비용과 재현

[비교 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m25-feature-sites)의 각 행은 최초 구현과 해당 변경을 비교한다. `first`에서 Python의 이력과 기능 검사를 합치고 Rust의 전체 복사와 두 언어의 경로 생성을 줄였다. `bounded`는 손상된 입력과 깊이를 확인한다. `leaves`는 사용자 자료가 없는 불변 상수식을 재사용하고 `confirm`은 설치 검사에 비용 기록을 추가한 뒤 다시 측정했다.

| 비교 | p50 / p95 / p99 (µs) | 최대(ms) | 합계(ms) |
| --- | --- | --- | --- |
| first · Python | 279.0 / 328.1 / 429.4 → 262.6 / 309.5 / 421.6 | 19.852 → 6.756 | 2359.3 → 2219.6 |
| first · Rust | 63.6 / 70.0 / 110.5 → 46.9 / 49.6 / 58.7 | 7.856 → 0.194 | 546.1 → 387.8 |
| bounded · Python | 278.5 / 305.0 / 422.6 → 260.3 / 287.8 / 445.4 | 46.925 → 2.713 | 2402.0 → 2204.2 |
| bounded · Rust | 63.2 / 67.3 / 88.3 → 47.4 / 51.4 / 64.2 | 7.700 → 0.398 | 534.9 → 396.0 |
| leaves · Python | 280.0 / 339.7 / 2085.1 → 229.0 / 258.5 / 416.9 | 64.891 → 70.239 | 3292.4 → 2149.5 |
| leaves · Rust | 64.0 / 68.9 / 101.8 → 47.9 / 53.2 / 131.2 | 3.469 → 3.453 | 554.8 → 425.8 |
| confirm · Python | 279.7 / 353.0 / 452.3 → 230.5 / 259.0 / 408.6 | 11.663 → 2.586 | 2421.0 → 1942.7 |
| confirm · Rust | 63.8 / 68.5 / 86.5 → 47.3 / 50.2 / 57.6 | 0.240 → 0.593 | 529.2 → 393.5 |

macOS 26.5.2 arm64, Python 3.11.18과 Rust 1.100.1에서 64회 준비 후 2,048회씩 네 차례 교차 실행했다. 세 선언을 읽고, 설명에서 기능 목록을 직렬화하고, 기대값과 대조한 뒤 로그를 비웠다. 읽기→쓰기 크기는 각각 548→214B, 243→22B, 1,388→214B로 판본별 합계 21,536,768B가 같다. 로컬 CI와 시간이 겹쳤다. 네 번 모두 중앙값과 합계는 줄었으나 `bounded`의 Python과 `leaves`의 Rust는 p99가 늘었다. 최종 Rust의 최대값도 늘었다. 외부 실측과 실제 주문은 생략했다. 실전 지연이나 처리 기한을 판정하지 않았다.

```sh
for candidate in 31238999bc4d1ce4e83802d2c6dba30af406e055 796496d36fb6a0da3a8eb2b3ad03adff784ae759 e1f0e461ab2513aa761884612e21d8f785b88aaf 4032747ac15bd1b6add32cfb8a137e55e1ba5cc9
do
  bash scripts/compare_event_edits.sh f19edf0b86fd14b0b3a02b494637b12b61b98c98 "$candidate" features
done
```
