# 작업 재개 시 통합 이력 대조

[재개 명령](progress.md)으로 현재 작업 트리의 검증 기록을 GitHub의 마일스톤별 통합 PR과 비교한다. 새 체크아웃에서는 먼저 두 브랜치의 이력을 가져온다. 수정 중인 파일이 있으면 보존하고, 검증한 커밋을 별도 작업 트리에서 확인한다.

[미해결 리뷰와 조회 실패 복구](roadmap_reviews.md)에서 상태를 확인한 시점과 링크를 읽는 시점을 구분하고 비용과 복구 결과를 대조한다.

## 결과 읽기

`matching records`는 통합 PR과 병합 커밋이 한·영 이력의 링크와 일치하고 두 문서가 같은 상대 경로에 있는 단계 수다. 문서 내용의 정확성이나 실행 성공은 단계별 검증으로 확인한다. 매칭 수에 들어간 단계에도 Git 이력 경고가 있을 수 있다.

아래는 [M35 통합 직전](https://github.com/hyophyop/qmtl/commit/bc50b0e3a7c606d1494c0fa73a123dd6d4be63b6) 작업 트리에 M37 종료 시점의 GitHub 상태를 적용한 첫 차이다.

```text
local HEAD bc50b0e3a7c6  matching records 34/37
  M35 history ko:missing en:missing HEAD:absent
```

두 언어 모두 M35 기록이 없고 해당 병합은 현재 커밋에 없다. M36·M37도 같았다. 반면 M36 병합 직후인 `3b3daeb7`에서는 M36에 두 언어의 누락만 표시했다. 이후 단계 기록까지 있는 `8b17dfc8`에서는 37건이 일치했다. M38~M40은 이 조회 당시 병합 전이었다.

| 표시 | 확인할 내용 |
| --- | --- |
| `ko:pr`, `en:commit`, `invalid` | 마일스톤 PR과 기록을 대조한다. 표시한 번호와 실제 링크, 커밋 줄임말을 함께 확인한다. |
| `missing`, `duplicate`, `document`, `different_documents` | 두 언어의 이력 행과 검증 문서 경로를 확인한다. |
| `record_pending`, `missing_merge`, `ambiguous_merge` | 해당 단계의 상태, 통합 PR, 병합 후 기록 여부를 확인한다. |
| `absent`, `unknown` | 완전한 이력의 미포함과 확인 근거 부족을 구별한다. 원격 끝점이 없으면 두 브랜치를 가져온 뒤 다시 검사한다. |

`--json`의 `history.stages.M35`에서 기록 차이는 `issues`, 끝점별 판정은 `reachability`로 확인한다. 마일스톤에 배정한 GitHub 이슈와 PR은 최상위 `stages`에 있다. `history.extra`는 로드맵에 없는 이력 행이다. 전체 조회에는 GitHub 접근 권한이 필요하다. `--design-only`는 로컬 설계와 참조만 검사한다.

## 오류 검출과 복구

[독립 9단계 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_history.json)와 별도 Git 저장소에서 분기 병합, 얕은 복제, 같은 끝점과 내려받지 않은 끝점을 대조했다. 첫 부모만 따라가면 실제 M5 병합을 놓쳤다. 모든 부모를 따라가며 보이지 않는 병합은 이력이 완전할 때만 미포함으로 판정한다. Git이 없는 압축본에서도 기록 37건을 대조했고 끝점 세 곳의 111개 판정은 모두 미확인으로 남았다.

[M7 검산](product.md)은 보존한 원자료와 설치 당시 소스의 대조를 구분한다. `fc497900`에서 소스 259개가 일치했다. `0e00c66f`에서는 추가·삭제·수정한 329개 경로를 검출했다. 이력 없는 압축본에서 보존 결과를 다시 계산한 출력은 체크아웃과 같았다. 다른 저장소 안에 압축을 풀어도 소스 대조는 그 저장소의 무시 규칙을 사용하지 않는다.

## 반복 조회 비용

`8e5134d7`은 끝점별 전체 이력을 읽었다. `e3f86aba`는 대상 병합에서 각 끝점의 조상을 제외한 나머지를 읽는다. 같은 끝점은 한 번만 읽고 다른 끝점은 동시에 최대 세 곳을 확인한다. 일부 객체가 없으면 해당 끝점에서 읽을 수 있는 이력으로 다시 확인한다.

Apple M1 Max, macOS 26.5.2, Python 3.11.18, Apple Git 2.50.1에서 M38 로컬 검사와 함께 실행했다. 회차 종료 시 1분 평균 부하는 순서대로 12.2, 17.4, 18.7, 23.6이었다. 각 회차는 예열 한 쌍 뒤 128쌍의 실행 순서를 번갈아 바꿨다. A는 첫 구현, B는 변경한 구현이며 화살표는 A에서 B로의 변화다. 첫 열은 같은 입력을 읽은 작업 트리, 둘째 열은 예열 뒤 먼저 실행한 구현이다.

두 언어 문서 읽기부터 Git 조회, 이력 텍스트·JSON 직렬화, 바이트 계측과 임시 로그 쓰기·비우기까지 쟀다. p50은 중앙값, p95와 p99는 해당 순위를 올림한 관측값이다. 합계는 구현별 128회 경과 시간의 합이다. GitHub 응답 대기는 측정에서 뺐다. 다른 프로세스의 부하를 통제하지 않았다.

| 작업 트리 | 먼저 실행 | p50 ms | p95 ms | p99 ms | 최대 ms | 합계 s |
| --- | --- | --- | --- | --- | --- | --- |
| `8b17dfc8` | A | 64.628 → 40.575 | 86.903 → 53.956 | 104.706 → 74.334 | 240.325 → 102.180 | 8.780 → 5.451 |
| `bc50b0e3` | A | 118.999 → 62.029 | 189.287 → 94.883 | 234.982 → 106.294 | 243.490 → 116.272 | 15.945 → 8.098 |
| `bc50b0e3` | B | 131.086 → 70.771 | 186.889 → 96.164 | 213.320 → 112.069 | 277.947 → 124.961 | 17.580 → 9.275 |
| `8b17dfc8` | B | 101.074 → 66.109 | 141.355 → 93.020 | 185.393 → 275.265 | 337.866 → 294.487 | 13.763 → 9.277 |

네 회차에서 중앙값과 합계가 줄었다. 마지막 회차에서 p99는 89.872ms 늘었다. Git 표준 출력은 일치하는 작업 트리에서 297,461 → 47B(3회 호출), 이전 작업 트리에서 444,815 → 1,154B(4회 호출)였다. 두 구현의 이력 출력은 512쌍 모두 바이트까지 같았다.

당시 M40까지의 40단계를 조회했다. 이력 표시를 추가하기 전과 같은 20,074B의 GraphQL 질의를 한 번만 보냈다. 같은 조회 자료에서 이력 표시를 포함한 전체 텍스트는 9,215 → 9,263B, JSON은 47,420 → 54,478B였다. Git 출력 크기는 로컬 프로세스 사이의 값이다. 인터넷 전송량, GitHub 응답 시간의 개선이나 거래 지연은 판정하지 않았다.

## 로드맵 자체가 오래된 경우

M39의 통합을 기다리던 시점에 M13의 두 언어 로드맵을 읽었다. 이전 조회에서 로드맵 밖의 열린 이슈·PR은 4건이었다. M14~M38은 모두 닫혀서 이 목록에 나타나지 않았다. 개선한 조회는 [단계 표기와 번호](progress.md)를 대조해 빠진 단계 28개 중 25개가 닫혔음을 표시했다. 이미 등록된 같은 번호의 제목 뒷부분이 바뀌어도 단계 표기가 같으면 같은 배정이다.

`outside local roadmap`이나 JSON의 `outside`에 단계가 보이면 작업 파일을 보존하고 최신 `next`에서 다시 조회한다. 이 목록의 `CLOSED`는 GitHub의 마일스톤 상태다. 로컬 이력의 포함 여부와 남은 검토 항목은 해당 단계를 포함한 로드맵으로 확인한다. 마일스톤을 100개까지 한 번에 읽는다. 다음 페이지가 남으면 부분 결과로 완료를 판단할 수 없어 조회를 중단한다.

### 조회 크기와 처리 비용

마일스톤 41개의 상세 필드를 GraphQL 조각 하나로 정의했다. 질의 본문은 20,565→2,422B가 됐다. GitHub의 상태·제목·번호 목록을 추가해 저장소 응답을 공백 없는 UTF-8 JSON으로 표현한 크기는 290,081→294,304B가 됐다. 한 번의 응답에서 목록이 없는 경우와 있는 경우를 비교했다. 로컬에 없는 단계가 없으면 이력을 제외한 텍스트는 9,414B로 같고 JSON은 46,580→46,597B다.

같은 컴퓨터에서 12쌍을 준비 실행한 뒤 순서를 바꿔 각 512쌍을 비교했다. JSON 읽기, 단계별 상태 계산, 텍스트와 JSON 작성, 로그 쓰기와 버퍼 비우기를 포함했다. Git과 네트워크 대기는 제외했다. `catalog.jsonl`의 시간은 ns, 크기는 B이며 각 배열은 목록 추가 전후 순서다. 추가 판정의 비용이 두 회차에 모두 나타났다.

| 회차 | p50 ms | p99 ms | 합계 ms |
| --- | ---: | ---: | ---: |
| 1 | 2.443 → 2.497 | 4.827 → 4.712 | 1,283.508 → 1,304.105 |
| 2 | 2.410 → 2.454 | 3.824 → 4.510 | 1,263.148 → 1,345.622 |

### 이전 로드맵 대조

아래 명령은 보존한 `milestones.json`과 일곱 시점의 로드맵으로 커밋, 배정이 없는 단계 수, 그중 닫힌 단계 수를 출력한다. 첫 줄은 `7fb35944 28 25`, 마지막은 `c873700b 0 0`이다.

```sh
uv run --locked python - <<'PY'
import json
import subprocess
from pathlib import Path
from scripts.roadmap_status import assignments, nodes, outside_stages

page = json.loads(Path("verification/m40-roadmap-history/milestones.json").read_bytes())
for sha in ("7fb35944", "fca746e3", "768196c8", "784ef47d", "26121634", "8b17dfc8", "c873700b"):
    doc = subprocess.check_output(["git", "show", f"{sha}:docs/ko/roadmap.md"])
    outside = list(outside_stages(assignments(doc.decode()), nodes(page)))
    print(sha, len(outside), sum(item["state"] == "CLOSED" for item in outside))
PY
```

## 재현

전체 이력이 있는 저장소에서 실행한다. 임시 복제본의 체크아웃만 바뀐다. [고정한 조회 입력과 시간 원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m40-roadmap-history)에 이슈 본문이나 인증 정보는 없다.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python"
  uv run --locked python -m pytest -q -p no:cacheprovider -W error \
    tests/scripts/test_roadmap_status.py tests/scripts/test_roadmap_history.py
  tmp=$(mktemp -d)
  git show 8e5134d791dbb7f8edf0a279a4c774fdde5ed8ae:scripts/roadmap_history.py >"$tmp/before.py"
  git clone --local --quiet --no-checkout . "$tmp/repo"
  for rev in 8b17dfc8 bc50b0e3; do
    git -C "$tmp/repo" switch --quiet --detach "$rev"
    uv run --locked python -m scripts.roadmap_history_probe "$tmp/before.py" "$tmp/repo"
  done
  for rev in bc50b0e3 8b17dfc8; do
    git -C "$tmp/repo" switch --quiet --detach "$rev"
    uv run --locked python -m scripts.roadmap_history_probe "$tmp/before.py" "$tmp/repo" --reverse
  done
)
```
