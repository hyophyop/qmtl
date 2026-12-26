# M8 계정 평가와 복구 일관성

[M6의 검토 흐름](campaign.md)과 [M7의 설치 결과](product.md)를 바탕으로 [계정 평가와 복구](../roadmap.md#m8)를 다시 시험했다. 사례는 연구·기록용이다. 실제 주문을 보내지 않았다.

## 무엇을 다시 확인했나

- [계정 평가](../contracts/core_loop.md) · B가 O8을 기록한 뒤 멈추고 F8이 늦게 도착한다. 이전에는 같은 현금과 보유량으로도 마지막 재개 순서에 따라 순자산이 100,780 또는 101,180이었다. A와 B의 재개 순서만 바꿨다. 실제 주문과 체결을 정렬하지 않았다. 두 모드에서 [독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign_consistency.json)의 Q60(950ms)을 사용하면 순자산은 유지 100,780, 상승 101,180, 하락 100,380이다. 각 경우 순서와 무관하게 현금 99,180, 보유 4, 비용 20이다. 중단 없는 상승도 101,180이다. 원천이 다르거나 같은 위치의 시각·가격이 충돌하면 평가를 보류하며 의무와 중단 경로를 유지한다.
- 수신과 적용 · Q41, Q42 뒤에 Q41이나 Q40을 받으면 수신 범위의 끝은 각각 41과 40이다. 적용한 마지막 위치와 공유 후보의 입력은 42다. 설치한 Python과 Rust SDK로 두 모드에서 Q41 재전달과 상승 사례의 조회·추적을 대조한다. 나머지 가격과 손상 주입은 서비스 시험이 맡는다.
- [첫 분석](../contracts/first_run.md) · [적용 결과](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/application_checkpoint.json) 중 12번 또는 20번을 생략하거나 15번을 변경했을 때 확인 위치는 0이다. 확정 후 응답 단절, 구간 누락·변경과 순번 손상을 접수 재시도, 조회, 재개, 추적과 재시작에서 구별한다. 원본 복원 후 20개 적용에 20개 확인, 이동평균 18개다. 원천이 일시 중단된 일반 조회는 로컬 완료 근거까지만 대조한다. 전체 원천과 다시 대조하려면 복구 뒤 추적한다.
- 중단과 운영 권한 · 전략 중단 뒤 계정 중단이 다시 A를 포함할 때 미확인 B를 계속 보여 준다. 뒤의 대상 행, 승인 전이 또는 영수증을 빠뜨려도 새 성공이나 권한을 만들지 않는다. 검증되지 않은 범위는 복구를 요구하며 다른 계정의 중단과 기존 주문에 대한 늦은 통지를 시험한다.

## 기존 프로젝트 전환

[서비스 전환 절차](services.md)와 [예상 결과](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operator_upgrade.json)를 [실측 기록](https://github.com/hyophyop/qmtl/blob/next/verification/m8-consistency/from-M7.json)과 대조했다. M7에서 생성한 월드·이벤트·DAG·Gateway를 순서대로 전환하다가 8/8/7/7에서 중단하고 8/8/8/8로 복구했다. 두 시점 모두 M7의 재개는 `configuration_mismatch`로 막혔다. 이 호스트에서 중단까지 2.475초, 재개 시험 3.028초였다. 서비스 기동을 포함한 각 1회다.

원래 승인 A, 중단 B를 재요청해 같은 답을 확인했다. 기존 기록에서 새 실행 권한이 생기지 않았다. A 중단과 늦은 B 체결 뒤 추가 주문 0, 미결 예약 1, 현금 99,590, 보유 3, 비용 10, 순자산 100,790이다. 대상 누락이나 승인 한도·만료의 불일치는 해당 월드의 판본을 7에 남겼다. 원본 복구 후 같은 버전으로 재개했다. 원본과 검증 자료 모두의 동시 소실, 물리 매체 손상, 여러 호스트의 동시 전환은 검증하지 않았다.

## 두 모드의 조회 비용

[비교 원시 자료](https://github.com/hyophyop/qmtl/tree/next/verification/m8-consistency)에서 `m7`은 fc497900, `checked`는 검사를 추가한 0a0af6f7, `candidate`는 eb0b7c61이다. 마지막 빌드는 한 번의 계정 조회 안에서 검증한 자료를 재사용하고 읽는 쪽별 공유 판정을 묶는다. 구간 내 재검증도 보강했으므로 두 빌드의 차이를 한 최적화에 전부 귀속할 수 없다.

Apple M1 Max 32 GB, macOS 26.5.2 arm64, Python 3.11.18, GHC 9.14.1, QuestDB 9.4.3에서 각 모드에 세 배치를 동시에 띄우고 한 번 예열했다. 세 빌드의 여섯 순서를 네 번 반복했다. 블록마다 완료된 분석 20건과 두 슬롯 계정에 각각 조회·재개·추적 네 순환(12회), 이미 준비된 조회 8건의 직렬 처리를 기록했다. 클라이언트 호출 시작부터 전체 응답 반환까지 단조 시계로 쟀다. 서비스 로그·진단과 루프백 요청을 포함한다. 직렬화한 본문 길이 재계산, 검산과 자료 압축은 호출 밖에서 했다. 1분 부하 평균 범위는 모드 순서대로 14.66~16.23, 13.80~17.37이었다.

단위는 ms다. 단건은 288회, 8건은 첫 호출부터 마지막 반환까지 24회다. `campaign`은 계정, `analysis`는 첫 분석이다. 8건은 클라이언트에서 대기하는 일감이며 서버가 동시에 받은 요청이나 최대 처리율을 나타내지 않는다.

| 모드 | 대상 | 빌드 | 단건 p50 | p99 | 최대 | 8건 p50 | 8건 최대 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| pseudo-distributed | campaign | m7 | 9.078 | 16.624 | 18.186 | 72.615 | 86.506 |
| pseudo-distributed | campaign | checked | 9.178 | 16.777 | 19.563 | 74.221 | 89.963 |
| pseudo-distributed | campaign | candidate | 7.158 | 13.057 | 14.372 | 53.091 | 61.080 |
| pseudo-distributed | analysis | m7 | 2.962 | 7.675 | 14.894 | 19.649 | 25.988 |
| pseudo-distributed | analysis | checked | 3.564 | 8.584 | 10.372 | 24.156 | 71.937 |
| pseudo-distributed | analysis | candidate | 3.612 | 9.079 | 13.446 | 24.050 | 37.292 |
| distributed | campaign | m7 | 9.876 | 27.795 | 34.970 | 79.528 | 360.262 |
| distributed | campaign | checked | 10.002 | 25.394 | 51.134 | 81.754 | 192.508 |
| distributed | campaign | candidate | 7.888 | 22.174 | 30.225 | 63.600 | 97.947 |
| distributed | analysis | m7 | 3.769 | 17.694 | 19.975 | 22.515 | 56.395 |
| distributed | analysis | checked | 4.726 | 23.036 | 48.202 | 29.083 | 108.429 |
| distributed | analysis | candidate | 4.709 | 15.814 | 70.082 | 25.908 | 79.728 |

계정 단건 중앙값은 M7보다 각각 21%, 20% 줄었고 블록별 중앙값은 24쌍 중 23쌍과 22쌍에서 작았다. 8건은 24쌍과 23쌍에서 줄었다. 분석 단건 중앙값은 각각 0.65ms, 0.94ms 늘었다. `first`에는 보강 전 546d0870으로 측정한 분산 계정 8건의 235.981ms도 남겼다. `cost`에는 M7의 360.262ms와 후보의 분석 단건 70.082ms가 있다. 두 측정의 표본은 합치지 않았다. 원인 분리와 전송 기한은 [M9](../roadmap.md#m9)의 범위다.

- 단일 소비자의 계산·개별 상태 판정에서 줄바꿈을 포함한 커널 왕복은 2회 1,739바이트에서 1회 949바이트로 줄었다. 완료된 분석의 일반 조회·재개에는 이벤트 서비스 확인 1회(102+44바이트)가 추가된다. 추적은 기존 이력을 사용한다. 내부 교환량은 같은 입력의 별도 호출로 검산했다.
- 클라이언트의 요청과 성공 응답 JSON 합은 계정 조회·재개·추적에서 각각 20,872/20,874/21,155바이트에서 21,015/21,017/21,298바이트가 됐다. 분산 모드는 각각 7바이트 작다. 분석 1,844/1,845/8,380바이트는 그대로다. 전송 헤더, TLS, 저장 바이트는 제외했다. 설치와 첫 기동, 외부 네트워크, 실전 주문 기한은 이 수치로 판단할 수 없다.

## 재현

저장소 루트에서 두 자료의 해시와 집계를 재계산한다. 손상시킨 표본과 이전 증거도 시험한다.

```sh
uv run --locked python -m scripts.consistency_cost verification/m8-consistency/first
uv run --locked python -m scripts.consistency_cost verification/m8-consistency/cost
uv run --locked python -m pytest -q tests/scripts/test_consistency.py
```

새로 측정하려면 전체 Git 이력과 [서비스 준비](services.md)를 마치고 빈 디렉터리에서 세 빌드를 사용한다. 서비스 설정과 JAR 경로는 절대 경로로 지정한다. 시간은 실행마다 달라진다.

```sh
t="$(mktemp -d)"
git worktree add --detach "$t/m7" fc497900a21e7e6b2b736f8ee44f324ef6ab45ac
git worktree add --detach "$t/checked" 0a0af6f7235c4493f3132626271b81a73727701d
git worktree add --detach "$t/current" eb0b7c61e7a625a37876c1de70cbeccdf5ffabf1
for tree in "$t/m7" "$t/checked" "$t/current"; do
  (cd "$tree" && cabal build exe:qmtl-kernel)
done
(
  cd "$t/current" || exit 1
  export PYTHONPATH="$PWD/python"
  export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
  uv run --locked python -m scripts.upgrade_trial --from-stage M7 > "$t/upgrade.json"
  uv run --locked python -m scripts.consistency_cost "$t/compare" --capture "$t/m7" "$t/checked"
)
```

현재 브랜치에서 `bash scripts/run_ci_local.sh`로 두 SDK의 설치와 회귀 시험을 포함한 전체 검증을 실행한다. [통합 이력](progress.md)에서 병합과 잔여 이슈를 별도로 확인한다.
