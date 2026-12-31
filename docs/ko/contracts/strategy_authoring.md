# 전략을 한 번 작성해 월드에 제출하기

Concept ID: `SDK-AUTHORING`

[첫 실행](first_run.md)을 마쳤다면 아래 예제로 시작한다. 작성자는 규칙과 입력, 월드를 정한다. SDK가 선언을 [공통 전략 IR](../architecture/sdk.md)로 바꾸고 월드가 [평가부터 성과 확인까지](core_loop.md) 진행한다. 지원 범위와 재현 방법은 [SDK 검증 근거](#sdk-evidence)에서 작업별로 찾을 수 있다.

## 첫 전략과 첫 결과

예제 프로젝트에는 판본이 고정된 입력 `day1`과 기록용 월드 `paper`가 있다. 아래에서는 평가만 요청한다. `day1`은 프로젝트에 등록한 자료의 이름이다. 다른 프로젝트에서는 전략 코드를 유지하고 입력 바인딩만 바꾼다.

같은 언어의 코드 조각을 위에서부터 읽는다. [한 번에 실행하는 예제와 명령](../verification/authoring_guide.md)도 있다. 명령행 예제는 새 디렉터리 경로를 인자로 하나 받는다. 이미 있는 디렉터리에는 쓰지 않는다. 요약의 필드 순서와 들여쓰기는 결과 비교에서 제외한다. 첫 조각에서 새 출력 디렉터리 `folder` 아래에 로컬 프로젝트를 만든다. Python의 `folder`는 `pathlib.Path`다. Rust는 `PathBuf`와 `use qmtl::Strategy;`를 준비하고 `?`를 쓸 수 있는 함수 안에서 실행한다. [첫 평가와 내보내기 기대값](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/authoring_guide.json)은 두 언어에 같다.

```python
from qmtl import Quotes, Session

project = folder / "paper"
maker = Quotes("X", minimum=5, maximum=12, ceiling=2, lots=1)
with Session.local(project) as session:
    world = session.world("paper")
    run = world.submit(maker, data="day1")
    result = run.wait().summary()
```

```rust
use qmtl::{Feed, Session};

let project = folder.join("paper");
let maker = Strategy::quotes("X", 5, 12, 2, 1, None)?;
let session = Session::local(project, Feed::Guided)?;
let world = session.world("paper")?;
let run = world.submit(&maker, "day1")?;
let completed = run.wait()?;
let result = completed.summary();
```

먼저 Python에서 `print(result)`, Rust에서 `println!("{result}");`로 확인한다. 예제의 첫 판단은 X의 41번 호가에서 `empty`다. 6행 중 중복 1행을 빼고 5번 판단했으며 주문은 0건이다. 기록을 파일에 쓰는 절차는 첫 평가에 필요하지 않다.

첫 결과에서 요청 ID, 실행 참조, 평가 구간과 입력 충족 여부, 첫 판단 또는 보류 지점, 결과의 성격과 다음 조치를 읽는다. 입력 이름이 모호하면 허용된 후보만 보여 준다. 자료가 없으면 준비할 항목을 알린다. 사용자가 직접 파일을 읽어 전송 객체를 조립하거나 배치, 백필, 계측, 재개 순서를 제어할 필요가 없다. 이미 준비한 `Recording`이나 버전이 있는 입력 참조도 같은 자리에 전달할 수 있다.

- **기본 동작**은 해당 월드의 평가다. `data`는 월드에 단일 기본 입력이 설정됐을 때만 생략한다. 시점·입력 판본·기본 정책을 고정하고 확인할 수 있게 한다. 배치 지정이 없으면 `auto`로 요구 조건에 맞는 계획을 고른다. 연결 모드, 수신 계획, 계정 또는 승인 범위를 추정하지 않는다. 원격에서는 세션 생성만 `Session.connect` 또는 `Session::connect`로 바꾼다.
- **추가 동작**은 같은 전략으로 요청한다. Python의 `world.submit(maker, data="day1", action=simulate, placement=worker)`와 Rust의 `world.request(&maker, "day1")?.simulate().placement(worker).submit()?`는 기록용 모사를 선택한다. 월드 심사는 `campaign(account, slot)`을 선택한다. 각 동작은 자체 요청과 결과를 갖고, 월드 정책이 진행시키는 내부 단계는 원래 실행에 연결된다. 평가로부터 모사·심사·실전 승인을 추정하지 않는다.
- **제출 전 확인**은 같은 요청의 `explain()`으로 한다. 확장한 규칙, 자동 선택값과 출처, 필요한 이력·트리거·권한·빌드, 실행 후보와 탈락 이유를 보여 준다. 로컬 선언 검사는 오프라인으로 가능하다. 월드 조회가 필요한 항목은 미확인으로 표시한다. 조회로 구독, 주문, 예약, 승인을 만들지 않는다. 확인한 계획을 지정해 제출하면 바뀐 전제는 재확인을 요구한다.

공통 제출은 기존 `Session.submit`, `run_strategy`, `submit_campaign`과 함께 제공한다. Python `Trial`의 모사 기본값과 Rust `Trial`의 명시적 동작 선택을 유지한다. 새 호출에서 그 객체를 넘기면 명시된 동작을 보존하고, 서로 다른 두 동작이나 배치를 함께 지정하면 전송 전에 충돌을 알린다. 각 언어에서 상세 입력·이력 보충·복구 범위·기한·아티팩트를 지정할 수 있어야 한다.

월드에 접속하기 전에 Python의 `explain(maker)["required_features"]`나 Rust의 `maker.explain()["required_features"]`로 [기능과 최초 사용 위치](../architecture/sdk.md)를 확인한다. 예를 들어 `/decision/updates/0/2/1`은 첫 갱신식의 첫 인자다. 상태 갱신을 바꾼 뒤 다시 조회하면 필요한 기능이 달라질 수 있다. 빌드, 접근 권한과 실행 가능 여부는 월드와 확인한다.

### 기록 월드의 입력과 요청 참조

[이름 선택·계획 재확인·응답 유실 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_submission.json)는 `authoring@1` 기능이 있는 `paper` 월드를 대상으로 한다. 예제의 유일한 기본 입력은 `day1@7`이다. `gap@7`은 같은 자료에서 완료 봉 하나를 뺀 보류 사례다. 예제 프로젝트의 자동 배치는 기한을 요구하지 않을 때 검증된 로컬 계산을 선택한다. 명시적인 `worker`는 격리된 계산을 요구한다. 실행 근거가 없는 기한은 완화하지 않는다.

1. 현재 주체의 읽기 권한을 먼저 확인해야 한다. 허용된 입력 안에서만 이름과 `이름@판본`을 해석한다. 입력 생략은 읽을 수 있는 기본값이 정확히 하나일 때만 허용한다. 접근할 수 없는 이름과 없는 이름은 같은 `missing_data`다. `ambiguous_data`에는 읽을 수 있는 후보만 담는다.
2. `explain`은 입력의 판본·내용, 요청한 배치와 선택 결과, 정책·권한 판본·빌드·책임 주체를 고정한다. 제출 시 전제가 달라지면 `recheck_required`로 보류하고 읽기 철회가 우선한다. 확인은 접수나 실행 승인이 아니다. 같은 키로 이미 접수한 요청은 원래 해석과 대조한다. 이름을 다른 판본으로 다시 해석해 재시도하거나 다른 실행을 만들지 않는다.
3. 두 SDK는 쓰기 호출 전에 프로젝트·주체·월드별 비공개 기록을 확정해야 한다. `world.requests()`로 미확정을 포함한 로컬 요청 ID를 찾고 현재 권한으로 `lookup`한다. 참조에는 요청과 해석의 근거를 남기고 접속 정보와 자격 증명은 제외한다. 자동 ID의 보존 실패는 `request_id_required`다. 명시한 ID도 보존할 수 없으면 `reference_unavailable`로 중단한다. 응답 유실은 `outcome_unknown`과 원래 ID로 보고한다. 같은 키의 중복 제출은 접수된 작업을 자동 재개하지 않는다.
4. 유한 작업의 대기는 조회만 한다. 완료·보류·지정 단계에서 반환하고 기한까지 도달하지 못하면 요청과 실행을 가리키는 `timeout`을 돌려준다. 판단이 미준비인 채로 평가 구간을 끝낼 수 있다. 첫 보류 지점과 누락된 입력, 모의 명령과 실제 효과를 구별해야 한다. 기록 모사의 철회는 별도 요청이며 취소 완료를 뜻하지 않는다.

### 미확정 요청 복구

[두 저장소의 같은 요청 ID](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/request_recovery.json)를 구분한다. 첫 기기에서 `day1@7`을 보관한 뒤 접수 전에 멈출 수 있다. 같은 주체가 다른 기기에서 같은 ID로 `gap@7`을 접수했다면 첫 기기의 `world.lookup`은 `request_conflict`로 멈춘다. 이 조회로 다른 실행을 재개하거나 철회할 핸들을 만들지 않는다.

1. 동기·비동기 `world.lookup`은 현재 주체의 읽기 권한과 서버의 접수 결과를 먼저 확인한다. 읽기가 철회됐거나 미접수인 경우 원래 거절을 유지한다. 로컬 파일은 권한이나 접수의 근거가 될 수 없다.
2. 읽을 수 있는 접수증에는 인증된 프로젝트·주체·월드의 불투명한 참조 범위가 대응한다. 서버가 조회 응답에 `reference_scope`를 함께 주면 이를 사용한다. 이 필드가 없는 이전 서버에서는 같은 세션의 `references`로 범위를 조회한다. 잘못된 범위 값은 `invalid_response`다.
3. 그 범위와 요청 ID의 비공개 참조 하나만 확인한다. 해당 파일이 없으면 다른 기기에서처럼 허용된 접수증을 읽을 수 있다. 기존 파일의 형식·소유·접근 제한·무결성을 확인하지 못하면 `recovery_required`로 멈춘다. 다른 참조의 손상은 이 조회를 막지 않는다.
4. 참조가 있으면 그 요청의 확정한 동작·실행 계획·입력 바인딩으로 대조한다. 같은 판본을 가리키는 이름과 고정 참조, 생략한 기본값과 같은 명시값은 같은 해석을 쓴다. 현재 읽기 권한의 판본을 과거 값으로 되돌리지 않는다. 해석이 다르면 `request_conflict`로 멈추고 보관한 파일과 접수증을 모두 보존한다. 새 계획을 제출하려면 새 ID를 쓴다.
5. 조회에는 참조 쓰기, 자동 제출·재개·철회가 없다. 이미 받은 핸들은 원래 접수증을 기준으로 다시 읽는다. 확인한 뒤의 재개와 철회는 별도 명시 동작이다.

### 접수증을 받은 실행의 조회와 재개

[두 실행 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/accepted_run.json)처럼 복구로 서버의 접수 기록이 과거로 돌아갈 수 있다. 같은 주체가 같은 ID와 같은 계획을 다시 제출해도 새로 부여한 실행은 다른 실행이다.

- `world.lookup(요청 ID)`는 현재 접수를 찾는다. 반면 이미 받은 핸들의 `status`, `result`, `trace`, `wait`, `resume`은 **접수증의 실행 ID**로만 원래 실행을 지정한다. 실행 요청을 처리하기 전에 서버가 대상을 확정한다. 응답의 전체 접수증도 원래 값과 대조한다.
- 읽기가 철회됐으면 `read_revoked`가 우선이다. 원래 실행이 사라졌으면 `not_found`에서 멈춘다. 요청 ID로 대체하거나 다른 실행을 자동 재개·제출하지 않는다. 같은 ID가 가리키는 현재 접수는 원래 접수증과 대사한 뒤 이용한다.
- 재개 응답이 유실되면 `outcome_unknown`과 원래 요청 ID를 보존한다. 재전송하지 않고 원래 핸들의 상태나 현재 접수증을 조회해 진행 여부와 실행 ID를 확인한다. 철회는 원래 모사 실행을 대상으로 하는 별도 요청이다.
- 이 규칙은 접수증을 가진 실행 핸들의 보장이다. 로컬의 미확정 요청 참조에는 원래 실행 ID가 없을 수 있다. 서버의 모든 접수·원장 기록과 받아 둔 접수증을 함께 잃었다면 같은 ID와 계획만으로 과거 실행을 식별할 수 없다.

### 실행 핸들의 대기 기한

Python `run.wait(timeout=초, stage=단계)`와 Rust `run.wait_until(단계, 기간)`은 동기·비동기에서 같은 [시계 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/wait_deadline.json)를 따른다. 기본은 10초이며 단계 지정은 선택이다. 이 규칙은 접수한 기록 실행에 적용한다.

- 양수이면 대기를 시작한 단조 시각부터 기한 **직전**까지가 관측 구간이다. 조회 배정과 전송, 응답 대조, 다음 조회까지의 대기가 모두 포함된다. 기한에 이르면 새 조회를 시작하지 않는다. 그때까지 검증을 마치지 못한 결과와 오류는 반환하지 않는다.
- 0은 현재 권한으로 한 번만 조회한다. 통상적인 전송 제한을 따르고 재조회하지 않는다. 저장된 요약으로 대신할 수 없다.
- 구간 안에서 확인한 완료·진행 불가·지정 단계 이상은 그 관측을 반환한다. 먼저 확인한 조회 오류는 유지한다. 시간 만료 또는 한 번의 조회에서 미도달이면 `wait` 단계의 `timeout`에 원래 `request_id`와 `run`을 담는다.
- 시간 만료와 대기 취소는 실행과 주문을 바꾸지 않는다. 같은 핸들로 다시 읽을 수 있다. 이미 발송한 읽기는 나중에 끝날 수 있다. 스케줄러 지연이나 진행 중인 시스템 호출 때문에 호출자에게 제어가 돌아오는 시각까지 보장하지 않는다.

### 접수한 실행의 단계와 완료

두 SDK는 [단계·보류·완료 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_progress.json)대로 `paper`의 진행 정보를 먼저 확인한다. 요약과 진행 정보에 같은 모순이 있어도 `invalid_response`다. 최초 접수 결과와 이후의 모든 조회·재개에서 검사한다. 거부한 관측으로 단계에 도달했다고 알리거나, 자동 재요청·재개·주문을 하지 않는다. 이전 핸들로 원래 실행을 다시 읽을 수 있다.

- 평가·기록 모사·철회에서 진행 중이면 `state`와 `stage`가 같은 `accepted`, `committed`, `propagated` 중 하나다. 완료는 `state=complete`, `stage=reconciled`, `complete=true` 세 값이 함께 있을 때뿐이다. 전파 전에는 `allowed`가 거짓이다. 완료로 현재 권한이나 주문 취소를 추정하지 않는다.
- 보류 시 상태는 진행 단계와 구별되는 사유다. 완료와 허용은 모두 거짓이며 마지막으로 확인한 진행 단계를 유지한다. 심사 결정이 없으면 접수 또는 그 지점의 보류만 가능하다. 게이트웨이가 `phase=accepted`와 함께 보고한 실패 위치(예를 들어 `dag`)는 진단용이다. 후속 실행 단계나 심사 단계를 뜻할 수 없다. 연구 월드의 `history_ready`나 `following`은 보류 사유로도 쓰지 않는다.
- 심사 결정이 있으면 `stage`는 결정의 `phase`와 같고 `held`일 때만 `evaluation`이다. 상태는 보류 사유가 있으면 그 사유, 그 외에는 결정 단계다. 승인 대기인 `missing_approval`은 `candidate`로 표시한다. 평가 보류·후보·승인에는 실행 목표가 없다. 확정·전파·대사는 기록 또는 중단이 목표다.
- 기록을 시도할 수 있는 월드의 결정(`active`)은 차단 사유 없이 대사된 기록 목표에 한한다. 진행 정보의 `allowed`는 기본적으로 이 값과 같다. 기록 목표에서는 대사 후 기록 완료까지 작업이 남을 수 있다. 과거의 기록 완료와 현재 권한은 별개다. 중단 목표는 항상 `withdrawn`이며 대사 때 완료된다. 미결 주문은 남을 수 있다.
- 대사 후 재생 검증이나 기록이 실패하면 월드의 최신 결정을 다시 확인한다. 이미 완료됐거나 권한이 바뀌었으면 그 상태를 우선한다. 여전히 기록이 가능한 미완료 모의 실행에서만 `active=true`인 채 `allowed=false`, `complete=false`로 보류할 수 있다. 이때 `state`는 기록 실패 사유이고 `stage`는 `reconciled`다. 진행 단계, 승인 대기, 중단 또는 연결·접근·결과 불명 오류는 이 사유로 쓸 수 없다. 비어 있지 않은 복구 안내(`next`)를 요약에도 그대로 표시한다. 보류를 관측해도 기록을 다시 시도하지 않는다.
- 실행 행·명령·가상 명령의 개수는 각각 해당 목록과 일치하는 정수다. 명령 목록은 필수이고 행이나 가상 명령의 생략은 빈 목록이다. 접수나 진단 시점, 평가·모사의 전파 전과 별도 철회 실행에는 자체 기록이 없다. 가상 명령은 평가에만, 기록 명령은 모사 또는 대사 후의 기록 심사에만 속한다. 중단을 처리하는 심사에는 그 실행에서 이미 기록한 명령이 남을 수 있다.

이전에 기록을 마친 심사를 다시 승인하면 현재 지시가 `committed` 또는 `propagated`로 돌아가도 이미 기록한 명령이 남는다. [재승인 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/rechecked_commands.json)처럼 이 단계의 기록 명령은 같은 심사 근거로 이어진 결정 이력에 이전 대사와 이후 `recheck`가 있어야 한다. 최초 승인과 활성화에서 시작해 적용·대사 순서와 중단 여부를 확인한다. 이력의 판본은 1부터 현재 결정 직전까지 연속이고 현재 목표 판본은 마지막 재승인 직후의 판본이다. `propagated`라면 그 뒤 적용까지 확인한다.

심사 응답에 기록 원장 `posted`가 있으면 재승인·대사 완료·중단 중에도 그 목록의 신규·정정·취소 요청이 1부터 세는 재생 행의 `command` 및 기록 목록 `orders`와 순서대로 일치해야 한다. 명령 수가 0이면 원장에도 요청이 없어야 한다. 빈 원장과 시세 표시만 있는 원장은 명령이 없다. 체결과 취소 확인은 새 요청으로 세지 않는다. 명령을 낸 행은 증가하고 명령 ID는 중복되지 않는다. 원장에 없는 시장은 해당 행에서 대조한다. 이미 기록된 수량과 예약을 보존하되 재승인 지시까지 대사하기 전에는 새 기록 권한과 완료를 인정하지 않는다. 응답 안의 일관성 검사로 서버 원장의 진위를 독립적으로 증명할 수는 없다.

<a id="observed-run-rows"></a>

### 실행 결과의 모든 행 확인하기

[행별 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_rows.json)의 평가와 모사는 관측한 행 전체를 검사한다. 중간 결과와 완료한 결과, 첫 판단·보류 뒤의 사건과 중복 사건, 명령 없는 행을 포함한다. `authoring@1`의 이전 요약에 첫 판단의 상세 정보가 없어도 같은 기준이다. 아직 행이 없는 경우에는 행을 요구하지 않는다.

- 평가와 모사는 첫 판단을 기다리는 동안에도 접수증에 있는 [명명된 출력](../architecture/sdk.md) 선언을 확인한다. `decision.outputs`는 IR 3의 `compose@1`에서만 허용한다. [접수증 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/aligned_outputs.json)처럼 출력 목록의 크기, `[이름, 단위, 식]` 배열 형식, 이름과 단위를 확인한다. 형식이 틀리거나 이름이 겹치면 실행 참조를 내주기 전에 `invalid_response`로 거부한다. 출력 선언이 없는 이전 접수증도 읽을 수 있다.
- 각 행의 원래 사건과 자동 여부, 판단 여부와 출력은 [기록 비교](#recorded-comparison)의 필드와 형식을 따른다. 사건·수신·적용 시각은 한 행 안에서 역행하지 않는다. 자동 사건은 타이머다. 판단을 생략한 이유와 판단한 출력을 섞지 않는다. 예를 들어 매수 수량은 양의 로트이고, 입력은 Y의 호가여도 주문 대상은 X일 수 있다. 명령은 아래 규칙으로 별도 대조한다.
- 접수한 전략의 IR 3에서는 초기값과 판본 0부터 [전용 상태](../architecture/sdk.md)를 대조한다. 각 행에 선언한 이름과 단위가 모두 있고 다른 이름은 없어야 한다. 같은 판본이면 값까지 같아야 한다. 다음 판본은 상태가 있는 전략에서 한 단계씩만 올라가고 같은 값을 다시 쓸 수 있다. 상태가 없는 IR 3은 빈 값과 판본 0을 유지한다. 이전 IR의 행에는 `private`이 없다.
- 한 행이라도 위반하면 그 응답을 `invalid_response`로 거절한다. 원래 접수증으로 다시 조회한다. 검증은 응답 하나 안의 관측 구간을 대상으로 한다. 모든 판단을 다시 계산하거나 명령의 체결을 확인하지 않는다.

### 기록 행과 명령 목록 확인하기

평가·모사의 응답에서 관측된 각 행에는 `command`가 있다. 값이 `null`이면 명령이 없다. 나머지 명령을 행 순서대로 읽으면 평가의 `hypothetical`, 모사의 `orders`와 같아야 한다. 반대 목록은 비어 있다. 중간 결과도 관측한 구간에 같은 검사를 적용한다. 심사와 별도 철회에는 위의 실행 단계별 소유 규칙을 적용한다. 정정·취소 **요청**은 거래소의 승인이나 취소 확인을 뜻하지 않는다.

- 신규는 `[명령ID, "new", 시장, 가격, 수량]`, 정정은 `[명령ID, "amend", 대상 주문ID, 가격]`, 취소는 `[명령ID, "cancel", 대상 주문ID]`다. 명령 ID는 관측 구간 안에서 한 번만 쓴다. 대상 주문 ID는 여러 명령이 참조할 수 있다.
- ID와 시장에는 기록 비교의 이름 규칙(영문자·숫자·밑줄·하이픈 1~80자), 가격에는 부호 있는 64비트 정수 틱, 수량에는 양의 64비트 부호 없는 정수 로트를 쓴다. 두 목록의 값과 형식이 일치해야 한다. 참·거짓을 수량으로 읽을 수 없다.
- [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_commands.json)처럼 개수만 맞거나 두 곳이 똑같이 잘못된 형식이면 `invalid_response`로 거절한다. 원본 접수증으로 다시 조회한다. 이 검사는 같은 응답 안에서의 일관성을 확인한다. 두 곳에서 모두 같은 형식으로 바꾼 유효한 값의 진위는 원본 저널과 대사해야 한다.

### 세션을 닫은 뒤 원래 실행 다시 열기

[실행 참조 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_reference.json)처럼 실행을 접수한 다음 `str(run.reference())`를 보관한다. Rust에서는 `run.reference().to_string()`을 쓴다. 나중에 Python의 `world.reopen(saved)` 또는 Rust의 `world.reopen(&saved.parse::<RunReference>()?)?`로 다시 연다. 비동기 경로에서 네트워크 호출을 기다리는 방법은 `lookup`과 같다. 참조 생성과 해석에는 연결이 필요하지 않다.

- 형식은 `paper@1:<실행 ID>:<접수증 대조값>`이다. 실행 ID는 영숫자로 시작하고 영숫자·밑줄·하이픈만 쓰는 ASCII 1~80자다. 대조값은 접수증 전체를 정규화한 UTF-8 바이트의 SHA-256 소문자 십육진수 64자다. 모든 객체의 키를 유니코드 코드 포인트 순으로 정렬하고 배열 순서를 유지한다. JSON은 구분자 공백 없이 쓰며 비ASCII 문자를 이스케이프하지 않는다. 줄바꿈을 덧붙이지 않는다. 예제의 축약한 접수증은 부호화만 검산한다.
- 형식이 맞지 않으면 연결 전에 `invalid_input`을 반환한다. 유효한 참조는 현재 프로젝트와 주체로 해당 실행을 한 번 조회한다. 권한 철회와 미접수는 위의 접수증 규칙을 따른다. 같은 실행 ID의 접수증이 대조값과 다르면 `recovery_required`로 멈춘다. 대조 후에는 최신 상태가 담긴 실행 핸들을 돌려준다.
- 참조는 권한이 아니다. 안전한 곳에 보관한다. 전체 계획·접속 정보·자격 증명은 넣지 않는다. 미확정 요청의 비공개 파일을 읽거나 쓰지 않고, 요청 ID로 대체하거나 자동 제출·재개·철회하지 않는다. 응답을 받지 못했다면 먼저 요청 ID로 복구한다.

### 판단과 명령 보류를 따로 읽기

`summary()`는 조회 시점까지 확인한 [실행 기록](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/first_result.json)을 요약한다. 행 번호는 자동 사건까지 포함해 1부터 센다. 같은 요청을 다시 읽어도 실행은 진전되지 않는다.

- `decisions`는 판단을 시도한 횟수다. `seq`, `intent`, `width_ticks`는 첫 시도에 속한다. `valid_decisions`는 여기서 `unavailable`을 뺀다. 빈 매수, 유지와 철회도 유효한 판단이다. 판단을 건너뛴 중복과 미확정 봉은 어느 수에도 넣지 않는다.
- `first_decision`은 첫 유효 판단의 `row`, `automatic`, 사건 `event`(종류와 세 시각, 있을 때 시장과 순번), `intent`와 그 출력 필드다. 사건의 시장과 주문 대상 시장은 다를 수 있다. 예를 들어 완료 봉 2행에서 목표량을 8로 정하고도 호가가 없어 주문을 보류할 수 있다. 기존 `first_valid`는 명령 보류가 없는 첫 유효 호가 판단의 [시장, 순번, 행]이다.
- `first_input_hold`는 판단에 필요한 입력이 준비되지 않은 첫 행의 `row`, `reason`, `missing_end_ms`다. 이력 보충 단계에서 멈추면 행은 없고 첫 누락 시각을 쓴다. 한 시장만 관측한 정렬 대기는 `preparation`에 두고 유효 판단도 다른 보류도 없을 때만 첫 준비 행을 입력 보류로 센다. 선택형 부재를 받아 판단했다면 입력 보류가 아니다. `input_ready`는 구간에 입력 보류가 있으면 거짓, 보류 없이 판단했으면 참, 양쪽 모두 없으면 미정이다.
- `first_command_hold`는 유효 판단 후 명령 계획이나 접수가 막힌 첫 `row`와 `reason`이다. `hold_row`와 `hold`에는 두 보류 중 먼저 나타난 것을 남긴다. 없는 첫 기록은 `null`이다. 이후 회복과 취소 확정은 원기록에서 확인한다. 첫 보류는 현재 미결 잔량을 의미하지 않는다.
- `next`는 월드의 안내와 철회 의무를 우선한다. 명령 보류가 있으면 주문·호가 근거와 남은 의무를 대사하고 입력 보류도 있으면 그 지점을 함께 확인한다. 취소 대기나 호가 부재만으로 입력 보충이나 재제출을 권하지 않는다. 조회는 주문이나 승인 권한을 부여하지 않는다.

[두 시장과 독립 출력](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/aligned_outputs.json)에서 첫 행의 정렬 대기는 준비 구간에 포함한다. 주시장만 읽는 상태가 바뀌어도 같다. 첫 유효 판단은 3행, 첫 입력 보류는 5행의 완료 봉, 첫 명령 보류는 14행의 취소 대기다. 심사에서 평가가 실패한다. 첫 세 행 뒤에 시각이 맞는 호가 쌍만 이으면 후보가 된다. 두 경우 모두 심사만으로 실행 권한을 주지 않는다.

<a id="summary-observations"></a>

### 첫 시도와 관측한 구간 대조

[실행 요약 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/summary_observations.json)의 평가와 모사는 중간·완료 결과에서 같은 응답의 접수증·행·요약을 대조한다.

- `requested`는 접수증의 요청 배치, `placement`는 계획이 선택한 배치와 각각 일치한다. 예를 들어 `auto`를 요청해 `local`을 선택하면 둘을 바꿔 적을 수 없다.
- `seq`, `intent`, `width_ticks`는 첫 시도의 원래 사건 순번, 의도와 관측한 틱 폭이다. 시도가 없으면 셋 모두 `null`이다. 시도에 순번이나 폭이 없으면 그 값만 `null`이다. 틱 폭은 음이 아닌 64비트 부호 없는 정수다. `interval_ms`는 자동 사건을 제외한 첫 행과 마지막 행의 **수신** 시각 쌍이다. 해당 행이 없으면 `null`이다. 명시한 타이머는 포함한다.
- `alignment`로 입력을 기다릴 때 `positions`는 [기록 비교의 이름](#recorded-comparison)과 양의 64비트 부호 없는 순번을 담은 두 원소 배열의 목록이다. 같은 시장이 두 번 나올 수 없다. 형식을 확인한 뒤 준비 행을 구분한다.
- 위 요약 필드는 값이 없어도 이름을 포함해야 한다. 숫자와 참·거짓을 섞지 않는다. `first_decision`·`valid_decisions`·`first_input_hold`·`first_command_hold`가 모두 없는 이전 `authoring@1` 형식은 첫 판단 또는 보류 중 앞선 행에서 순번·의도·폭을 읽는다. 일부만 있는 형식은 허용하지 않는다.
- 모순이 있으면 `invalid_response`로 거절한다. 같은 접수증으로 원래 실행을 다시 조회할 수 있다. 요약을 고치거나 실행을 자동으로 재개하지 않는다. 틱 폭을 원천 봉으로 다시 계산하지 않는다.

<a id="recording-summary"></a>

### 기록 심사 요약과 계정 대조

[심사 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_summary.json)의 `world` 실행 핸들은 같은 응답의 심사 기록과 `summary()["recording"]`을 대조한다. [명령과 기록의 연결](../verification/run_commands.md)과 [전략별 귀속](../architecture/portfolio.md)의 적용 결과를 읽는다.

- `campaign` 응답에 기록 목록 `posted`가 있으면 요약에 아래 아홉 필드가 필요하다. 다른 동작이나 기록 목록이 없는 응답에는 `recording`이 없다. [이전 형식](../verification/first_result.md)이 요약 전체에서 이 항목을 생략하면 그대로 읽는다. 제공한 값은 같은 규칙으로 대조한다. 월드가 다음 행동을 안내하면 요약의 `next`와 일치해야 한다.
- `simulated_commands`와 `simulated_fills`는 모사 명령 수와 중복을 뺀 모사 체결 건수다. 모사 결과가 없으면 둘 다 `null`이다. `recorded_fills`, `cancel_requests`, `cancel_confirmations`는 이 실행의 기록 목록에서 각각 `fill`, `cancel`, `released`를 센다. 체결·취소 확인은 앞선 요청과 해당 사건에 연결하며 같은 통지를 두 번 세지 않는다. 취소 요청만으로 예약을 풀지 않는다.
- `account_reserved_lots`는 이 실행이 속한 계정 전체의 매수 예약 수량이다. 계정 요약과 원장 잔액, 미결 수량을 대조한다. `confirmed_slot_net`은 이 실행의 배정이 확인되고 실행이 완료되고 계정 대사까지 끝난 경우에만 해당 슬롯의 실현액과 미실현액을 더해 비용을 뺀 값이다. 그 전에는 `null`이다. 계정 합계나 다른 슬롯의 값을 대신 쓰지 않는다. 대사 상태는 조회할 때마다 다시 확인한다.
- `exclusion_estimate`와 `venue_responses`는 미측정이므로 `null`이다. 모든 건수와 수량은 음이 아닌 정수다. 귀속액은 음수·0·양수일 수 있다. 누락·참거짓과 숫자를 구분한다. 모순된 응답은 `invalid_response`로 거절하고 원래 실행을 다시 조회할 수 있다. 조회는 심사·기록·주문을 진행하지 않는다.

## 템플릿을 벗어나기

창만 바꾸려면 Python에서는 `maker.window(30)`, Rust에서는 `maker.window(30)?`로 충분하다. 원래 선언은 그대로 둔다. 아래는 같은 변경을 입력부터 직접 조합한 예다.

다음은 같은 B 전략의 완료 분봉 수만 60에서 30으로 바꾼다. `q`의 호가마다 판단하며, `lots`와 `ticks`는 단위를 부여한다. `full`의 관리 범위는 X의 매수 슬롯 하나다. 빈 집합의 범위는 같은 출력의 선언에서 정한다. 유일하게 정할 수 없으면 시장과 관리 슬롯을 명시하도록 요구한다.

나머지 조각은 같은 함수 안에서 순서대로 선언한다. Python의 연산 검사기는 모듈에 등록된 생성자를 확인하므로 파일 맨 위에서 `from qmtl import Full, Missing, Observed, Ticks, operation`을 실행한다. Rust는 모듈에서 `use qmtl::{Observed, Result, Strategy};`를 가져오고 `world.registry()?`로 얻은 `registry`를 함수에 넘긴다. 예제 월드에는 `desk.half_edge`와 `desk.confirm_bid`가 있다. 두 언어 모두 마지막 조각의 `watch`를 같은 세션에서 Python은 `world.register(watch)`, Rust는 `world.register(watch)?`로 등록한다. Python에서는 위의 `with` 블록을 나오기 전에 작성 함수와 등록을 호출한다. 이 단계에서는 전략 15개를 내보내고 평가를 더 요청하지 않는다.

```python
from qmtl import bid, full, inventory, lots, minutes, on, quote, ticks

q = quote("X")
width = minutes("X").closed(30).range_ticks()
ok = (q.ask - q.bid >= ticks(5)) & (width <= ticks(12)) & (inventory("X") + lots(1) <= lots(2))
maker30 = on(q).choose(ok, full(bid("buy", q.bid, lots(1))), full())
```

```rust
use qmtl::{bid, full, inventory, lots, minutes, on, quote, ticks};

let q = quote("X")?;
let width = minutes("X")?.closed(30)?.range_ticks();
let ok = (q.ask() - q.bid()).ge(ticks(5))
    & width.le(ticks(12))
    & (inventory("X")? + lots(1)).le(lots(2));
let maker30 = on(&q).choose(ok.clone(), full([bid("buy", q.bid(), lots(1))?]), full([]))?;
```

`on`, `choose`와 연산자는 불변 선언을 만든다. 현재 호가를 읽지 않는다. Python은 기호식을 `if`, `and`, 연쇄 비교 등으로 즉시 참·거짓으로 바꾸려 하면 해당 식과 대안을 알려 준다. Rust는 단위와 반환형을 가능한 범위에서 정적으로 검사한다. 두 경로 모두 경계에서 동적 입력을 다시 검증한다.

`closed(60)`이면 템플릿과 같은 논리 그래프여야 한다. `closed(30)`이면 다른 그래프다. 30개가 필요한데 하나라도 빠졌다면 미준비다. 유효한 조건이 거짓일 때만 빈 전체 집합을 내며 [관리 슬롯 철회](../architecture/decision_algebra.md)를 뜻한다. 수량 조건은 보유량에 원하는 수량을 더해 확인한다. 이 판단으로 실제 주문 가능량을 확정하지 않는다.

### 필요한 부분만 직접 정의하기

템플릿의 `expand()`는 같은 공개 선언을 반환한다. 부분식을 이름으로 참조하고, 입력·상태·트리거·출력을 교체하거나 합성한 뒤 그대로 제출한다. 예를 들어 다음 규칙은 두 번 연속 평가 가능한 호가에서 조건을 만족할 때만 매수 의도를 낸다. 중복과 미준비는 이전 값을 바꾸지 않는다. 이전 사건의 조건을 읽고 현재 조건을 다음 사건에 쓴다.

```python
from qmtl import state

prev = state("previous", initial=False)
confirmed = (
    on(q).update(prev, ok).choose(prev.value & ok, full(bid("buy", q.bid, lots(1))), full())
)
```

```rust
use qmtl::state;

let prev = state("previous", false)?;
let confirmed = on(&q).update(&prev, &ok).choose(
    prev.value() & ok.clone(),
    full([bid("buy", q.bid(), lots(1))?]),
    full([]),
)?;
```

- **사건 선택**과 **유효기간**을 독립 지정한다. 예를 들어 체결 때만 재판단을 추가하거나, 호가와 만료 때 판단하되 체결은 재고에만 반영할 수 있다. `on(quote, fill, timer)`는 사건별 처리식을 연결한다. 중복 사건은 도착 시각과 무관하게 한 번만 적용한다. 만료 시 호가 무효화와 철회는 해당 타이머의 처리식에 명시한다.
- **임의 조합**은 동일한 선언 인터페이스를 쓴다. 통계 피처, 모델, 여러 시장과 슬롯, 점수·목표·개별 주문 등을 반환하는 부분 그래프를 함수로 재사용한다. 언어별 단축 문법이 없는 연산도 양쪽의 `op(ref, inputs, params)`와 타입이 있는 포트로 연결한다. 전체 선언을 내보내고 다른 SDK에서 읽어 수정·재제출할 수 있다. 손실 없는 편집이 불가능한 버전은 원본을 유지하고 위치와 이유를 알린다.

### 가져온 전략의 상태와 출력 바꾸기

위의 `confirmed`나 Python의 `read_strategy`, Rust의 `Strategy::read`로 읽은 같은 선언에서 [갱신식과 출력](../architecture/sdk.md)을 이름으로 가져온다. `armed`는 직전 상태와 현재 조건을 기록한다. 매수 판단에는 사건 시작 시점의 `armed`를 쓴다. 호가 차이 조건도 이번에 쓸 값만 바꾼다. 앞 예제의 기존 5틱 조건은 새로 더한 3틱보다 엄격하다. [독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/state_edit.json)는 기존 조건을 두 분봉의 폭으로 바꿔 각각의 영향을 확인한다.

```python
from qmtl import choose

prev, old = confirmed.update_for("previous")
prior = confirmed.output_for("buy")
armed = state("armed", initial=False)
edited = (
    confirmed.add_update(armed, prev.value & old)
    .replace_update(prev, old & (q.ask - q.bid >= ticks(3)))
    .with_output("buy", choose(armed.value, prior, full()))
)
```

```rust
use qmtl::choose;

let (prev, old) = confirmed.update_for("previous")?;
let prior = confirmed.output_for("buy")?;
let armed = state("armed", false)?;
let edited = confirmed
    .add_update(&armed, prev.value() & old.clone())?
    .replace_update(&prev, old & (q.ask() - q.bid()).ge(ticks(3)))?
    .with_output("buy", choose(armed.value(), prior, full([])))?;
```

### 완료 봉과 두 시장의 출력을 다시 연결하기

`Target`과 `Cross`를 먼저 `expand()`로 펼친다. [사건별 출력 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/event_outputs.json)처럼 직접 작성한 선언에서도 기존 출력을 새 조건의 한 가지로 쓸 수 있다. 여기서는 완료 봉이 7틱 이상일 때 8로트를 목표로 하고, 두 시장의 스프레드 차이는 4틱, 이전 호가의 기한은 100ms로 시작한다.

```python
from qmtl import Cross, Target, on_either, partial_bid

target = Target("X", 7, 8).expand()
cross = Cross("X", "Y", 4, 1, 100).expand()
bar, prior = target.closed_target()
capped = bar.target(choose(bar.close >= ticks(10), lots(3), prior))

pair, previous = cross.either_change()
x, y = pair.primary, pair.peer
rule = on_either(x, y, ttl_ms=51)
offer = partial_bid("buy", x.bid, lots(1))
revised = rule.emit(choose(x.ask - y.ask >= ticks(2), offer, previous))
```

```rust
use qmtl::{on_either, partial_bid};

let target = Strategy::target("X", 7, 8)?.expand()?;
let cross = Strategy::cross("X", "Y", 4, 1, 100)?.expand()?;
let (bar, prior) = target.closed_target()?;
let capped = bar.target(choose(bar.close().ge(ticks(10)), lots(3), prior))?;

let (pair, previous) = cross.either_change()?;
let (x, y) = (pair.primary(), pair.peer());
let rule = on_either(x, y, 51)?;
let offer = partial_bid("buy", x.bid(), lots(1))?;
let revised = rule.emit(choose((x.ask() - y.ask()).ge(ticks(2)), offer, previous))?;
```

- `closed_target()`은 `on_close@1`의 완료 봉과 목표 수량 식을, `either_change()`는 `on_either@1`의 두 시장 규칙과 부분 변경 식을 반환한다. 두 시장 규칙은 선언의 주시장·상대시장 순서와 원래 유효기간(Python `pair.ttl_ms`, Rust `pair.ttl_ms()`)을 보존한다. 다른 형태에 요청하면 각각 `invalid_port`와 위치 `target` 또는 `buy`를 반환한다.
- 가져온 식을 그대로 `bar.target(prior)` 또는 `pair.emit(previous)`에 연결하면 펼친 선언과 같다. 편집해도 원본은 보존한다. 새 식에 필요한 입력을 다시 계산한다. 다른 시장·단위·출력 범위와 잘못된 유효기간은 전송 전에 거절한다. Rust에서는 입력과 출력의 단위가 맞지 않으면 컴파일되지 않는다.
- [봉 정정·두 시장의 수신 기한·주문 범위](../architecture/sdk.md)는 유지한다. 목표 0은 목표량을 바꾼다. 부분 변경의 `unchanged()`는 기존 주문을 유지한다. 전체 매수 집합의 교체는 위의 `with_output`을 쓴다.

### 시장 입력 바꾸기

펼친 선언의 `markets()`는 주시장, 상대시장 순으로 역할을 알려 준다. 주시장은 사건과 주문의 귀속을 정한다. 상대시장이 없는 경우 Python의 튜플은 원소가 하나이고 Rust의 두 번째 값은 `None`이다. 읽기 포트가 없는 상수 출력도 역할은 유지한다.

여기서 `pair`는 규칙이며 `revised`는 그 출력까지 정한 전략이다. 새 전략 `revised`의 역할을 읽고 바꾼다.

```python
primary, peer = revised.markets()
swapped = revised.with_markets(peer, primary)
moved = confirmed.with_markets("Z")
```

```rust
let (primary, peer) = revised.markets();
let peer = peer.ok_or_else(qmtl::Failure::invalid)?;
let swapped = revised.with_markets(peer, Some(primary))?;
let moved = confirmed.with_markets("Z", None)?;
```

기존 두 시장의 이름을 한 번에 대응시킨다. 바뀐 역할로 호가·체결·완료 봉·재고를 읽고 필요한 포트를 다시 구한다. 같은 시각 정렬과 어느 쪽이든 도착하면 판단하는 방식, 수신 기한, 상태 이름과 초깃값, 만료 처리, 등록 연산과 호출 공유, 주문 슬롯을 보존한다. 시장 이름과 같은 상태나 슬롯은 그대로 둔다. 새 선언에 기존 실행의 관측·주문·상태를 복사하지 않는다.

[독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_roles.json)에서 입력 기록도 같이 바꾸면 첫 매수는 3행에 남는다. 같은 기록에서 역할만 바꾸면 2행으로 앞당겨진다. 역할 수를 바꾸거나 두 시장을 합치면 `unsupported_alignment`로 거절한다. 식별자 형식을 검사하고 사후 라벨(`label.*`)을 읽는 식은 선언을 작성하거나 가져올 때 모두 `noncausal_input`과 위치를 알린다.

### 직전 호가와 수량으로 판단하기

직전 매수 호가와 다음에 쓸 수량을 따로 기억한다. 처음에는 주문하지 않는다. 4틱, 5틱 순으로 호가가 오면 원래 규칙은 두 번째 판단에서 4틱에 2로트를 원한다. 수정한 규칙은 5틱을 원한다. 두 선언의 상태는 각 실행에 속한다.

```python
x = quote("X")
last = state("last", ticks(0))
clip = state("clip", lots(1))
ready = last.value >= ticks(1)
prices = (
    on(x)
    .update(last, x.bid)
    .update(clip, lots(2))
    .choose(ready, full(bid("buy", last.value, clip.value)), full())
)
slot, old = prices.update_for("last")
changed = prices.replace_update(slot, old + ticks(1))
```

```rust
use qmtl::{Lots, Ticks};

let x = quote("X")?;
let last = state("last", Ticks(0))?;
let clip = state("clip", Lots(1))?;
let ready = last.value().ge(ticks(1));
let prices = on(&x)
    .update(&last, &x.bid())
    .update(&clip, &lots(2))
    .choose(
        ready,
        full([bid("buy", last.value(), clip.value())?]),
        full([]),
    )?;
let (slot, old) = prices.update_as::<Ticks>("last")?;
let changed = prices.replace_update(&slot, old + ticks(1))?;
```

[상태 단위와 복구](../architecture/sdk.md)를 따른다. Python은 초기값으로 틱·로트 상수식을 받고 Rust는 구체적인 값을 받는다. Rust에서 편집하려는 상태의 타입을 알고 있으면 `update_as::<Ticks>`, `update_as::<Lots>` 또는 `update_as::<bool>`로 읽는다. 기존 `update_for`는 불리언용이다.

### 연산과 입력을 이름으로 고르기

[내장 연산 표](../architecture/sdk.md)에서 연산을 고른다. 다음은 앞 예제에서 뺄셈의 오른쪽 입력을 먼저 연결하고 30봉 폭을 계산하는 방법이다.

```python
from qmtl import op

spread = op("subtractTicks@1", {"rhs": q.bid, "lhs": q.ask}, {})
width = op("rangeTicks@1", {"bars": minutes("X")}, {"count": 30})
named = on(q).choose(
    (spread >= ticks(5)) & (width <= ticks(12)), full(bid("buy", q.bid, lots(1))), full()
)
```

```rust
use qmtl::{RangeTicksV1, SubtractTicksV1, op};

let spread = op(SubtractTicksV1, [("rhs", q.bid()), ("lhs", q.ask())], [])?;
let width = op(RangeTicksV1, [("bars", minutes("X")?)], [("count", 30)])?;
let named = on(&q).choose(
    spread.ge(ticks(5)) & width.le(ticks(12)),
    full([bid("buy", q.bid(), lots(1))?]),
    full([]),
)?;
```

### 도착이 늦은 완료 봉 다루기

최신 분봉의 적용을 기다리려면 `closed(2).range_ticks()`를 유지한다. [이전 확정 봉을 제한적으로 허용](../architecture/sdk.md)할 때는 Python에서 `minutes("X").closed(2).allow_previous(max_age_ms=62_000).range_ticks()`, Rust에서 `minutes("X")?.closed(2)?.allow_previous(62_000)?.range_ticks()`를 쓴다. 두 경우 모두 최신 확정 봉부터 연속한 두 봉의 폭을 구한다. 한도를 바꾸면 요청도 달라진다. 재생에서 선택한 봉과 보류 사유는 행별로 확인한다.

### 직접 작성한 연산 사용하기

Python과 Rust의 일반 함수가 위의 식을 반환하면 그 자리에서 그래프로 펼친다. 사건마다 실행할 새 알고리즘에는 별도 [등록 연산](../architecture/sdk.md)을 쓴다. 예를 들어 두 시장의 스프레드 차이를 반으로 나누고 음의 무한대 방향으로 내리는 규칙을 Python에서 한 번 정의한다.

```python
@operation("desk.half_edge", version=1)
def half_edge(delta: Ticks) -> Ticks:
    return Ticks(delta.value // 2)

x, y = quote("X"), quote("Y")
x_spread, y_spread = x.ask - x.bid, y.ask - y.bid
edge = half_edge(x_spread - y_spread)
edge_rule = on(x).aligned(y).choose(edge >= ticks(0), full(bid("buy", x.bid, lots(1))), full())
```

```rust
let (x, y) = (quote("X")?, quote("Y")?);
let (x_spread, y_spread) = (x.ask() - x.bid(), y.ask() - y.bid());
let half_edge = registry.unary::<Ticks, Ticks>("desk.half_edge", 1)?;
let edge = half_edge.apply(x_spread - y_spread);
let edge_rule = on(&x).aligned(&y)?.choose(
    edge.ge(ticks(0)),
    full([bid("buy", x.bid(), lots(1))?]),
    full([]),
)?;
```

두 시장을 같은 틱 단위와 관측 기준에 맞춘 뒤 `edge >= ticks(0)`을 판단한다. 차이가 −1틱일 때 예상값은 −1틱이다. 0 방향으로 잘라 매수 조건이 참이 되는 구현은 거부한다. Rust 예제는 이미 등록한 동일 빌드를 참조한다. 반대로 Rust에서 등록해 Python에서 참조할 수도 있다.

데코레이터는 연산 선언을 만든다. SDK가 의존성과 검산 사례를 묶어 제출 준비를 돕고, 등록소는 검증한 의미와 허용 빌드를 연결한다. 이름을 적는 것만으로 코드를 실행할 수 없다. 선언과 실행 빌드를 분리해 로컬·별도 워커의 지원 여부와 비용을 조회한다. 같은 입력에서 다른 결과를 내는 변경은 새 의미 버전으로 등록한다.

복잡한 전략은 사건 처리 전체를 함수로 등록할 수도 있다. 이 경우에도 이전 전용 상태와 허용된 관측을 인자로 받고, 다음 상태·판단·타이머 변경안을 값으로 반환한다. SDK가 직렬화와 호출을 맡는다. 내부를 분석할 수 없는 함수는 선언한 경계까지 하나의 연산으로 유지한다. 검증되지 않은 내부 계산을 다른 소비자와 공유하거나 자동으로 나누지 않는다.

같은 등록 식을 상태와 판단에서 읽는다면 Python은 `confirmed.share_calls()`, Rust는 `confirmed.share_calls()?`로 [한 사건 안의 재사용](../architecture/sdk.md)을 선택할 수 있다. 이 예제에서는 `ok`에 `half_edge`를 사용한 뒤 선택한다. 기존 요청을 다시 찾을 때는 원래 선언을 쓴다.

### 일반 함수로 상태와 판단 반환하기

앞의 연속 확인 규칙을 사건마다 실행하는 일반 함수로도 쓸 수 있다. 두 예 중 한 언어만 선택한다. 등록과 빌드 확인은 위와 같다. `handle`은 전용 상태의 이전 값과 지정한 식의 **계산된 값**을 전달한다. 함수 안에서 평소처럼 `if`를 쓸 수 있다.

```python
@operation("desk.confirm_bid", version=1)
def confirm_bid(previous: bool, eligible: bool, price: Ticks) -> tuple[bool, Full]:
    desired = Full.bid("buy", price, 1) if previous and eligible else Full.empty()
    return eligible, desired

native = on(q).handle(confirm_bid, state=prev, inputs=(ok, q.bid), slots=("buy",))
```

```rust
use qmtl::{Full, operation};

#[operation("desk.confirm_bid", version = 1)]
fn confirm_bid(previous: bool, eligible: bool, price: Ticks) -> Result<(bool, Full)> {
    let desired = if previous && eligible {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((eligible, desired))
}

let native = on(&q).handle(confirm_bid, &prev, (&ok, q.bid()), ["buy"])?;
```

`Full`은 관리 슬롯의 희망 잔량을 나타내는 값이다. 함수는 다음 상태와 판단을 한 번에 돌려준다. `handle`에 지정한 `buy`가 빈 집합에도 적용된다. 같은 사건에서 두 반환값을 쓰더라도 한 번의 논리 호출로 처리한다. 누락된 필수 입력과 중복 사건은 함수를 호출하지 않는다. 누락 자체에 반응하려면 그 입력을 사유가 있는 선택형으로 선언해 누락을 관측값으로 받는다. 실패는 해당 전이의 `Fault`로 전달한다.

`confirmed`와 `native`의 그래프 ID는 다르다. 독립 예제에서는 같은 입력과 초기값으로 판단과 상태를 대조한다. 함수 결과가 예제에서 같아도 서로의 캐시나 체크포인트를 그대로 가져오지 않는다. 두 구현을 함께 등록하려면 같은 의미 버전의 계약을 각각 검증해야 한다.

### 누락이 확인을 끊도록 작성하기

이전 예제의 적합 여부 `ok`에 필요한 완료 봉이 없다면 확인을 끊고 싶을 수 있다. [선택형 입력](../architecture/sdk.md)을 받는 처리기를 등록한다. 등록소에서 Python은 `handler("lab.watch", 1)`, Rust는 `observed_handler("lab.watch", 1)`로 조회한다. Rust의 `handler`는 `bool`을 받고 `observed_handler`는 `Observed<bool>`을 받는다.

```python
@operation("lab.watch", version=1)
def watch(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
    if isinstance(eligible, Missing):
        return False, Full.empty()
    ok = eligible.value
    desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
    return ok, desired

observed = on(q).handle(watch, state=prev, inputs=(ok, q.bid), slots=("buy",))
```

```rust
#[operation("lab.watch", version = 1)]
fn watch(previous: bool, eligible: Observed<bool>, price: Ticks) -> Result<(bool, Full)> {
    let Observed::Ready(ok) = eligible else {
        return Ok((false, Full::empty()));
    };
    let desired = if previous && ok {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((ok, desired))
}

let observed = on(&q).handle(watch, &prev, (&ok, q.bid()), ["buy"])?;
```

판단을 보류한 경우와 빈 전체 집합을 낸 경우는 다르다. [독립 예제](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/optional_input.json)의 43번 호가는 허용한 나이를 1ms 넘었다. 이때 호출 인자와 취소 요청이 처음 어떻게 달라지는지 확인한다.

## 실행을 잃지 않고 결과 확인하기

예제의 `day1@7`에서 60봉의 폭은 13틱, 30봉의 폭은 12틱이다. `trace()`에서 첫 차이는 41번 호가다. 기본형은 빈 전체 집합을, 30봉 전략은 4틱 매수 잔량 1을 원한다. 연속 확인을 추가하면 중복 41번을 건너뛰고 42번에 처음 매수 의도를 낸다. 이 기록만으로 주문·체결·손익이 발생했다고 표시할 수 없다.

| 호출 | 사용자가 확인할 동작 |
| --- | --- |
| `world.submit(...)` | 접수 시 `Run`에 불변 접수증과 조회 참조를 담는다. 거부는 단계·원인·최초 실패 지점·가능한 조치를 반환한다. 접수 여부가 불명확하면 요청 ID와 조회 방법을 반환한다. |
| `run.status()`, `run.wait()` | 현재 상태 조회와 읽기 전용 대기다. 유한 작업은 완료, 진행 불가 또는 제한 시간까지 기다린다. 지속 실행은 기본으로 첫 유효 결과까지 기다린다. 단계와 기한을 선택할 수 있다. 대기 취소·시간 초과는 실행을 중단하지 않는다. |
| `run.trace()`, `run.result()` | 판단별 입력 위치, 적용한 규칙·상태, 의도와 실제 명령·응답·체결·잔여 의무를 구별한다. 결과는 평가, 모사, 월드 확정 귀속과 [전략 제외 추정](../architecture/portfolio.md)을 구분한다. 근거가 없는 성과는 미측정으로 둔다. 기록 실행의 `lifecycle`이 있으면 [선정과 적용 근거](core_loop.md)를 확인한다. |
| `world.lookup(request_id)`, `run.resume()` | 다른 세션과 언어에서도 같은 범위에서 원래 실행을 찾는다. 재개는 명시적으로 요청하고, 현재 권한과 복구 조건을 재검사한다. |
| `run.withdraw()` | 기록용 모사에서 원래 실행을 대상으로 새 철회 요청을 만든다. 월드·계정 중단, 주문 취소 확인, 승인과 활성화는 각 소유자의 별도 동작이다. |

SDK는 생략한 요청 ID를 첫 전송 전에 발급하고 복구 가능한 요청 참조와 확정한 제출 내용을 보존한다. 명시한 ID도 같은 규칙을 적용한다. 자동 발급 시 복구 기록을 남길 수 없으면 전송 전에 명시적 ID를 요청한다. 프로세스가 중단되어도 프로젝트의 해당 주체가 미확정 요청을 찾아 조회할 수 있게 한다. 자격 증명을 참조에 넣지 않는다. 새로 호출한 `submit`과 원래 요청의 재시도를 구별한다. [응답 유실](../architecture/architecture.md) 시 자동 재발행하지 않는다.

동기·비동기, 로컬·원격, 기본·상세 호출은 같은 제출 의미를 갖는다. 세션을 닫아도 참조로 다시 조회할 수 있다. 읽기 권한을 확인할 수 없으면 과거에 얻은 결과를 최신 응답으로 돌려주지 않는다.

<a id="recorded-comparison"></a>

### 같은 입력에서 처음 달라진 행

Python에서 `left.compare(right)`, Rust에서 `left.compare(&right)?`로 같은 세션에서 읽은 `paper`의 평가와 모사를 비교한다. 비동기 호출은 같은 결과를 기다린다. 다른 세션이나 언어에서 만든 실행은 현재 월드에서 요청 ID로 다시 조회한다. [독립 비교 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/trace_comparison.json)는 다음 범위를 고정한다.

- `trace-compare@1`을 지원하면 `compare`가 `world`와 두 실행 ID인 `left`·`right`를 받는다. 권한과 자료 접근을 두 실행에서 확인하고 같은 읽기 판본에서만 결과를 돌려준다. 새로 접수·재개하거나 참조를 쓰지 않는다. 세션·동작이 맞지 않으면 `wrong_scope`, 기능이 없으면 `unsupported_capability`다. 접근 철회나 불완전한 복구 근거를 이전 관측으로 채우지 않는다.
- 응답의 `left`와 `right`는 원래 실행·요청 ID, 동작, 그래프, 고정한 입력, 행 수와 완료 여부를 담는다. 명령의 성격은 평가의 `hypothetical`과 모사의 `simulated`다. 입력 지문이 다르면 `different_input`으로 행을 비교하지 않는다. 같은 입력에서는 중복까지 포함해 `automatic`과 원래 `event` 전체가 같은 앞부분만 `aligned`에 센다.
- 첫 사건 차이 또는 완료한 쪽의 끝을 넘어선 상대의 행은 `misaligned`로 멈추고 `timeline`에 1부터 센 행 번호와 양쪽 사건을 남긴다. 미완료 구간의 끝을 넘겨 비교하지 않는다. 두 쪽이 모두 끝나고 행이 정렬됐으면 `complete`, 더 관측해야 하면 `prefix`다. 이 표시는 비교 범위를 설명한다.
- `first`의 `decision`·`private`·`command`는 각각 처음 달라진 행 번호, 사건, 좌우 값을 보여 준다. 해당 구간에서 차이를 관측하지 못했으면 `null`이다. 판단은 `judged`, `intent`와 해당하는 시장·목표량·매수가·수량·부분 여부·미준비 사유와 누락 위치를 비교한다. 전용 상태는 판본과 값이며 판본 0의 빈 상태는 상태가 없는 경우와 같다. 명령은 행의 명령 본문 전체를 비교한다. 원인, 체결이나 성과를 추정하지 않는다. 더 자세한 입력과 계산은 해당 행의 `trace()`에서 확인한다.
- [명명된 출력](../architecture/sdk.md)을 선언하면 그 행의 판단에 `outputs`를 함께 비교한다. 두 SDK는 비교한 행이 없거나 첫 차이가 없어도 양쪽에 [같은 접수증 검사](#observed-run-rows)를 각각 적용한다. 차이가 있으면 해당 행의 판단 여부와 출력 이름·단위를 각 선언과 대조한다. 첫 매수 판단의 요약은 그대로다. [스프레드의 두 피연산자만 교환한 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/aligned_outputs.json)는 3행에서 `basis`가 3틱과 −3틱으로 갈린다. 같은 전용 상태와 명령에 차이를 만들지 않는다.

### 첫 차이의 전용 상태를 확인하는 범위

[첫 차이 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/comparison_state.json)에서 비교할 양쪽은 각자의 접수증을 사용한다. 비교를 위해 읽은 전체 구간에는 [행별 검사](#observed-run-rows)의 전용 상태 규칙을 적용한다. 첫 차이 뒤의 행도 확인한다. 같은 실행을 양쪽에 지정하거나 입력이 달라도 저장된 상태의 모순은 `invalid_response`다.

첫 차이만 받는 쪽에서는 두 실행의 공통 구간 안에서 다음을 확인한다.

- 이름과 단위가 다르면 첫 행부터 상태가 다르다. 공통 행이 없으면 차이를 보고하지 않는다. 상태가 없는 쪽은 `null`로만 표시한다.
- 상태가 있는 쪽의 판본은 0 이상이고 해당 행 번호 이하이다. 판본 0의 값은 선언한 초기값과 이름·단위·값이 모두 같다.
- 첫 차이 직전까지 양쪽 상태가 같으므로 두 판본은 최대 한 단계 차이 난다. 초기값이 다르고 첫 차이가 두 번째 행 이후라면, 공통 상태에 이르는 데 양쪽이 이미 한 번 이상 갱신했다. 다시 달라질 때 한쪽은 판본 2 이상이어야 한다.

응답에서 모순을 발견하면 두 SDK 모두 그 비교를 `invalid_response`로 거절한다. 나머지 행을 추가 조회하지 않는다. 첫 차이만으로는 보고되지 않은 행에서 실제로 갱신했는지 확인할 수 없다.

<a id="sdk-evidence"></a>

## SDK 검증 근거

| 하고 싶은 일 | 두 설치판에서 확인한 범위 |
| --- | --- |
| 작성 가이드를 순서대로 실행하기 | [첫 평가와 전략 파일 15개 대조](../verification/authoring_guide.md) |
| 첫 실행을 찾고 복구하기 | [월드 제출과 응답 유실](../verification/world_submission.md), [전략 교환과 전용 상태 복구](../verification/composition.md) |
| 조건과 상태 바꾸기 | [완료 봉·두 시장·외부 신호](../verification/event_rules.md), [목표와 부분 변경 재사용](../verification/event_outputs.md), [시장 역할 교체](../verification/market_roles.md), [체결과 만료](../verification/reactions.md), [갱신식과 매수 출력](../verification/state_edit.md), [틱과 로트의 직전 값](../verification/amount_state.md) |
| 입력의 시점과 누락 다루기 | [완료 봉의 나이와 정정](../verification/bar_age.md), [선택형 입력과 필수 가격](../verification/optional_input.md) |
| 연산을 연결하고 검산하기 | [이름으로 입력 연결](../verification/named_inputs.md), [등록 연산과 빌드 검산](../verification/operations.md), [이름과 계산 의미 대조](../verification/operation_bindings.md), [한 사건에서 첫 호출 공유](../verification/call_sharing.md) |
| 첫 결과 해석하기 | [입력 준비와 명령 보류, 응답 비용](../verification/first_result.md) |
| 첫 시도의 순번과 첫 유효 판단의 순번이 다른 이유 | [두 시장의 첫 시도와 관측 구간](../verification/summary_observations.md) |
| 대사가 끝난 뒤에도 슬롯의 귀속액이 계정 합계와 다른 이유 | [체결·예약과 두 슬롯의 귀속](../verification/recording_summary.md) |
| 미확정 요청과 원래 접수증 | [두 저장소가 같은 ID를 쓴 경우와 응답 유실](../verification/request_recovery.md) |
| 같은 요청 ID가 복구 뒤 다른 실행을 가리킨다 | [접수증으로 실행을 한정한 조회와 재개](../verification/accepted_run.md) |
| 늦은 응답을 기다리는 동안 다른 실행을 확인하기 | [단계 대기와 기한·취소 뒤의 재조회](../verification/wait_deadline.md) |
| 대사와 기록 완료·현재 권한을 구별하기 | [모순된 진행 정보 거부와 재조회](../verification/run_progress.md) |
| 평가·모사의 명령을 확인하기 | [행과 목록의 첫 차이 및 재조회](../verification/run_commands.md) |
| 첫 판단 뒤의 사건·수량·전용 상태를 확인하기 | [중간·완료 결과 대조와 거절 후 복구](../verification/run_rows.md) |
| 초기값이 달라도 첫 행의 상태가 같을 수 있는가 | [판본과 첫 차이 대조](../verification/comparison_state.md) |
| 세션과 언어를 바꾼 뒤 원본 다시 열기 | [접수증 참조의 대조와 조회 비용](../verification/run_reference.md) |
| 기존 월드에 연결하는 클라이언트 | [실행 서비스 없는 설치판과 네 사용자 시험](../verification/portable_authoring.md) |
| 제출 전후 대조하기 | [필요한 기능과 첫 위치](../verification/feature_sites.md), [공통 구간의 첫 차이](../verification/trace_comparison.md), [두 시장의 심사와 계정 한도](../verification/market_review.md) |

## 완료를 판단하는 사용자 시험

[독립 사례](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json)를 기준으로 각 SDK에서 다음을 확인한다. 일반 설계와 설치판에서 확인한 범위는 [추적표](../architecture/implementation_traceability.md)와 각 검증 기록에서 구분한다.

1. 새 프로젝트에 예제 자료를 준비하고 첫 평가 결과와 첫 보류 사유를 각각 확인한다. CLI 분기, JSON, 수동 요청 키, 검증용 타이머, 운영자 자격 없이 끝내야 한다.
2. 템플릿, 직접 조합, 다른 언어에서 읽은 선언의 그래프·판단·거부 위치를 대조한다. 창, 재판단 사건, 사용자 상태와 연산을 바꿀 때 공통 코어와 SDK 소스를 수정하지 않는다.
3. 같은 전략을 재생·모사·월드 심사로 보낸다. 필요한 기능을 갖춘 월드에서는 다중 시장 전략도 끝까지 진행한다. 특정 기능이 빠진 월드에서 그 기능과 최초 소비 위치를 지목해야 한다. 배치 변경과 재시작 후 첫 차이, 중복 효과, 입력 누락, 적체 회복과 기한은 [실행 시험](../verification/replay.md)으로 확인한다.
4. 응답 유실 뒤 다른 언어에서 복구하고, 같은 요청의 중복과 변경, 접근 철회, 미결 의무를 확인한다. 사용 예제와 설치·장애·성능 시험은 분리하고 같은 공개 API를 쓴다.
