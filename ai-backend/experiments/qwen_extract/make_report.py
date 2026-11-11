#!/usr/bin/env python3
"""[실험] Claude vs Qwen 요구사항 추출 결과를 기획서 항목별로 나란히 보여주는 HTML 보고서 (LLM 호출 없음).

  .venv/bin/python experiments/qwen_extract/make_report.py \\
      --a claude=output/result.json --b qwen3.8-27b=experiments/qwen_extract/output/qwen3.8-27b_full/result.json

기획서 원문이 들어 있으므로 결과 파일은 output/ 아래(공유 금지 자료)에 만든다.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))
sys.path.insert(0, str(HERE))

from compare import run_info, score  # noqa: E402
from eval_stage1 import squash  # noqa: E402
from id_fix import _split_id, parse_spec  # noqa: E402

from specpilot.documents.parsers import read_document  # noqa: E402

E = html.escape


def load(arg: str) -> tuple[str, dict]:
    name, _, path = arg.partition("=")
    p = Path(path)
    return name, json.loads((p if p.is_absolute() else BACKEND / p).read_text(encoding="utf-8"))


def item_key(rid: str, screens: list[str]) -> tuple[str, str]:
    parsed = _split_id(rid, screens)
    return (parsed[0], parsed[1]) if parsed else ("기타", rid)


def token_order(tok: str) -> tuple:
    return (0, int(tok), "") if tok.isdigit() else (1, 0, tok)


PRINT = False


def card(r: dict, spec_sq: str, fixed_from: str | None) -> str:
    grounded = bool(r.get("original_text")) and squash(r["original_text"]) in spec_sq
    unc = r.get("uncertainty") or {}
    lists = lambda xs: "".join(f"<li>{E(x)}</li>" for x in xs) or "<li class=muted>없음</li>"  # noqa: E731
    badges = []
    if not grounded:
        badges.append('<span class="badge warn">원문 그대로 아님</span>')
    if unc.get("status") == "NEEDS_REVIEW":
        badges.append('<span class="badge info">확인 필요</span>')
    if fixed_from:
        badges.append(f'<span class="badge fix">번호 보정: {E(fixed_from)} → {E(r["id"])}</span>')
    qs = "".join(f"<li>{E(q)}</li>" for q in unc.get("clarification_questions", []))
    return f"""
<div class="card">
  <div class="card-head"><code>{E(r['id'])}</code> <b>{E(r.get('feature', ''))}</b> {''.join(badges)}</div>
  <table class="fields">
    <tr><th>조건</th><td>{E(r.get('condition', ''))}</td></tr>
    <tr><th>처리</th><td>{E(r.get('action', ''))}</td></tr>
    <tr><th>업무 규칙</th><td><ul>{lists(r.get('business_rules', []))}</ul></td></tr>
    <tr><th>기대 결과</th><td>{E(r.get('expected_result', ''))}</td></tr>
    <tr><th>예외</th><td><ul>{lists(r.get('exception_cases', []))}</ul></td></tr>
  </table>
  <details{" open" if PRINT else ""}><summary>원문 · 위치 · 확인 질문</summary>
    <div class="orig">{E(r.get('original_text', ''))}</div>
    <div class="muted">위치: {E(r.get('source_location', ''))}</div>
    {f'<div class="muted">확인 필요 이유: {E(unc.get("reason", ""))}</div><ul>{qs}</ul>' if unc.get('reason') else ''}
  </details>
</div>"""


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--a", default="Claude Sonnet 5=output/result.json")
    p.add_argument("--b", default="Qwen3.8 27B=experiments/qwen_extract/output/qwen3.8-27b_full/result.json")
    p.add_argument("--spec", default=str(BACKEND / "data" / "thinktree" / "spec_v0_2.pptx"))
    p.add_argument("--gold", default=str(BACKEND / "sample" / "thinktree" / "ground_truth_stage1.json"))
    p.add_argument("--out", default=str(HERE / "output" / "compare_report.html"))
    p.add_argument("--print", action="store_true", help="PDF 인쇄용 (원문 펼침, A4 가로)")
    args = p.parse_args()
    global PRINT
    PRINT = args.print

    (na, ra), (nb, rb) = load(args.a), load(args.b)
    spec_text = read_document(args.spec)
    spec_sq = squash(spec_text)
    slides = parse_spec(spec_text)
    screens = sorted({s for st in slides.values() for s in st.screens})
    screen_order = []
    for n in sorted(slides):
        for s in slides[n].screens:
            if s not in screen_order:
                screen_order.append(s)
    screen_slides = defaultdict(list)
    for n, st in slides.items():
        for s in st.screens:
            screen_slides[s].append(n)
    gold = json.loads(Path(args.gold).read_text(encoding="utf-8"))["items"]
    sa, sb = score(ra, gold, spec_sq), score(rb, gold, spec_sq)
    ia, ib = run_info(ra), run_info(rb)
    fixes_b = {f["to"]: f["from"] for f in (rb.get("_experiment") or {}).get("id_fixes", [])}
    gold_by_item = defaultdict(list)
    for g in gold:
        gold_by_item[item_key(g["id"], screens)].append(g["id"])

    groups: dict[tuple, dict[str, list]] = defaultdict(lambda: {"a": [], "b": []})
    for side, res in (("a", ra), ("b", rb)):
        for r in res["requirements"]:
            groups[item_key(r["id"], screens)][side].append(r)

    def table_cell(screen: str, tok: str) -> str:
        for n in screen_slides.get(screen, []):
            st = slides[n]
            for row_tok in list(st.numbers.values()) + list(st.buttons.values()):
                if row_tok == tok:
                    return f"slide {n}"
        return ""

    # 요약
    na_cnt, nb_cnt = len(ra["requirements"]), len(rb["requirements"])
    summary = f"""
<table class="summary">
 <tr><th></th><th>{E(na)}</th><th>{E(nb)}</th></tr>
 <tr><th>요구사항 수</th><td>{na_cnt}개</td><td>{nb_cnt}개</td></tr>
 <tr><th>정답 통과 (51개 항목)</th><td>{sa['passed']}/{len(gold)}</td><td>{sb['passed']}/{len(gold)}</td></tr>
 <tr><th>원문 그대로 옮긴 비율</th><td>{sa['grounded']}/{na_cnt} ({sa['grounded']/max(na_cnt,1):.0%})</td><td>{sb['grounded']}/{nb_cnt} ({sb['grounded']/max(nb_cnt,1):.0%})</td></tr>
 <tr><th>걸린 시간</th><td>{E(ia['time'])}</td><td>{E(ib['time'])}</td></tr>
 <tr><th>비용 (기획서 1개)</th><td>{E(ia['cost'])}</td><td>{E(ib['cost'])}</td></tr>
 <tr><th>토큰</th><td>{E(ia['tokens'])}</td><td>{E(ib['tokens'])}</td></tr>
 <tr><th>메모</th><td>{E(ia['note'])}</td><td>{E(ib['note'])}</td></tr>
</table>"""

    # 화면별 개수
    rows = []
    for s in screen_order:
        ca = sum(len(v["a"]) for k, v in groups.items() if k[0] == s)
        cb = sum(len(v["b"]) for k, v in groups.items() if k[0] == s)
        diff = cb - ca
        rows.append(f"<tr><td><a href='#{s}'>{s}</a></td><td>slide {', '.join(map(str, screen_slides[s]))}</td>"
                    f"<td>{ca}</td><td>{cb}</td><td class='{'pos' if diff > 0 else 'neg' if diff < 0 else ''}'>{diff:+d}</td></tr>")
    by_screen = ("<table class='summary'><tr><th>화면</th><th>슬라이드</th>"
                 f"<th>{E(na)}</th><th>{E(nb)}</th><th>차이</th></tr>" + "".join(rows) + "</table>")

    # 항목별 나란히
    sections = []
    for s in screen_order + (["기타"] if any(k[0] == "기타" for k in groups) else []):
        keys = sorted((k for k in groups if k[0] == s), key=lambda k: token_order(k[1]) if s != "기타" else (2, 0, k[1]))
        rows = []
        for k in keys:
            g = groups[k]
            gold_ids = gold_by_item.get(k, [])
            gold_html = ""
            if gold_ids:
                ok_a = all(sa["per_item"][gid] == "통과" for gid in gold_ids)
                ok_b = all(sb["per_item"][gid] == "통과" for gid in gold_ids)
                gold_html = (f"<span class='badge {'ok' if ok_a else 'bad'}'>{E(na)} 정답 {'통과' if ok_a else '실패'}</span>"
                             f"<span class='badge {'ok' if ok_b else 'bad'}'>{E(nb)} 정답 {'통과' if ok_b else '실패'}</span>")
            only = ""
            if not g["a"]:
                only = f"<span class='badge warn'>{E(nb)}만 뽑음</span>"
            elif not g["b"]:
                only = f"<span class='badge warn'>{E(na)}만 뽑음</span>"
            col = lambda reqs, fx: "".join(card(r, spec_sq, fx.get(r["id"]) if fx else None) for r in reqs) or "<div class='empty'>뽑지 않음</div>"  # noqa: E731
            label = f"{k[0]}-{k[1]}" if s != "기타" else k[1]
            rows.append(f"""
<div class="item">
  <div class="item-head"><span class="item-id">{E(label)}</span>
    <span class="muted">{E(table_cell(*k)) if s != '기타' else ''}</span>
    <span class="count">{len(g['a'])}개 ↔ {len(g['b'])}개</span> {gold_html} {only}</div>
  <div class="cols"><div class="col">{col(g['a'], None)}</div><div class="col">{col(g['b'], fixes_b)}</div></div>
</div>""")
        sections.append(f"<h2 id='{E(s)}'>{E(s)}</h2><div class='colhead'><div>{E(na)}</div><div>{E(nb)}</div></div>" + "".join(rows))

    page = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<title>요구사항 추출 비교: {E(na)} vs {E(nb)}</title>
<style>
 body {{ font-family: -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif; margin: 0; color: #1f2328; background: #f6f8fa; }}
 main {{ max-width: 1400px; margin: 0 auto; padding: 24px; }}
 h1 {{ font-size: 22px; }} h2 {{ margin-top: 40px; padding-top: 8px; border-top: 2px solid #d0d7de; }}
 .lead {{ color: #57606a; }}
 table.summary {{ border-collapse: collapse; background: #fff; margin: 12px 0; }}
 table.summary th, table.summary td {{ border: 1px solid #d0d7de; padding: 6px 12px; text-align: left; }}
 table.summary tr:first-child th {{ background: #eaeef2; }}
 .pos {{ color: #0969da; }} .neg {{ color: #cf222e; }}
 .colhead {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; position: sticky; top: 0; background: #f6f8fa; padding: 6px 0; font-weight: 700; z-index: 1; }}
 .item {{ background: #fff; border: 1px solid #d0d7de; border-radius: 8px; margin: 10px 0; padding: 10px; }}
 .item-head {{ margin-bottom: 8px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
 .item-id {{ font-weight: 700; font-family: ui-monospace, Menlo, monospace; }}
 .count {{ color: #57606a; font-size: 13px; }}
 .cols {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
 .card {{ border: 1px solid #e1e4e8; border-radius: 6px; padding: 8px; margin-bottom: 8px; background: #fbfcfd; font-size: 13px; }}
 .card-head {{ margin-bottom: 6px; }}
 table.fields {{ border-collapse: collapse; width: 100%; }}
 table.fields th {{ width: 70px; color: #57606a; font-weight: 600; vertical-align: top; text-align: left; padding: 2px 6px 2px 0; }}
 table.fields td {{ padding: 2px 0; }} table.fields ul {{ margin: 0; padding-left: 18px; }}
 .orig {{ background: #fff8c5; padding: 6px; border-radius: 4px; margin: 6px 0; white-space: pre-wrap; }}
 .muted {{ color: #6e7781; font-size: 12px; }}
 .empty {{ color: #8c959f; padding: 12px; text-align: center; border: 1px dashed #d0d7de; border-radius: 6px; }}
 .badge {{ font-size: 11px; padding: 1px 6px; border-radius: 10px; border: 1px solid; white-space: nowrap; }}
 .ok {{ color: #1a7f37; border-color: #1a7f37; }} .bad {{ color: #cf222e; border-color: #cf222e; }}
 .warn {{ color: #9a6700; border-color: #d4a72c; }} .info {{ color: #0969da; border-color: #54aeff; }} .fix {{ color: #8250df; border-color: #c297ff; }}
 code {{ font-size: 12px; }}
 @page {{ size: A4 landscape; margin: 12mm; }}
 @media print {{ body {{ background: #fff; }} main {{ max-width: none; padding: 0; }} .colhead {{ position: static; }} .card {{ break-inside: avoid; }} .item-head {{ break-after: avoid; }} h2 {{ break-before: page; border-top: none; }} h2.nobreak {{ break-before: auto; }} a {{ color: inherit; text-decoration: none; }} summary {{ display: none; }} }}
</style></head><body><main>
<h1>요구사항 추출 비교: {E(na)} vs {E(nb)}</h1>
<p class="lead">기획서 spec_v0_2.pptx (15장) · 같은 문서 분할·같은 출력 형식 · 정답 파일은 Claude 초안(사람 확인 전)이라 Claude 쪽에 유리할 수 있음</p>
<h2 class="nobreak" style="border:none">한눈에 보기</h2>{summary}
<h2 class="nobreak" style="border:none">화면별 요구사항 수</h2>{by_screen}
<p class="lead">아래는 기획서 항목(화면ID-번호/버튼)마다 두 모델이 뽑은 요구사항을 나란히 놓은 것입니다.
<span class="badge warn">원문 그대로 아님</span> 원문을 바꿔 쓴 것 ·
<span class="badge info">확인 필요</span> 모델이 사람 확인이 필요하다고 표시 ·
<span class="badge fix">번호 보정</span> 프로그램이 원문 표와 대조해 번호를 고친 것</p>
{''.join(sections)}
</main></body></html>"""
    out = Path(args.out)
    out.write_text(page, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
