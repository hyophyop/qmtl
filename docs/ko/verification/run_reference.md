# 세션과 언어를 바꾼 뒤 원본 다시 열기

[실행 참조](../contracts/strategy_authoring.md)로 받은 접수증을 지정한다. [기존 핸들](accepted_run.md)과 달리 프로그램이 끝나도 같은 실행을 찾을 수 있다. 접수증을 아직 못 받았을 때는 [요청 복구](request_recovery.md)를 쓴다.

## 설치본에서 확인한 경계

[독립 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_reference.json)에는 비ASCII 문자가 있는 접수증과 잘못된 표기 13개가 있다. Python과 Rust는 같은 문자열을 만들었다. 잘못된 표기는 읽기 전에 거절했다. 아래는 두 언어의 동기·비동기 경로를 바꿔 가며 임시 기록 월드에서 확인한 결과다.

| 조건 | 관측 |
| --- | --- |
| `q7` 접수 후 다른 프로필과 세션에서 조회 | 네 경로가 같은 105B 참조를 돌려줬다. Rust의 결과를 다른 세션에 전달했다. |
| 게이트웨이 재시작 | 원본은 접수 상태다. 대조값을 바꾸면 `recovery_required`다. |
| 접수 전 시점으로 복구 | 원래 실행은 `not_found`다. |
| 같은 요청과 계획을 새 실행으로 접수 | 옛 참조는 계속 `not_found`다. 새 ID에 옛 대조값을 붙이면 `recovery_required`다. 새 참조만 접수 상태를 가리켰다. |
| 읽기 철회 | 없는 실행, 대조값 변경, 온전한 참조 모두 `read_revoked`였다. |
| 명시 재개 | 조회만 할 때는 작업·행·명령과 추가 철회가 모두 0건이었다. 권한 복구 뒤 Rust 비동기 경로가 새 참조로 재개한 다음 네 경로에서 `reconciled`를 읽었다. |

조회 전용 프로필에 요청 파일이 생기지 않았다. 별도 Python 클라이언트 휠(72,125B)에서는 두 제출과 요청 조회, 재개, 6행 대조와 유효 판단 5건을 검산했다. 이 별도 시험에서는 기존 핸들을 썼다.

## 참조 발급과 전체 조회 비용

[원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m31-run-reference)의 `final`은 macOS arm64, Python 3.11.18에서 같은 로컬 서버에 직렬로 요청한 결과다. 각 행에서 세 방법을 여섯 순서로 순환하며 12묶음 예열 후 1,020묶음을 기록했다. 오프라인 시험은 8,160묶음이다. 두 번째 회차는 순서를 뒤집었다. 시간에는 응답 확인, 로그 작성과 flush, 계측을 포함했다. 접수증·요약 검산과 HTTP 바이트 확인은 별도로 했다.

| 회차 | 행 | 요청 조회 | 참조로 열기 | 기존 핸들 | 재직렬화 | 바이트 재사용 | 참조 해석 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 6 | 2.992 / 6.554 | 2.822 / 7.016 | 2.800 / 6.714 | 22.708 / 51.958 | 7.333 / 13.333 | 6.542 / 14.042 |
| 1 | 96 | 8.386 / 13.681 | 7.598 / 12.285 | 7.579 / 12.059 | 24.084 / 38.958 | 6.666 / 9.000 | 5.875 / 8.459 |
| 2 | 6 | 2.636 / 6.308 | 2.506 / 6.534 | 2.487 / 6.085 | 21.042 / 47.000 | 6.417 / 10.875 | 5.708 / 10.333 |
| 2 | 96 | 8.570 / 15.759 | 7.774 / 13.357 | 7.727 / 13.045 | 24.292 / 40.000 | 6.750 / 10.333 | 6.000 / 9.875 |

각 칸은 p50 / p99다. 앞 세 열은 HTTP 한 번을 포함한 전체 지연(ms), 뒤 세 열은 로컬 비용(µs)이다. 실행 핸들이 이미 보유한 정규 바이트를 재사용해 참조를 만들면 네 경우 모두 발급 시간이 줄었다. 전체 조회에서 요청 ID 대신 참조를 쓰면 중앙값은 모두 줄었고 p99는 6행에서 늘고 96행에서 줄었다. 측정 종료 시 1분 부하 평균은 10.8~15.7이었다.

- 요청 조회는 로컬 요청 파일 1,466B 또는 51,887B도 확인한다. 참조는 두 경우 모두 105B로, 전체 접수증 873B 또는 1,004B보다 작다. 응답의 접수증 검증은 유지한다.
- HTTP 왕복은 6행 7,004→6,942B, 96행 68,388→68,322B였다. 참조를 여는 방식과 기존 핸들은 전송량이 같았다.
- `initial`과 `paired`는 510묶음씩 두 회차다. 첫 두 회차의 발급 중앙값 20.834~24.166µs에서 재직렬화를 찾았다. 같은 입력으로 두 방법을 짝지은 뒤 설치본을 새로 만들어 `final`에서 재확인했다. 실제 주문과 외부 실측은 생략했다.

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)에서 다음과 같이 재현한다.

```sh
api=820ee7d9d70eb57f7a7559764718205bf1ff4327
checks=af1e465b954fee20fc9540e50461963152ae0439
probe=957149f70aead1adab11a9be1315a1070197123e
optimized=c67cdf9d4928a7a560b7bba572d01dbd27f4966f
git show "${api}:python/qmtl/run_reference.py"
git show "${checks}:scripts/installed_run_reference.py"
git show "${probe}:scripts/run_reference_probe.py"
git worktree add --detach ../qmtl-reopen "$optimized"
cd ../qmtl-reopen
bash scripts/check_install.sh
tmp=$(mktemp -d)
uv run --locked python scripts/build_research_wheel.py --out "$tmp/artifacts"
uv venv --python 3.11 "$tmp/env"
uv pip install --python "$tmp/env/bin/python" --no-index "$tmp"/artifacts/*.whl
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.run_reference_probe --tools "$tmp/env/bin" --groups 1020
uv run --locked python -m scripts.run_reference_probe --tools "$tmp/env/bin" --groups 1020 --reverse
```
