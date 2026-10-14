"""Synthetic controlled-layout acceptance file, not a customer presentation."""
import json
from pathlib import Path

from app.workbench.ppt.render import render_ppt

root = Path("data/ppt-acceptance")
root.mkdir(parents=True, exist_ok=True)
plan = {"title": "合成项目验收报告", "summary": "仅用于兼容测试。", "ppt": {"theme": "emerald", "footer_text": "仅合成验收数据"},
        "slides": [
            {"title": "合成项目验收报告", "layout": "cover", "bullets": ["自然语言办公交付", "统一样式与原生对象"], "notes": "测试样本，不含客户信息。"},
            {"title": "一、交付范围", "layout": "section", "bullets": ["Word排版", "Excel清洗与报表", "PPT制作与样式整理"]},
            {"title": "本次已完成的检查", "layout": "bullets", "bullets": ["输入版本可核对", "清洗方案由用户确认", "金额与原生图表对应真实值", "生成独立副本，不覆盖原件"]},
            {"title": "双环境验收分工", "layout": "two_column", "bullets": ["Microsoft Office：编辑与保存", "WPS：编辑与保存", "两套软件：完整文字与页脚", "双向往返：对象不丢失"]},
            {"title": "下一步与边界", "layout": "summary", "bullets": ["保留真实失败证据", "复杂品牌模板仍需单独标定", "机器学习由独立资源池执行"]},
            {"title": "合成销售汇总", "layout": "chart", "bullets": [], "notes": "A=30.15；B=8.75；均为固定合成值，未使用模型估算。"},
        ],
        "verified_analysis": {"plan": {"group_by": ["region"], "value": "amount", "chart": "bar"}, "columns": ["region", "amount"], "table": [{"region": "A", "amount": 30.15}, {"region": "B", "amount": 8.75}]}}
result = render_ppt(plan, [], root)
(root / "generation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print("Synthetic six-slide native PPT generated")
