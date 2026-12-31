# 구현과 검증 기록

[로드맵](../roadmap.md)은 완료 조건, [추적표](../architecture/implementation_traceability.md)는 규칙별 코드와 시험을 안내한다. 아래 결과는 각 단계에서 확인한 범위다. 실제 통합 여부는 [next 대상 PR](https://github.com/hyophyop/qmtl/pulls?q=is%3Apr+base%3Anext)에서 확인한다.

[설계 대조표](design_audit.md)에서 M47~M56의 구현 누락과 검증 과제를 구분한다.

과거 이력과 네트워크 없이도 `uv run --locked python -m scripts.roadmap_status --design-only --audit`로 [설계 대조](design_audit.md)를 확인한다. [보관본](https://github.com/hyophyop/qmtl/blob/next/verification/m46-design-audit/initial.json)은 [M46](https://github.com/hyophyop/qmtl/commit/d4c2fd54c30bc8ded93f80bd25535c74981d23f7)의 `partial` 42개에 [착수 당시](https://github.com/hyophyop/qmtl/commit/28360ea080e8af706b7987cfbd26b29639917303)의 판정·단계·이슈·설계 문서·코드 경로를 연결한다. 두 언어가 함께 바뀌어도 이 연결이 달라지면 집계를 중단한다. [대조 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_audit.json)에서 행 순서와 설명은 바꿀 수 있다. [#2258](https://github.com/hyophyop/qmtl/issues/2258)의 정정은 최초 판정을 보존한다. 현재 상태는 체크아웃한 추적표만 따른다.

## 작업 재개

이 저장소의 기본 브랜치와 차세대 기준 브랜치는 다르다. `next` 또는 그 구현 브랜치에서 시작한다. 아래 읽기 전용 조회는 두 언어 로드맵의 배정과 GitHub를 대조한다. 열린 이슈, 닫힌 이슈의 남은 항목, PR별 미해결 리뷰, 마일스톤과 문서의 차이를 함께 확인한다. `--json`에는 이미 끝난 이슈의 최근 댓글과 병합 커밋 전체 번호도 있다. 이슈 상태가 바뀌어도 당시 측정 결과는 각 단계의 커밋에 남는다.

`uv run --locked python -m scripts.roadmap_status --design-only`로 현재 체크아웃의 두 언어 추적표와 참조 경로를 검증하고 상태별 규칙 ID를 확인한다. GitHub 조회 없이 실행할 수 있다. 마일스톤 완료와 설계의 지원 범위는 별도로 확인한다.

```sh
git status --short --branch
git fetch origin next codex/next-core
uv run --locked python -m scripts.roadmap_status
git ls-remote --heads origin 'codex/m*'
gh run list --limit 10
git log --left-right --oneline origin/next...origin/codex/next-core
gh pr list --base next --state all --limit 10
gh issue list --state open --limit 100 --json number,title,milestone
gh run list --branch codex/next-core --limit 5
bash scripts/run_ci_local.sh
```

[개발 환경](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 먼저 준비한다. 이전 실행의 결과를 새 빌드의 보장으로 쓰지 않는다.

### 통합 이력 판정

[M40](../roadmap.md#m40)의 [이력 조회와 재현 방법](roadmap_history.md)에서 판정 예시를 확인한다. [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_history.json)는 아래 규칙을 따른다.

- 한국어와 영어의 단계별 통합 이력에서 같은 단계가 가리키는 PR, 병합 커밋과 각 언어의 검증 문서를 대조한다. 두 문서는 같은 상대 경로에 있어야 한다. 각 단계의 근거는 해당 마일스톤에서 `codex/next-core`를 `next`에 병합한 PR이다. 표시한 번호와 짧은 커밋 ID도 링크와 일치해야 한다.
- 열린 단계에 아직 병합이 없으면 진행 중이다. 병합 직후 기록이 없으면 기록 대기, 닫힌 단계의 누락·중복·불일치는 확인할 차이로 표시한다. 하나라도 어긋나면 해당 단계와 원인을 텍스트와 JSON에 함께 남긴다. PR과 이슈 상태, CI, 설계의 검증 범위는 각자 확인한다.
- 병합 커밋이 로컬 `HEAD`, GitHub의 `next`, `codex/next-core`에서 도달 가능한지 각각 판정한다. 병합 커밋 자체도 포함한다. 완전한 이력에서 찾지 못하면 미포함, 내려받지 않은 끝점이나 얕은 복제의 경계 너머처럼 판정 근거가 부족하면 미확인이다. Git 이력이 없는 압축본에서도 문서와 PR을 대조한다. 작업 파일의 변경분이 검증됐다는 뜻은 아니다.
- GitHub 마일스톤 제목의 공백으로 구분한 첫 단어가 `M`과 1 이상의 십진수(앞자리 0 제외)로 이루어지면 단계 표기로 읽는다. 단계와 마일스톤 번호의 조합이 로컬 로드맵에 없으면 열린 이슈가 없어도 번호, 단계와 상태를 함께 표시한다. 상세 대조는 해당 단계를 포함한 최신 로드맵에서 수행한다.
- GitHub 상태는 한 번 조회한다. 브랜치를 바꾸거나 원격 Git 객체를 내려받지 않는다. 최신 이력이 필요하면 위의 `git fetch` 후 다시 확인한다.
- [리뷰 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_reviews.json)처럼 상태를 읽을 때 남아 있던 리뷰의 첫 댓글 링크만 모아 조회한다. 판정은 첫 응답을 기준으로 한다. 미해결 항목이 없으면 추가로 조회하지 않는다.
- 리뷰 ID와 PR을 모두 대조한다. 링크를 읽는 사이에 리뷰가 해결됐거나 다른 PR을 가리키거나 댓글을 읽지 못하면 원래 PR 주소를 유지한다. `unresolved`에 항목별로 한 건씩 원래 순서로 남기고, 상세 링크를 얻지 못한 항목이 있으면 `unlinked`에 그 수를 표시한다.
- 상태 조회가 실패하거나 목록이 일부만 있으면 결과를 출력하지 않고 실패로 종료한다. 상세 링크만 얻지 못했다면 상태와 원래 PR을 계속 보여 준다. 횟수 제한이나 연결 문제는 복구한 뒤 다시 확인한다.

### 단계별 통합 이력

| 단계 | `next`에 병합한 PR | 병합 커밋 | 검증 기록 |
| --- | --- | --- | --- |
| M1 | [#2132](https://github.com/hyophyop/qmtl/pull/2132) | [1cd3bab6](https://github.com/hyophyop/qmtl/commit/1cd3bab6e05d7df5580be954dce141e0556a3032) | [완료 봉과 검증 비용](assurance.md) |
| M2 | [#2133](https://github.com/hyophyop/qmtl/pull/2133) | [79b25437](https://github.com/hyophyop/qmtl/commit/79b2543783e5e3ce7c1869c8762c5cb57eded646) | [두 실행 모드](services.md) |
| M3 | [#2134](https://github.com/hyophyop/qmtl/pull/2134) | [26c588a0](https://github.com/hyophyop/qmtl/commit/26c588a04b331bc75605d4a416fdc3caa75f3ed1) | [두 DAG와 복구](../contracts/first_run.md) |
| M4 | [#2135](https://github.com/hyophyop/qmtl/pull/2135) | [31d0532a](https://github.com/hyophyop/qmtl/commit/31d0532a3ed8647a9562b51bcfce3cab38d46f32) | [저장과 인계](services.md) |
| M5 | [#2136](https://github.com/hyophyop/qmtl/pull/2136) | [276cfb1a](https://github.com/hyophyop/qmtl/commit/276cfb1a03346feee1f628afe948bfa2067c6011) | [기한과 배치](latency.md) |
| M6 | [#2138](https://github.com/hyophyop/qmtl/pull/2138) | [b69f8f60](https://github.com/hyophyop/qmtl/commit/b69f8f60875bac2e01b169100a133881ac3c5920) | [월드 원장과 여섯 가설](campaign.md) |
| M7 | [#2151](https://github.com/hyophyop/qmtl/pull/2151) | [fc497900](https://github.com/hyophyop/qmtl/commit/fc497900a21e7e6b2b736f8ee44f324ef6ab45ac) | [설치와 대사](product.md) |
| M8 | [#2164](https://github.com/hyophyop/qmtl/pull/2164) | [e14a7809](https://github.com/hyophyop/qmtl/commit/e14a7809c7e585755c3b20f497b4b42b347f8ea8) | [평가와 복구](consistency.md) |
| M9 | [#2165](https://github.com/hyophyop/qmtl/pull/2165) | [2959774c](https://github.com/hyophyop/qmtl/commit/2959774c9fe82e9a9ae11a44b4e7c18328ba82a4) | [전송 지연과 복구](dispatch.md) |
| M10 | [#2166](https://github.com/hyophyop/qmtl/pull/2166) | [95b02ca3](https://github.com/hyophyop/qmtl/commit/95b02ca39e9a8484b9ddf871d65e46c0b9f35432) | [공개 시세 수신과 판단 복구](receiver.md) |
| M11 | [#2175](https://github.com/hyophyop/qmtl/pull/2175) | [ae9a0e7d](https://github.com/hyophyop/qmtl/commit/ae9a0e7d8d0848e109752d554121a3b60eff5ad0) | [경로 세대와 전송 지연](network_measurements.md) |
| M12 | [#2176](https://github.com/hyophyop/qmtl/pull/2176) | [878ae111](https://github.com/hyophyop/qmtl/commit/878ae11113b1719d98e2fff08251fb12acd6fa96) | [모의 송신과 미확정 예약](send_paths.md) |
| M13 | [#2177](https://github.com/hyophyop/qmtl/pull/2177) | [7fb35944](https://github.com/hyophyop/qmtl/commit/7fb3594425408b70ede064b24d3bcffbc2976755) | [채널과 경로 선택](path_experiments.md) |
| M14 | [#2186](https://github.com/hyophyop/qmtl/pull/2186) | [6ddc829f](https://github.com/hyophyop/qmtl/commit/6ddc829f888905c91e3137bc7d4ad040bea9a5d5) | [호가 세션과 접수 순서](dispatch_ordering.md) |
| M15 | [#2187](https://github.com/hyophyop/qmtl/pull/2187) | [6ff6b535](https://github.com/hyophyop/qmtl/commit/6ff6b5353fd2c590c8daca306b6e653275a3e7ee) | [기록 월드 제출과 요청 복구](world_submission.md) |
| M16 | [#2188](https://github.com/hyophyop/qmtl/pull/2188) | [69334190](https://github.com/hyophyop/qmtl/commit/69334190d5dae832f3308d1514ffbd5d42d87d63) | [전략 조합과 전용 상태 복구](composition.md) |
| M17 | [#2189](https://github.com/hyophyop/qmtl/pull/2189) | [cc2e4cfc](https://github.com/hyophyop/qmtl/commit/cc2e4cfc361c64acf78009bdcd18f13781e856e9) | [등록 연산과 사건 처리기](operations.md) |
| M18 | [#2192](https://github.com/hyophyop/qmtl/pull/2192) | [fca746e3](https://github.com/hyophyop/qmtl/commit/fca746e3c6a37e994a99bab67218aaf6d1948ac4) | [월드 기능과 두 시장의 심사](market_review.md) |
| M19 | [#2193](https://github.com/hyophyop/qmtl/pull/2193) | [ad2b974c](https://github.com/hyophyop/qmtl/commit/ad2b974c541b2ecd48c3c972c16abd5b589dae63) | [완료 봉·두 시장·외부 신호 편집](event_rules.md) |
| M20 | [#2196](https://github.com/hyophyop/qmtl/pull/2196) | [744f40ad](https://github.com/hyophyop/qmtl/commit/744f40ad97858b09707947896d747a1d5b88c494) | [호가·체결 판단과 만료 시 상태 복구](reactions.md) |
| M21 | [#2198](https://github.com/hyophyop/qmtl/pull/2198) | [7c0265d2](https://github.com/hyophyop/qmtl/commit/7c0265d2f1e890583755b76a551f66688d8d7435) | [이름 있는 입력과 매개변수로 전략 조합](named_inputs.md) |
| M22 | [#2200](https://github.com/hyophyop/qmtl/pull/2200) | [4708e3d6](https://github.com/hyophyop/qmtl/commit/4708e3d67dea3514c6a345fc5dbc805d83b3b939) | [한 사건 안에서 같은 등록 계산 공유](call_sharing.md) |
| M23 | [#2203](https://github.com/hyophyop/qmtl/pull/2203) | [768196c8](https://github.com/hyophyop/qmtl/commit/768196c822ea13a85ba8eb7966a35941ecd94c20) | [허용한 나이 안에서 완료 봉 선택](bar_age.md) |
| M24 | [#2205](https://github.com/hyophyop/qmtl/pull/2205) | [ecc67cd7](https://github.com/hyophyop/qmtl/commit/ecc67cd751337a132ab3f779f57d6f5e65ea2500) | [저장한 전략의 전용 상태와 출력 편집](state_edit.md) |
| M25 | [#2207](https://github.com/hyophyop/qmtl/pull/2207) | [d823396b](https://github.com/hyophyop/qmtl/commit/d823396bcdb7db57367915adf30634ef2536878d) | [전략에 필요한 기능과 최초 사용 위치](feature_sites.md) |
| M26 | [#2210](https://github.com/hyophyop/qmtl/pull/2210) | [f489f3cf](https://github.com/hyophyop/qmtl/commit/f489f3cf441bb5e91f85d6fb44926ac598bac491) | [같은 기록에서 두 실행의 최초 차이 확인](trace_comparison.md) |
| M27 | [#2214](https://github.com/hyophyop/qmtl/pull/2214) | [784ef47d](https://github.com/hyophyop/qmtl/commit/784ef47d29c119b2d7243da1e637511d3ca72aaf) | [누락 사유를 받는 선택형 입력](optional_input.md) |
| M28 | [#2216](https://github.com/hyophyop/qmtl/pull/2216) | [c6304141](https://github.com/hyophyop/qmtl/commit/c6304141c55636013624ea25e138b9893abb35b6) | [첫 판단과 입력·명령 보류](first_result.md) |
| M29 | [#2219](https://github.com/hyophyop/qmtl/pull/2219) | [8e46f01e](https://github.com/hyophyop/qmtl/commit/8e46f01e73d3850f34d727662595a2a6bcdda793) | [불확실한 요청의 접수증 복구](request_recovery.md) |
| M30 | [#2224](https://github.com/hyophyop/qmtl/pull/2224) | [c69528c7](https://github.com/hyophyop/qmtl/commit/c69528c797dafa8c2fd08325e0062a5e56304075) | [접수한 실행에 한정한 조회와 재개](accepted_run.md) |
| M31 | [#2225](https://github.com/hyophyop/qmtl/pull/2225) | [f2d8c10e](https://github.com/hyophyop/qmtl/commit/f2d8c10e4c66c643b862d3a7b89a0fbfc7b8315b) | [세션을 닫은 뒤 원래 실행 다시 열기](run_reference.md) |
| M32 | [#2226](https://github.com/hyophyop/qmtl/pull/2226) | [7fc5fd2a](https://github.com/hyophyop/qmtl/commit/7fc5fd2a60f3ac4d004615832abb8afe732bef89) | [설치한 클라이언트의 전략 작성과 복구 검증](portable_authoring.md) |
| M33 | [#2227](https://github.com/hyophyop/qmtl/pull/2227) | [26121634](https://github.com/hyophyop/qmtl/commit/261216347af0d4ca577ad12606bf228250de2092) | [틱과 로트를 기억하는 전략 상태](amount_state.md) |
| M34 | [#2228](https://github.com/hyophyop/qmtl/pull/2228) | [c35f1d04](https://github.com/hyophyop/qmtl/commit/c35f1d04d0bab9d1395af312729bb8f5ab620b8c) | [실행 대기의 기한과 조회 범위](wait_deadline.md) |
| M35 | [#2229](https://github.com/hyophyop/qmtl/pull/2229) | [40781a27](https://github.com/hyophyop/qmtl/commit/40781a27e82c2f2f22debbc4b3acc07d4d76ab0f) | [실행 단계와 완료 상태의 일관성](run_progress.md) |
| M36 | [#2230](https://github.com/hyophyop/qmtl/pull/2230) | [3b3daeb7](https://github.com/hyophyop/qmtl/commit/3b3daeb790fc55af7db4fca45f8df616e31da052) | [완료 봉과 두 시장 전략의 출력 재사용](event_outputs.md) |
| M37 | [#2231](https://github.com/hyophyop/qmtl/pull/2231) | [62d46bd0](https://github.com/hyophyop/qmtl/commit/62d46bd0046209be42ada2efed2bf7c4b0c2d7f6) | [전략의 시장 입력 교체와 왕복](market_roles.md) |
| M38 | [#2233](https://github.com/hyophyop/qmtl/pull/2233) | [0594f3a2](https://github.com/hyophyop/qmtl/commit/0594f3a25b3f075a89f4f450e6a87025cf05c06f) | [평가와 모사의 행별 명령 대조](run_commands.md) |
| M39 | [#2235](https://github.com/hyophyop/qmtl/pull/2235) | [c54b8f8a](https://github.com/hyophyop/qmtl/commit/c54b8f8a6cf9ee79233919463c02df0fb0ac98c0) | [전략 작성 가이드를 처음부터 실행하기](authoring_guide.md) |
| M40 | [#2236](https://github.com/hyophyop/qmtl/pull/2236) | [2ca83bde](https://github.com/hyophyop/qmtl/commit/2ca83bdecf483ee590cfabd18ccb12c251b670d8) | [작업 재개 시 통합 이력 대조](roadmap_history.md) |
| M41 | [#2237](https://github.com/hyophyop/qmtl/pull/2237) | [c9de8712](https://github.com/hyophyop/qmtl/commit/c9de871237d5fe887999f338b13acb0c73fa840e) | [등록 연산의 이름과 계산 의미 대조](operation_bindings.md) |
| M42 | [#2240](https://github.com/hyophyop/qmtl/pull/2240) | [c92e7e5e](https://github.com/hyophyop/qmtl/commit/c92e7e5e1995426554c25313c1f41fdf449ec43e) | [로드맵 조회 비용과 미해결 리뷰 복구](roadmap_reviews.md) |
| M43 | [#2242](https://github.com/hyophyop/qmtl/pull/2242) | [981c49d1](https://github.com/hyophyop/qmtl/commit/981c49d116f4cdd9703aa37fc3aeb5a14dd45f6a) | [실행 결과의 모든 행과 전용 상태 대조](run_rows.md) |
| M44 | [#2244](https://github.com/hyophyop/qmtl/pull/2244) | [832dce5a](https://github.com/hyophyop/qmtl/commit/832dce5a32fe52f4ea98aa6e3e5fbd56a75da9f2) | [기록 비교에서 전용 상태의 판본과 초기값 확인](comparison_state.md) |
| M45 | [#2245](https://github.com/hyophyop/qmtl/pull/2245) | [e656562e](https://github.com/hyophyop/qmtl/commit/e656562ed5162c578285faaa8a51fd6c554c3db3) | [실행 요약의 첫 시도와 관측 구간 대조](summary_observations.md) |
| M46 | [#2247](https://github.com/hyophyop/qmtl/pull/2247) | [752df6e0](https://github.com/hyophyop/qmtl/commit/752df6e04bb6aefc0faca4532a9da0083fdcabf5) | [기록 심사 요약과 계정 원장 대조](recording_summary.md) |
| M47 | [#2269](https://github.com/hyophyop/qmtl/pull/2269) | [ba5f46d8](https://github.com/hyophyop/qmtl/commit/ba5f46d8c9cf57287a3c2d8009d1b6ac75b97977) | [예측 입력과 판단의 인과성](design_results.md) |
| M48 | [#2270](https://github.com/hyophyop/qmtl/pull/2270) | [e3adf021](https://github.com/hyophyop/qmtl/commit/e3adf021928c9a1b5d98453880ea0ee3a456f4a0) | [부호 있는 목표와 슬롯별 주문 계획](design_results.md) |
| M49 | [#2271](https://github.com/hyophyop/qmtl/pull/2271) | [c7689f74](https://github.com/hyophyop/qmtl/commit/c7689f7448b0830c731e482ba70f08b06e70b9aa) | [동적 입력과 여러 원천의 이력 인계](design_results.md) |
| M50 | [#2272](https://github.com/hyophyop/qmtl/pull/2272) | [ea4786aa](https://github.com/hyophyop/qmtl/commit/ea4786aa7ac6e6d5a442957f322b9fbd0abb037a) | [소비자별 계산 공유와 배치 전환](design_results.md) |
| M51 | [#2275](https://github.com/hyophyop/qmtl/pull/2275) | [ba94c32e](https://github.com/hyophyop/qmtl/commit/ba94c32eae0230e434b3554dc20ede07ee9fefba) | [계정 자원 예약과 실행 경계](design_results.md) |
| M52 | [#2276](https://github.com/hyophyop/qmtl/pull/2276) | [a0d8f891](https://github.com/hyophyop/qmtl/commit/a0d8f891e755eacbed07f012f0d33964f7743eca) | [연속 배분과 전략별 성과 대사](design_results.md) |
| M53 | [#2278](https://github.com/hyophyop/qmtl/pull/2278) | [ce91bc48](https://github.com/hyophyop/qmtl/commit/ce91bc48bc690e9d19e04e454d0abba3c6b72618) | [거래·증분 호가 복구와 경로 교체](design_results.md) |
| M54 | [#2279](https://github.com/hyophyop/qmtl/pull/2279) | [0ab8e8c0](https://github.com/hyophyop/qmtl/commit/0ab8e8c06b05dadd3e6ecff15d1261a00d392c91) | [두 시장의 완료 봉과 조합 전략](design_results.md) |
| M55 | [#2281](https://github.com/hyophyop/qmtl/pull/2281) | [117b2de2](https://github.com/hyophyop/qmtl/commit/117b2de281a61653c9efa236ac0f62acf7d6f8c2) | [월드 재평가와 승인 범위](design_results.md) |
| M56 | [#2282](https://github.com/hyophyop/qmtl/pull/2282) | [ddb6584f](https://github.com/hyophyop/qmtl/commit/ddb6584f29f087f4494b6a37ba26a1de41a5fb14) | [월드 전 과정과 설치판 복구 검증](design_results.md) |

M5의 병합 커밋은 [`7aea7287`의 두 번째 부모](https://github.com/hyophyop/qmtl/commit/7aea728700210da682e801857a7e20946fd219c5)다. 전체 Git 이력에서 `git merge-base --is-ancestor 276cfb1a origin/next`의 종료 코드가 0이면 포함된 것이다. `--first-parent`만 보면 이 PR을 놓칠 수 있다.

M7에서는 [제품 검토](product.md)의 측정 커밋과 [마일스톤의 통합 PR](https://github.com/hyophyop/qmtl/milestone/12)을 구분한다. 재개 명령의 `--json` 결과에서 `stages`의 M7을 찾아 `pulls`의 `merge`와 `unresolved`, `issues`의 `unchecked`를 확인한다. 병합 전에는 `merge`가 `null`이다. [#2131](https://github.com/hyophyop/qmtl/issues/2131)에는 검토 중 발견한 공백과 재검증 근거가 있다.

## M1 · 코어와 시간

입력과 [변경 영향 표본](https://github.com/hyophyop/qmtl/blob/6d1d4fb6/contracts/d3-impact.json)을 6d1d4fb6에 고정했다. 코어 fbc3276a의 [시간 선택](../architecture/time.md)과 관측 타입을 시험했다. D3 승인은 [결정 기록](../design/README.md), 계산 재사용과 SDK 영향은 [그래프](../architecture/computation.md)와 [전략 선언](../architecture/sdk.md)에서 추적한다.

| 실행 | 관측 결과와 한계 |
| --- | --- |
| `cabal test contracts --test-show-details=direct` | 50ms와 1초 표본 각각 20/20. 7번 공백·역전·중복, 재시작, 12·13 중첩, 14번 누락과 내용 충돌을 구분했다. 고정한 Q41에 Q42의 같은 5틱을 붙이면 거부한다. 전송 전 검사는 거부 조건만 확인했다. |
| D3 | 6개 고정 시점 × 두 정책, 추가 13개 사례와 시드 2125의 속성 시험 2 × 2,500건이 통과했다. 수신 누락과 미확정은 별도 사유다. 휴장은 주어진 달력으로 시험했다. 실제 달력 공급자의 정확성은 범위 밖이다. |
| `uv run --locked python scripts/replay_history.py` | Git 전체 이력이 필요하다. 1fd37df7의 Kafka 시각 변환·캐시·skip 분기를 분리 실행했다. 시각 1700000000000ms에 1번을 적용한 뒤 50ms 후 2번에서 처음 갈렸다. 이전 분기 1/20, 현재 20/20. 1초 간격은 양쪽 20/20이다. 매 사건 판단에 초 단위 결측 규칙을 쓰지 않기로 한 의도적 변경이다. |
| `bash scripts/check_language.sh` | [언어 대조군](assurance.md)을 GHC·Rust에서 다시 컴파일했다. 정상 코어 입력은 허용하고 다른 입력 표지를 직접 또는 `coerce`로 혼합한 두 사례는 거부했다. 외부에서 온 결과는 실행 중 원천·내용·빌드·포트·버전을 확인한다. |

### 검증 수단의 비용과 발견한 반례

2026-12-26 macOS arm64, GHC 9.14.1, LiquidHaskell 0.9.14.1.2, Z3 5.5.0, rustc 1.100.1에서 실행했다. `uv run --locked python scripts/check_d3.py`는 원본 소스를 임시 경로에 복사해 명세와 구현을 각각 변형한다. 각 검사에 30초를 부여하고 시간 초과와 진단 불일치는 검사 실패로 남긴다.

| 구분 | 첫 시도 | 피드백 반영 |
| --- | --- | --- |
| Python과 같은 입력의 Haskell 속성 대조 | 1,066개 입력에서 각각 4/5 검출, 잘못된 통과 1/5. 수신 무시·미적용 허용·상한 미포함·항상 거부를 검출했다. | 86,400,000ms에서만 거부하는 삽입 오류의 반례를 한 건 더 주면 5/5다. 두 언어의 후보 함수는 다르다. |
| 같은 Haskell 함수에 정제 조건 추가 | GHC가 허용한 위 구현 오류 5/5를 거부했다. 정상 함수는 통과했다. | 적격 조건의 양방향 함의와 두 후보의 최댓값 검사를 유지한다. 달력 구성·입력 변환·목록 순회·외부 사실·실행 시간은 이 증명에 포함되지 않는다. |
| 약한 명세와 공허한 전제 | 잘못된 두 명세 모두 정상 구현에서 `SAFE`였다. 함수 내부 검사만으로 놓친 비율은 2/2다. | 호출부에서 62,001ms의 만료와 62,000ms의 허용을 독립적으로 요구한다. 정상 명세는 통과하고 두 변형은 거부된다. |

첫 실행 8개 빌드의 합계는 Python 후보 계산 0.0017초, GHC 빌드 8.42초, Haskell 프로세스 실행·입출력 3.85초, 플러그인 재검사 48.21초였다. 서로 다른 구간이라 언어별 처리량 비교에 쓰지 않는다. 도구는 이미 설치돼 있었고 초기 적격·최댓값 명세는 첫 검사에서 통과했다. 이후 호출부 증인 두 개를 추가했다. 컴파일 진단 도구의 빈 표준 출력 처리 한 건도 수정했다. 의존성 설치와 사람의 작성·검토 시간은 따로 측정하지 않았다. 이 결과로 전체 코어에 증명을 확대하지 않는다.

### 변경 영향과 문서 이동

`uv run --locked python -m scripts.check_d3_impact`는 미리 고정한 재검토 14개와 대조군 10개에서 상한 미포함을 가정한다. 직접 링크는 누락 10·과잉 2(0.71ms), 규칙의 코드·시험과 번역을 더하면 누락 2·과잉 4(10.3ms)였다. SDK와 검증 방법의 영향은 수동으로 보완했다. 같은 작성자가 고정한 표본이고 사람의 검토 속도나 독립 검토자 간 일치도를 측정하지 않았다. 첫 차이는 추가 사례 2번이다. 직전 사례는 같은 시각의 기본 미준비다. 62초 대체에서 실제 코어와 승인 조건은 A, 미포함 변형은 미준비다. 달라지는 사례는 2·9·13이다.

과거 NodeID 산식과 정렬한 의존성만으로 명명된 포트와 입력 권한을 복원할 수 없다. 기존 DAG·NodeID 안내는 [계산의 다섯 식별 기준](../architecture/computation.md)으로, 자동화와 워크플로 안내는 [제품 생애주기](../contracts/core_loop.md)로 연결한다. 초안·보관 경로와 이전 완료 표시를 지원 근거에서 제외한다. [체결의 두 반영 경로](../architecture/architecture.md)에서 수수료 정정은 [원장과 귀속](../architecture/portfolio.md)을, 시장 간 동시각 순서 변경은 관측과 전략 전이·[재생 추적](replay.md)을 다시 확인한다.

## M2 · 데이터 서비스와 두 모드

[서비스 시험과 설정](services.md)은 독립 입력 c621071d와 구현 624f32e1에서 출발한다. [#2107](https://github.com/hyophyop/qmtl/issues/2107)과 [#2109](https://github.com/hyophyop/qmtl/issues/2109)는 동일 호스트의 두 모드에서 검증했다. macOS arm64, Python 3.11, JDK 26, QuestDB 9.4.3에서 서비스 시험 5개가 통과했다. 저장 12번 지연 중 발행 13·연속 11, 보충 뒤 고정 이력 13, 중첩 2, 스프레드 20·평균 18을 관측했다. 응답을 읽지 않고 연결을 끊은 뒤 Gateway를 강제 재시작해 같은 접수와 구독 한 건을 확인했다. 접근 거부, 이벤트·월드·저장 중단, 기동 실패의 정리도 검사했다.

## M3 · 설치한 두 SDK에서 첫 실행과 복구

[설치와 예제](../getting_started.md) 및 `bash scripts/check_install.sh`를 사용한다. 구현 42b887b4에서 [첫 실행](../contracts/first_run.md)의 독립 입력을 대조했다. 2026-12-26 macOS 26.5.2 arm64, Python 3.11.18, Java 26, rustc 1.100.1, 디버그 빌드 한 번의 경과 시간이다. 휠과 Cargo 패키지 생성, 도구 설치와 의존성 다운로드는 구간 밖이다. 동일한 설치를 공유한 뒤 SDK별 새 프로젝트에서 순차 실행했다.

| 측정 구간 | Python | Rust |
| --- | --- | --- |
| 휠 설치와 Rust 클라이언트 준비 | 빈 가상환경 생성과 휠 설치 0.68초 | 같은 런타임에 추가로 새 대상 디렉터리에서 오프라인 빌드와 복사 18.69초 |
| 클라이언트 기동 직후부터 첫 평균 조회까지 | 5.72초 | 6.14초 |
| 첫 거부 요청부터 원인과 다음 조치 수신까지 | 2.34ms | 7.45ms |
| 연속 피드 이력 경계와 최종 적용 위치 | 5 → 20 | 6 → 20 |

설치부터의 누적 시간은 51e3bbd2의 SDK를 새 경로 두 곳에 따로 설치해 한 번씩 재었다. `bash scripts/check_install.sh`와 `uv run --locked python scripts/build_research_wheel.py`로 패키지를 준비한 뒤 `uv run --locked python -m scripts.time_first_run`을 실행한다. 이 측정 중 별도 CI도 진행했다.

| 독립 설치 시작부터 | 설치 완료 | 첫 평균 | 첫 승격 거부 원인 |
| --- | ---: | ---: | ---: |
| Python | 0.435초 | 7.276초 | 7.281초 |
| Rust와 공통 런타임 | 25.087초 | 32.936초 | 32.949초 |

별도 소스 사본에서 안내 명령으로 모듈 해시 확인, 커널·휠 빌드와 Cargo 설치, 양쪽 `demo`·`lookup`·`resume`의 접수와 결과 일치도 확인했다. 설치 뒤 필요한 실행 환경은 Python과 Java 두 개다. 로컬 주소·권한·백필의 수동 설정은 0개다. 코드를 가져와 빌드하는 데 드는 시간은 위 누적값에서 제외했다. Rust 설치에는 패키지를 컴파일하는 시간이 포함된다.

안내형 두 제출은 양쪽 모두 고정 이력 13, 중복 12·13, 스프레드 20과 평균 18이다. 14번 평균은 3틱이다. 12번 저장 지연 중 X를 고정한 뒤 실제 HTTP 응답 유실, Gateway 재시작, 동일 태그 후보 추가와 재시도를 겹쳤다. 원래 요청·실행·X를 복원했고 구독은 한 건이다. 14번 누락 뒤 확인 13에서 DAG Manager를 중단하고 읽기를 철회했다. 재기동해도 13에서 멈추며 권한 복원 후 20에 도달했다. 다른 흐름에서 13번 내용 충돌, 미발견·모호성, 지원하지 않는 IR, 이벤트 서비스 중단과 복구를 확인했다.

두 SDK에서 기동 도중과 기동 후 취소를 검사했다. 양 SDK 각각의 비동기 세션 두 개에서 한쪽의 종료·재개 후 다른 세션과 호출자 루프가 유지됐다. 운영자 서비스에 Python으로 제출하고 Rust로 재접속해 같은 결과와 유지된 다섯 프로세스를 확인했다. 시험용 `--control`은 소유자 전용 디렉터리의 로컬 소켓을 명시할 때만 열리며 일반 Gateway 자격으로 장애를 주입할 수 없다.

초기 Linux 브랜치 검사에서 Rust의 연속 구독 경계가 20 미만이라는 가정이 실패했다. 이력 준비와 실행 부하는 호스트마다 다르다. 자연 경계와 경과 시간을 기록하며, 별도로 발행을 멈추지 않고 QuestDB 기록만 6번 이후 지연시킨다. 발행 8번 이상에서 구독해 이력 1~6, 전달 5~20을 확인한다. 발행 20·저장 6을 관측한 뒤 지연을 풀고 새 독자의 이력 경계 20도 검사한다.

이 결과는 표본과 설치 환경에 한정한다. 전략별 처리 기한·호스트 유실·실전 권한을 판정하지 않는다. M4는 [#2110](https://github.com/hyophyop/qmtl/issues/2110)의 네 조합 전체와 외부 연결, 저장과 소유 세대의 복원을 확인한다.

## M4 · 발행부터 소비자 확인까지

M1~M3의 구현은 [#2132](https://github.com/hyophyop/qmtl/pull/2132)·[#2133](https://github.com/hyophyop/qmtl/pull/2133)·[#2134](https://github.com/hyophyop/qmtl/pull/2134)로 `next`에 통합했다. M4는 51e7429b의 기대값에 서비스 26fe648c와 설치 시험 b3b5324e를 대조했다. [절차와 소유 경계](services.md)를 준비하고 다음 명령을 실행한다. [관측 시각과 대조 결과](https://github.com/hyophyop/qmtl/blob/next/verification/m4-services.json)는 2026-12-26 macOS 26.5.2 arm64, Python 3.11.18, JDK 26, QuestDB 9.4.3, rustc 1.100.1 디버그 빌드에서 한 번씩 관측한 값이다. 다른 빌드와 일부 측정 구간이 겹쳤다.

```sh
set -e
bash scripts/check_install.sh > installed.log 2>&1
uv run --locked python -m scripts.check_guest > guest.log 2>&1
uv run --locked python -m scripts.service_record installed.log guest.log > service-record.json
```

| SDK | 배치 | 기동 ms | 재기동·대조 ms | 적용 후 중단 → 확인 20 ms | 할당 / 논리 크기 MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| Python | `pseudo-distributed` | 5149.79 | 4918.34 | 368.84 | 29.90 / 360.75 |
| Python | `distributed` | 6125.16 | 4467.82 | 354.28 | 28.90 / 360.78 |
| Rust | `pseudo-distributed` | 5752.68 | 5019.46 | 376.08 | 24.77 / 360.78 |
| Rust | `distributed` | 5912.74 | 5244.83 | 330.87 | 24.06 / 360.75 |
| Python | `pseudo-distributed` + volume | 4923.35 | 5223.49 | 358.09 | 75.64 / 410.95 |
| Rust | `pseudo-distributed` + volume | 5429.20 | 5340.96 | 358.33 | 71.54 / 410.91 |

기동은 운영자와 클라이언트를 열어 준비 응답을 받을 때까지다. 재기동은 두 접수·분석 결과·행별 증거를 다시 대조할 때까지다. 두 제출 직후 프로젝트의 할당 블록과 파일 길이를 합산했다. 설치 공용 파일은 제외했다. 전용 볼륨에는 실행 파일 사본이 들어 있다. 이 구성에서 Python·Rust 순으로 별도 경로 준비는 73·84ms, 백업 시작부터 새 경로에서 같은 입력과 적용을 확인하고 종료하기까지 6.84·5.76초였다. 한 번의 측정으로 성능 우위를 판단하지 않는다.

- 네 조합 모두 두 제출과 재기동, 중복, 내용 충돌·공백, 이전 세대 차단, 월드 거부·복구, 응답 유실과 고정 구독 복원을 통과했다. 호가 20건·평균 18건·실제 주문 0건이다. 13건 적용·확인 0에서 DAG Manager를 강제 종료한 뒤 기존 적용 시각을 보존해 확인 20까지 복원했다. 전용 볼륨에서도 같은 장애를 주입했다.
- 원시 시각은 `origin_ns`에 `relative`의 단계별 나노초를 더해 복원한다. `event_ms`는 표본 원문 시각이다. 연속 입력의 자연 경계는 Python 5·Rust 6이었다. 저장 지연 사례는 모두 6에서 인계하고 나중 독자는 이력 20을 읽었다. 모드별 주소와 생성한 ID만 기능 비교에서 대응시켰다. D1에는 행동 기한이 없다.
- TLS로 Linux 7.0.14-linuxkit aarch64 게스트에서 Mac의 서비스에 접속했다. 일시적인 클라이언트 컨테이너를 없애고 재접속해 같은 접수와 원문·효과를 대조하고 종료하는 데 Python 721ms·Rust 441ms가 걸렸다. 서비스 5개가 유지됐다. 잘못된 CA·프로젝트·인증·모드·지원 기능·주소에서 로컬을 시작하지 않았다.
- M3의 실제 스키마 1 자료 사본은 실행과 확인 20을 유지한 채 2로 전진했다. 새로 추가한 다섯 종류의 시각은 각각 0건이다. 구버전 기동을 거부했다. 별도 시험에서 철회 전 백업·변조본·미완료 인계·이전 자격을 거부하고 새 경로에서 원래 정책과 입력을 복원했다.
- 동일 물리 호스트의 연구용 서비스가 대상이다. 외부 주문 전송·호스트 유실·고가용성·실전 승인은 검증 범위 밖이다. [M5](../roadmap.md)는 ff998b54의 독립 전략·부하 사례에서 시작한다.

## M5 · 기록 실행과 전송 복구

[마일스톤 10](https://github.com/hyophyop/qmtl/milestone/10)은 [PR #2136](https://github.com/hyophyop/qmtl/pull/2136)으로 `276cfb1a`에 통합했다. 모든 전송 시험은 기록 전용이다.

- `41b7f7ec`에서 Python과 Rust가 각자 선언한 A·B·B1·M과 등록 계산을 설치한 패키지로 확인했다. `scripts/paper_checks.py`가 두 모드의 로컬·격리 프로세스에서 같은 IR을 재사용한다. SDK별 추가 언어 재작성은 0회다. 접수, 확정, 전파, 첫 기록, 대사의 중단과 철회를 따로 시험한다. 원래 명령이 없는 변경 전략에는 조건부 체결을 주입하지 않는다.
- `2df38c2a`의 [프로세스 시험](https://github.com/hyophyop/qmtl/blob/next/verification/m5-process.json)에서 원본 준비 도중 한 전제씩 바꿨다. 정상만 소비 1회, 11개 차단 사례는 모두 0회였다. 대기 시작부터 변경 적용, 준비 완료, 소비 또는 거부 확정까지의 누적 시간을 ns로 남긴다. 로컬 소켓에 339바이트 중 0·169·339바이트를 쓴 뒤 각각 SIGKILL을 보냈다. 중단 요청부터 종료·복원·재시도 확인까지가 각 행의 세 시각이다. 재고 0, 미확정 예약 10, 재발행 0회였다. 대기 후 재검사는 합성 시각이고 영속화와 소켓은 실제 경로다.
- `de74ca28`의 [송신 환경 유실](https://github.com/hyophyop/qmtl/blob/next/verification/m5-host.json)에서는 macOS arm64 기록 소유자와 Linux aarch64 송신 환경을 분리했다. 독립 소유자에 소비를 확정한 뒤 TLS로 기록용 명령을 보내고 응답 전 송신 컨테이너와 임시 파일시스템을 제거했다. 누적 시각은 확정·기록 수신·제거·원본 복원·대체 환경 확인 순이다. 이 1회는 마지막 확인까지 약 734ms였다. 지문, 원주문과 예약을 복원해 2세대로 넘겼다. 재발행은 없었고 옛 세대의 요청을 거부했다. 프로세스 범위 기록만으로는 송신 전 차단했다. 별도 물리 장비·리전 유실과 고가용성은 미검증이다.
- `2851d7e2`의 [채널 기록](https://github.com/hyophyop/qmtl/blob/next/verification/market_channels.json)은 8개 파일 114,612,189행을 대조한다. UTC 자정을 넘겨 마지막 호가 유효시간을 늘렸던 오류를 고쳐 7월 `quotes`의 차이가 19,739μs에서 0이 됐다. [관측 구간](replay.md)의 수집 시각 동률은 파일 순서로 유지한다. 두 거래소의 실제 적용 선후와 체결은 알 수 없다.

### 기록 재현

```sh
bash scripts/check_install.sh
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.strategy_cases > recording.json
uv run --locked python -m pytest -q -W error tests/runtime/test_{dispatch,paper,strategy,decisions}.py
uv run --locked python -m scripts.dispatch_trial --kernel "$QMTL_KERNEL"
uv run --locked python -m scripts.check_guest
uv run --locked python -m scripts.market_observations /tmp/qmtl-observed --fetch
```

### 체결 귀속과 지연 측정

[실행기 실측](latency.md)과 [기준](replay.md)을 함께 확인한다. `da18a672`에서 340개 요청 벡터, 17,160개 누적 전이, 837,590개 분할을 검증했다. 수량 증가와 미배분 감소가 일치하는 함수는 LiquidHaskell을 통과했고 차감을 뺀 변형은 실패했다. `54578bba`에서 B 철회 후 응답 유실과 2개 추가 체결을 주입했다. 분리·조건부 감축·전체 취소 모두 귀속 (5, 3), 예약 (3, 1)을 확정 전까지 지켰다. 전체 취소 후 A 재제출은 합성 시각 5→8의 공백과 우선순위 상실이 있었다. 실제 외부 효력은 미측정이다.

### 구독 변경과 생산권

[독립 기대값](https://github.com/hyophyop/qmtl/blob/3534511d/contracts/fixtures/subscription.json)을 고정했다. `tests/runtime/test_subscriptions.py`의 운영자 기록 시험에서 두 모드의 DAG Manager가 권한을 포함한 전체 스냅샷, 적용 위치, 구간 경계, 결과와 게시 세대를 같은 트랜잭션에 기록했다. X@3·Y@2의 합 벡터 [6,14]에서 X의 마지막 위치 2를 유지했다. X@3·Z@1의 첫 위치는 3·1이며 Z의 두 번째 값이 준비된 뒤 [12,22]가 됐다. 단일 추종 구독은 모호함을 표시했고 X 읽기 철회 후 고정 구독은 정지했다. 교체와 철회 직후 각 서비스 프로세스를 중단하고 재시작했다. 이전 요청 재전송은 권한을 되돌리지 못했고 7번째 기록 손실은 복원 거부로 드러났다.

같은 첫 위치를 두 클라이언트가 동시에 발행해도 A·B에 한 번씩 적용했다. A 이탈 뒤 B는 유지되고 마지막 구독자 이탈 시 확정 위치 2에서 수요 기반 생산권이 해제됐다. 명시적 수집 생산권은 유지됐다. 세대 전환과 공백·충돌에서 이력과 확정 위치를 대조하고 이전 세대의 게시를 거부했다. 캐시 제거 후 복원은 발행 내역만 사용한다. 증분·전체 비용은 구독 (5,105), 원천 읽기와 연산을 모두 허용한 독립 계산 (13,113)으로 검산했다.

기록 범위는 관리자 자격, 단일 범위의 사전 등록 발행물 8종, 질의 6개, 사건 64개까지다. 현재의 일반 SDK 첫 실행은 [D1 고정 구독](../contracts/first_run.md)이다. 입력 목록이 동적으로 변하는 공개 SDK 제출, 외부 카탈로그의 실제 갱신 지연은 시험하지 않았다.

### 이전과 소유권 교체

M4 `31d0532a`와 M5 `9d4ca4c9`의 [업그레이드 기록](https://github.com/hyophyop/qmtl/blob/next/verification/m5-upgrade.json)에서 두 건을 제출한 뒤 WorldService와 이벤트 서비스만 스키마 3으로 옮기고 중단했다. DAG Manager와 Gateway는 2였다. 중단까지 9.348초, 새 기동과 대사에 10.853초가 걸렸다. 일부·전체 이전 후 구버전 기동은 WorldService에서 거절됐다. 다른 커널과 함께 기동한 서비스는 빌드 불일치로 거부됐다. 기록을 현재 버전으로 다 옮긴 뒤 두 번째 접수증과 20개 입력이 보존됐고 적용·확인 위치는 20, 생산 세대는 1→3이었다. 이전은 정지 상태에서 시작한다. 무중단 전환은 지원하지 않는다.

소유권 이전 시험에서 첫 주문까지 기록한 실행에 새 소유자가 `resume`을 호출하자 행이 1개에서 23개로 늘었다. [소유자 교체 기대값](https://github.com/hyophyop/qmtl/blob/70785942/contracts/fixtures/recording_service.json)에 따라 `3c80478f`·`14245d38`에서 접수와 월드 승인에 원래 소유자를 연결했다. 중단 지점 5개에서 조회·재개·재제출이 원래 접수와 의무를 유지했다. 새 소유자는 이전 권한으로 기록을 늘릴 수 없고, 철회와 대사 후 새 요청으로 진행한다. 동일 소유자의 재시작에서는 기존 근거를 검증한다.

전체 Git 이력과 [시험 환경](services.md)을 준비하고 위의 환경 변수를 사용한다.

```sh
uv run --locked python -m scripts.upgrade_trial
uv run --locked python -m pytest -q -W error tests/runtime/test_{snapshots,paper,policy}.py
```

### 모드별 범위

[정책 진단](services.md) `4304e9a8`에서 모드마다 D3 25건과 D4 4건, D5 6건을 비교했다. 작성자 승인, 계정 범위 이탈, 만료, 반영된 철회와 상한 미확인의 사유를 분리했다. 일반 자격, 내부 서비스 자격과 진단이 꺼진 운영자 호출은 실패했다. 모든 성공 판정도 거래 권한을 생성하지 않는다.

`4136b623`에서 M의 시작 주문 P7을 Y에 복원했다. X와 Y는 서로 다른 미체결 수량과 체결 이력을 가지며 계정 한도를 함께 쓴다. Y의 시작 주문은 재발행하지 않는다. X·Y에 같은 체결 번호가 와도 주문별로 한 번씩 적용한다. 주문과 시장이 일치하지 않는 중복 통지와 시작 이후의 원주문 삽입은 거부한다. 두 언어의 설치 시험은 로컬·분리 실행, 실행기 중단 뒤 M과 등록 연산의 복원을 포함한다.

## M6 · 전략 검토와 월드 원장

[마일스톤 11](https://github.com/hyophyop/qmtl/milestone/11)의 [승인·철회 실습](campaign.md)에 작성자·운영자 명령과 여섯 가설의 결론이 있다. 입력과 독립 기대값은 [원장·배분·기여](https://github.com/hyophyop/qmtl/tree/c323e102/contracts/fixtures)와 [세 실행의 비교](https://github.com/hyophyop/qmtl/blob/c323e102/contracts/fixtures/campaign.json)로 구분한다.

- [설치 기록](https://github.com/hyophyop/qmtl/tree/next/verification/m6-campaign)은 `9b6a62c2`에서 만든 같은 설치의 Python·Rust × 로컬·외부 × 정상·지연 8회다. `uv run --locked python -m scripts.campaign_trial verify verification/m6-campaign`으로 각 실행의 전략·입력·판단·원장과 첫 차이를 검산한다. 원본 추적은 `raw.json.gz`에 있다. 타이밍은 새 빌드로 이월하지 않는다.
- `tests/runtime/test_campaign.py`는 승인과 활성화 사이, 적용·대사와 첫 기록 사이, O8 이후의 중단을 구분한다. 사후 F8, 미응답, 같은 저장소의 재시작과 다른 소유자로의 이전, 손상된 기록, 12개 한도의 중복 사용을 검사한다. 승인과 중단은 운영자 요청이다. 실행기의 적용은 `resume`으로 진행한다.
- `tests/runtime/test_world_book.py`와 `tests/runtime/test_portfolio_service.py`에서 합성 명세 재수신과 정정 이후에도 미상 의무를 보존한다. 입력 이력, 정책, 평가, 한도, 실행기와 계정 상태를 고정한 시험이다. 실전 승격, 고가용성이나 실제 거래소 대사는 지원하지 않는다.
- [검토 후 재실행](https://github.com/hyophyop/qmtl/tree/next/verification/m6-review)은 [독립 경계 사례](https://github.com/hyophyop/qmtl/commit/5872da94)와 `4e7a4bbb`의 설치본을 사용했다. 다른 계정의 승인 이력이 손상돼도 대상 계정 두 실행의 중단이 확정된다. 수수료를 반영해 가용 현금이 −10센트인 명세는 잔액 일치 후에도 미확정이다. 마지막 2개 체결을 전량 취소한 사례에서 먼저 체결한 1개와 1,005센트의 지급액, 미결 2개를 보존했다. 수정 전 실패한 회귀 시험 5건과 8개 설치 조합을 재검산했다.
- `f4281f3e`의 시험은 위와 같은 실행 파일로 M4·M5에서 시작해 네 저널 중 둘만 바뀐 시점에 멈춘다. 재개 후의 수신 내역·확인 위치와 구버전의 쓰기 차단을 비교한다. M5의 미결 명령에는 원래 예약을 유지하고 철회 후에도 추가 명령은 허용하지 않는다. 전체 Git 이력과 [검증 환경](services.md)을 준비한 뒤 `uv run --locked python -m scripts.upgrade_trial --from-stage M5`를 실행한다. M4의 경우 마지막 인자를 `M4`로 바꾼다. `uv run --locked python -m pytest -q tests/scripts/test_campaign_evidence.py`는 저장한 두 시험과 설치본의 지문·결과를 검산한다.

## M7 · 설치에서 대사까지

[제품 검토와 재실행](product.md)은 [2a6bd65b](https://github.com/hyophyop/qmtl/commit/2a6bd65b)의 설치본과 저장한 기록을 연결한다. [#2131](https://github.com/hyophyop/qmtl/issues/2131)에서 다룬 범위는 연구용 표본과 기록 전용 전략이다. 구현 이력과 실제 통합 커밋은 위 GitHub 조회에서 구분한다.

- [#2139](https://github.com/hyophyop/qmtl/issues/2139)에서 [이전 여섯 검토 의견의 회귀 시험](https://github.com/hyophyop/qmtl/commit/d27a7b58)을 연결했다. 공유 결과보다 늦게 고정한 소비자, 역행한 새 호가와 만료 타이머, 세션의 연속 취소·암묵적 정리, 전용 저장소의 중단된 복사를 다룬다.
- [#2137](https://github.com/hyophyop/qmtl/issues/2137)에서 [세 번의 연구 제출](forecast.md)을 양 SDK에 연결했다. [c227f6e5](https://github.com/hyophyop/qmtl/commit/c227f6e5)의 서비스는 이미 확인한 결과가 사라져도 새 실행으로 바꾸지 않는다.
- [#2140](https://github.com/hyophyop/qmtl/issues/2140)의 [반례](https://github.com/hyophyop/qmtl/issues/2140#issuecomment-8092328707)에서는 다른 요청 ID로 기존 판본을 바꿀 수 있었다. [계약과 기대값](https://github.com/hyophyop/qmtl/commit/d082438e)에 따라 원천 기록과 확정한 실행을 대조한다. 손상된 순번의 재사용은 보류하고 원래 자료를 복구한 뒤 같은 ID로 재개한다.
- [#2141](https://github.com/hyophyop/qmtl/issues/2141)의 [구간 제출](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8092870807)에서 11번 호가가 잘못된 시각에 확정됐다. [계약과 기대값](https://github.com/hyophyop/qmtl/commit/a0337c6a)에 따라 앞뒤의 확정 호가와 비교한 뒤 새 자료를 기록한다. [이전 설치본의 두 프로젝트](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8093193718)에서 충돌이 있는 판본은 격리하고 다른 판본의 결과와 접수증은 보존했다.
- [#2142](https://github.com/hyophyop/qmtl/issues/2142)의 [비교 순서와 독립 기대값](https://github.com/hyophyop/qmtl/commit/b4a75ea4)을 고정하고 [이어서 처리하는 변경](https://github.com/hyophyop/qmtl/commit/bec0bfb1)을 검증했다. [제품 검토](product.md)의 `cost/`에 동일한 동기화에서 잰 두 빌드의 처리 시간, 전달량과 누적 지연을 보존한다.
- [#2143](https://github.com/hyophyop/qmtl/issues/2143)의 [첫 반례](https://github.com/hyophyop/qmtl/issues/2143#issuecomment-8094523044)는 쓰기 오류 없이 일부 기록이 누락된 경우다. [계약과 기대값](https://github.com/hyophyop/qmtl/commit/c264d13c)에 따라 [각 소유자의 확정 검사](https://github.com/hyophyop/qmtl/commit/b2cfeedc)를 추가했다. `load/confirmed.json`과 `raw.json.gz`의 `matrix`에서 실패 직후, 재개, 반복, 재시작을 순서대로 읽는다.
- [#2144](https://github.com/hyophyop/qmtl/issues/2144)의 [첫 반례](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8094881459)에서 접수 근거가 없는 발행이 진행됐고, 분석의 포트가 바뀌어도 완료로 보였다. [계약과 기대값](https://github.com/hyophyop/qmtl/commit/87eace8e)을 [접수 저널과 실행 경계](https://github.com/hyophyop/qmtl/commit/ed49e53d)에 적용했다. 제품 검토의 `matrix`에서 `receipts`를, 스키마 5의 연구 결과를 옮긴 기록은 `upgrade/V5.json`에서 확인한다.
- [#2145](https://github.com/hyophyop/qmtl/issues/2145)에서 [기한을 넘긴 응답과 조기 종료](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095529817)를 분리했다. [계약과 기대값](https://github.com/hyophyop/qmtl/commit/35c5063b)에 따라 [두 SDK와 감독자](https://github.com/hyophyop/qmtl/commit/31697ff2)가 완전한 응답을 받은 시각을 검사한다. 설치 시험에서 [첫 준비 전 조회](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8095872694)를 바로잡았다. 제품 검토의 `matrix`에서 기존·신규 프로젝트의 `startup`과 재개 후 접수를 대조한다.
- [#2146](https://github.com/hyophyop/qmtl/issues/2146)의 [첫 반례](https://github.com/hyophyop/qmtl/issues/2146#issuecomment-8096259577)에서 철회한 설정을 잃자 허용 1로 되돌아갔다. [기대값](https://github.com/hyophyop/qmtl/commit/bce30f09)과 [변경 후 재검증](https://github.com/hyophyop/qmtl/issues/2146#issuecomment-8096513138)을 연결했다. [저널 7의 권한 확인](https://github.com/hyophyop/qmtl/commit/fa11dd88)과 [서로 다른 실행 빌드의 연결 거부](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8096513182)를 별도로 검사한다.
- [#2147](https://github.com/hyophyop/qmtl/issues/2147)의 [응답](https://github.com/hyophyop/qmtl/issues/2147#issuecomment-8096958938)과 [요청](https://github.com/hyophyop/qmtl/issues/2147#issuecomment-8097038244) 반례는 JSON으로 읽히는 본문이 예고보다 짧았다. [응답](https://github.com/hyophyop/qmtl/commit/bebe4c8c)과 [요청](https://github.com/hyophyop/qmtl/commit/beb58360)의 기대값을 [전송 경계](https://github.com/hyophyop/qmtl/commit/2a14093d)에 적용했다. [설치 시험](https://github.com/hyophyop/qmtl/issues/2147#issuecomment-8097379269)의 호출 횟수와 원래 실행은 `matrix`의 `responses`에, 연결 수와 HTTP 바이트는 `cost/`에 기록했다.
- [#2148](https://github.com/hyophyop/qmtl/issues/2148)의 [첫 반례](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097642959)에서는 읽기 실패 뒤 다음 호출이 이전 판단을 받았다. [기한과 재개 기대값](https://github.com/hyophyop/qmtl/commit/22f8e484)을 [커널 연결](https://github.com/hyophyop/qmtl/commit/3cfa8439)에 적용했다. [재검사](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097855429)에서 확정 기록은 중단 전후 모두 3건, 재개와 반복 후 모두 4건이었다. 기록용 명령은 한 번만 나왔다. [연결 수를 분리한 비교](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8097821490)는 직전 두 판본을 사용했다. 이번 빌드의 전송량과 지연은 [제품 검토](product.md)의 `cost/`에서 확인한다.
- [#2149](https://github.com/hyophyop/qmtl/issues/2149)의 [첫 반례](https://github.com/hyophyop/qmtl/issues/2149#issuecomment-8098015232)에서는 11번 호가를 저장하면서 6번을 잃어도 완료를 표시했다. [소유자별 기대값](https://github.com/hyophyop/qmtl/commit/c7a7895b)과 [수정](https://github.com/hyophyop/qmtl/commit/0c3f982a) 뒤에는 이전 원천·부모 결과·확인 기록을 바꾸는 추가를 취소한다. 접수와 이미 확정한 결과를 유지한 채 같은 ID로 재개한다.
- [전송량을 줄이는 두 실험](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098437957)에서 응답 버퍼링을 제외했다. [서버 버전 헤더를 뺀 구현](https://github.com/hyophyop/qmtl/commit/3e14758d)은 요청 로그와 본문 유형·길이·날짜를 유지한다. [추가 비교](https://github.com/hyophyop/qmtl/commit/c4da3415)는 첫 관측을 보존하고 두 빌드 모두 새로 측정한 구간만 모은다.
- [#2150](https://github.com/hyophyop/qmtl/issues/2150)에서 [누락된 근거](https://github.com/hyophyop/qmtl/issues/2150#issuecomment-8099061220)와 [한쪽에서만 일치한 결과](https://github.com/hyophyop/qmtl/issues/2150#issuecomment-8099524643)를 재현했다. [계보 대조](https://github.com/hyophyop/qmtl/commit/0e8caeb6)와 [판정 순서](https://github.com/hyophyop/qmtl/commit/2a6bd65b)를 고쳐 앞선 기록이 맞을 때까지 새 요청과 기존 조회를 보류했다. [같은 ID로 복구하는 방법](forecast.md)을 확인한다.
- [연구 조회 비용](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099593270)을 분리해 [확인된 성공 응답](https://github.com/hyophyop/qmtl/commit/4dd12adf)의 본문을 줄이고 [연결 한 개](https://github.com/hyophyop/qmtl/commit/4651ce11)를 이어 썼다. [양쪽 방향의 HTTP 전송량](https://github.com/hyophyop/qmtl/commit/e037e119)과 [추가 32쌍의 측정 조건](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099675371)을 [제품 검토](product.md)에 연결했다.

## M8 · 계정 평가와 복구

[이전 및 비교 실험](consistency.md)은 독립 기대값과 두 번의 비용 측정을 보관한다. 위 조회 결과에서 M8의 병합 커밋과 미해결 항목을 확인한 뒤 [M9](../roadmap.md#m9)의 전송 지연 조사로 이어간다.

## M9 · 전송 지연 조사와 개선

[원래 기록과 반복 대조](dispatch.md)는 필수 판단이 처음 늦어진 구간, 확정할 수 있는 입력의 범위와 복구 시험을 연결한다. [M10](../roadmap.md#m10)에서 시세 수신 이득과 처리 비용을 나눠 확인한다.

## M10 · 공개 시세 수신과 판단 복구

[수신과 재생](receiver.md)에서 경로 수와 별개로 최초 유효본과 만료를 고정한다. 설치한 두 SDK로 연구용 접수·조회·종료와 종료 뒤 이력 읽기를 검증했다. [원본과 집계](https://github.com/hyophyop/qmtl/tree/95b02ca39e9a8484b9ddf871d65e46c0b9f35432/verification/m10-receiver)에서 첫 실험과 복구 수정 뒤 재측정의 분모·누락·기한을 각각 확인한다. 모든 기록 명령은 합성 사례다. 5ms 무초과와 실전 전송은 지원 범위 밖이다. 로컬 전체 검사에서 Python 시험 840개, Haskell과 Rust 시험, 문서와 설치 검사를 통과했다. [M11](../roadmap.md#m11)에서 원장 확정과 수신 대기 비용을 구분한다.

## M11 · 경로 세대와 전송 지연

[#2167](https://github.com/hyophyop/qmtl/issues/2167)–[#2169](https://github.com/hyophyop/qmtl/issues/2169)에서 접속 예산·세대를 함께 확정하고 소비자별 채택본과 원래 만료, 단일 명령의 경로와 예약을 복구했다. [검산 절차와 기록](network_measurements.md)은 M10 보관본 3회, 상세 계측 30회, 10구성 × 5부하 × 3회와 프로세스 중단 30건을 분리한다. 각 대조에서 필수 관측 2,805건과 명령 117건이 한 번씩 남았지만 명령 117건 모두 5ms를 초과했다. 기본 경로와 내구 설정을 유지한다. 실제 전송은 하지 않았다.

## M12 · 모의 송신과 미확정 예약

3단·10단 모의 상대에서 [송신 기록](send_paths.md) 1,764회와 강제 종료 세 지점을 검산했다. 34,398건 중 33,894건이 응답까지 완료됐고 252건은 도착 후 본문 정지, 252건은 미도착으로 예약이 남았다. 첫 신규 5ms와 전량 8ms를 충족한 설정은 없다. 예열·동적 선택은 꺼 둔다. 로컬 전체 검사에서 Python 1,001개와 두 SDK의 설치·복구, Haskell 계약·증명 검사를 통과했다. 실계좌·외부망의 효과는 검증하지 않았다.

## M13 · 채널과 경로 선택

[채널과 경로 검증](path_experiments.md)에서 두 거래소 모두 합성 입력의 두 번째 관측부터 신호와 모의 명령이 달라졌다. 8번 경로가 필수인 6경로 조합 21개 중 앞 구간 비용이 최소인 조합만 다음 구간에서 누락을 보였다. 종료를 확인한 슬롯만 해제하며 교체를 중단한 후보의 세대를 재사용하지 않는다. 리뷰에 따른 회귀 시험 2개를 포함해 Python 1,183개, Haskell·Rust와 설치 검사가 통과했다. 요청에 따라 거래소 동시 수집과 도쿄 6연결, 호스트·OS 실측은 생략했다. 물리 부하 15개와 기법 20개의 측정 결과는 비어 있다. 자동 선택과 실전 권한은 없다.

## M14 · 호가 세션과 접수 순서

- [호가 세션과 접수 순서](dispatch_ordering.md) 25건을 전체·단건·묶음과 재시작에서 비교했다. 수정 전 19건에서 차이가 났다. 단절 뒤 과거 위치와 원래 만료를 지키고 체결 뒤의 늦은 접수·중복이 대기나 발행을 반복하지 않는다.
- 로컬 검사에서 Python 1,239개, Haskell·Rust, 설치·복구와 문서가 통과했다. 같은 저널을 네 번 읽으면 커널 IPC가 32쌍 합계 380,800 → 0바이트였다. 기동과 최초 재생, 저장장치 비용은 남는다. 주문 기한 충족은 확인하지 않았다.

## M15 · 기록 월드 제출과 요청 복구

[설치한 두 SDK](world_submission.md)에서 `day1@7`의 41번 빈 의도와 `gap@7`의 입력 미준비를 구별했다. 자동·명시 ID와 양방향 언어 전환을 조합해 접수 후 응답을 잃은 네 건을 재전송 없이 복구했다. 원격 전용 패키지의 입력 참조 누락을 고친 뒤 Python 1,267개, Haskell과 Rust, 문서·설치 검사를 통과했다. 사전 확인 512쌍에서 커널 왕복은 절반으로 줄었지만 p99 개선은 확인되지 않았다.

## M16 · 전략 조합과 전용 상태 복구

[#2182](https://github.com/hyophyop/qmtl/issues/2182)와 [#2183](https://github.com/hyophyop/qmtl/issues/2183)에서 Python·Rust의 선언 교환과 상태 전이를 검증했다. 41번 호가 확정 뒤 재개해도 매수 판단은 42·45번이다. [환경·부하와 비교 결과](composition.md)는 기록용 커널까지다. 로컬 전체 검사와 GitHub 검사 두 건을 통과했다. 등록 함수는 [M17](../roadmap.md#m17), 월드 심사 범위는 [M18](../roadmap.md#m18)에서 확인한다.

## M17 · 등록 연산과 사건 처리기

[#2184](https://github.com/hyophyop/qmtl/issues/2184)에서 두 설치판이 서로 등록한 연산의 의미·빌드·사례를 검증했다. 음수 내림과 연속 확인을 포함한 네 선언의 바이트와 모의 명령이 일치했다. `day1@7`에서 처리기를 다섯 번 호출하고 42·45번에서만 매수를 선택했다. 첫 호출이나 결과를 저장한 뒤 중단하고 다른 SDK에서 재개해도 다시 확정하지 않았다. [검증 범위](operations.md)는 매개변수를 가진 두 가지 계산 형태와 기록용 실행이다. 임의 코드 배포와 실전 기한 인증은 포함하지 않는다.

## M18 · 월드 기능과 두 시장의 심사

[#2185](https://github.com/hyophyop/qmtl/issues/2185)의 심사 기능, 준비 구간, 공동 한도, 정정·체결과 대사를 설치한 두 SDK로 확인했다. 10행에서 신규·정정·신규 3건과 체결 1건이 일치했다. 미결 1랏이 남아 확정 귀속은 보류했다. 7행에서 끝내고 대사한 별도 기록의 확정 귀속은 90이다. DAG Manager와 월드를 각각 중단한 뒤 다른 언어에서 복구했다.

공통 CI의 선택 읽기 모의 장애가 실행 지연으로 생략되는 반례를 재현하고 고쳤다. 전체 재실행은 Python 1,402건과 Haskell·Rust, 문서, 설치판 확인까지 통과했다. [계측·로그를 포함한 두 회차](market_review.md)에서 총 입력 8,000개와 필수 전송 3,840건은 일치했고 누락·중복은 없었다. 집중 유입에서 5ms 기한을 넘긴 명령은 각각 33/560, 91/560이었다. 실시간 적격성과 실제 주문 권한은 부여하지 않았다.

## M19 · 완료 봉·두 시장·외부 신호 편집

[#2190](https://github.com/hyophyop/qmtl/issues/2190)과 [#2191](https://github.com/hyophyop/qmtl/issues/2191)의 A·M 확장과 외부 신호 편집을 확인했다. A의 임계값을 높이면 2행에서, 목표의 기본값을 바꾸면 4행에서 처음 달라졌다. M의 가격을 4에서 5로 바꿔도 상대 시장의 주문을 건드리지 않았다. 신호 식의 최댓값을 최솟값으로 바꾸면 첫 주문이 5행에서 3행으로 이동했다.

[설치판 시험과 비용](event_rules.md)에서 두 SDK로 조건 변경 4건, 중단 후 교차 복구 6건, 잘못된 파일 28건의 거부와 원본 보존을 확인했다. 재시도 후 추가 명령은 0건이었다. 로컬 전체 검사에서 Python 1,445건, Haskell·Rust와 문서·설치판을 검증했다. A와 M의 실행 요청은 63B와 266B 줄었다. A의 p99는 1,024쌍에서 증가했고 2,048쌍에서 감소했다. 실전 기한 충족 판정은 보류한다.

## M20 · 호가·체결 판단과 만료 시 상태 복구

[#2194](https://github.com/hyophyop/qmtl/issues/2194)에서 두 SDK에 `is_fill()`과 `reset_on_expiry`를 연결했다. 새 체결을 재고에 반영한 뒤에만 체결 판단을 실행한다. 만료된 호가에서 가져온 확인만 지우면 다음 매수 요청은 10행에서 9행으로 옮겨 간다. 중복 통지·교체한 타이머·취소 중 체결을 포함해 설치판으로 두 방향에서 네 번 복구했다. 매번 13행의 상태와 모의 명령 네 건이 같았고 잘못된 설정 16건은 접수 전에 거부했다.

[재현 절차](reactions.md)에서 8,192회 수정의 누적 시간은 Python 4,040→3,023ms, Rust 499→412ms였다. Rust 첫 비교에서 악화한 p99는 추가 복사 제거 후 별도 비교에서 71.5→67.5µs였다. 기존 96호가와 새 13행의 기준·증분 응답이 일치했다. 로컬 CI(Python 1,472건 포함)와 GitHub의 브랜치·PR 검사 두 건을 통과했다. 외부 실측은 생략했다.

## M21 · 이름 있는 입력과 매개변수로 전략 조합

[#2195](https://github.com/hyophyop/qmtl/issues/2195)의 [두 설치판 비교](named_inputs.md)에서 입력을 나열한 순서와 작성 언어를 바꿔도 여덟 연산의 선언 540바이트와 접수증이 같았다. 뺄셈의 좌우 역할이나 창 길이를 바꾸면 첫 판단이 달라졌다. 변경한 선언에 원래 요청 키를 쓴 8건은 거절됐다. 중단 뒤 재개한 두 언어에서 6행의 상태와 42·45번 매수 의도, 모의 신규·취소 요청이 일치했다.

로컬 전체 검사(Python 1,504건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 로컬 8,192회 작성·내보내기에서 언어별 8,880,128바이트를 유지하고 누적 시간이 Python 1,158→790ms, Rust 125→98ms로 줄었다. 두 회차의 p99가 개선됐지만 첫 회차의 Python과 두 번째의 Rust에서 최대 시간은 늘었다. 이미 하나의 값으로 합쳐진 사전 키의 중복은 검출할 수 없다.

## M22 · 한 사건 안에서 같은 등록 계산 공유

[#2197](https://github.com/hyophyop/qmtl/issues/2197)의 [등록 계산 비교](call_sharing.md)에서 한 사건 안의 같은 연산과 인자 식만 공유했다. 6행의 상태·판단과 3행의 모의 신규, 4행의 취소 요청을 유지하면서 호출은 10건에서 5건으로 줄었다. 두 설치판에서 첫 결과를 받기 전과 확정한 뒤에 중단해 4건을 복구했다. 14건의 잘못된 선언을 거절했다.

로컬 전체 검사(Python 1,522건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 첫 변경에서 기존 경로의 p99가 41.095→43.077ms로 늘었다. 원장 검증에서 요청 재구성을 없앤 후에는 43.128→37.477ms였다. 합성 호가 96개씩 256쌍에서 공유를 켜면 p99가 40.944→28.371ms가 됐다. 회당 요청은 56바이트 늘고 응답은 7,240바이트, 저장한 행 본문은 15,638바이트 줄었다. 로컬 메모리 원장의 결과다.

## M23 · 허용한 나이 안에서 완료 봉 선택

[#2199](https://github.com/hyophyop/qmtl/issues/2199)의 [완료 봉과 나이 상한](bar_age.md)에서 61,999ms와 62,000ms를 허용하고 62,001ms에 보류했다. 정정 뒤 창의 폭은 10틱에서 8틱으로 바뀌었다. 11행에서 42·47번 호가는 매수 의도, 2행과 7행은 모의 신규·취소 요청이었다. 체결은 없었다. 심사 준비에서 두 정책이 함께 요구하는 봉의 누락을 놓쳤던 경우도 보충 전후에 다시 검사했다.

로컬 전체 검사(Python 1,560건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 설치판은 네 차례 복구, 잘못된 입력 18건과 요청 충돌 4건의 거절을 확인했다. 512봉·96호가의 로컬 증분 재생에서 512쌍의 p99는 20.729→8.834ms, 1,024쌍은 28.669→13.150ms였다. 요청과 응답 크기는 같았다. 짧은 창은 최대 지연이 늘었다.

## M24 · 저장한 전략의 전용 상태와 출력 편집

[#2201](https://github.com/hyophyop/qmtl/issues/2201)의 [상태와 출력 편집](state_edit.md)을 두 SDK에서 대조했다. 15행에서 `armed`만 추가하면 판단은 같았다. `previous`에 3틱 조건만 추가하면 11행부터, 두 변경 뒤 출력에 이전 `armed`까지 요구하면 2행부터 판단이 달라졌다. 모의 신규·취소 요청은 2·7행에서 13·15행으로 이동했다. 취소 확인과 체결은 없었다.

양방향 편집과 네 차례 재개, 기존 요청 충돌 6건과 잘못된 파일 8건의 거절을 확인했다. 로컬 전체 검사(Python 1,589건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 최종 8,192회 재검사에서 p99는 Python 501.8→476.5µs, Rust 122.0→97.7µs였다. 입출력 합계는 같고 Python 최대는 세 번 모두 늘었다.

## M25 · 전략에 필요한 기능과 최초 사용 위치

[#2202](https://github.com/hyophyop/qmtl/issues/2202)의 [전략 기능과 최초 사용 위치](feature_sites.md)를 두 SDK에서 대조했다. `explain`은 제출할 선언 9개의 요구 기능을 소스 위치와 함께 보여 준다. `mixed`에서 상태 갱신 둘을 상수로 바꾸고 공유를 끄자 이력은 2봉에서 0봉으로 줄고 첫 등록 연산이 출력으로 이동했다.

네 설치 경로의 거절 32건은 연결 확인만 남겼다. 미지원 전략이 제출되거나 참조가 생성된 적은 없다. 처음에는 사용 위치가 없는 심사 거절까지 형식이 바뀌어 설치 검사가 실패했다. 양쪽 예제에서 일반 심사 응답은 유지하고 사전 진단에서 사용 위치가 없어도 거절 단계를 알린다. 로컬 전체 검사(Python 1,618건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 마지막 8,192회에서 p99는 Python 452.3→408.6µs, Rust 86.5→57.6µs였다. 입출력은 같았고 중간 회차에서 각 언어의 p99가 한 번씩 늘었다.

## M26 · 같은 기록에서 두 실행의 최초 차이 확인

[#2204](https://github.com/hyophyop/qmtl/issues/2204)의 [첫 차이 비교](trace_comparison.md)를 설치한 네 경로에서 48회 확인했다. 상태 갱신식만 바꾸면 15행 중 상태는 10행, 판단은 11행부터 달랐고 명령 차이는 없었다. 만료 100ms와 102ms의 사건열은 7행에서 갈렸다. 첫 판단 직후 중단한 실행은 조회와 재시작으로 진행되지 않았고 명시적으로 재개하자 15행까지 완료됐다.

로컬 전체 검사(Python 1,640건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 96행 전체 조회 두 번과 비교 한 번의 SDK 왕복은 각각 136,588B와 1,262B였다. 최종 512쌍의 96행 p99는 27.608→13.625ms였고 중간 판본 간 15행 비교 p99는 한 회차 악화됐다.

첫 검사의 클라이언트 전용 휠에는 비교 검증 모듈이 빠져 있었다. 두 모듈을 포함하고 서버 기록 코드 없이 휠 하나로 최초 전략을 불러오는 시험을 추가했다.

## M27 · 누락 사유를 받는 선택형 입력

[#2206](https://github.com/hyophyop/qmtl/issues/2206)의 [선택형 입력](optional_input.md)에서 이전 봉의 나이가 한도보다 1ms 많은 3행에 적합 여부의 누락이 기록됐다. 필수 입력을 기다리면 7행, 누락을 받아 확인을 초기화하면 3행에 같은 O8을 취소 요청했다. 취소 확인이나 체결은 없다. 설치한 두 SDK로 네 번 중단·복구해 매번 7개 호출을 한 번씩 기록했다.

로컬 전체 검사(Python 1,666건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 적용된 호출을 대조할 때 요청을 다시 직렬화하지 않았다. 1,536쌍씩 두 회차에서 선택형 입력의 p99는 4.617→4.228ms와 4.375→4.054ms였다. 필수 입력 최대 지연은 두 회차 모두 늘었다. 외부 실측은 생략했다.

## M28 · 첫 판단과 입력·명령 보류

[#2208](https://github.com/hyophyop/qmtl/issues/2208)의 [첫 판단과 보류](first_result.md)에서 2행은 완료 봉으로 목표 8을 정했지만 호가가 없어 명령을 보류했다. 미확정과 중복은 유효 판단 수에서 제외했고 정정은 새로 셌다. 두 SDK 설치판에서 52회 조회했다. 중단과 재시작 뒤 2행을 유지했고 명시적으로 재개한 뒤 13행과 모의 명령 4건으로 끝났다.

로컬 전체 검사(Python 1,675건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사를 통과했다. 2,048쌍에서 96행의 요약 생성 p50은 35.500→28.333µs였다. 추가 근거로 응답이 295B 커졌고 읽기와 대조를 포함한 p50은 1.431→1.494ms였다. 외부 실측은 생략했다.

## M29 · 불확실한 요청의 접수증 복구

[#2209](https://github.com/hyophyop/qmtl/issues/2209)의 [요청 복구](request_recovery.md)에서는 기기 두 대가 `q7`으로 서로 다른 입력을 선택했다. `day1@7`을 확인한 기기가 `gap@7`을 이어받지 않았다. 서버별로 네 설치 경로에서 60회씩 확인했다. 접수 후 응답만 유실된 일곱 단계는 같은 접수증으로 복구했다.

로컬 전체 검사(Python 1,680건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 이전 서버에 조회 범위를 따로 묻는 경로보다 HTTP 1회와 394B를 줄였다. 계획 대조 전보다 85B 늘었고 p99가 여섯 비교 중 다섯 번 늘었다. 외부 실측은 생략했다.

M30~M39의 준비 브랜치는 `codex/m30-m39-sdk`다. `git fetch origin next codex/next-core codex/m30-m39-sdk` 뒤 `git log --reverse --oneline origin/next..origin/codex/m30-m39-sdk`로 대기 중인 변경을 이슈 번호별로 확인한다. 같은 이슈의 마지막 커밋에는 검증 기록이 있다. 반영된 단계는 위 통합 이력과 GitHub의 PR 병합 커밋으로 확인한다. 준비 브랜치에 있는 것만으로 해당 단계의 전체 검사가 끝난 것은 아니다.

## M30 · 접수한 실행에 한정한 조회와 재개

[#2211](https://github.com/hyophyop/qmtl/issues/2211)에서는 [접수한 실행의 조회와 재개](accepted_run.md)가 대체 실행을 진행시키던 문제를 고쳤다. 원래 접수 전으로 복구하고 같은 ID와 같은 계획을 접수해도, 이전 핸들로 명령·행·작업을 만들 수 없었다. 네 설치 경로에서 응답이 사라진 재개는 각각 한 번만 도착했다.

로컬 전체 검사(Python 1,713건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 실행 ID로 조회할 때 HTTP 62B 또는 66B가 줄었다. 두 회차에서 p99는 줄었고 p50은 네 비교 중 세 번 늘었다. 외부 실측은 생략했다.

재현 명령에서 `git show`의 판본 변수에 중괄호를 붙였다. zsh가 `:scripts`를 치환으로 해석해 파일 대신 커밋을 보여 주던 경우를 막았다. Bash와 zsh에서 M29와 M30의 두 언어 명령 12건이 원본 파일과 일치했다. [준비 브랜치의 문서 보정](https://github.com/hyophyop/qmtl/commit/e0bb5dbd4f375c4f31858b245684caae379a4afc)은 M31·32·34·35·37을 통합할 때도 그 단계의 문서에 같이 적용한다.

## M31 · 세션을 닫은 뒤 원래 실행 다시 열기

[#2212](https://github.com/hyophyop/qmtl/issues/2212)의 [실행 참조](run_reference.md)로 세션과 SDK를 바꿔 원래 실행만 열었다. 현재 권한으로 한 번 조회하고 접수증을 대조한다. 네 설치 경로에서 일곱 조건과 잘못된 표기 13개를 확인했다. 조회만으로 새 작업·행·명령·철회는 생기지 않았다.

로컬 전체 검사(Python 1,715건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 두 입력의 참조는 각각 105B다. 요청 ID 조회 대비 전체 p99는 두 회차 모두 6행에서 늘고 96행에서 줄었다. 외부 실측은 생략했다.

## M32 · 설치한 클라이언트의 전략 작성과 복구 검증

[#2213](https://github.com/hyophyop/qmtl/issues/2213)에서 [설치한 두 언어의 전략 교환과 복구](portable_authoring.md)를 확인했다. M26에서 Python 클라이언트의 실행 서비스 의존성을 없앤 뒤 패키지 설치 시험에 비교 동작을 추가했다. 두 SDK는 잘못된 입력 26건을 거절했다. 정상 실행으로 같은 월드 원장에 접수 4건, 작업 4건, 24행, 모의 명령 2건이 늘었다. 조회로 생긴 실행은 없었다.

로컬 전체 검사(Python 1,715건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 12개 입력의 오프라인 검사 중앙값은 두 회차에서 약 1초에서 84ms로 줄었다. 외부 실측은 생략했다.

## M33 · 틱과 로트를 기억하는 전략 상태

[가격과 수량 상태](amount_state.md)를 추가한 [#2215](https://github.com/hyophyop/qmtl/issues/2215)에서 2행의 호가가 5틱일 때 직전 4틱·2로트를 사용했다. 한 상태의 갱신식만 바꿔 1행의 첫 차이를 양방향으로 8회 확인했다. 네 번의 복구에서 13행과 모의 명령 4건을 보존했다. 중간 상태의 단위나 판본이 손상된 기록은 거절했다.

로컬 전체 검사(Python 1,753건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 검증된 행과 명령을 재사용해 두 회차 모두 96행 처리 중앙값을 줄였다. 13행의 p95는 늘었다. 전송량은 같았다. 실주문과 외부 실측은 생략했다.

## M34 · 실행 대기의 기한과 조회 범위

[#2217](https://github.com/hyophyop/qmtl/issues/2217)에서 [실행 대기](wait_deadline.md)가 기한에 새 조회를 시작하던 오류를 고쳤다. 20ms 기한의 19ms 응답과 20ms 응답을 구별했다. 네 경로가 750ms 대기 후 다른 실행과 원래 실행을 다시 읽었다. 두 비동기 경로의 대기를 취소해도 재개나 철회가 일어나지 않았다.

로컬 전체 검사(Python 1,784건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 대기 작업자 재사용 후 전송량은 같고 96행 p99는 두 번 모두 줄었다. 6행 p99는 두 번째에 늘었다. 실주문과 외부 실측은 생략했다.

## M35 · 실행 단계와 완료 상태의 일관성

[#2218](https://github.com/hyophyop/qmtl/issues/2218)의 [접수와 완료 대조](run_progress.md)에서는 두 SDK가 접수와 대사 도달을 함께 주장하는 응답을 거절했다. 정상 재승인에서 이미 대사한 명령과 1로트 예약을 보존했다. DAG와 월드를 따로 재시작한 뒤 10개 입력에서 기록 명령 3건과 모의 체결 1건씩을 확인했다.

로컬 전체 검사(Python 1,914건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 추가 검토에서 원장에 O8이 남아도 명령 목록과 요약이 모두 0이면 읽던 오류를 고쳤다. 기록 실패 시 활성 결정과 복구 안내를 보존하고 먼저 확정된 중단을 우선한다. 설치판 네 경로에서 각각 진행 100건과 재승인 32건을 조회했다. 같은 사례의 전송량은 유지했고 검증 p99는 줄었으나 96행과 심사의 왕복 p99는 늘었다. 실계좌 주문과 외부 실측은 생략했다.

## M36 · 완료 봉과 두 시장 전략의 출력 재사용

[#2220](https://github.com/hyophyop/qmtl/issues/2220)의 [전략 출력 재사용](event_outputs.md)에서는 다른 SDK에서 받은 완료 봉 목표와 두 시장의 변경 식에 조건을 추가했다. 1로트를 보유한 상태에서 목표 3로트에 필요한 2로트만 요청했고 취소 확인 전까지 예약을 보존했다. 도착 순서와 기한에 따라 첫 명령이 3행과 4행으로 갈렸다.

로컬 전체 검사(Python 1,934건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 제출 전 거부 24건과 다른 언어에서의 재개 4건을 확인했다. 편집 중앙값은 여덟 비교 모두 줄었다. 목표 편집 합계는 처음엔 네 번 모두 늘었고 공개 커밋 재빌드에서는 세 번 줄고 한 번 늘었다. 외부 실측과 실계좌 주문은 생략했다.

## M37 · 전략의 시장 입력 교체와 왕복

[#2221](https://github.com/hyophyop/qmtl/issues/2221)에서 [시장 입력을 다시 연결한](market_roles.md) 일곱 선언을 양방향으로 복원했다. 두 시장과 기록을 함께 맞교환했을 때는 3행에, 역할만 바꿨을 때는 2행에 Y 매수 1로트가 처음 생겼다. Python에서 사후 라벨을 읽는 규칙을 작성할 때부터 거절했다.

로컬 전체 검사(Python 1,964건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 거부 28건과 두 언어 사이의 중단·재개 8건을 확인했다. 선언 크기는 유지했고 열두 비교에서 편집 중앙값은 모두 줄고 p99는 여덟 번 줄었다. 외부 실측과 실계좌 주문은 생략했다. 공개 커밋을 분리해 빌드한 반복 시험에서 편집 중앙값과 합계는 열두 비교 모두 줄었다. Rust 목표 규칙의 p99는 두 번 늘었다.

## M38 · 평가와 모사의 행별 명령 대조

[#2222](https://github.com/hyophyop/qmtl/issues/2222)의 [행별 명령 대조](run_commands.md)에서는 수량 전략 2행의 4틱을 목록에서만 5틱으로 바꾼 경우를 두 SDK가 거절했다. 설치판 네 경로는 각각 98회 조회했다. 오류 후 원래 실행을 다시 읽었고 추가 변경 요청은 없었다. 양쪽이 똑같이 다른 유효한 값이면 원본 저널 대사가 필요하다.

로컬 전체 검사(Python 1,972건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 중단으로 시간에 영향을 받은 시험과 실행 파일이 같은 비교를 제외하고 재검증했다. HTTP 크기를 유지했고 모사 13행의 Python 검증 중앙값은 4.124·4.333µs 늘었다. 외부 실측과 실계좌 주문은 생략했다. 공개 커밋 재빌드에서도 1틱 반례가 재현됐다. 13행 검증 중앙값은 검사 전보다 4.333·4.250µs 늘었다.

## M39 · 전략 작성 가이드를 처음부터 실행하기

[#2223](https://github.com/hyophyop/qmtl/issues/2223)의 [전략 작성 가이드](authoring_guide.md)를 새 프로젝트에서 두 언어로 실행했다. 첫 평가는 6행 중 중복 1행과 판단 5건으로 접수증·작업을 한 건씩 만들었다. 가상·기록 명령은 없었다. 별도 연산은 `lab.watch`만 등록했다. 두 언어의 선언 15쌍이 합계 8,314B로 일치했다.

로컬 전체 검사(Python 1,980건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 두 언어의 표준 출력은 각각 778B다. 기존 설치판과 다시 빌드한 설치판에서 전체 실행 합계는 두 번 모두 Python에서 줄고 Rust에서 늘었다. 외부 실측과 실계좌 주문은 생략했다.

## M40 · 작업 재개 시 통합 이력 대조

[#2232](https://github.com/hyophyop/qmtl/issues/2232)의 [통합 이력 대조](roadmap_history.md)는 마일스톤에 배정한 PR·병합 커밋과 두 언어의 기록을 대조하고, 현재 체크아웃과 GitHub의 두 브랜치를 각각 확인한다. M37까지 병합한 시점의 조회 입력으로 M34 기록까지만 있는 체크아웃에서 첫 차이 M35를 찾았다. 압축본에서는 문서 37건을 검증하고 Git 판정 111건을 미확인으로 남겼다. 별도 조회에서 M13 문서에 없는 단계 28개 중 닫힌 25개를 구별했다. 보존한 M7 결과는 현재 소스와의 대조 없이도 검산할 수 있다.

로컬 전체 검사(Python 2,002건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 두 구현의 출력이 512쌍 모두 일치했다. 네 회차의 로컬 조회 중앙값과 합계가 줄었고 한 회차에서 p99는 늘었다. 단계 목록을 추가한 두 회차에서 상태 처리 중앙값이 0.054·0.044ms 늘었다. GitHub 응답 시간과 거래 지연은 측정 대상에서 제외했다.

## M41 · 등록 연산의 이름과 계산 의미 대조

[#2234](https://github.com/hyophyop/qmtl/issues/2234)의 [연산 이름 대조](operation_bindings.md)에서 생성자를 바꿔 계산이 달라진 사례를 재현했다. Python은 등록과 제출 전, Rust는 컴파일 중에 거절했다. 같은 이름과 판본의 올바른 선언을 다시 등록해 두 설치판에서 빌드 식별자 3개와 계산 17건의 일치를 확인했다.

로컬 전체 검사(Python 2,020건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. Python의 등록 본문 세 개는 합계 937B다. 두 번 새로 비교한 네 회차에서 선언부터 로그까지의 중앙값은 줄었고 Rust 컴파일 검사 중앙값은 늘었다. 같은 Rust 실행 파일의 p99 변동과 계산만의 비용은 별도로 기록했다. 외부 실측과 실계좌 주문은 생략했다.

### 보존 자료 검산

[이력 대조](roadmap_history.md)는 어떤 변경이 포함됐는지 확인한다. 아래에서는 M5~M13과 M18의 보존 자료와 독립 사례를 읽는 명령 29개를 실행했다. [M6 원장](campaign.md)의 설치판·모드·상황 8조합, [M7 제품 결과](product.md), [M8 계정 평가](consistency.md), [경로 후보](path_experiments.md)와 [두 시장 심사](market_review.md)를 포함한다. M13의 두 실험은 입력 예시에 대한 구현 검증이다. 외부 시세 수신, 도쿄 호스트 실측과 실계좌 주문을 실행하지 않는다.

위 표의 M41 병합 커밋에서 [개발 도구와 의존성](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md)을 준비하고 루트에서 Bash 또는 zsh로 실행한다. macOS arm64와 Python 3.11.18에서 표준 출력의 합계는 630,178B, 순서대로 이은 바이트의 SHA-256은 `47ea5252451b06d1c8109f6a3b540b443de5dda39d16405b65aadbb61dd00965`이었다. Git 이력과 기존 설치판·커널 설정이 없는 압축본에서도 재현했다. 명령이나 표시 형식이 바뀐 판에서는 각 보고서의 검증 결과와 첫 차이를 확인한다.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python" UV_PYTHON=3.11 PYTHONHASHSEED=457
  output=$(mktemp)
  trap 'rm -f "$output"' EXIT
  append_qmtl_report() {
    uv run --locked python -m "scripts.$1" "${@:2}" >> "$output"
  }
  append_qmtl_report latency_report verification/m5-latency/market-placement
  append_qmtl_report latency_report verification/m5-latency/reverse
  append_qmtl_report latency_report verification/m5-latency/synthetic
  append_qmtl_report action_report verification/m5-actions/paired.json.gz
  append_qmtl_report action_report verification/m5-actions/raw.json.gz
  append_qmtl_report budget_trial verification/m5-budget
  append_qmtl_report campaign_trial verify verification/m6-campaign
  append_qmtl_report product_trial verify verification/m7-product
  append_qmtl_report verify_product --summary
  append_qmtl_report latency_report verification/m7-product/load/first
  append_qmtl_report action_report verification/m7-product/load/actions.json.gz
  append_qmtl_report action_report verification/m7-product/load/paired.json.gz
  append_qmtl_report budget_trial verification/m7-product/load/capacity
  append_qmtl_report consistency_cost verification/m8-consistency/cost
  append_qmtl_report consistency_cost verification/m8-consistency/first
  append_qmtl_report ready_trial verification/m9-dispatch
  append_qmtl_report ready_history
  append_qmtl_report product_trial verify verification/m10-receiver/installation
  append_qmtl_report market_report
  append_qmtl_report network_baseline
  append_qmtl_report network_report
  append_qmtl_report network_adoption
  append_qmtl_report network_recovery
  append_qmtl_report network_encoding
  append_qmtl_report send_report --full
  append_qmtl_report channel_study
  append_qmtl_report path_study
  append_qmtl_report latency_report verification/m18-review
  append_qmtl_report latency_report verification/m18-review/concurrent
  wc -c < "$output"
  shasum -a 256 < "$output"
)
```

## M42 · 로드맵 조회 비용과 미해결 리뷰 복구

[#2238](https://github.com/hyophyop/qmtl/issues/2238)의 [로드맵 조회와 복구](roadmap_reviews.md)에서 GitHub 상태를 한 번 읽고 미해결 리뷰만 추가로 확인한다. 상세 응답이 누락되거나 그사이 해결돼도 원래 PR과 미해결 수를 보존한다. 실제 리뷰 16건을 로컬에서 미해결로 바꿔 연결 중단 뒤 원래 댓글 16건을 다시 확인했다. 상태 조회 자체가 실패하면 보고서를 출력하지 않는다.

로컬 전체 검사(Python 2,046건, Haskell, Rust, 문서, 설치판)와 브랜치·PR 검사가 통과했다. 미해결 리뷰가 없던 42단계에서 GitHub 비용은 891→51점, 응답은 1,122B 줄었다. 고정 응답으로 각 1,024회 비교한 두 회차에서 로컬 처리 중앙값과 합계가 줄었다. p99는 예비 시험에서 늘었고 최종 비교에서 줄었다.

## M43 · 실행 결과의 모든 행과 전용 상태 대조

[#2239](https://github.com/hyophyop/qmtl/issues/2239)의 [실행 결과 대조](run_rows.md)에서 첫 판단과 명령을 그대로 둔 채 뒤쪽 수량을 음수로 바꿨다. 명령이 없는 95행도 두 SDK가 거절했다. 각 설치 경로는 150회 조회에서 모순 120건을 거절하고 원래 실행 6개를 다시 읽었다. 중간 구간, 이전 요약, 서로 다른 호가와 주문 시장을 보존했다. 두 실행의 첫 차이를 비교하는 경우는 [#2241](https://github.com/hyophyop/qmtl/issues/2241)에서 따로 검증한다.

로컬 전체 검사(Python 2,064건, Haskell, Rust, 문서와 설치판)와 브랜치·PR 검사가 통과했다. 96행의 Python 검증 중앙값은 이전 0.0683ms에서 첫 구현 0.4235ms로 늘었고, 판단 필드 사본을 없앤 뒤 0.2960–0.3033ms였다. 12,430개 판정과 전송량은 정리 전후 같았다. 검증 p99는 이전보다 늘었고 왕복 비용 증감은 섞였다.

## M44 · 기록 비교에서 전용 상태의 판본과 초기값 확인

[#2241](https://github.com/hyophyop/qmtl/issues/2241)의 [첫 상태 차이 검증](comparison_state.md)에서는 서로 다른 초기값이 첫 판단에서 같아지고 10행의 판본 4에서 갈라지는 사례를 확인했다. 서비스는 이전에 받아들인 이력 7개를 거절했다. 설치한 네 경로는 각각 12개 실행을 열고 이전에 통과한 20건을 포함해 요약 32건을 거절한 뒤 정상 결과를 다시 읽었다. 두 SDK는 비교 중에 실행을 변경하지 않았다. 보고되지 않은 행의 실제 갱신 여부는 요약으로 판정하지 않는다.

로컬 전체 검사(Python 2,078건, Haskell, Rust, 문서와 설치판)와 브랜치·PR 검사가 통과했다. 중복 검사를 줄이기 전후의 이력·응답 판정 9,355개가 일치했다. Python의 96행 전체 비교 중앙값은 이전 판본보다 18.9–19.3% 줄었고 차이가 없는 응답만 받는 구간은 약 1.4–1.5µs 늘었다. 본문 크기는 같았다. 일부 최대 지연은 늘었고 Rust 왕복 시간의 증감은 섞였다.

## M45 · 실행 요약의 첫 시도와 관측 구간 대조

[#2243](https://github.com/hyophyop/qmtl/issues/2243)의 [두 시장 사례](summary_observations.md)에서 1행의 순번 41은 Y를 기다리는 첫 시도다. 2행의 순번 501에서 X를 사는 첫 판단을 했다. 마지막 사건은 9ms에 발생해 11ms에 도착했고 12ms에 적용했다. 요약에는 수신 구간 0–11ms를 남겼다. 자동 만료가 뒤따라도 수신 구간이 달라지지 않는다.

로컬 전체 검사(Python 2,100건, Haskell, Rust, 문서와 설치판)와 브랜치·PR 검사가 통과했다. 설치한 네 경로는 각각 모순 132건을 거절하고 원래 실행 10개를 다시 읽었다. M15와 M27의 요약 함수가 각각 낸 결과도 확인했다. Python의 경계 판정 16,748개가 정리 전후 일치했다. 96행에서 Python 응답 검증과 Rust 요약 검사의 중앙값이 줄었다. 전송량은 같았다. 일부 최대 지연과 짧은 심사 사례의 검사 비용은 늘었다. 거래소 실측과 실계좌 주문은 생략했다.

## M46 · 기록 심사 요약과 계정 원장 대조

[#2246](https://github.com/hyophyop/qmtl/issues/2246)의 [두 시장 심사](recording_summary.md)에서 모사 체결 1건과 승인 전 기록 체결 0건을 구분했다. 실행이 끝나도 예약이 있으면 확정 귀속은 `null`이다. 다른 슬롯의 취소가 확인된 뒤 다시 읽으면 두 슬롯은 각각 90과 0을 보였다. 평가 호가가 내려간 별도 실행은 −100이었다.

로컬 전체 검사(Python 2,109건, Haskell, Rust, 문서와 설치판)와 GitHub의 브랜치·PR 검사가 통과했다. 설치한 네 경로는 각각 모순 127건을 거절하고 원래 실행 14개를 다시 읽었다. 같은 접수증으로 두 번의 서비스 재시작과 전략 중단을 확인한 별도 시험에서도 경로별로 정상 44건을 보존하고 모순 15건을 거절했다. M15·M27 요약 함수의 결과도 확인했다. 정리 전후 Python 경계 판정 두 묶음이 일치했다. 같은 검사를 수행하는 첫 구현에서 반복 비교를 줄여 Python 검증 중앙값을 낮췄다. 검사를 추가하기 전보다 검증 비용이 늘었다. 전송량은 같았고 왕복 p99는 회차별로 달랐다. 거래소 실측과 실계좌 주문은 생략했다.

GitHub에서 구현 브랜치만 새로 복제해 `efacdd7d`의 설치판으로 [M6 실습](campaign.md)을 다시 실행했다. [8조합의 원자료](https://github.com/hyophyop/qmtl/tree/next/verification/m46-recording-summary/campaign)와 M6의 `9b6a62c2`를 대조했다. 24개 실행에서 판단 404행과 주문·상태가 일치했다. 정상과 지연·철회 시 순자산은 각각 100,780센트와 100,790센트였다. 지연 시 첫 차이는 22번째 판단이었다.

원장의 `audit_count`는 정상 46→7, 지연·철회 23→4로 달라졌다. 예약·체결·정산은 각각 6건과 3건 그대로다. [M8의 평가 규칙](consistency.md)에 따라 호가 40건 또는 20건을 각각 장부에 올리던 방식에서 마지막 원천 위치 Q60(950ms) 한 건으로 바뀌었다. 아래 명령으로 이번 원자료와 요약을 다시 대조할 수 있다.

```sh
uv run --locked python -m scripts.campaign_trial verify verification/m46-recording-summary/campaign
```

## M47 · 예측 입력과 판단의 인과성

[#2248](https://github.com/hyophyop/qmtl/issues/2248) · [#2249](https://github.com/hyophyop/qmtl/issues/2249) · [확인한 동작과 재현 명령](design_results.md#m47)

로컬 전체 검사(Python 2,129건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52583914073)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52583956674) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M48 · 부호 있는 목표와 슬롯별 주문 계획

[#2250](https://github.com/hyophyop/qmtl/issues/2250) · [#2251](https://github.com/hyophyop/qmtl/issues/2251) · [확인한 동작과 재현 명령](design_results.md#m48)

로컬 전체 검사(Python 2,156건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52597559849)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52597566327) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M49 · 동적 입력과 여러 원천의 이력 인계

[#2252](https://github.com/hyophyop/qmtl/issues/2252) · [#2253](https://github.com/hyophyop/qmtl/issues/2253) · [#2254](https://github.com/hyophyop/qmtl/issues/2254) · [확인한 동작과 재현 명령](design_results.md#m49)

로컬 전체 검사(Python 2,175건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52620248181)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52620255643) 검사가 통과했다. 외부 실측과 실주문은 생략했다. 앞선 `d1a321b2`의 첫 로컬 실행에서 1MiB 요청의 마지막 바이트를 기한 직전에 받는 시험이 `kernel_unavailable`로 실패했다. 최초 원인은 확인되지 않았다. 같은 커밋에서 기한을 유지한 채 커널 통신 시험 18건, 해당 사례의 추가 반복 12회와 전체 재검사를 통과했다.

## M50 · 소비자별 계산 공유와 배치 전환

[#2255](https://github.com/hyophyop/qmtl/issues/2255) · [#2256](https://github.com/hyophyop/qmtl/issues/2256) · [확인한 동작과 재현 명령](design_results.md#m50)

로컬 전체 검사(Python 2,210건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52912880702)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52912886428) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M51 · 계정 자원 예약과 실행 경계

[#2257](https://github.com/hyophyop/qmtl/issues/2257) · [#2258](https://github.com/hyophyop/qmtl/issues/2258) · [확인한 동작과 재현 명령](design_results.md#m51)

로컬 전체 검사(Python 2,225건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52917532648)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52917543402) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M52 · 연속 배분과 전략별 성과 대사

[#2259](https://github.com/hyophyop/qmtl/issues/2259) · [#2260](https://github.com/hyophyop/qmtl/issues/2260) · [#2273](https://github.com/hyophyop/qmtl/issues/2273) · [#2277](https://github.com/hyophyop/qmtl/issues/2277) · [확인한 동작과 재현 명령](design_results.md#m52)

로컬 전체 검사(Python 2,327건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52925262141)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52925266951) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M53 · 거래·증분 호가 복구와 경로 교체

[#2261](https://github.com/hyophyop/qmtl/issues/2261) · [#2262](https://github.com/hyophyop/qmtl/issues/2262) · [확인한 동작과 재현 명령](design_results.md#m53)

로컬 전체 검사(Python 2,373건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52930170128)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52930189365) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M54 · 두 시장의 완료 봉과 조합 전략

[#2263](https://github.com/hyophyop/qmtl/issues/2263) · [#2264](https://github.com/hyophyop/qmtl/issues/2264) · [확인한 동작과 재현 명령](design_results.md#m54)

로컬 전체 검사(Python 2,401건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52944451239)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52944458319) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M55 · 월드 재평가와 승인 범위

[#2265](https://github.com/hyophyop/qmtl/issues/2265) · [#2266](https://github.com/hyophyop/qmtl/issues/2266) · [확인한 동작과 재현 명령](design_results.md#m55)

로컬 전체 검사(Python 2,429건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52950067657)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52950080707) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

## M56 · 월드 전 과정과 설치판 복구 검증

[#2267](https://github.com/hyophyop/qmtl/issues/2267) · [#2268](https://github.com/hyophyop/qmtl/issues/2268) · [#2280](https://github.com/hyophyop/qmtl/issues/2280) · [확인한 동작과 재현 명령](design_results.md#m56)

로컬 전체 검사(Python 2,453건, Haskell, Rust, 문서와 설치판)와 [브랜치](https://github.com/hyophyop/qmtl/actions/runs/52956785803)·[PR](https://github.com/hyophyop/qmtl/actions/runs/52956859418) 검사가 통과했다. 외부 실측과 실주문은 생략했다.

M46 이후의 [42개 설계 대조](design_audit.md)를 마쳤다. 두 언어의 대조표와 M46의 부분 구현 목록이 일치했다. Git 이력 없이 내보낸 같은 소스에서 `git`과 `gh`를 사용할 수 없을 때도 `--design-only --audit --json` 결과가 바이트 단위로 같았다. 설치판의 기록 복구는 두 SDK의 동기·비동기 경로별로 재기동 응답 188건과 계좌 응답 302건을 대조했다.
