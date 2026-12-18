"""Readable local review copies, with provenance from one workspace snapshot."""
from __future__ import annotations

import difflib
import json


def render_preview(view: dict, *, materials: bool = False, changes: bool = False) -> str:
    lines = [f"# {view['project']}", "", "> 검토용 사본 · 공개 내보내기 전", "",
             view['description'], ""]
    seen = set()
    for block in view['blocks']:
        lines.extend([block['text'], ""])
        links = list(dict.fromkeys(e['url'] for c in block['claims'] for e in c['evidence'] if e['url']))
        lines.extend(['근거: ' + ', '.join(f'[{i}]({url})' for i, url in enumerate(links, 1)), ''])
        if materials:
            for claim in block['claims']:
                lines.extend(f"- {label}: {claim['materials'][key]}" for key, label in
                             [('problem', '문제'), ('role', '담당 역할'), ('action', '기여'), ('result', '결과')])
            lines.append('')
        if len(block['text']) > 240:
            lines.append('편집 제안: 긴 문장을 문제와 기여 중심으로 나누세요.\n')
        if 'front' in block['text'] and '중앙' not in block['text']:
            lines.append('편집 제안: front가 중앙 대화 세션임을 처음에 설명하세요.\n')
        if block['text'] in seen:
            lines.append('편집 제안: 같은 문장이 반복됩니다.\n')
        seen.add(block['text'])
    if changes:
        before = json.dumps(view['previous_blocks'], ensure_ascii=False, indent=2).splitlines()
        after = json.dumps([{k: b[k] for k in ('id', 'text', 'disclosure', 'bindings')} for b in view['blocks']], ensure_ascii=False, indent=2).splitlines()
        lines.extend(['## 이전 버전과 비교', '', '```diff',
                      *difflib.unified_diff(before, after, fromfile='previous', tofile='current', lineterm=''), '```', ''])
    lines.extend(['<details>', '<summary>검토 정보와 리비전</summary>', '', '```json',
                  json.dumps(view, ensure_ascii=False, indent=2), '```', '', '</details>', ''])
    return '\n'.join(lines)
