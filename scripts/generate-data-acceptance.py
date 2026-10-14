"""Generate one synthetic application report for native Office acceptance."""
import json
from pathlib import Path

from app.workbench.data.engine import execute
from app.workbench.data.workbook import generate

root = Path("data/data-acceptance")
root.mkdir(parents=True, exist_ok=True)
one, two = root / "input-one.csv", root / "input-two.csv"
one.write_text("id,region,amount,date\n001,A,10.05,2026-09-01\n002,A,20.10,2026-09-02\n002,A,20.10,2026-09-02\n003,B,7.25,2026-09-03\nbad,C,oops,2026-09-04\n", encoding="utf-8")
two.write_text("id,region,amount,date\n004,B,1.50,2026-09-05\n", encoding="utf-8")
plan = {"title": "合成门店销售月报", "sources": [{"index": 0}, {"index": 1}],
        "operations": [{"op": "dedupe", "keys": ["id"], "keep": "first"},
                       {"op": "cast", "column": "amount", "dtype": "decimal", "on_error": "quarantine"},
                       {"op": "date", "column": "date", "date_format": "%Y-%m-%d"}],
        "group_by": ["region"], "metrics": [{"column": "amount", "label": "销售额", "aggregation": "sum"}],
        "chart": "bar", "assumptions": ["仅合成验收数据；金额单位为元。", "按明确订单ID保留第一行，非法金额隔离，不补为0。"]}
result = generate(execute([one, two], plan), plan, root)
(root / "generation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"xlsx": str((root / "report.xlsx").resolve()), "input_rows": result["input_rows"], "output_rows": result["output_rows"]}))
