# QMTL 기여 방법

구현을 시작하거나 재개할 때는 [구현 로드맵](docs/ko/roadmap.md)에서 단계별 목표와 관련 이슈를 확인합니다.

[개발 지침](AGENTS.md)과 [설계 지도](docs/ko/index.md)를 먼저 읽습니다. 설계 변경은 관측 가능한 차이를 한 가지 사례로 설명합니다. 영향을 받는 소비자, 변경 전후 입력과 기대 결과, 실패 후 복구 조건을 명시합니다.

## 문서 변경

1. [결정 기록](docs/ko/design/README.md)에서 제안, 채택 범위, 아직 검증할 질문을 구분합니다. 공개 동작의 정본 한 곳을 수정하고 다른 문서에서는 상대 링크로 참조합니다.
2. 같은 경로의 영어 번역과 [탐색 목록](mkdocs.yml)을 맞춥니다. 제목 구조와 링크 대상을 유지합니다. 운영 자료와 테스트 데이터는 문서 트리 밖에서 관리합니다.
3. 규칙을 옮길 때는 기존 Concept ID를 유지하고 [구현 추적표](docs/ko/architecture/implementation_traceability.md)의 출처를 바꿉니다. 설계 판본을 변경할 때는 [버전 목록](contracts/architecture.toml)을 함께 갱신합니다. 구현과 시험의 증거가 생기면 실제 경로를 연결합니다.

## 계약 사례

[계약 검증 자료](contracts/README.md)에서 영향을 받는 사례를 고릅니다. 입력 사건과 독립 기대값을 별도 필드에 기록합니다. 관측한 출력으로 기대값을 자동 갱신하지 않습니다. 새 연산을 제안하면 정상 사례와 그 제안이 실패할 수 있는 경계 사례를 함께 적습니다.

## Haskell 개발 환경

LiquidHaskell과 Haskell Language Server의 호환성을 위해 [Cabal 프로젝트](cabal.project)에서 GHC 9.14.1을 선택합니다. GHCup을 사용한다면 `ghcup install ghc 9.14.1 --no-set`으로 전역 기본값을 유지하면서 설치할 수 있습니다.

저장소 루트에서 `cabal path --compiler-info`로 프로젝트의 컴파일러를 확인합니다. 셸에서 직접 실행한 `ghc`는 전역 설정을 따릅니다.

아직 Haskell 패키지가 없는 단계에서는 Cabal의 패키지 환경이 비어 있습니다. GHC에 포함된 라이브러리만 쓰는 단일 파일은 `cabal exec -- ghc -package-env - -fno-code Example.hs`로 검사합니다.

## 로컬 확인

Python 3.11과 `uv`가 있는 새 체크아웃에서 아래 명령을 실행합니다. 첫 실행 시 [잠금 파일](uv.lock)에 기록된 검증 도구를 설치합니다.

```sh
bash scripts/run_ci_local.sh
```

[CI](.github/workflows/ci.yml)도 같은 명령으로 문서 링크, 판본과 추적표, 번역 구조, 검증 도구와 계약 사례, 한영 사이트의 엄격한 빌드를 확인합니다. 개별 검사는 [실행 스크립트](scripts/run_ci_local.sh)에서 확인합니다. 의존성을 변경할 때는 `uv lock`으로 잠금 파일을 갱신합니다.

검토 요청에는 확인한 결과와 미검증 범위를 밝힙니다. 구현이 생기면 같은 입력에서 실제 동작과 기대값을 대조하고 최초로 달라진 사건을 기록합니다. 성능과 실행 동등성은 [실행 시험](docs/ko/verification/replay.md)에서 별도로 판정합니다.
