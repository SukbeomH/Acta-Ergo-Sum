# Acta Ergo Sum

*I act, therefore I am.*

GitHub에서 내가 작성한 PR과 커밋을 찾아 **근거가 연결된 프로젝트 소개문**을 만드는 CLI입니다.
팀이 만든 기능과 내가 맡은 일을 구분해 기록하고, 다음 수집 때 근거가 바뀐 문장을 다시 검토할 수 있습니다.
포트폴리오 작성과 내보내기는 로컬에서 동작하며 외부 LLM 키가 필요 없습니다.

[빠른 시작](#빠른-시작) · [비공개 경험](#비공개-프로젝트에서-문제-해결-경험-추출) · [공고별 구성](#공고별-지원-자료) · [공개 프로젝트](#첫-소개문-작성) · [갱신](#갱신과-재검토) · [명령어](#명령어-안내) · [출력](#출력-파일)

```mermaid
flowchart LR
    GH["GitHub 활동"] -->|run| S["수집 기록"]
    S -->|portfolio init| W["내 작업 공간"]
    M["수동 기록"] --> W
    W --> D["근거와 기여 문장"]
    D -->|사용자 확인| P["공개용 소개문과 근거 목록"]
    S -.->|refresh| W
    classDef local fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e
    classDef ready fill:#dcfce7,stroke:#15803d,color:#14532d
    class W,D local
    class P ready
```

### 작성 예시

예약 서비스의 중복 요청 처리를 담당했다고 가정해 봅시다.

| 단계 | 기록할 내용 |
|---|---|
| 근거 | 내가 작성한 PR에서 요청 키 검사와 중복 요청 테스트를 확인 |
| 팀 성과 | 예약 서비스 출시 |
| 개인 기여 | 예약 API에서 같은 요청 키로 재시도할 때 기존 예약을 반환하도록 구현했습니다. |
| 추가 확인 | 중복 예약이 얼마나 줄었는지 쓰려면 비교 기간과 측정 자료가 필요합니다. |

공개 프로젝트는 `document.md`와 `evidence.json`에 소개문과 출처를 남깁니다.
비공개 프로젝트의 경험은 검토한 문제 해결 과정만 별도 Markdown 파일로 내보냅니다.

## 빠른 시작

저장소 루트에서 Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)를 사용하세요.
GitHub에서 수집하려면 [GitHub CLI](https://cli.github.com/)로 로그인합니다.

```bash
uv sync
gh auth status
# 로그인하지 않았다면 gh auth login 실행
```

아래 세 가지 시작 방법 중 **하나만** 선택하세요. 예시는 기본 작업 공간 `./portfolio`를 사용합니다.
이미 초기화했다면 [갱신과 재검토](#갱신과-재검토)로 이동하세요.

**저장소를 직접 고를 때**는 `OWNER/REPO`를 본인이 기여한 저장소로 바꾸세요. 여러 개라면 `--repo`를 반복합니다.

```bash
uv run acta run --repo OWNER/REPO --output ./selected_data
uv run acta portfolio init --source ./selected_data
```

**계정 전체에서 후보를 찾을 때**는 조회 기간을 지정합니다.

```bash
uv run acta run --days 365 --output ./acta_data
uv run acta portfolio init --source ./acta_data
```

**GitHub 없이 시작할 때**는 프로젝트와 근거를 직접 입력합니다.

```bash
uv run acta portfolio init
uv run acta portfolio add-project --name "팀 예약 서비스"
```

## 비공개 프로젝트에서 문제 해결 경험 추출

위에서 작업 공간을 초기화한 뒤 실행하세요. 원본은 비공개로 유지하세요.
작성 중에는 터미널에 프로젝트명과 근거가 표시되므로 로컬에서 검토합니다.

```mermaid
flowchart TD
    A["로컬 원본 · PR과 커밋"] --> B["내 역할과 해결 방법 확인"]
    B --> C["경험 초안 · 식별 정보가 있는 필드 보류"]
    C --> D{"문장 검사와 공개 검토"}
    D -->|수정 필요| C
    D -->|승인| E["소개문 · 이력서 · 면접 메모"]
    A -. 근거 변경 .-> D
```

```bash
uv run acta portfolio experience start
```

프로젝트와 근거를 번호로 선택한 뒤 본인 역할, 개인 또는 팀 기여, 문제와 해결 방법을 입력합니다.
확인하면 비공개 기여 기록과 미승인 경험 초안이 생깁니다. 이미 확인한 기여가 있다면
`uv run acta portfolio experience create --claim CLAIM_ID`로 바로 시작하세요.
아래 `EXP_ID`는 출력된 경험 ID로 바꿉니다.

```bash
uv run acta portfolio experience edit EXP_ID
uv run acta portfolio experience check EXP_ID
uv run acta portfolio experience review EXP_ID
uv run acta portfolio experience preview EXP_ID
uv run acta portfolio experience export EXP_ID --output ./portfolio_exports/story
```

편집기에서 제목, 문제, 본인 역할, 해결 방법을 채우세요. 원인, 검증, 결과, 역량은 선택 사항입니다.
`〈수정 필요〉`는 원문을 보류한 자리입니다. 예를 들어 내부 함수명 대신 “같은 요청 키로 재시도하면 기존 결과를 반환했습니다”처럼 동작을 설명하세요.
알려진 프로젝트명과 계정, 경로, 링크, 코드 서식, 숫자와 날짜 등을 검사합니다. 기술 버전과 성능 수치도 이 경로에서는 제외합니다.
자동 검사는 고유한 사업 규칙이나 고객을 추정할 수 있는 정황까지 판별하지 못합니다. 공개 검토에서 기여 범위와 기밀 여부를 직접 확인하세요.

| 필요한 자료 | 명령 옵션 | 생성 파일 |
|---|---|---|
| 문제 해결 과정 | `--format portfolio` (기본) | `experience.md` |
| 이력서 문장 | `--format resume` | `resume.md` |
| 면접 질문과 확인한 답변 | `--format interview` | `interview.md` |

`preview`와 `export` 모두 승인된 경험만 사용합니다. `--include OTHER_EXP_ID`로 여러 경험을 순서대로 묶습니다.
`skills`를 쉼표나 가운뎃점으로 구분하면 `experience groups`에서 프로젝트 간 공통 역량을 찾을 수 있습니다.
재수집 후 `uv run acta portfolio experience list`로 상태를 확인하세요. 근거 변경 시 원본 기여를 먼저 확인하고 경험을 다시 검토합니다.
기존 수집 자료에 조직 내부 전용 저장소가 있다면 공개 내보내기 전에 다시 수집하거나 `uv run acta portfolio refresh --probe-selected`로 공개 범위를 갱신하세요.
원본 확인이 실패하면 해당 근거를 다시 조회한 뒤 내보내세요.
내보내기는 기존 파일을 덮어쓰지 않습니다. 이전에 만든 파일은 자동으로 회수되지 않습니다.

### 여러 비공개 저장소에서 경험 후보 찾기

수집할 때 `--repo`를 저장소별로 반복합니다. `portfolio projects`에서 ID를 확인하고 분석할 프로젝트만 선택하세요.
이미 선택한 프로젝트의 공개 설정은 그대로 유지해도 됩니다. 아래 예시는 새로 선택하는 경우입니다.

```bash
uv run acta portfolio select PROJECT_A --reason "기여 검토" --disclosure private
uv run acta portfolio select PROJECT_B --reason "기여 검토" --disclosure private
uv run acta portfolio experience scan --project PROJECT_A --project PROJECT_B --limit 10
uv run acta portfolio experience candidates
uv run acta portfolio experience candidates --grouped
```

분석 범위는 명시한 프로젝트마다 수집된 최근 커밋을 기본 10건, 최대 100건까지입니다.
GitHub에 로그인한 계정이 수집 계정과 일치해야 합니다. 커밋 작성자를 다시 확인하고 병합 커밋은 건너뜁니다.
각 커밋의 첫 100개 파일에서 GitHub가 제공한 변경분을 읽습니다. 변경분이 없거나 파일 목록이 잘렸을 수 있는 경우 `truncated`에 집계합니다.

| 단계 | 동작 |
|---|---|
| 변경 해석 | Python의 기본값 선택, 예외 처리, 조건부 번역, 자바스크립트의 선택적 접근, Go의 잠금과 시간 제한 등 지원하는 패턴을 찾습니다. |
| 근거 연결 | GitHub가 연결한 PR 중 같은 저장소에서 본인이 작성하고 수집한 PR 하나와 관련 테스트 변경을 찾습니다. 테스트 통과 여부는 판단하지 않습니다. |
| 선택적 모델 분석 | `scan`에 `--model ./model.gguf`를 추가하면 로컬 모델에 커밋 메시지, 연결된 PR 제목과 본문, 변경 전후 코드 일부를 제공합니다. 모델이 인용한 변경 행이 입력과 일치하는지 확인합니다. |
| 저장 | 원본 diff와 모델 인용문은 저장하지 않습니다. 후보는 기여 근거의 버전과 연결되고, 같은 커밋과 유형을 다시 분석하면 후보만 갱신됩니다. |

`unmatched`는 단일 변경 패턴이 없는 커밋 수입니다. `rejected`는 식별 정보나 근거 검사에서 보류한 후보 수입니다.
GitHub 요청 또는 로컬 모델 실행이 일부 실패하면 성공한 후보를 저장하고 종료 코드 1을 반환합니다.
공통 역량은 서로 다른 프로젝트에 같은 역량 태그가 있을 때만 표시합니다.

### 여러 커밋의 설계 의도 검토

`scan`은 같은 프로젝트에서 직접 이어지는 부모와 자식 커밋을 순서대로 연결합니다.
각 변경 간격은 최대 7일입니다. 같은 PR이면 근거가 된 소스 또는 테스트 파일이 겹쳐야 합니다.
공통 PR을 확인하지 못하면 소스와 테스트가 모두 겹쳐야 합니다. 분기점과 테스트만 있는 묶음은 제외합니다.
커밋 설명과 변경 코드에서 추론한 목적은 추정으로 표시합니다. 실제 장애나 성과는 별도로 확인하세요.

| 집계 | 의미 |
|---|---|
| `sequences` | 여러 커밋을 연결해 만든 과정 후보 수 |
| `linked_commits` | 과정 후보의 근거가 된 커밋 수 |
| `covered_commits` | 단일 후보와 과정 후보가 다룬 커밋 수로 중복 제외 |
| `uncovered` | 분석했지만 어느 후보에도 포함되지 않은 커밋 수 |

### 유사 경험을 묶고 먼저 검토할 사례 고르기

```bash
uv run acta portfolio experience shortlist --limit 5
uv run acta portfolio experience shortlist --skill "예외 처리"
uv run acta portfolio experience shortlist --include-reviewed
```

`shortlist`는 작업 공간에서 근거가 유효한 후보를 읽습니다. `--skill`은 묶기 전에 역량 태그 전체를 대소문자 구분 없이 대조합니다.
각 묶음에서 `representative`의 문제와 해결 방법, `reasons`와 `cautions`를 먼저 읽으세요.
`skills`는 묶음 전체의 태그이며 `members`는 개별 후보의 ID와 점수, 채택 상태입니다.
`project_count`와 `commit_count`는 묶음 안에서 중복을 제외한 수입니다. 서로 다른 묶음에 같은 커밋이 포함될 수 있습니다.

문제와 해결 방법을 따로 비교합니다. 공백과 문장부호를 정리한 뒤 연속된 두 글자 쌍의 Dice 유사도가 각각 0.84와 0.90 이상이어야 합니다.
12자 미만의 짧은 문장은 일치해야 하고, 취소·유지 등 대비되는 표현과 묶음의 모든 쌍을 확인합니다.
같은 근거와 유형에서 작성한 Codex 검토본은 원본과 함께 표시합니다. 문구가 비슷해도 실제 맥락이 다를 수 있으므로 개별 근거를 확인하세요.

| 검토 우선순위 기준 | 점수 |
|---|---:|
| 구체적인 단일 처리 규칙 | 40 |
| 연속 변경 또는 인용 기반 제안 | 25 |
| 단순 누락 검사 등 그 외 유형 | 0 |
| 여러 커밋의 변경 순서 확인 | +20 |
| 연결된 본인 PR 확인 | +15 |
| 관련 함수 호출과 검증문이 있는 테스트 변경 | +25 |
| 그 밖의 테스트 변경 동반 | +5 |
| 변경분 일부 누락 가능성 | −20 |

처음 세 유형 중 하나와 테스트 근거 중 최대 하나를 적용합니다. 최저점은 0입니다. 점수는 검토 순서를 정하는 참고값입니다.
실제 성과나 테스트 통과 여부는 직접 확인해야 합니다. 변경분 누락 여부를 기록하기 전의 후보는 미확인으로 표시하므로 필요하면 다시 스캔하세요.
점수가 같으면 Codex 검토본, 제목, 후보 ID 순으로 정렬합니다. 이미 채택한 후보가 있거나 전부 반려된 묶음은 기본적으로 숨깁니다.
`--include-reviewed`로 다시 확인할 수 있습니다. `--limit`은 최종 출력할 묶음 수만 제한합니다.

대표 사례를 선택했다면 `representative.id`를 아래 `trace`와 `adopt`에 사용합니다.
채택 시 그 후보의 근거만 연결됩니다. 묶음 조회는 원본을 수정하거나 자동으로 공개하지 않습니다.

### 미추출 변경에서 새 경험 찾기

최근 `scan`의 단일·연속 후보가 다루지 못한 커밋에 파일 교체와 정리, 유한성 검사, 심볼릭 링크 검사, 종료 시 자원 반환 규칙을 추가로 적용합니다.
같은 커밋에서 여러 후보가 나올 수 있습니다. `coverage`는 커밋을 한 번씩만 셉니다.

```bash
uv run acta portfolio experience gaps
uv run acta portfolio experience codex --discover
# 현재 Codex 세션에서 아래 기준으로 작성한 JSON을 적용합니다.
uv run acta portfolio experience codex --apply /path/to/discoveries.json
uv run acta portfolio experience coverage
```

- `gaps`는 추가 규칙 적용 **전**의 미추출 원인을 집계합니다. 소스 단계만 인식한 경우, 테스트 단계만 인식한 경우(소스 추가 유무로 구분), 소스 추가만 있는 경우, 나머지로 분류합니다.
- `--discover`는 추가 규칙을 적용한 뒤에도 남은 커밋 중 소스 추가와 테스트 검증문 변경이 함께 있고, 익명 연산으로 표현할 수 있는 건만 보여줍니다. `before`와 `after`는 같은 변경 구간의 삭제·추가 행에서 인식한 연산 순서입니다. 비어 있는 목록만으로 기존 동작이 없었다고 판단할 수 없습니다.
- `partial`은 파일 목록이나 변경분이 불완전할 가능성을 나타냅니다. 테스트 변경은 동시 발생만 확인하며 테스트의 관련성이나 통과를 보장하지 않습니다.
- `coverage`에서 `baseline`은 기존 후보, `with_rules`는 추가 규칙까지 적용한 누적 수입니다. `discovered`는 현재 근거가 유효한 신규 Codex 커밋 수이며 `covered`에 합산합니다. 기준 집계는 최근 스캔 시점의 값입니다. 다시 스캔하면 탐색 키가 바뀝니다.

현재 세션에 다음과 같이 요청하세요.

> 익명 연산에서 문제와 해결 방법이 구체적으로 드러난 경우만 골라 주세요. 같은 목적의 반복 변경은 대표 사례만 남기고 근거가 약하면 생략하세요.
> 최상위 discoveries 배열에 선택한 항목의 id, digest를 복사하고 refs에는 해당 항목에서 인용한 ref 번호를 넣으세요.
> title, problem, solution, skills는 각각 한글 400자 이내로 작성하고 problem에 ‘추정’을 포함하세요. 식별자와 수치, 성과 단정은 제외하세요.
> 선택한 항목이 없으면 적용하지 마세요.

근거 키와 인용 번호는 로컬에서 대조합니다. 문장의 의미가 근거와 맞는지는 채택 전에 `trace`의 연산과 실제 변경 내용을 확인하세요.
저장한 탐색 결과는 비공개 후보이며 기존 후보 검토와 별개입니다.

### 현재 Codex 세션에서 검토하기

별도 모델이나 API 키 없이 현재 세션에 다음 작업을 요청할 수 있습니다.

```bash
uv run acta portfolio experience codex
# Codex가 검토한 JSON 파일을 작업 공간 밖에 저장한 뒤 적용합니다.
uv run acta portfolio experience codex --apply /path/to/review.json
```

> 첫 명령의 후보 중 여러 커밋의 변경 과정을 골라 문제와 설계 의도, 조치 순서를 한국어로 다듬어 주세요.
> 추정 표현은 유지하고 근거에 없는 성과나 역할을 추가하지 마세요. 후보별 id와 digest는 보존하고
> title, problem, solution, skills만 각각 400자 이내로 수정해 같은 candidates 구조로 저장한 뒤 적용하세요.

첫 명령은 검사를 통과한 원본 후보의 문장과 대조용 키만 출력합니다. 원본 코드나 링크가 있는 `trace`는 전달하지 마세요.
두 번째 명령은 근거 변경, 중복, 식별 정보 등을 검사하고 검토본을 별도 후보로 저장합니다.
같은 후보를 다시 검토하면 해당 검토본을 갱신합니다. 자동으로 다른 세션을 실행하거나 공개하지 않습니다.
채택 전에는 비공개 `trace`의 `steps`에서 커밋별 파일 번호를 대조하세요.

```bash
# trace는 비공개 링크를 포함합니다. 로컬에서만 확인하세요.
uv run acta portfolio experience trace CANDIDATE_ID
uv run acta portfolio experience adopt CANDIDATE_ID --role "직접 맡은 역할" --scope individual
uv run acta portfolio claim review CLAIM_ID
uv run acta portfolio experience create --claim CLAIM_ID
```

`trace`의 파일 번호는 GitHub 커밋 응답에서 0부터 셉니다. 팀 성과라면 `--scope team`으로 지정하세요.
후보는 원인과 해결 방법에 대한 제안입니다. 변경의 주된 목적과 부수적인 수정이 다를 수 있습니다.
기여 내용을 대조하고 필요한 경우 `claim edit --project PROJECT_ID --claim CLAIM_ID`로 수정하세요.
기여 확인 후에도 경험 초안은 별도의 공개 검토를 거쳐야 합니다.

### 선택한 변경분 분석과 문장 다듬기

```bash
uv run acta portfolio experience edit EXP_ID --patch ./selected.diff
uv run acta portfolio experience edit EXP_ID --patch ./selected.diff --model ./model.gguf
```

직접 선택한 UTF-8 unified diff(최대 64 KiB)의 추가 행에서 캐시, 재시도, 검증문 등의 단서를 표시합니다.
테스트 실행 결과는 추정하지 않습니다. 로컬 GGUF 모델을 지정하면 설치된 `llama-cli`를 오프라인 모드로 실행하고
문제·역할·행동·결과와 선택한 추가 행으로 편집안을 만듭니다. 변경분 파일은 자동 갱신 대상이 아닙니다.

외부 편집은 선택 사항입니다. `uv run acta portfolio experience polish EXP_ID --model MODEL_ID`는
[Anthropic Messages API](https://platform.claude.com/docs/en/api/messages/create)에 보낼 승인된 경험과 요청 내용을 먼저 보여줍니다.
명시적으로 동의하면 `ANTHROPIC_API_KEY`를 사용해 전송합니다. 수정안을 저장하면 다시 검토해야 합니다.
기존 `analyze --call-api`는 원본 파일을 조합하므로 비공개 경험 작성에 사용하지 마세요.

## 공고별 지원 자료

```bash
uv run acta portfolio application add --title "백엔드" --job-file ./job.txt
uv run acta portfolio application edit APP_ID
uv run acta portfolio application gaps APP_ID
uv run acta portfolio application preview APP_ID
uv run acta portfolio application export APP_ID --output ./portfolio_exports/backend
```

공고 파일에서 비어 있지 않은 줄마다 요구사항이 생깁니다. `APP_ID`를 첫 명령의 결과로 바꾸세요.
편집기에서 각 요구사항의 `items`에 아래처럼 승인한 경험이나 공개 프로젝트 문장을 순서대로 연결합니다.
편집 파일의 `workspace_revision`과 대상 ID(`application_id`, `experience_id`, `draft_id` 중 해당 항목)는 유지하세요. 이전에 저장한 파일에 ID가 없으면 해당 `document` 명령으로 다시 받아 수정하세요.
일부만 충족하면 `partial`을 `true`로 설정하세요. 근거가 없는 항목은 빈 배열로 남깁니다.

```json
[{"experience_id": "EXP_ID"}, {"draft_id": "DRAFT_ID", "block_id": "BLOCK_ID"}]
```

`application.md`에는 선택한 내용만 한 번씩 들어갑니다. 공고명과 요구사항은 로컬에 남습니다.
연결한 내용이 바뀌면 `gaps`에서 확인한 뒤 원본 검토와 공고별 연결을 다시 진행하세요.

## 첫 소개문 작성

### 1. 프로젝트와 근거 선택

각 명령이 출력한 ID로 다음 예시의 `PROJECT_ID`, `EVIDENCE_ID`, `CLAIM_ID`, `DRAFT_ID`를 바꾸세요.
아래는 공개 가능한 프로젝트의 예입니다. 공개 여부를 결정하지 않았다면 `--disclosure public`을 생략하세요.

```bash
uv run acta portfolio projects
uv run acta portfolio select PROJECT_ID --reason "예약 API 설계 경험" --disclosure public
uv run acta portfolio evidence list --project PROJECT_ID
```

수집한 근거가 있으면 다음 명령으로 발췌문과 공개 범위를 검토하세요. 직접 입력하려면 2단계로 이동하세요.

```bash
uv run acta portfolio evidence edit EVIDENCE_ID
```

### 2. 내가 맡은 일 기록

```bash
uv run acta portfolio claim edit --project PROJECT_ID
```

열린 JSON 편집기에서 `statement`에 소개문으로 쓸 문장을 입력합니다. 아래는 공개 가능한 PR을 연결하는 예시입니다.
`EVIDENCE_ID`는 같은 프로젝트에서 선택한 근거의 실제 ID로 바꾸세요.

```json
{
  "scope": "individual",
  "role": "예약 API 개발",
  "problem": "요청을 재시도하면 같은 예약이 중복 생성될 수 있었습니다.",
  "action": "요청 키를 검사하고 중복 요청 테스트를 추가했습니다.",
  "result": "같은 키로 재시도하면 기존 예약을 반환합니다.",
  "statement": "예약 API에서 같은 요청 키로 재시도할 때 기존 예약을 반환하도록 구현했습니다.",
  "evidence_ids": ["EVIDENCE_ID"],
  "result_kind": "qualitative",
  "metrics": [],
  "disclosure": "public"
}
```

직접 기록한 근거를 쓰려면 `evidence_ids`를 `[]`로 두고 `manual_evidence`의 `excerpt`와 `disclosure`를 채우세요.
팀 성과는 `scope`를 `team`으로 지정하고 `role`에 본인이 맡은 범위를 씁니다.

### 3. 초안 읽기와 수정

```bash
uv run acta portfolio draft create --project PROJECT_ID --unreviewed --claim CLAIM_ID
uv run acta portfolio draft preview DRAFT_ID --materials
uv run acta portfolio draft edit DRAFT_ID
uv run acta portfolio draft preview DRAFT_ID --changes
```

기본 생성은 확인된 기여 문장만 사용합니다. `--unreviewed`를 주면 확인 전에도 초안을 읽을 수 있습니다.
미리보기에는 비공개 자료가 포함될 수 있습니다. 편집하면서 새 수치를 넣었다면 원래 주장과 측정 근거도 함께 검토하세요.

<details>
<summary>JSON 파일로 수정하고 변경 내용을 로컬에 저장하기</summary>

```bash
uv run acta portfolio draft document DRAFT_ID > edit.json
# edit.json의 blocks에서 text를 수정하고 draft_id, claim_ids, workspace_revision은 유지합니다.
uv run acta portfolio draft edit DRAFT_ID --file edit.json
uv run acta portfolio draft preview DRAFT_ID --changes --output review.md
```

`review.md`는 읽기용 사본입니다. [선택 수집과 초안 편집 안내](docs/plans/2026-11-05-portfolio-authoring.md)에서 편집 충돌 처리 방법을 확인하세요.

</details>

### 4. 확인한 문장 내보내기

```bash
uv run acta portfolio claim review CLAIM_ID
uv run acta portfolio draft review DRAFT_ID
uv run acta portfolio export DRAFT_ID --audience public --output ./portfolio_exports
```

```mermaid
flowchart TD
    A["내보낼 문장 선택"] --> B{"현재 버전의 주장과 문장을 확인했나요?"}
    B -->|아니요| R["변경된 내용과 근거 재검토"]
    B -->|예| C{"프로젝트와 문장, 연결 근거가 모두 공개 가능한가요?"}
    C -->|아니요| X["내보내기 중단 · 공개 범위 확인"]
    C -->|예| O["로컬 폴더에 저장"]
    O --> D["document.md · 소개문"]
    O --> E["evidence.json · 근거 목록"]
```

## 갱신과 재검토

처음 선택한 수집 방식에 맞춰 **한 행의 명령만** 실행하세요.

| 처음 수집한 범위 | 다시 수집할 명령 | 확인할 점 |
|---|---|---|
| 선택한 저장소 | `uv run acta run --repo OWNER/REPO --output ./selected_data` | 같은 저장소 목록으로 기간을 다시 조회합니다. 목록을 바꾸면 새 출력 폴더를 사용하세요. |
| 계정 전체 | `uv run acta run --since-last-run --output ./acta_data` | 단계별 마지막 성공 시점부터 갱신합니다. |

```bash
uv run acta portfolio refresh
uv run acta portfolio review
```

`refresh`는 기본적으로 로컬 수집 결과를 읽습니다. 선택한 프로젝트의 GitHub 근거를 직접 다시 조회하려면
`uv run acta portfolio refresh --probe-selected`를 실행하세요. 수동 프로젝트만 있다면 기록을 직접 편집하고 다시 검토합니다.

`projects`는 수집 계정·시점·조회 범위와 후보를 함께 표시합니다. 프로젝트·주장·근거·초안 ID는 각 명령의 출력에 표시됩니다. 기본 작업 공간은 현재 디렉터리의 `./portfolio`입니다.
다른 경로는 `acta portfolio --workspace ./my_portfolio <command>`로 지정합니다.
GitHub 외 프로젝트는 `add-project --name "프로젝트명"`으로 추가합니다. 수집 없이 `portfolio init`으로 시작할 수도 있습니다.

편집기는 `scope`(`individual`, `team`, `unknown`), `role`, `problem`, `action`, `result`, `statement`,
`evidence_ids`, `result_kind`(`qualitative`, `measured`), `metrics`, `disclosure`를 보여줍니다.
수동 근거는 `manual_evidence`에 `excerpt`와 `disclosure`를 입력합니다. 자기 보고로 표시되며 독립적으로 검증된 사실을 의미하지 않습니다.
수치가 없어도 정성적 기여를 확인할 수 있습니다. 측정 결과에는 값·단위·기간·방법·연결 근거가 필요하고 비교에는 기준값과 조건도 필요합니다.
숫자 패턴은 검토 누락을 막는 보조 검사이며 사실의 진위를 자동 판정하지 않습니다.

`claim review`와 `draft review`는 정확한 본문과 근거를 보여준 뒤 사용자 확인을 받습니다.
`--show`는 확인 없이 조회합니다. 자동화에서는 이 출력의 `digest`와 `revision`을 `--approve <digest> --revision <revision>`으로 전달합니다.
편집 명령은 `--file <json>`과 `--revision <revision>`도 지원합니다. 편집 전의 revision을 전달하면 오래된 파일로 새 편집을 덮어쓰지 않습니다.
충돌하거나 잘못된 JSON을 저장하려 했을 때는 제안 내용을 작업 공간의 `edits/`에 보존합니다.

확인은 정확한 주장·문장·근거 버전에 연결됩니다. 내용을 수정하거나 연결 근거가 바뀌면 관련 확인이 무효가 됩니다.
재생성은 별도 초안을 만들고 이전 초안의 편집 이력은 유지합니다.
`draft list --project <project-id>`, `draft history <draft-id>`, `claim history <claim-id>`로 초안과 이전 버전·확인 이력을 다시 조회합니다. 새 관찰이 없는 캐시를 최신 확인이나 삭제로 해석하지 않습니다.
404는 삭제 확정이 아닌 접근 불가 또는 찾을 수 없음으로 기록하며, 요청 실패는 마지막 정상 내용을 유지합니다.

공개 내보내기는 프로젝트·블록·주장·발췌와 URL의 공개 여부를 함께 검사합니다.
기본값 `needs_review`나 비공개 자료가 있으면 중단하고 이유를 표시합니다. 명시적으로 제외할 문장은 `--exclude-block <block-id>`를 지정할 수 있습니다.
성공하면 유일한 디렉터리에 `document.md`와 공개 가능한 `evidence.json`을 함께 게시합니다. 원격 GitHub에는 쓰지 않습니다.

수집기의 `portfolio-source.json`은 버전·계정·범위·고정 식별자·실제 관찰을 담은 단일 입력입니다.
이 파일이 없는 이전 출력은 `portfolio init --source ./acta_data --legacy`로 명시적으로 이관할 수 있습니다.
고정 ID·공개 상태·관찰 시점이 없으면 미확인으로 남습니다. 재수집이나 선택 근거 조회로 보완하거나 수동 기록을 작성하세요.

작업 공간의 정본은 `portfolio/workspace.sqlite3`입니다. 수집 결과와 경로를 겹치게 지정할 수 없습니다.
일관된 DB 백업은 `acta portfolio backup --output ./portfolio-backup.sqlite3`로 생성합니다.
기존 `analyze` 출력은 미검토 초안이며 포트폴리오 확인 상태를 자동으로 얻지 않습니다.

## 명령어 안내

| 목적 | 명령 | 결과 |
|---|---|---|
| 활동 수집 | `acta run` | 활동 기록과 포트폴리오 입력 |
| 기여 문장 작성 | `acta portfolio` | 편집 이력과 검토한 소개문 |
| 저장소 이해 | `acta deep` | 구조, 기술 스택, 변경 이력 |
| 분석 준비 | `acta analyze` | 템플릿과 자료를 결합한 프롬프트 |
| 에이전트 연결 | `acta mcp` | 저장소 분석 도구 |

### 계정 전체 활동 수집

```bash
# 최근 365일 활동 수집 (기본)
uv run acta run

# 기간 / 출력 경로 지정
uv run acta run --days 90 --output ./my_data

# 빠른 실행 — 느린 단계 건너뛰기
uv run acta run --days 30 --skip-readmes --skip-stars

# 인증 확인
uv run acta whoami
```

수집한 커밋·PR·이슈·리뷰·스타는 `.records/`의 원본 기록을 고유키로 병합합니다.
반복 실행해도 이전 기록을 유지하며 `SUMMARY.md`, `timeline.csv`, 월별 파일은 누적 기록에서 생성합니다.
`--days` 등은 이번에 조회할 기간을 지정합니다. 별도의 기간별 자료가 필요하면 새 전용 `--output` 디렉터리를 사용하세요.
작업 디렉터리 자체나 상위 디렉터리는 출력 대상으로 사용할 수 없습니다.

```bash
# 성공한 단계별 기준 시각부터 증분 갱신
uv run acta run --since-last-run
```

기준 시각은 실행 시작 시점으로 기록합니다. 건너뛴 활동 단계는 기존 기록과 기준 시각을 유지합니다.
API 오류나 시간 초과가 발생하면 종료 코드 1을 반환하고 이전 출력과 기준 시각을 보존합니다.
기존 Markdown 출력에 원본 캐시가 없으면 원래 수집 기간을 한 번 다시 조회합니다.
이 이관이 필요한 활동 단계는 처음 한 번 `--skip-*` 없이 실행해야 합니다.
저장소와 README 파일명은 소유자를 포함한 `owner__repo.md`, `owner__repo_readme.md` 형식입니다.

### 레포 딥 분석 (`deep`)

```bash
# 특정 레포 분석 → deep_analysis/{repo}/ 에 파일 생성
uv run acta deep owner/repo

# stdout 모드 — LLM 에이전트에 파이프
uv run acta deep owner/repo --stdout

# 내 기여 분석 포함
uv run acta deep owner/repo --include-me
```

### MCP 서버 (`mcp`)

먼저 `uv sync --extra mcp`로 MCP 의존성을 설치하세요.

```bash
# MCP 서버 시작 — Claude Code, Cursor 등에서 tool로 연결
uv run acta mcp
```

MCP 추가 의존성은 SDK 1.x(`>=1.30,<2`)를 사용합니다. stdio 연결에서 진행 로그는 stderr로 출력합니다.

MCP로 노출되는 도구:

| Tool | 용도 |
|---|---|
| `deep_analyze_repo` | 전체 딥 분석 (섹션 선택 가능) |
| `get_repo_structure` | 디렉토리 트리 + 파일 분포 |
| `get_repo_key_files` | 핵심 설정 파일 내용 (manifest, CI, docs 등) |
| `get_repo_evolution` | 릴리스 + 커밋 + CHANGELOG |

### 활동 수집 옵션

| Flag | Default | Description |
|---|---|---|
| `--repo` | 미지정 | 지정한 저장소만 수집합니다. 반복 가능하며 `--since-last-run`과 함께 사용할 수 없습니다. |
| `--days`, `-d` | `365` | 수집 기간 (일) |
| `--months`, `-m` | `0` | 수집 기간 (월, --days보다 우선) |
| `--years`, `-y` | `0` | 수집 기간 (년) |
| `--output`, `-o` | `./acta_data` | 출력 디렉토리 |
| `--skip-readmes` | `false` | README 수집 건너뛰기 |
| `--skip-commits` | `false` | 커밋 수집 건너뛰기 |
| `--skip-prs` | `false` | PR 수집 건너뛰기 |
| `--skip-issues` | `false` | 이슈 수집 건너뛰기 |
| `--skip-reviews` | `false` | 리뷰 수집 건너뛰기 |
| `--skip-stars` | `false` | 스타 수집 건너뛰기 |
| `--skip-contributed` | `false` | 기여 레포 수집 건너뛰기 |
| `--since-last-run` | `false` | 단계별 마지막 성공 시점부터 갱신하고 기존 기록과 병합 |

---

### 분석 프롬프트 생성 (`analyze`)

```bash
# 설치된 기본 템플릿 사용 — 현재 디렉터리와 무관
uv run acta analyze -t profile -i ./acta_data

# 사용자 템플릿 디렉터리 지정
uv run acta analyze -t profile -i ./acta_data --template-dir ./my_templates
```

기본 템플릿 `profile`, `resume`, `weekly`, `project-summary`는 `acta/templates/`에 포함되며 wheel에도 함께 설치됩니다.
생성된 프롬프트는 입력 디렉터리의 `analysis/`에 저장합니다.

## 출력 파일

### 계정 전체 수집 결과

```text
acta_data/
├── portfolio-source.json  # 버전 있는 포트폴리오 입력과 실제 관찰
├── .records/              # 누적 활동 원본 JSON — 증분 실행 시 유지
├── profile.md             # 사용자 프로필 (bio, location, social)
├── pinned.md              # 핀된 레포 (포트폴리오 하이라이트)
├── contributions.md       # 잔디 데이터 (streak, 월별/요일별 집계)
├── repositories/          # owner__repo.md (owned + contributed)
├── commits/               # YYYY-MM.md — 월별 커밋
├── pull_requests/         # PR별 .md (리뷰, 상태, 설명)
├── issues/                # YYYY-MM.md — 월별 이슈
├── reviews/               # YYYY-MM.md — 코드 리뷰
├── readmes/               # README 아카이브
├── stars/                 # YYYY-MM.md — 스타 레포
├── projects/              # GitHub Projects v2
├── organizations/         # 소속 조직
├── metadata.json          # LLM용 인덱스
├── timeline.csv           # 시계열 로그
└── SUMMARY.md             # 활동 리포트
```

### `acta deep` 출력

```text
deep_analysis/{repo}/
├── overview.md            # 메타 + README + 라이선스
├── structure.md           # 트리 + 파일 분포 + 진입점
├── tech_stack.md          # 언어 + 의존성 + 설정 파일 내용
├── evolution.md           # 릴리스 노트 + CHANGELOG + 커밋 요약
├── community.md           # 건강도 + 라벨 분포 + 거버넌스
├── my_contribution.md     # (--include-me) 내 기여 통계
└── metadata.json          # 분석 메타데이터
```

---

### 계정 전체 수집 항목

| Data Source | API | Output |
|---|---|---|
| User Profile | GraphQL | `profile.md` |
| Pinned Repos | GraphQL | `pinned.md` |
| Contribution Calendar | GraphQL | `contributions.md` |
| Owned Repositories | GraphQL | `repositories/*.md` |
| Contributed Repos | GraphQL | `repositories/*.md` |
| Commits | GraphQL | `commits/YYYY-MM.md` |
| Pull Requests | GraphQL | `pull_requests/*.md` |
| Issues | GraphQL | `issues/YYYY-MM.md` |
| Code Reviews | GraphQL | `reviews/YYYY-MM.md` |
| Stars | GraphQL | `stars/YYYY-MM.md` |
| READMEs | REST | `readmes/*_readme.md` |
| Projects (v2) | GraphQL | `projects/*.md` |
| Organizations | REST | `organizations/*.md` |

### `acta deep` — 레포지토리 딥 분석

특정 레포를 분석하여 LLM이 "이 프로젝트가 뭐고, 어떻게 설계됐고, 왜 만들었는지"를 이해할 수 있는 컨텍스트를 생성.

```mermaid
graph LR
    REPO[owner/repo] --> COLL[Collector]
    COLL --> OV[overview.md<br/>메타+README+라이선스]
    COLL --> ST[structure.md<br/>트리+파일분포+진입점]
    COLL --> TS[tech_stack.md<br/>언어+의존성+설정파일]
    COLL --> EV[evolution.md<br/>릴리스+커밋+CHANGELOG]
    COLL --> CM[community.md<br/>건강도+라벨+거버넌스]
    COLL --> MY[my_contribution.md<br/>내 기여 요약]
```

| Section | 데이터 소스 | 목적 |
|---|---|---|
| `overview.md` | GraphQL + README | 프로젝트 정체성 |
| `structure.md` | Git Tree + Languages API | 아키텍처 파악 |
| `tech_stack.md` | Dependency Graph + 핵심 파일 | 기술 스택 이해 |
| `evolution.md` | Releases + Commits + CHANGELOG | 진화 내러티브 |
| `community.md` | Community Profile + Labels | 운영/거버넌스 |
| `my_contribution.md` | Stats API | 개인 기여 정량화 |

---

## Architecture

```mermaid
flowchart TD
    GH["GitHub CLI"] --> R["run · 활동 수집"]
    GH --> D["deep · 저장소 분석"]
    R --> S["portfolio-source.json"]
    R --> M["활동 기록과 요약"]
    S --> P["portfolio · 작성과 검토"]
    P <--> DB[("workspace.sqlite3")]
    P --> E["공개용 로컬 파일"]
    M --> A["analyze · 프롬프트 생성"]
    D --> A
    MCP["MCP 도구"] --> D
```

### Module Breakdown

| Module | Responsibility |
|---|---|
| `acta/client.py` | `GitHubClient` — REST/GraphQL via `gh` CLI |
| `acta/extractors.py` | 13 `extract_*` functions (profile, pinned, calendar, repos, commits, PRs, issues, reviews, stars, readmes, projects, orgs, contributed) |
| `acta/writers.py` | MD/JSON/CSV/Summary 출력 |
| `acta/portfolio/` | 프로젝트 선택, 기여 검토, 초안 편집, SQLite 저장과 내보내기 |
| `acta/collection_export.py` | 포트폴리오 수집 입력 생성 |
| `acta/cli.py` | Typer CLI (`run`, `deep`, `mcp`, `analyze`, `portfolio`, `whoami`) |
| `acta/deep/collector.py` | 레포 딥 분석 데이터 수집 |
| `acta/deep/detector.py` | 핵심 파일/진입점 자동 감지 |
| `acta/deep/renderer.py` | 딥 분석 마크다운 렌더링 |
| `acta/mcp_server.py` | FastMCP 서버 (4 tools) |

### Design Decisions

| Decision | Rationale |
|---|---|
| `gh` CLI 래핑 | 인증/토큰 관리를 `gh`에 위임 |
| Dependency Injection | `GitHubClient` 주입으로 테스트 격리 |
| `FakeGitHubClient` | subprocess 없는 빠른 테스트 |
| YAML Frontmatter | LLM 파싱 가능한 구조화 메타데이터 |
| `--stdout` 모드 | LLM 에이전트에 직접 파이프 가능 |
| MCP 서버 | Claude Code/Cursor 등에서 tool로 직접 호출 |
| 핵심 파일 자동 감지 | 매니페스트/CI/Dockerfile 등 패턴 매칭 |

---

## Testing

```bash
uv sync --dev --extra mcp
uv run pytest tests/ -v
uv build
uv run python scripts/check_wheel.py dist/*.whl
```

CI는 Python 3.12와 3.13에서 수집 회귀 테스트와 전체 테스트를 실행합니다.
wheel 검증은 소스 디렉터리 밖의 격리된 환경에서 기본·사용자 템플릿, 설치된 CLI의 포트폴리오 완주, 실제 MCP stdio 초기화·도구 조회·호출을 확인합니다.
MCP 테스트의 GitHub 응답은 가짜 `gh` 실행 파일로 제공하므로 인증이나 네트워크가 필요하지 않습니다.

---

## License

MIT

[![HExoskeleton](https://img.shields.io/badge/assisted%20with-HExoskeleton-blueviolet?style=flat-square)](https://github.com/SukbeomH/HExoskeleton)
