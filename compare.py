import json
import sys


def summarize(path):
    with open(path, encoding="utf-8") as f:
        results = json.load(f)
    summary = {}
    for r in results:
        s = summary.setdefault(r["name"], {"passed": 0, "runs": 0, "cost": 0.0})
        s["runs"] += 1
        s["passed"] += r["passed"]
        s["cost"] += r["cost"]
    return summary


def cell(s):
    return f"{s['passed']}/{s['runs']}" if s else "-"


old = summarize(sys.argv[1])
new = summarize(sys.argv[2])

print(f"{'case':<20}{'before':>8}{'after':>8}")
for name in sorted(set(old) | set(new)):
    o, n = old.get(name), new.get(name)
    flag = ""
    if o and n and n["passed"] / n["runs"] < o["passed"] / o["runs"]:
        flag = "   ⚠️ REGRESSION"
    print(f"{name:<20}{cell(o):>8}{cell(n):>8}{flag}")

old_cost = sum(s["cost"] for s in old.values())
new_cost = sum(s["cost"] for s in new.values())
print(f"\nTotal cost: ${old_cost:.4f} → ${new_cost:.4f}")