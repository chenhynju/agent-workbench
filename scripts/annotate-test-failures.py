"""Correct validation labels of the two proven, synthetic pre-fix samples."""

import subprocess

sql = """
UPDATE agent_data.wb_outputs
SET validation=(validation::jsonb || '{"formula":"历史验收未通过：公式缓存为0，修复后新任务为300"}'::jsonb)::text
WHERE run_id='2ca1b368-9e8a-41dd-9e38-e47edfd527dc' AND name='workbook.xlsx';
UPDATE agent_data.wb_outputs
SET validation=(validation::jsonb || '{"semantic":"历史验收未通过：图表字段别名不匹配，修复后新任务生成真实柱状图"}'::jsonb)::text
WHERE run_id='1d6e55c9-3651-4638-8660-0e54fb859999' AND name='chart.png';
"""
result = subprocess.run(
    [
        "docker",
        "exec",
        "-i",
        "agent-workbench-postgres-1",
        "psql",
        "-U",
        "administrator",
        "-d",
        "workbench",
        "-v",
        "ON_ERROR_STOP=1",
    ],
    input=sql.encode(),
    capture_output=True,
)
if result.returncode:
    raise RuntimeError("Synthetic validation annotation failed")
print("Two pre-fix synthetic artifact validation labels corrected; original files preserved")
