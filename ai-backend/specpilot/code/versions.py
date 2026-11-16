"""코드 버전: 새 코드와 이전 코드를 비교하고, 바뀐 파일을 근거로 쓴 요구사항을 찾는다 (LLM 없음).

코드를 다시 올리거나 코드 검토 탭에서 저장하면 새 버전이 생긴다. 그때
  1. 파일 단위로 비교해 바뀐 파일과 늘고 준 줄 수를 센다 (diff_files)
  2. 판정 때 LLM 에 보여준 코드(shown_code)나 근거(evidence)에 바뀐 파일이 들어 있는 요구사항을 고른다 (affected_requirements)
나머지 요구사항은 판정에 쓴 코드가 그대로이므로 이전 판정을 그대로 쓴다.

한계: 새로 생긴 파일은 어떤 요구사항도 아직 본 적이 없어 영향 목록에 잡히지 않는다.
그런 요구사항(예: 미구현 후보)은 사용자가 직접 골라 다시 판정한다.
"""
from __future__ import annotations

import difflib
import shutil
import zipfile
from pathlib import Path

from specpilot.code.loader import load_repo
from specpilot.config import IGNORE_DIRS
from specpilot.pipeline.runner import RunResult
from specpilot.schemas import Status


def read_code(root: str | Path) -> dict[str, list[str]]:
    """코드 폴더의 코드 파일 {상대 경로: 줄 목록}. load_repo 와 같은 파일만 본다."""
    return {f.path: f.lines for f in load_repo(root)}


def diff_files(old: dict[str, list[str]], new: dict[str, list[str]]) -> list[dict]:
    """바뀐 파일만 [{file, status, added, removed}]. status: modified | added | deleted. 경로 순."""
    out: list[dict] = []
    for path in sorted(old.keys() | new.keys()):
        a, b = old.get(path), new.get(path)
        if a == b:
            continue
        if a is None:
            out.append({"file": path, "status": "added", "added": len(b), "removed": 0})
        elif b is None:
            out.append({"file": path, "status": "deleted", "added": 0, "removed": len(a)})
        else:
            added = removed = 0
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
                if tag in ("replace", "delete"):
                    removed += i2 - i1
                if tag in ("replace", "insert"):
                    added += j2 - j1
            out.append({"file": path, "status": "modified", "added": added, "removed": removed})
    return out


def files_used_by(result: RunResult, req_id: str) -> set[str]:
    """요구사항 판정에 쓴 파일: LLM 에 보여준 코드 + 판정 근거."""
    files = {c["file"] for c in result.shown_code.get(req_id, []) if c.get("file")}
    files |= {e.file for v in result.verifications_of(req_id) for e in v.evidence}
    return files


def affected_requirements(result: RunResult, changed: set[str]) -> list[str]:
    """바뀐 파일을 판정에 쓴 요구사항 ID (요구사항 순서대로)."""
    return [r.id for r in result.requirements if files_used_by(result, r.id) & changed]


def code_nodes(root: str | Path, scope_paths: list[str] | None = None) -> set[str]:
    """코드 지도의 노드 ID(파일#클래스.함수 등) 목록. 파싱만 하고 LLM 은 부르지 않는다. 지원하지 않는 프로젝트면 빈 집합."""
    from specpilot.codemap.build import build_any   # 무거운 import 를 필요할 때만
    try:
        return set(build_any(root, None, scope_paths).nodes)
    except Exception:  # noqa: BLE001 - 안내용이라 실패하면 안내만 빠진다
        return set()


def new_code_files(before: set[str], after: set[str], changes: list[dict]) -> list[str]:
    """새 파일이 생겼거나 함수·클래스가 새로 생긴 파일. 미구현 후보가 이제 구현됐을 수 있다는 안내에 쓴다."""
    files = [c["file"] for c in changes if c["status"] == "added"]
    files += sorted({n.split("#", 1)[0] for n in after - before})
    return list(dict.fromkeys(files))


def unimplemented_candidates(result: RunResult) -> list[str]:
    """판정이 미구현 후보인 요구사항. 판정 때 본 코드에 없던 새 코드에 구현됐을 수 있다."""
    return [s.requirement_id for s in result.requirement_statuses() if s.item_count and s.status == Status.NOT_FOUND]


def snapshot(code_root: str | Path, dest: Path) -> None:
    """코드 폴더를 버전 폴더로 복사한다 (이미 있으면 그대로). node_modules 같은 폴더는 뺀다."""
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(code_root, dest, ignore=shutil.ignore_patterns(*IGNORE_DIRS))


def _all_files(root: Path) -> dict[str, Path]:
    """코드 폴더의 모든 파일 {상대 경로: 경로} (코드가 아닌 파일도 포함, node_modules 같은 폴더는 뺀다)."""
    out = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.is_file() and not (set(rel.parts[:-1]) & IGNORE_DIRS):
            out[rel.as_posix()] = p
    return out


def changed_since(base: Path, root: Path) -> tuple[list[str], list[str]]:
    """base 에서 root 로 오며 바뀌었거나 새로 생긴 파일, 없어진 파일."""
    old, new = _all_files(base), _all_files(root)
    changed = [rel for rel, p in new.items() if rel not in old or old[rel].read_bytes() != p.read_bytes()]
    return changed, sorted(set(old) - set(new))


def zip_files(root: Path, files: list[str] | None = None, note: str = "") -> bytes:
    """코드 폴더(또는 그중 files 만)를 zip 바이트로. note 가 있으면 맨 위에 안내 파일로 넣는다."""
    import io
    buf = io.BytesIO()
    all_files = _all_files(root)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in files if files is not None else all_files:
            zf.write(all_files[rel], rel)
        if note:
            zf.writestr("SPECPILOT_변경_안내.txt", note)
    return buf.getvalue()


def safe_extract(zip_path: Path, dest: Path) -> None:
    """zip 을 dest 에 푼다. 폴더 밖으로 나가는 경로(../, 절대 경로)가 있으면 ValueError."""
    root = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            target = (root / name).resolve()
            if target != root and root not in target.parents:
                raise ValueError(f"zip 안에 폴더 밖을 가리키는 경로가 있습니다: {name}")
        zf.extractall(root)


def _single_top_dir(root: Path) -> Path | None:
    """맨 위에 폴더 하나만 있으면 그 폴더 (macOS 가 zip 에 넣는 __MACOSX 는 무시)."""
    entries = [p for p in root.iterdir() if p.name not in {"__MACOSX", ".DS_Store"}]
    return entries[0] if len(entries) == 1 and entries[0].is_dir() else None


def match_layout(old_root: Path, new_root: Path) -> Path:
    """새로 올린 코드의 맨 위 폴더 구조를 지금 코드에 맞춘다. 맞춘 코드 폴더를 돌려준다.

    폴더째 압축한 zip(my-app/src/...)과 내용만 압축한 zip(src/...), 폴더 업로드는 맨 위 폴더 하나가 있고 없고가 다르다.
    그대로 비교하면 모든 파일이 지워지고 새로 생긴 것으로 잡히므로, 지금 코드와 경로가 가장 많이 겹치는 모양을 고른다.
    """
    old = set(read_code(old_root))
    candidates = [new_root]
    top = _single_top_dir(new_root)
    if top is not None:
        candidates.append(top)                              # 새 코드에서 맨 위 폴더를 뗀다
    old_top = _single_top_dir(old_root) if old_root.exists() else None
    if old_top is not None and not (new_root / old_top.name).exists():
        candidates.append(None)                             # 새 코드를 지금 코드의 맨 위 폴더 안에 넣는다
    best, best_n = new_root, -1
    for c in candidates:
        if c is None:
            n = len(old & {f"{old_top.name}/{p}" for p in read_code(new_root)})
        else:
            n = len(old & set(read_code(c)))
        if n > best_n:
            best, best_n = c, n
    if best is None:
        wrapped = new_root.with_name(new_root.name + "-wrapped")
        wrapped.mkdir()
        shutil.move(str(new_root), str(wrapped / old_top.name))   # type: ignore[union-attr]
        return wrapped
    return best


def write_file(code_root: Path, rel: str, content: str) -> None:
    """코드 검토 탭에서 고친 파일 하나를 쓴다. 원래 파일이 줄바꿈으로 끝났으면 그대로 맞춘다."""
    root = code_root.resolve()
    path = (root / rel).resolve()
    if root not in path.parents:
        raise ValueError(f"코드 폴더 밖의 파일입니다: {rel}")
    raw = path.read_bytes() if path.exists() else b""
    if raw.endswith(b"\n") and not content.endswith("\n"):
        content += "\n"
    if b"\r\n" in raw:   # Windows 줄바꿈 파일은 그대로 유지
        content = content.replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(content.encode("utf-8"))
