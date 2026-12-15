"""Public task labels and execution boundaries. Dynamic facts only come from the selected site."""

from datetime import datetime

OTHER = [
    ("fusion", "本机 Fusion", "消息接入，内部刷批与清扫不发起调查"),
    ("platform", "SpiritHub 平台", "资产同步、扫描由平台开关管理"),
    ("full_api", "完整 API", "摘要、保留、投递等由全站启动器注册，本站调查 HTTP 不启动"),
    ("workers", "其他服务", "Agents、情报、湖告警投递各按原服务管理"),
    ("os", "操作系统", "本机分词加载和保活，健康探测及重启不算业务周期"),
]
NAMES = {"incident": "事件复查", "case": "案件续查", "alert": "告警分诊"}
LABELS = {
    "completed": "完成",
    "failed": "失败",
    "unknown": "结果未知",
    "interrupted": "中断、结果未知",
    "skipped": "跳过",
    "unconfigured": "未装配",
    "unavailable": "不可用",
    "paused": "暂停",
    "idle": "等待到期",
    "due": "到期",
    "queued": "已受理",
    "running": "执行中",
    "waiting": "等待",
    "checked": "检查完成",
    "unchanged": "无变化",
    "partial": "部分完成",
    "empty": "当前无有效点",
}


def inventory(report, history):
    tasks = report.get("tasks", {})
    for key, row in tasks.items():
        row.update(
            owner="dispatcher",
            trigger="ingress" if key == "alert" else "subject_due",
            actions=["read"] if key == "alert" else ["read", "existing_subject_operation"],
        )
    return {
        "scope": "selected_local_tenant",
        "timezone": "UTC",
        "dispatcher": report.get("runtime"),
        "subjects": tasks,
        "retry": {
            "owner": "dispatcher",
            "limit": report.get("retry_limit"),
            "delay_seconds": report.get("retry_delay_seconds"),
        },
        "history": history,
        "other": [{"key": k, "owner": o, "boundary": note, "state": "not_checked"} for k, o, note in OTHER],
    }


def render(view, zone):
    def time(value, empty="无记录"):
        if not value:
            return empty
        return datetime.fromisoformat(value).astimezone(zone).strftime("%Y-%m-%d %H:%M:%S")

    def attempt(info):
        if not info["at"]:
            return "无记录"
        return time(info["at"]) + " " + "/".join(LABELS[k] for k in info["outcomes"])

    lines = [f"本机调查任务  ·  当前配置租户  ·  时区 {zone}"]

    def out(text):
        lines.append(text)

    d = view["dispatcher"]
    subjects = view["subjects"]
    if d:
        out(f"\n调度器  ·  dispatcher.json  ·  每轮后等待 {d['interval_seconds']} 秒")
        out(
            "  "
            + "    ".join(
                k + ("通过" if d[v] else "未确认")
                for k, v in (
                    ("启用 ", "enabled"),
                    ("配置 ", "config_unchanged"),
                    ("单锁 ", "locked"),
                    ("数据库 ", "postgres"),
                    ("队列依赖 ", "redis"),
                )
            )
        )
        out(
            f"  原进程最近数据库活动 {time(d['last_connection_activity_at'], '未知')}    "
            f"待存回执 {d['receipts_pending'] if d['receipts_pending'] is not None else '未知'}"
        )
        if not d["config_unchanged"]:
            out("  配置在进程启动后变更，以下仅为磁盘设置，实际生效时间未知。")
        out("  精确轮询时刻与下次唤醒未知。轮询和业务执行分别核对。")
    if not subjects:
        out("  未取得完整的只读业务快照，资格、运行和等待状态未知。")
    for subject in ("incident", "case", "alert"):
        if subject not in subjects:
            continue
        row = subjects[subject]
        if subject != "alert":
            out(
                f"\n{NAMES[subject]}  ·  dispatcher / analysis-tasks.json  ·  每主体 {row['interval_seconds']} 秒"
            )
            out(
                f"  登记 {row['registered']}，到期 {row['due']}    合格 {row['eligible']}，其中到期 {row['eligible_due']}"
            )
            gates = row["gates"]
            out(
                f"  关闭 {gates.get('closed', 0)}    过期 {gates.get('expired', 0)}    "
                f"自动停止 {gates.get('stopped', 0)}    主体缺失 {gates.get('missing', 0)}"
            )
            out(
                f"  最近可证检查 {time(row['last_checked_at'], '未知')}    最近正常完成 {time(row['last_normal_at'])}"
            )
            out(
                f"  最早检查点 {time(row['next_due_at'], '未排期')}    合格范围最早 {time(row['next_eligible_at'], '未排期')}"
            )
            out(
                f"  最近周期受理 {time(row['last_periodic_submit_at'])}    周期尝试 {attempt(row['last_periodic_attempt'])}"
            )
            out("  按主体查询或沿原入口人工发起。无独立暂停开关。")
        else:
            out("\n告警分诊  ·  接入触发  ·  周期不适用")
        out(
            f"  全部来源最近受理 {time(row['last_submitted_at'])}    最近结束的尝试 {attempt(row['last_attempt'])}"
        )
        out(f"  最近失败 {time(row['last_failure_at'])}    最近未知或中断 {time(row['last_unknown_at'])}")
        out(
            f"  已受理 {row['accepted']}    等待 {row['waiting']}    执行中 {row['running']}    "
            f"无变化跳过 {row['no_changes']}，最近 {time(row['last_no_changes_at'])}"
        )
    if subjects:
        out(
            f"\n原任务重试  ·  analysis-tasks.json  ·  最多 {view['retry']['limit']} 次，最短 {view['retry']['delay_seconds']} 秒"
        )
        for key, row in subjects.items():
            out(
                f"  {NAMES[key]}  等待 {row['retry_waiting']}，到期 {row['retry_due']}    "
                f"最早 {time(row['next_retry_at'], '未排期')}    最近重试 {attempt(row['last_retry_attempt'])}"
            )
    h = view["history"]
    on = {True: "开启", False: "关闭", None: "未知"}[h["enabled"]]
    interval = str(h["interval_seconds"]) + " 秒" if h["interval_seconds"] else "未配置"
    out(
        f"\n题级历史维护  ·  dispatcher / schedule.json  ·  {LABELS[h['state']]}    自动 {on}    间隔 {interval}"
    )
    out(
        f"  最近检查 {time(h['last_checked_at'], '未知')}    最近刷新尝试 {time(h['last_run_at'])}    下次 {time(h['next_due_at'], '未排期')}"
    )
    recent = h["last_result"]
    if recent:
        out(f"  最近动作 {recent['action']}    {LABELS[recent['state']]}    {recent['reason'] or ''}")
    if h["reason"] in {"write_unconfirmed", "control_unconfirmed"}:
        out("  执行结果未核实，先查原回执，禁止重复发起。")
    if "accepted" in h:
        out("  本次控制" + ("已受理" if h["accepted"] else "未受理"))
    if h["reason"] or h["pending"]:
        out(f"  待办 {h['pending'] or '无'}    原因 {h['reason'] or '无'}")
    if h["counts"]:
        out("  " + "    ".join(f"{k} {v}" for k, v in h["counts"].items()))
    out("  可用操作 " + "、".join(h["actions"]))
    out("\n独立入口  ·  以下不在本命令控制范围，运行状态未核")
    for item in view["other"]:
        out(f"  {item['owner']}    {item['boundary']}")
    return "\n".join(lines)
