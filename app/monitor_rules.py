"""Deterministic alert rules; input is sanitized collector data, not model output."""


def evaluate(metrics, business):
    alerts = []

    def add(rule, severity, summary, value=None, tenant=None, run_id=None, actor=None):
        alerts.append(
            {
                "rule": rule,
                "severity": severity,
                "summary": summary,
                "value": value,
                "tenant": tenant,
                "run_id": run_id,
                "actor": actor,
            }
        )

    for field, summary in [
        ("console_ready", "控制台 API 健康检查失败"),
        ("execution_ready", "执行服务健康检查失败"),
        ("public_ready", "公网前端至后端健康检查失败"),
    ]:
        if metrics.get(field) is not True:
            add(field, "critical", summary)
    if metrics.get("database_ready") is not True:
        add("database_ready", "critical", "监控只读数据库查询失败")
    if metrics.get("workers_alive", 0) < metrics.get("workers_expected", 2):
        add("worker_count_low", "critical", "在线 Worker 数量低于配置值", metrics.get("workers_alive", 0))
    for field, threshold, summary in [
        ("disk_percent", 85, "磁盘使用率超过阈值"),
        ("memory_percent", 85, "内存使用率超过阈值"),
        ("cpu_percent", 90, "CPU 使用率持续偏高"),
    ]:
        if metrics.get(field, 0) >= threshold:
            add(field, "warning", summary, round(metrics[field], 1))
    if metrics.get("backup_age_hours") is None or metrics["backup_age_hours"] > 30:
        add("backup_stale", "warning", "未找到最近 30 小时内的成功备份", metrics.get("backup_age_hours"))
    for row in business.get("failed_runs", []):
        add(
            "run_failed",
            "warning",
            "任务执行失败，请按运行 ID 排查",
            row.get("error"),
            row["tenant"],
            row["id"], row.get("requester"),
        )
    for row in business.get("uncertain_models", []):
        add(
            "model_outcome_unknown",
            "warning",
            "模型调用结果或用量未确认，预算预留仍保留",
            row.get("error_code"),
            row["tenant"],
            row["run_id"], row.get("requester"),
        )
    for row in business.get("failed_searches", []):
        add(
            "search_failed",
            "warning",
            "搜索失败或调用结果待核对，未自动重发",
            row.get("error_code"),
            row["tenant"],
            row["run_id"], row.get("requester"),
        )
    return alerts
