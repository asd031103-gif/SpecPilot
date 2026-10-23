#!/usr/bin/env python3
"""터미널에서 돌린 파이프라인 결과(result.json)를 DB 프로젝트로 가져온다. 화면에서 그대로 볼 수 있게.

1단계(요구사항·체크리스트) 결과와 판정 결과를 따로 돌렸으면 둘 다 넘긴다. 판정 결과의 요구사항·항목은
1단계 결과에 ID 로 합쳐지고, 판정을 안 돌린 요구사항은 화면에 '미판정' 으로 나온다.

예)
  python scripts/import_result.py --owner-id 8 --name "ThinkTree React" \
      --result ../mvp3/backend/output/result.json \
      --verify-result ../mvp3/backend/output/react_after/result.json \
      --spec ../mvp3/backend/data/thinktree/spec_v0_2.pptx \
      --code ../mvp3/backend/data/thinktree/projects/specpilot-react
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specpilot.config import DATA_DIR  # noqa: E402
from specpilot.db import repository as repo  # noqa: E402
from specpilot.db.models import LLMCallRow  # noqa: E402
from specpilot.db.session import get_session, init_db  # noqa: E402
from specpilot.pipeline.runner import RunResult  # noqa: E402
from specpilot.schemas import ChecklistItem, Requirement, Verification  # noqa: E402

IGNORE_CODE = shutil.ignore_patterns("node_modules", ".git", "build", "dist", "target", ".gradle", ".idea", "__pycache__")


def merge_results(paths: list[Path]) -> tuple[RunResult, list[dict]]:
    """result.json 여러 개를 ID 기준으로 합친다. 뒤 파일이 앞 파일을 덮어쓴다."""
    reqs: dict[str, dict] = {}
    items: dict[str, dict] = {}
    verifs: dict[str, dict] = {}
    shown_code: dict[str, list] = {}
    code_selection: dict[str, dict] = {}
    grounding: dict[str, list] = {}
    usages: list[dict] = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        reqs.update({r["id"]: r for r in data.get("requirements", [])})
        items.update({c["id"]: c for c in data.get("checklist", [])})
        verifs.update({v["checklist_item_id"]: v for v in data.get("verifications", [])})
        shown_code.update(data.get("shown_code", {}))
        code_selection.update(data.get("code_selection", {}))
        grounding.update(data.get("grounding_problems", {}))
        usages.append(data.get("usage", {}))

    result = RunResult(
        requirements=[Requirement.model_validate(r) for r in reqs.values()],
        checklist=[ChecklistItem.model_validate(c) for c in items.values()],
        verifications=[Verification.model_validate(v) for v in verifs.values()],
        shown_code=shown_code,
        code_selection=code_selection,
        grounding_problems=grounding,
    )
    return result, usages


def usage_rows(project_id: int, usages: list[dict]) -> list[LLMCallRow]:
    """usage 요약(단계별 합계)을 호출 수만큼의 행으로 풀어 넣는다. 합계는 원본과 같다."""
    rows = []
    for usage in usages:
        for stage, s in usage.get("by_stage", {}).items():
            calls = max(1, s.get("calls", 1))
            for i in range(calls):
                def part(total: int) -> int:
                    return total // calls + (1 if i < total % calls else 0)
                rows.append(LLMCallRow(
                    project_id=project_id, stage=stage, model="imported",
                    input_tokens=part(s.get("input_tokens", 0)), output_tokens=part(s.get("output_tokens", 0)),
                    cache_read_tokens=part(s.get("cache_read_tokens", 0)), cost_usd=s.get("cost_usd", 0.0) / calls,
                ))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--owner-id", type=int, required=True, help="Java users.id (화면에 로그인한 사용자)")
    ap.add_argument("--name", required=True, help="프로젝트 이름")
    ap.add_argument("--result", type=Path, required=True, help="1단계(또는 전체) result.json")
    ap.add_argument("--verify-result", type=Path, action="append", default=[], help="판정 결과 result.json (여러 번 가능)")
    ap.add_argument("--spec", type=Path, required=True, help="원본 기획서")
    ap.add_argument("--code", type=Path, required=True, help="판정에 쓴 코드 폴더 (근거 코드 조각 표시용)")
    args = ap.parse_args()

    for p in [args.result, *args.verify_result, args.spec, args.code]:
        if not p.exists():
            sys.exit(f"없는 경로: {p}")

    result, usages = merge_results([args.result, *args.verify_result])

    init_db()
    session = get_session()
    try:
        project = repo.create_project(session, owner_id=args.owner_id, name=args.name, spec_path="", code_root="")
        project_dir = DATA_DIR / "projects" / str(project.id)
        project_dir.mkdir(parents=True, exist_ok=True)
        spec_path = project_dir / f"spec{args.spec.suffix.lower()}"
        shutil.copyfile(args.spec, spec_path)
        code_root = project_dir / "code"
        shutil.rmtree(code_root, ignore_errors=True)
        shutil.copytree(args.code, code_root, ignore=IGNORE_CODE)

        project.spec_path = str(spec_path)
        project.code_root = str(code_root)
        session.commit()

        repo.save_result(session, project.id, result)
        session.add_all(usage_rows(project.id, usages))
        session.commit()
        repo.set_status(session, project.id, "done", progress={"stage": "done", "done": 1, "total": 1, "message": "가져옴"})
        print(f"프로젝트 {project.id} 생성: 요구사항 {len(result.requirements)}개, 체크리스트 {len(result.checklist)}개, "
              f"판정 {len(result.verifications)}개")
    finally:
        session.close()


if __name__ == "__main__":
    main()
