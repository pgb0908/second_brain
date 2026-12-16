"""검색 평가: evals/cases.jsonl의 질문을 돌려 기대한 자료를 찾는지 본다.

사용법:
    .venv/bin/python evals/run.py                      # planner (현재 방식)
    .venv/bin/python evals/run.py --strategy baseline  # 질문 계획 이전 방식 (비교용)
    .venv/bin/python evals/run.py --only f02,l01       # 일부만

먼저 평가용 위키를 만든다 (처음 한 번, 정리 프롬프트를 고친 뒤에는 --all):
    .venv/bin/python tools/wiki_build.py --root evals/fixture

판정 기준
    answer: 기대 자료 중 하나 이상이 상위 3개 안, 금지 자료 없음
    list:   기대 자료를 모두 찾음, 금지 자료 없음
    none:   아무것도 찾지 않음
    chat:   검색하지 않음 (또는 아무것도 찾지 않음)
"""

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import brain  # noqa: E402


def run_case(case, root, index, strategy):
    history = []
    for q in case.get("history", []):
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": "(앞 답변)"}]
    t = time.monotonic()
    plan = None
    if strategy == "baseline":
        hits, _, _, _ = brain.search(root, case["q"], ollama_url=brain.OLLAMA_URL, embed_model=brain.EMBED_MODEL,
                                     index=index, tag_bonus=0.1)
        searched = True
    else:
        plan, hits, _, _ = brain.retrieve(root, history, case["q"], index)
        searched = plan.get("need_search", True)
    found = [h.raw for h in hits] if searched else []
    expect, forbid = case.get("expect", []), case.get("forbid", [])
    bad = [f for f in forbid if f in found]
    kind = case["type"]
    if kind == "answer":
        ok = any(e in found[:3] for e in expect) and not bad
    elif kind == "list":
        ok = all(e in found for e in expect) and not bad
    else:  # none, chat
        ok = not found
    return ok, found, plan, time.monotonic() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(HERE, "fixture"))
    ap.add_argument("--strategy", choices=["planner", "baseline"], default="planner")
    ap.add_argument("--only", default="")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    cases = [json.loads(line) for line in open(os.path.join(HERE, "cases.jsonl"), encoding="utf-8") if line.strip()]
    if args.only:
        keep = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in keep]
    index = brain.Index()
    by_type: dict[str, list[bool]] = {}
    times = []
    for c in cases:
        ok, found, plan, dt = run_case(c, args.root, index, args.strategy)
        by_type.setdefault(c["type"], []).append(ok)
        times.append(dt)
        mark = "O" if ok else "X"
        line = f"{mark} {c['id']:4} {c['type']:6} {c['q'][:30]:32} → {len(found)}건"
        if not ok or args.verbose:
            line += "  " + ", ".join(os.path.basename(f) for f in found[:6])
            if plan:
                line += "\n" + " " * 14 + json.dumps({k: plan[k] for k in plan if plan[k] not in ("", [], None)},
                                                     ensure_ascii=False)
        print(line, flush=True)
    total = sum(sum(v) for v in by_type.values())
    print(f"\n[{args.strategy}] 통과 {total}/{len(cases)}  " +
          "  ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(by_type.items())) +
          f"  · 질문당 평균 {sum(times) / max(1, len(times)):.1f}초")


if __name__ == "__main__":
    main()
