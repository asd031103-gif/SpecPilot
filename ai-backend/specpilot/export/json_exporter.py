"""SpecPilot 1단계 결과 JSON 저장.

이 모듈은 요구사항과 구현 체크리스트만 저장한다. 코드 검증·테스트 사양서 결과는 다음 단계의 별도 export 책임이다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from specpilot.pipeline.runner import RunResult


def _write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def export_json_files(result: "RunResult", out_dir: str | Path) -> dict[str, Path]:
    """다음 담당자에게 넘길 1단계 JSON 파일을 저장한다."""
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)

    requirements = {"requirements": [item.model_dump(mode="json") for item in result.requirements]}
    checklist = {"checklist": [item.model_dump(mode="json") for item in result.checklist]}
    summary = result.to_dict()
    return {
        "requirements": _write_json(output / "requirements.json", requirements),
        "checklist": _write_json(output / "checklist.json", checklist),
        "result": _write_json(output / "result.json", summary),
    }
