#!/usr/bin/env python3
"""코드 선택 평가: 정답 코드 위치 라벨을 LLM 에 보여준 코드가 얼마나 담는지. LLM 을 부르지 않는다 (비용 0).

두 가지를 잰다.
  oracle     : 정답 화면 1개를 골랐다고 가정하고 그 화면 컴포넌트 전부 + 의존 확장 (2단계 LLM 선택의 상한)
  --result   : 실제로 판정을 돌린 result.json 의 shown_code (LLM 이 실제로 고른 코드). 상한과 비교해 선택 손실을 본다.

측정 (요구사항마다)
  recall    : 정답(required) 줄 중 보여준 줄 비율
  span_hit  : 정답 구간 중 절반 이상 보여준 구간 수 / 전체
  tokens    : 보여준 코드 블록의 추정 토큰

라벨 형식은 sample/thinktree/code_labels_*.json 참고.

예)
  python scripts/eval_codemap.py                                                   # Spring 샘플 상한
  python scripts/eval_codemap.py --labels sample/thinktree/code_labels_react.json --code data/thinktree/projects/specpilot-react
  python scripts/eval_codemap.py --result output/result.json                       # 실제 판정 결과의 선택 품질
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from specpilot.code.chunk import CodeChunk, estimate_tokens  # noqa: E402
from specpilot.code.formatting import format_chunks  # noqa: E402
from specpilot.codemap.build import build_any  # noqa: E402
from specpilot.codemap.context import expand_context  # noqa: E402
from specpilot.config import CONTEXT_DEP_DEPTH, CONTEXT_TOKEN_CAP, STYLE_TOKEN_CAP  # noqa: E402


def _span(lines: str) -> tuple[int, int]:
    a, _, b = lines.partition("-")
    return int(a), int(b or a)


def _label_lines(labels: list[dict]) -> set[tuple[str, int]]:
    out = set()
    for lb in labels:
        if lb.get("required", True):
            a, b = _span(lb["lines"])
            out |= {(lb["file"], n) for n in range(a, b + 1)}
    return out


def measure(labels: list[dict], spans: list[tuple[str, int, int]], tokens: int) -> dict:
    shown = {(f, n) for f, a, b in spans for n in range(a, b + 1)}
    req = _label_lines(labels)
    hits, missed = 0, []
    required = [lb for lb in labels if lb.get("required", True)]
    for lb in required:
        a, b = _span(lb["lines"])
        span_lines = {(lb["file"], n) for n in range(a, b + 1)}
        if len(span_lines & shown) * 2 >= len(span_lines):
            hits += 1
        else:
            missed.append(f"{lb['file'].rsplit('/', 1)[-1]}:{lb['lines']} {lb['note']}")
    return {"recall": len(req & shown) / len(req) if req else 1.0, "span_hit": f"{hits}/{len(required)}",
            "tokens": tokens, "missed": missed}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default=str(BACKEND / "sample/thinktree/code_labels_spring.json"))
    ap.add_argument("--code", default=str(BACKEND / "data/thinktree/projects/specpilot"))
    ap.add_argument("--result", default="", help="실제 판정을 돌린 result.json (shown_code 를 평가)")
    ap.add_argument("--depth", type=int, default=CONTEXT_DEP_DEPTH)
    args = ap.parse_args()

    labels = {k: v for k, v in json.loads(Path(args.labels).read_text(encoding="utf-8")).items() if not k.startswith("_")}
    cm = build_any(args.code)
    print(f"코드 지도: {cm.router}, 화면 {len(cm.screens)}개, 노드 {len(cm.nodes)}개 | 라벨 {len(labels)}개 | 의존 깊이 {args.depth}")

    shown_by_req: dict[str, list[dict]] = {}
    if args.result:
        shown_by_req = json.loads(Path(args.result).read_text(encoding="utf-8")).get("shown_code", {})

    rows = []
    for rid, lbs in labels.items():
        best = None
        for sid, sc in cm.screens.items():
            selected = sc.components + [n for n in cm.shared if cm.nodes[n].kind == "config"]
            ctx = expand_context(cm, selected, dep_depth=args.depth, token_cap=CONTEXT_TOKEN_CAP,
                                 style_cap=STYLE_TOKEN_CAP)
            m = measure(lbs, [(c.file, c.start_line, c.end_line) for c in ctx.chunks], ctx.tokens)
            m["screen"] = cm.nodes[sid].name
            if best is None or (m["recall"], -m["tokens"]) > (best["recall"], -best["tokens"]):
                best = m
        actual = None
        if rid in shown_by_req:
            spans = [(c["file"], c["start_line"], c["end_line"]) for c in shown_by_req[rid]]
            lines = {f: (Path(cm.root) / f).read_text(encoding="utf-8", errors="replace").split("\n") for f, _, _ in spans}
            chunks = [CodeChunk(f, a, b, "", "\n".join(lines[f][a - 1:b])) for f, a, b in spans]
            actual = measure(lbs, spans, estimate_tokens(format_chunks(chunks)) if chunks else 0)
        rows.append((rid, best, actual))

    def avg(key: str, which: int) -> str:
        vals = [r[which][key] for r in rows if r[which] is not None]
        return f"{sum(vals) / len(vals):.0%}" if vals and key == "recall" else (f"{sum(vals) / len(vals):,.0f}" if vals else "-")

    print(f"\n상한(oracle): recall {avg('recall', 1)}, 요구사항당 토큰 {avg('tokens', 1)}")
    if args.result:
        print(f"실제 선택   : recall {avg('recall', 2)}, 요구사항당 토큰 {avg('tokens', 2)} (result.json 에 있는 요구사항만)")
    print()
    for rid, best, actual in rows:
        line = f"{rid:<16} 상한 {best['recall']:>4.0%} ({best['span_hit']}) {best['tokens']:>6,}토큰  [{best['screen']}]"
        if actual is not None:
            line += f" | 실제 {actual['recall']:>4.0%} ({actual['span_hit']}) {actual['tokens']:>6,}토큰"
        print(line)
        for miss in (actual or best)["missed"]:
            print(f"    놓침: {miss}")


if __name__ == "__main__":
    main()
