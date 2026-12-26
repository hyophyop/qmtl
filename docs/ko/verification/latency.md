# M5 실행기 지연과 배치 비교

**판단과 기록의 동등성은 확인했다. 저지연 배치 승인은 보류한다.** [부하와 판정 기준](replay.md)은 합성 B1 단일 행동과 대기에 각각 5ms, 허용 초과 0건을 지정했다. 한 회차 통과를 모든 경로의 보장으로 쓰지 않는다.

[원시 시각과 지문](https://github.com/hyophyop/qmtl/tree/next/verification/m5-latency)은 커널 e65418b5 한 빌드의 53개 회차다. macOS 26.5.2 arm64, Apple M1 Max, GHC 9.14.1, `-O1 -threaded +RTS -T -N2`, CPU 고정 없이 다른 개발 작업이 있던 호스트에서 측정했다. 파일의 단위는 ns이며 관측된 시각 해상도는 1μs다. 각 언어의 예제 프로그램이 동일한 선언을 직렬화했다. 프로세스 시작, 제출용 선언, 입력 해석과 60봉 준비는 별도다. 비교에는 커널 진입 이후의 경로를 사용했다. 호가마다 SDK 호출은 0회였다.

## 판단과 전송

한 시장에서 B1에 호가 200개를 50ms 간격으로 주었다. 아래 시간은 μs이며 매 회차 첫 사건도 포함한다. 직접 호출은 고정 선언, Python과 Rust는 그 언어에서 생성한 선언이다. STM과 링은 Python 선언에 용량 64의 전달 단계를 추가했다. 독립 생산자는 이전 판단 완료를 기다리지 않는다. 예정 시각, 실제 수신, 전달 시작, 인출과 처리를 별도로 기록했다.

| 경로 | 정순 p50 / p99 | 초과 | 역순 p50 / p99 | 초과 |
| --- | ---: | ---: | ---: | ---: |
| direct | 139 / 886 | 0 | 141 / 5,028 | 3 |
| Python | 144 / 1,960 | 0 | 144 / 1,899 | 0 |
| Rust | 139 / 6,198 | 3 | 141 / 557 | 0 |
| STM | 156 / 6,777 | 4 | 153 / 3,955 | 2 |
| ring | 147 / 1,935 | 0 | 145 / 2,491 | 2 |
| socket | 114 / 3,276 | 1 | 133 / 1,314 | 0 |

- 명령이 없으면 판단까지, 거부는 거부 확정까지, 발행은 기록 파일 또는 로컬 소켓의 마지막 바이트까지 잰다. 타이머는 만료 예정 시각에서 시작한다. 독립 기대 명령, 입력, 포트 결과와 전송을 대조했다. 1초 간격 대조군은 호가 20회, 타이머 20회, 취소 확정 20회다. 첫 두 종류의 판단 40회 중 2회와 3회 초과했다. 별도 B1의 20개 호가, F8 2회 통지와 최종 만료에서 판단은 22회, 신규 1회, 최종 재고 2개였다.
- 정순에서 80건 동시 도착과 후속 60건 중 첫 소비자를 150ms 멈췄다. 정상 유입 재개 뒤 STM 103.947ms, 링 103.468ms에 적체가 풀렸다. 두 경우 모두 기한 초과 82건이다. 포화 시 원본 대기열에 남은 사건을 포함했다. 한 슬롯의 공개 전과 읽는 중 중단을 각각 주입한 뒤 1,024회 재사용했다. 링의 단일 생산자·단일 소비자 범위다.
- 판단 65ms, 전송 80ms, 두 지연을 같은 사건에 넣은 회차의 최대치는 각각 68.132·81.211·149.740ms였다. 로그 기록을 150ms 멈춘 회차는 151.578ms였다. 정순 1ms 간격 2,000건의 기록 경로에서 신규·정정·취소는 각각 500건 중 11·10·10건 초과했다. 별도 한도 거부 500건 중 17건 초과했다. 취소→확정→다음 독립 호가 신규 499구간의 시간은 별도다. 일괄 교체, 체결 후 헤지와 예약 충돌의 같은 기준 지연은 미측정이다.
- 실제 평가 경계와 지연 평가는 `explicit`과 기본 회차로 분리했다. 단계별 할당은 실행 스레드의 차이, 복사는 RTS의 GC 복사량과 입력·출력 바이트를 사용한다. 메모리는 직전 GC의 힙 크기를 시간 적분한 추정치다. 모든 복사나 전체 프로세스 상주량은 미측정이다. 기록과 계측을 실행 중에 수행했다. `flush`는 명령 전 관측 로그를 동기화한다. [복구 원본](progress.md)의 생성과 외부 효력·응답·체결을 이 소켓 시간에 더하지 않았다.

## 원속도 채널 재생

[채널 관측](replay.md)의 2026-12-01 UTC 동일 10초 구간을 파일별로 재생했다. B를 사용하고 재고를 상한에 두어 전송은 없었다. 파일 행 순서와 수집 시각 μs 간격을 유지했다. 판단용 시각은 ms, 같은 ms 내 순서와 수량은 보존했다. 원천 순번과 시장 간 실제 적용 순서는 알 수 없다. 아래 5ms는 비교선이다.

| 채널 | 행 | p50 μs | p99 μs | p99.9 μs | 5ms 초과 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Binance Futures · book_ticker | 11,197 | 3,710 | 87,966 | 90,195 | 5,049 |
| Bybit · book_ticker | 354 | 143 | 2,801 | — | 0 |
| Binance Futures · quotes | 308 | 142 | 2,660 | — | 0 |
| Bybit · quotes | 261 | 133 | 2,335 | — | 1 |

첫 행의 구간 오프셋을 중복 합산한 검증 오류를 `synthetic`에 보존하고 0bf694a7에서 수정해 네 구간을 다시 측정했다. 집중 구간은 최대 803건이 대기했다. 주입 지연 자체의 p99도 11.940ms였다. 이 부하로 시장 수용 한계나 실제 체결을 추정하지 않는다.

## 두 소비자와 비용

두 소비자는 60초간 1,200건씩 같은 상태·명령 기록을 냈다. 각 문자는 스프레드와 60봉 범위 순서로 독립 증분 L 또는 프로세스 내 공유 I다. A 처리와 기록 후 B가 진행한다. 전체 독립 재계산의 범위 계산은 2,400회였다.

| 배치 | 정순 초과 A / B | 역순 초과 A / B | 스프레드 / 범위 계산 |
| --- | ---: | ---: | ---: |
| LL | 4 / 10 | 5 / 11 | 2,400 / 2 |
| II | 9 / 18 | 8 / 13 | 1,200 / 1 |
| IL | 2 / 5 | 2 / 14 | 1,200 / 2 |
| LI | 5 / 10 | 1 / 9 | 2,400 / 1 |

[선택 규칙](../architecture/placement.md)에 16건씩 75개 구간을 썼다. 첫 구간은 준비, 다음 64개 중 끝 4·16·64개로 선택하고 마지막 10개에서 대조했다. 종료를 미리 알 수 있는 조건에서는 2개만 대조하고 이후 A 단독 경로를 공통으로 썼다. CPU 1ns, 네트워크 1바이트, 힙 1MB·초, 저장 1바이트의 실험 가격은 각각 1·10·1,000·5ns다. 로컬 네트워크 사용은 0이다. 전환 비용은 추가 시작과 첫 구간 중복 수행분으로 추정했다. 탐색 요청 시간은 별도 차감했다. 안전 여유를 실제 지출에 더하지 않았다.

최솟값과 하위 20%, 공유 비용 급등 0·1·2회, 구간 수와 종료 시점을 바꾼 72개 모의 선택에서 전환 후보 36건, 보류 36건이었다. 준비 비용과 탐색을 빼고 양의 순절감은 없었다. 64개 구간 조건에서는 모두 보류했다. 테스트 중 실제 운영 배치를 바꾸지 않았다. 9개 전수와 5개 축소 탐색의 별도 합성 표에서는 적격 3개를 놓쳐 비용 차이가 10이었다. R은 비용표에서만 평가했다.

`45b94d39`는 확정 주문 이력을 매번 합산하던 비용을 없앴다. 수정 전·후·후·전의 같은 2,000건에서 마지막 500건 처리시간 중앙값은 243·90·71·218μs, 할당량 중앙값은 약 248·74·74·248KB다. 네 기록의 출력 지문이 일치한다. 이후 빌드의 기한은 다시 확인해야 한다.

## 재현

[환경 준비](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) 뒤 저장한 결과는 `test_latency_archive.py`에서 검산한다. 새 측정은 새 폴더에 저장한다. 외부 수집 파일은 지문과 원본 위치로 확인한다.

```sh
bash scripts/run_ci_local.sh
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
cargo build --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example strategies
uv run --locked python -m pytest -q tests/runtime/test_latency*.py
uv run --locked python -m scripts.latency_report verification/m5-latency/synthetic
uv run --locked python -m scripts.latency_report verification/m5-latency/market-placement
uv run --locked python -m scripts.latency_report verification/m5-latency/reverse
out=$(mktemp -d)
uv run --locked python -m scripts.market_observations "$out/market" --fetch --capture 12 1796119551752000 1796119561752000 peak
uv run --locked python -m scripts.latency_run "$out/first" --capture "$out/market"
uv run --locked python -m scripts.latency_run "$out/reverse" --groups normal placement --reverse
uv run --locked python -m scripts.latency_report "$out/first" --summary "$out/readout.json"
uv run --locked python -m scripts.placement_trial "$out/first" "$out/placement.json"
```
