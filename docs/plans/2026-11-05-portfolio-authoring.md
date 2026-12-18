# 근거를 유지하는 포트폴리오 작성

확인 전 초안을 먼저 읽고 수정할 수 있습니다. 기본 초안 생성은 기존처럼 확인된 주장만 사용합니다. `--unreviewed`를 지정하면 미확인 주장을 포함하고, `--claim`으로 사용할 주장과 순서를 지정할 수 있습니다. 두 경로 모두 사용자 확인 기록을 생성하지 않습니다.

## 선택 저장소 수집

```bash
uv run acta run --repo OWNER/REPO --repo OWNER/OTHER --output ./selected_data
uv run acta portfolio --workspace ./portfolio init --source ./selected_data
```

선택 수집은 저장소 메타데이터, 기본 브랜치의 본인 작성 커밋, 기간 내 갱신된 본인 작성 PR, README를 조회합니다. 명시적으로 지정한 포크의 본인 커밋도 포함합니다. 계정 전체 활동은 조회하지 않습니다. `--skip-commits`, `--skip-prs`, `--skip-readmes`를 지원합니다. 그 밖의 계정 전체 수집용 skip 옵션은 선택 수집 범위를 바꾸지 않습니다.

같은 저장소 목록으로 다시 실행하면 `--days` 기간을 다시 조회하고 기존 기록에 병합합니다. `--since-last-run`은 선택 수집에서 지원하지 않습니다. 수집 범위를 바꾸려면 새 출력 폴더를 사용합니다. 부분 실패 시 성공한 관찰과 기존 자료를 보존하고, metadata.json에 실패 단계와 이유를 기록하며 종료 코드 1을 반환합니다. 이 경우에도 기존 작업 공간에 `portfolio refresh`로 결과를 반영할 수 있습니다.

## 초안 작성과 편집

프로젝트를 `portfolio select`로 선택하고 `portfolio claim edit`로 근거가 연결된 주장을 작성한 다음 실행합니다. 아래 ID는 실제 조회 결과로 바꿉니다.

```bash
uv run acta portfolio --workspace ./portfolio draft create --project PROJECT_ID --unreviewed --claim CLAIM_ID
uv run acta portfolio --workspace ./portfolio draft preview DRAFT_ID --materials
uv run acta portfolio --workspace ./portfolio draft document DRAFT_ID > edit.json
# edit.json의 blocks에서 text를 수정합니다. draft_id, claim_ids, workspace_revision은 유지합니다.
uv run acta portfolio --workspace ./portfolio draft edit DRAFT_ID --file edit.json
uv run acta portfolio --workspace ./portfolio draft preview DRAFT_ID --changes --output review.md
```

미리보기는 프로젝트 설명, 본문, 근거 링크와 접을 수 있는 검토 정보를 포함합니다. `--materials`는 문제·담당 역할·기여·결과를 보여줍니다. `--changes`는 직전 초안과 본문·주장 연결의 차이를 보여줍니다. 긴 문장, 중복, 미설명 front 용어는 편집 제안이며 저장을 막지 않습니다. 자동 요약이나 새로운 성과 생성은 하지 않습니다.

작업 공간의 버전이 바뀌면 오래된 편집 파일은 저장되지 않고 제안 파일이 edits/에 남습니다. 최신 문서를 다시 받아 변경 내용을 반영하세요. 미리보기 출력은 기존 파일을 덮어쓰지 않습니다. Markdown은 읽기용 사본이며 수정은 draft edit로 저장합니다.

초안은 연결 당시 주장 버전을 표시하고, 최신 주장과 달라지거나 근거가 바뀐 블록을 검토 대상으로 표시합니다. 공개 내보내기는 기존의 주장·문장 확인과 공개 범위 조건을 모두 통과해야 합니다. 미리보기에는 공개 승인 전 자료도 포함되므로 로컬 검토 사본으로 다룹니다.
