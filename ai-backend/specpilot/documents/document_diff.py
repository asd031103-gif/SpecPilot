# 김승철: 기획서 변경 감지 모듈 (슬라이드/페이지 단위 비교)
"""이전/수정 기획서의 텍스트를 비교해 변경된 구간을 찾는다.

기존 documents.parsers.read_document()의 ``--- slide N ---`` 및
``--- page N ---`` 표식을 활용한다. LLM 호출이나 기존 파일 수정은 없다.

주의: 이 모듈은 *텍스트* 변경만 감지하며 그림/목업 변화는 감지하지 못한다.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal


_MARKER = re.compile(r"^--- (slide|page) (\d+) ---\s*$", re.MULTILINE)
ChangeStatus = Literal["unchanged", "modified", "added", "deleted"]


@dataclass(frozen=True)
class DocumentUnit:
    """하나의 슬라이드/페이지 또는 표식 없는 문서 전체."""

    kind: str
    number: int
    text: str  # 원본 표식을 포함: 변경된 단위를 요구사항 추출기로 넘길 때 사용
    content: str  # 표식을 제외한 내용


@dataclass(frozen=True)
class UnitChange:
    status: ChangeStatus
    old: DocumentUnit | None
    new: DocumentUnit | None
    similarity: float

    @property
    def requires_extraction(self) -> bool:
        """새 요구사항 추출이 필요한 단위인지 여부."""
        return self.status in ("added", "modified")


@dataclass
class DocumentDiff:
    changes: list[UnitChange]

    @property
    def changed_units(self) -> list[DocumentUnit]:
        """신규 추출에 사용할 수정 문서 단위 (기존 extractor에 전달 가능)."""
        return [change.new for change in self.changes
                if change.requires_extraction and change.new is not None]

    @property
    def deleted_units(self) -> list[DocumentUnit]:
        """기존 추출 결과에서 제거해야 할 삭제 단위."""
        return [change.old for change in self.changes
                if change.status == "deleted" and change.old is not None]

    def counts(self) -> dict[str, int]:
        return {status: sum(c.status == status for c in self.changes)
                for status in ("unchanged", "modified", "added", "deleted")}


def split_document_units(text: str) -> list[DocumentUnit]:
    """슬라이드/페이지 표식으로 분할한다. 표식이 없으면 문서 전체를 1개로 취급."""
    markers = list(_MARKER.finditer(text))
    if not markers:
        return [DocumentUnit("document", 1, text.strip(), text.strip())] if text.strip() else []

    units: list[DocumentUnit] = []
    prefix = text[:markers[0].start()].strip()
    if prefix:
        units.append(DocumentUnit("document", 0, prefix, prefix))

    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        content = text[marker.end():end].strip()
        units.append(DocumentUnit(
            kind=marker.group(1),
            number=int(marker.group(2)),
            text=f"--- {marker.group(1)} {marker.group(2)} ---\n{content}".strip(),
            content=content,
        ))
    return units


def _normalize(text: str) -> str:
    """표면적인 공백 변경은 무시하되 실제 글자/문장 차이는 보존한다."""
    return " ".join(text.split())


def _similarity(left: DocumentUnit, right: DocumentUnit) -> float:
    if left.kind != right.kind:
        return 0.0
    a, b = _normalize(left.content), _normalize(right.content)
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def compare_document_texts(
    old_text: str,
    new_text: str,
    *,
    similarity_threshold: float = 0.50,
) -> DocumentDiff:
    """텍스트를 비교해 변경 유형을 반환한다.

    동적 계획법으로 문서의 순서를 유지하면서 대응 단위를 찾는다.
    따라서 중간에 새 슬라이드가 삽입되어 뒤 번호가 밀려도 동일한
    슬라이드는 재추출하지 않는다. 유사도 기준 미만의 완전 재작성은
    '삭제 + 추가'로 분류될 수 있다.

    similarity_threshold: 수정 슬라이드로 매칭할 최소 텍스트 유사도.
    """
    if not 0.0 < similarity_threshold <= 1.0:
        raise ValueError("similarity_threshold는 0보다 크고 1 이하여야 합니다.")
    old_units = split_document_units(old_text)
    new_units = split_document_units(new_text)
    n, m = len(old_units), len(new_units)

    # gap 페널티보다 약한 임의 쌍을 매칭하지 않도록 기준값을 사용한다.
    gap = -0.35
    scores = [[0.0] * (m + 1) for _ in range(n + 1)]
    choices = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        scores[i][0] = i * gap
        choices[i][0] = "delete"
    for j in range(1, m + 1):
        scores[0][j] = j * gap
        choices[0][j] = "add"

    similarities = [[_similarity(a, b) for b in new_units] for a in old_units]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            options = [
                (scores[i - 1][j] + gap, "delete"),
                (scores[i][j - 1] + gap, "add"),
            ]
            similarity = similarities[i - 1][j - 1]
            if similarity >= similarity_threshold and old_units[i - 1].kind == new_units[j - 1].kind:
                # 동일한 내용의 매칭을 우선하고, 비슷한 내용의 변경도 허용한다.
                options.append((scores[i - 1][j - 1] + similarity, "match"))
            scores[i][j], choices[i][j] = max(options, key=lambda item: item[0])

    changes: list[UnitChange] = []
    i, j = n, m
    while i or j:
        action = choices[i][j]
        if action == "match":
            a, b = old_units[i - 1], new_units[j - 1]
            similarity = similarities[i - 1][j - 1]
            status: ChangeStatus = "unchanged" if similarity == 1.0 else "modified"
            changes.append(UnitChange(status, a, b, similarity))
            i -= 1
            j -= 1
        elif action == "delete":
            changes.append(UnitChange("deleted", old_units[i - 1], None, 0.0))
            i -= 1
        else:
            changes.append(UnitChange("added", None, new_units[j - 1], 0.0))
            j -= 1

    changes.reverse()
    return DocumentDiff(changes)


def compare_document_files(
    old_path: str | Path,
    new_path: str | Path,
    *,
    similarity_threshold: float = 0.50,
) -> DocumentDiff:
    """기존 파서로 두 파일을 읽고 변경 결과를 반환한다."""
    from specpilot.documents.parsers import read_document

    return compare_document_texts(
        read_document(old_path),
        read_document(new_path),
        similarity_threshold=similarity_threshold,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="기획서의 수정된 슬라이드/페이지를 확인합니다.")
    parser.add_argument("old_file", help="이전 기획서 경로")
    parser.add_argument("new_file", help="수정된 기획서 경로")
    parser.add_argument("--json", action="store_true", help="비교 결과를 JSON으로 출력")
    args = parser.parse_args()
    diff = compare_document_files(args.old_file, args.new_file)
    if args.json:
        print(json.dumps({
            "counts": diff.counts(),
            "changes": [asdict(change) for change in diff.changes],
        }, ensure_ascii=False, indent=2))
        return

    labels = {"unchanged": "변경 없음", "modified": "수정", "added": "추가", "deleted": "삭제"}
    for change in diff.changes:
        old_label = f"{change.old.kind} {change.old.number}" if change.old else "-"
        new_label = f"{change.new.kind} {change.new.number}" if change.new else "-"
        print(f"[{labels[change.status]}] {old_label} -> {new_label}")
    print("합계:", diff.counts())


if __name__ == "__main__":
    main()
