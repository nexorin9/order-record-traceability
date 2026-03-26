"""报告生成器 - 生成结构化矛盾报告和溯源路径"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple

from src.contradiction_detector import (
    Contradiction,
    generate_contradiction_summary,
    contradictions_to_dataframe,
)
from src.matching_engine import MatchResult
from src.order_loader import OrderRecord
from src.emr_loader import EMRRecord


# 严重程度权重（用于风险评分计算）
SEVERITY_WEIGHTS = {
    "high": 3.0,
    "medium": 2.0,
    "low": 1.0,
}

# 矛盾类型中文名称
CONTRADICTION_TYPE_NAMES = {
    "discharge": "出院矛盾",
    "surgery": "手术矛盾",
    "transfer": "转科矛盾",
    "death": "死亡矛盾",
    "execution_status": "执行状态矛盾",
    "timeline_crossover": "时序交叉矛盾",
    "cross_patient": "患者ID混淆矛盾",
    "implied_event": "隐含事件矛盾",
}


@dataclass
class DeptReport:
    """科室报告"""
    dept_name: str  # 科室名称
    total_contradictions: int  # 总矛盾数
    risk_score: float  # 风险评分
    by_type: Dict[str, int]  # 按矛盾类型统计
    by_severity: Dict[str, int]  # 按严重程度统计
    patient_count: int  # 涉及患者数
    patient_ids: List[str]  # 患者ID列表
    monthly_trend: Optional[Dict[str, Dict[str, int]]] = None  # 月度趋势（如有）


@dataclass
class ReportHeader:
    """报告头部信息"""
    patient_ids: List[str]  # 涉及的患者ID列表
    time_range_start: Optional[datetime]  # 时间范围开始
    time_range_end: Optional[datetime]  # 时间范围结束
    total_orders: int  # 医嘱记录总数
    total_emr: int  # 病历记录总数
    summary: Dict[str, Any] = field(default_factory=dict)  # 统计摘要


@dataclass
class TracePath:
    """溯源路径"""
    patient_id: str
    event_type: str
    contradiction: Contradiction
    order_record: Optional[OrderRecord]
    emr_record: Optional[EMRRecord]
    match_result: Optional[MatchResult]
    trace_steps: List[Dict[str, str]] = field(default_factory=list)  # 追溯步骤


def calculate_risk_score(contradictions: List[Contradiction]) -> float:
    """
    计算风险评分

    风险评分 = Σ(矛盾数量 × 严重程度权重)

    Args:
        contradictions: 矛盾列表

    Returns:
        风险评分（浮点数）
    """
    if not contradictions:
        return 0.0

    score = 0.0
    for c in contradictions:
        weight = SEVERITY_WEIGHTS.get(c.severity, 1.0)
        score += weight

    return score


def calculate_patient_risk_scores(contradictions: List[Contradiction]) -> Dict[str, float]:
    """
    计算每个患者的风险评分

    Args:
        contradictions: 矛盾列表

    Returns:
        {patient_id: risk_score}
    """
    patient_scores: Dict[str, float] = {}

    for c in contradictions:
        weight = SEVERITY_WEIGHTS.get(c.severity, 1.0)
        patient_scores[c.patient_id] = patient_scores.get(c.patient_id, 0.0) + weight

    return patient_scores


def generate_summary_report(
    contradictions: List[Contradiction],
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    patient_ids: Optional[List[str]] = None,
) -> Tuple[ReportHeader, Dict[str, Any]]:
    """
    生成汇总报告

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        patient_ids: 指定患者ID列表（可选）

    Returns:
        (ReportHeader, 详细统计字典)
    """
    # 过滤指定患者
    if patient_ids:
        filtered_contradictions = [c for c in contradictions if c.patient_id in patient_ids]
    else:
        filtered_contradictions = contradictions

    # 收集涉及的患者ID
    all_patient_ids = list(set(c.patient_id for c in filtered_contradictions))

    # 时间范围
    all_times = []
    for c in filtered_contradictions:
        if c.order_time:
            all_times.append(c.order_time)
        if c.emr_time:
            all_times.append(c.emr_time)

    time_start = min(all_times) if all_times else None
    time_end = max(all_times) if all_times else None

    # 生成基础摘要
    base_summary = generate_contradiction_summary(filtered_contradictions)

    # 计算风险评分
    risk_score = calculate_risk_score(filtered_contradictions)
    patient_risk_scores = calculate_patient_risk_scores(filtered_contradictions)

    # 创建报告头部
    header = ReportHeader(
        patient_ids=sorted(all_patient_ids),
        time_range_start=time_start,
        time_range_end=time_end,
        total_orders=len(order_records),
        total_emr=len(emr_records),
        summary=base_summary,
    )

    # 详细统计
    detailed_stats = {
        **base_summary,
        "risk_score": risk_score,
        "patient_risk_scores": patient_risk_scores,
        "high_risk_patients": sorted(
            [pid for pid, score in patient_risk_scores.items() if score >= 3.0],
            key=lambda x: patient_risk_scores[x],
            reverse=True
        ),
        "contradictions_by_type_and_severity": _group_by_type_and_severity(filtered_contradictions),
    }

    return header, detailed_stats


def _group_by_type_and_severity(contradictions: List[Contradiction]) -> Dict[str, Dict[str, int]]:
    """
    按矛盾类型和严重程度分组统计

    Args:
        contradictions: 矛盾列表

    Returns:
        {contradiction_type: {severity: count}}
    """
    result: Dict[str, Dict[str, int]] = {}

    for c in contradictions:
        if c.contradiction_type not in result:
            result[c.contradiction_type] = {"high": 0, "medium": 0, "low": 0}
        if c.severity in result[c.contradiction_type]:
            result[c.contradiction_type][c.severity] += 1

    return result


def generate_trace_report(
    contradictions: List[Contradiction],
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    patient_ids: Optional[List[str]] = None,
) -> List[TracePath]:
    """
    生成溯源路径报告

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        patient_ids: 指定患者ID列表（可选）

    Returns:
        溯源路径列表
    """
    if patient_ids:
        filtered = [c for c in contradictions if c.patient_id in patient_ids]
    else:
        filtered = contradictions

    # 按患者分组
    trace_paths: List[TracePath] = []

    for c in filtered:
        # 获取源医嘱和病历记录
        order_record = c.order_record if c.order_record else _find_order_record(c, order_records)
        emr_record = c.emr_record if c.emr_record else _find_emr_record(c, emr_records)

        # 构建追溯步骤
        trace_steps = _build_trace_steps(c, order_record, emr_record)

        # 获取匹配结果
        match_result = c.match_result

        trace_path = TracePath(
            patient_id=c.patient_id,
            event_type=c.event_type,
            contradiction=c,
            order_record=order_record,
            emr_record=emr_record,
            match_result=match_result,
            trace_steps=trace_steps,
        )
        trace_paths.append(trace_path)

    # 按患者ID和严重程度排序
    trace_paths.sort(key=lambda x: (
        x.patient_id,
        SEVERITY_WEIGHTS.get(x.contradiction.severity, 0),
    ), reverse=True)

    return trace_paths


def _find_order_record(contradiction: Contradiction, order_records: List[OrderRecord]) -> Optional[OrderRecord]:
    """查找与矛盾对应的医嘱记录"""
    for order in order_records:
        if (order.patient_id == contradiction.patient_id and
            order.order_time == contradiction.order_time and
            order.content == contradiction.order_desc):
            return order
    return None


def _find_emr_record(contradiction: Contradiction, emr_records: List[EMRRecord]) -> Optional[EMRRecord]:
    """查找与矛盾对应的病历记录"""
    for emr in emr_records:
        if (emr.patient_id == contradiction.patient_id and
            emr.record_time == contradiction.emr_time and
            emr.content == contradiction.emr_desc):
            return emr
    return None


def _build_trace_steps(
    contradiction: Contradiction,
    order_record: Optional[OrderRecord],
    emr_record: Optional[EMRRecord],
) -> List[Dict[str, str]]:
    """
    构建追溯步骤

    Args:
        contradiction: 矛盾对象
        order_record: 医嘱记录
        emr_record: 病历记录

    Returns:
        步骤列表
    """
    steps = []

    # 步骤1: 发现矛盾
    steps.append({
        "step": 1,
        "type": "矛盾发现",
        "description": f"检测到{CONTRADICTION_TYPE_NAMES.get(contradiction.contradiction_type, contradiction.contradiction_type)}",
        "details": contradiction.description,
    })

    # 步骤2: 医嘱来源
    if order_record:
        steps.append({
            "step": 2,
            "type": "医嘱来源",
            "description": f"患者 {order_record.patient_id} 的医嘱",
            "details": f"科室: {order_record.dept or '未知'}, 时间: {order_record.order_time.strftime('%Y-%m-%d %H:%M') if order_record.order_time else '未知'}",
            "content": order_record.content,
        })
    else:
        steps.append({
            "step": 2,
            "type": "医嘱来源",
            "description": "医嘱记录",
            "details": contradiction.order_desc,
        })

    # 步骤3: 病历来源
    if emr_record:
        steps.append({
            "step": 3,
            "type": "病历来源",
            "description": f"患者 {emr_record.patient_id} 的病历",
            "details": f"科室: {emr_record.dept or '未知'}, 时间: {emr_record.record_time.strftime('%Y-%m-%d %H:%M') if emr_record.record_time else '未知'}",
            "content": emr_record.content,
        })
    else:
        steps.append({
            "step": 3,
            "type": "病历来源",
            "description": "病历记录",
            "details": contradiction.emr_desc,
        })

    # 步骤4: 时间分析
    if contradiction.order_time and contradiction.emr_time:
        time_diff = abs((contradiction.emr_time - contradiction.order_time).total_seconds() / 3600)
        steps.append({
            "step": 4,
            "type": "时间分析",
            "description": f"时间间隔: {time_diff:.1f} 小时",
            "details": f"医嘱时间: {contradiction.order_time.strftime('%Y-%m-%d %H:%M')}, 病历时间: {contradiction.emr_time.strftime('%Y-%m-%d %H:%M')}",
        })

    # 步骤5: 风险评估
    steps.append({
        "step": 5,
        "type": "风险评估",
        "description": f"严重程度: {contradiction.severity}",
        "details": f"风险权重: {SEVERITY_WEIGHTS.get(contradiction.severity, 1.0)}",
    })

    return steps


def to_markdown(
    contradictions: List[Contradiction],
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    patient_ids: Optional[List[str]] = None,
    title: str = "医嘱-病历矛盾检测报告",
) -> str:
    """
    生成 Markdown 格式报告

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        patient_ids: 指定患者ID列表（可选）
        title: 报告标题

    Returns:
        Markdown 格式的报告字符串
    """
    # 生成汇总信息
    header, stats = generate_summary_report(contradictions, order_records, emr_records, patient_ids)

    lines = []
    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")

    # 执行摘要
    lines.append("## 执行摘要")
    lines.append("")
    lines.append(f"- **总矛盾数**: {stats['total']}")
    lines.append(f"- **风险评分**: {stats['risk_score']:.1f}")
    lines.append(f"- **涉及患者**: {len(header.patient_ids)} 人 ({', '.join(header.patient_ids)})")
    lines.append(f"- **高风险患者**: {len(stats['high_risk_patients'])} 人")
    if stats['high_risk_patients']:
        lines.append(f"  - {', '.join(stats['high_risk_patients'])}")
    lines.append(f"- **医嘱记录数**: {header.total_orders}")
    lines.append(f"- **病历记录数**: {header.total_emr}")
    if header.time_range_start and header.time_range_end:
        lines.append(f"- **时间范围**: {header.time_range_start.strftime('%Y-%m-%d')} ~ {header.time_range_end.strftime('%Y-%m-%d')}")
    lines.append("")

    # 按类型统计
    lines.append("## 矛盾类型分布")
    lines.append("")
    if stats['by_type']:
        for ctype, count in sorted(stats['by_type'].items(), key=lambda x: x[1], reverse=True):
            type_name = CONTRADICTION_TYPE_NAMES.get(ctype, ctype)
            lines.append(f"- **{type_name}**: {count} 例")
    else:
        lines.append("未检测到矛盾")
    lines.append("")

    # 按严重程度统计
    lines.append("## 严重程度分布")
    lines.append("")
    severity_names = {"high": "高危", "medium": "中危", "low": "低危"}
    for sev, count in stats['by_severity'].items():
        sev_name = severity_names.get(sev, sev)
        lines.append(f"- **{sev_name}**: {count} 例")
    lines.append("")

    # 高级矛盾类型（新增的复杂矛盾检测）
    advanced_types = [
        "execution_status",
        "timeline_crossover",
        "cross_patient",
        "implied_event",
    ]
    advanced_contradictions = [c for c in contradictions if c.contradiction_type in advanced_types]
    if advanced_contradictions:
        lines.append("## 高级矛盾检测")
        lines.append("")
        lines.append(f"检测到 **{len(advanced_contradictions)}** 例高级矛盾（需重点关注）：")
        lines.append("")

        # 按高级矛盾类型分组
        advanced_by_type: Dict[str, List[Contradiction]] = {}
        for c in advanced_contradictions:
            advanced_by_type.setdefault(c.contradiction_type, []).append(c)

        for adv_type, adv_list in advanced_by_type.items():
            type_name = CONTRADICTION_TYPE_NAMES.get(adv_type, adv_type)
            lines.append(f"### {type_name} ({len(adv_list)} 例)")
            lines.append("")

            for c in adv_list:
                sev_name = severity_names.get(c.severity, c.severity)
                lines.append(f"- **患者 {c.patient_id}** [{sev_name}]")
                lines.append(f"  - {c.description}")
                if c.order_time:
                    lines.append(f"  - 医嘱时间: {c.order_time.strftime('%Y-%m-%d %H:%M')}")
                if c.emr_time:
                    lines.append(f"  - 病历时间: {c.emr_time.strftime('%Y-%m-%d %H:%M')}")
                lines.append("")

    # 详细矛盾列表
    if contradictions:
        lines.append("## 矛盾详情")
        lines.append("")

        for i, c in enumerate(contradictions, 1):
            type_name = CONTRADICTION_TYPE_NAMES.get(c.contradiction_type, c.contradiction_type)
            sev_name = severity_names.get(c.severity, c.severity)

            lines.append(f"### {i}. {type_name} - 患者 {c.patient_id}")
            lines.append("")
            lines.append(f"| 项目 | 内容 |")
            lines.append(f"|------|------|")
            lines.append(f"| 矛盾类型 | {type_name} |")
            lines.append(f"| 严重程度 | {sev_name} |")
            lines.append(f"| 医嘱时间 | {c.order_time.strftime('%Y-%m-%d %H:%M') if c.order_time else '未知'} |")
            lines.append(f"| 病历时间 | {c.emr_time.strftime('%Y-%m-%d %H:%M') if c.emr_time else '未知'} |")
            lines.append(f"| 矛盾描述 | {c.description} |")
            lines.append("")

            lines.append(f"**医嘱内容**:")
            lines.append(f"```")
            lines.append(c.order_desc)
            lines.append(f"```")
            lines.append("")

            lines.append(f"**病历内容**:")
            lines.append(f"```")
            lines.append(c.emr_desc)
            lines.append(f"```")
            lines.append("")

    # 溯源路径详情
    trace_paths = generate_trace_report(contradictions, order_records, emr_records, patient_ids)
    if trace_paths:
        lines.append("## 溯源路径")
        lines.append("")

        for i, path in enumerate(trace_paths, 1):
            type_name = CONTRADICTION_TYPE_NAMES.get(path.contradiction.contradiction_type, path.contradiction.contradiction_type)
            lines.append(f"### {i}. 患者 {path.patient_id} - {type_name}")
            lines.append("")

            for step in path.trace_steps:
                lines.append(f"**步骤 {step['step']}: {step['type']}**")
                lines.append(f"- {step['description']}")
                if step.get('details'):
                    lines.append(f"  - {step['details']}")
                if step.get('content'):
                    lines.append(f"  - 内容: {step['content'][:100]}..." if len(step.get('content', '')) > 100 else f"  - 内容: {step.get('content', '')}")
                lines.append("")

    # 页脚
    lines.append("---")
    lines.append("")
    lines.append("*本报告由医嘱-病历双向溯源验证器自动生成*")

    return "\n".join(lines)


def to_dataframe(
    contradictions: List[Contradiction],
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    patient_ids: Optional[List[str]] = None,
) -> Tuple['pd.DataFrame', 'pd.DataFrame', 'pd.DataFrame']:
    """
    生成结构化 DataFrame 用于导出

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        patient_ids: 指定患者ID列表（可选）

    Returns:
        (矛盾DataFrame, 溯源路径DataFrame, 统计摘要DataFrame)
    """
    # 矛盾 DataFrame
    contradiction_df = contradictions_to_dataframe(contradictions)

    # 溯源路径 DataFrame
    trace_paths = generate_trace_report(contradictions, order_records, emr_records, patient_ids)
    trace_data = []
    for path in trace_paths:
        trace_data.append({
            "patient_id": path.patient_id,
            "event_type": path.event_type,
            "contradiction_type": path.contradiction.contradiction_type,
            "severity": path.contradiction.severity,
            "risk_weight": SEVERITY_WEIGHTS.get(path.contradiction.severity, 1.0),
            "order_time": path.order_record.order_time if path.order_record and path.order_record.order_time else path.contradiction.order_time,
            "emr_time": path.emr_record.record_time if path.emr_record and path.emr_record.record_time else path.contradiction.emr_time,
            "order_dept": path.order_record.dept if path.order_record else None,
            "emr_dept": path.emr_record.dept if path.emr_record else None,
            "match_score": path.match_result.match_score if path.match_result else None,
            "is_confident": path.match_result.is_confident if path.match_result else None,
            "trace_steps_count": len(path.trace_steps),
        })

    import pandas as pd
    trace_df = pd.DataFrame(trace_data) if trace_data else pd.DataFrame()

    # 统计摘要 DataFrame
    header, stats = generate_summary_report(contradictions, order_records, emr_records, patient_ids)
    summary_data = {
        "指标": ["总矛盾数", "风险评分", "涉及患者数", "高风险患者数", "医嘱记录数", "病历记录数"],
        "值": [
            stats['total'],
            stats['risk_score'],
            len(header.patient_ids),
            len(stats['high_risk_patients']),
            header.total_orders,
            header.total_emr,
        ]
    }
    summary_df = pd.DataFrame(summary_data)

    return contradiction_df, trace_df, summary_df


def _collect_dept_data(contradictions: List[Contradiction]) -> Dict[str, Dict[str, Any]]:
    """
    收集科室级别的矛盾数据

    Args:
        contradictions: 矛盾列表

    Returns:
        {科室名称: {total, by_type, by_severity, patients, monthly}}
    """
    dept_data: Dict[str, Dict[str, Any]] = {}

    for c in contradictions:
        # 获取科室
        dept = None
        if c.order_record and c.order_record.dept:
            dept = c.order_record.dept
        elif c.emr_record and c.emr_record.dept:
            dept = c.emr_record.dept

        if dept is None:
            dept = "未知科室"

        if dept not in dept_data:
            dept_data[dept] = {
                'total': 0,
                'by_type': {},
                'by_severity': {'high': 0, 'medium': 0, 'low': 0},
                'patients': set(),
                'risk_score': 0.0,
                'monthly': {},
            }

        # 更新统计
        dept_data[dept]['total'] += 1
        dept_data[dept]['patients'].add(c.patient_id)

        # 按类型统计
        ctype = c.contradiction_type
        if ctype not in dept_data[dept]['by_type']:
            dept_data[dept]['by_type'][ctype] = 0
        dept_data[dept]['by_type'][ctype] += 1

        # 按严重程度统计
        if c.severity in dept_data[dept]['by_severity']:
            dept_data[dept]['by_severity'][c.severity] += 1

        # 风险评分
        dept_data[dept]['risk_score'] += SEVERITY_WEIGHTS.get(c.severity, 1.0)

        # 月度趋势
        timestamp = c.order_time or c.emr_time or c.timestamp
        if timestamp:
            month_key = timestamp.strftime('%Y-%m')
            if month_key not in dept_data[dept]['monthly']:
                dept_data[dept]['monthly'][month_key] = {'total': 0, 'high': 0, 'medium': 0, 'low': 0}
            dept_data[dept]['monthly'][month_key]['total'] += 1
            if c.severity in dept_data[dept]['monthly'][month_key]:
                dept_data[dept]['monthly'][month_key][c.severity] += 1

    return dept_data


def generate_dept_report(
    contradictions: List[Contradiction],
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    historical_data: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Tuple[List[DeptReport], Dict[str, Any]]:
    """
    生成科室级别聚合报告

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        historical_data: 历史数据（可选），格式: {科室: {月份: {total, risk_score}}}

    Returns:
        (科室报告列表, 汇总统计)
    """
    if not contradictions:
        return [], {"total_depts": 0, "total_contradictions": 0, "avg_risk_score": 0.0}

    # 收集科室数据
    dept_data = _collect_dept_data(contradictions)

    # 生成科室报告
    dept_reports: List[DeptReport] = []
    for dept_name, data in dept_data.items():
        # 计算环比变化
        month_over_month_change = None
        if historical_data and dept_name in historical_data:
            months = sorted(data['monthly'].keys())
            if len(months) >= 2:
                current_month = months[-1]
                prev_month = months[-2]
                current = data['monthly'][current_month]['total']
                previous = data['monthly'][prev_month]['total']
                if previous > 0:
                    month_over_month_change = ((current - previous) / previous) * 100

        report = DeptReport(
            dept_name=dept_name,
            total_contradictions=data['total'],
            risk_score=data['risk_score'],
            by_type=data['by_type'],
            by_severity=data['by_severity'],
            patient_count=len(data['patients']),
            patient_ids=sorted(list(data['patients'])),
            monthly_trend=data['monthly'] if data['monthly'] else None,
        )
        dept_reports.append(report)

    # 按风险评分排序
    dept_reports.sort(key=lambda x: x.risk_score, reverse=True)

    # 汇总统计
    total_contradictions = sum(r.total_contradictions for r in dept_reports)
    total_risk_score = sum(r.risk_score for r in dept_reports)
    avg_risk_score = total_risk_score / len(dept_reports) if dept_reports else 0.0

    summary = {
        "total_depts": len(dept_reports),
        "total_contradictions": total_contradictions,
        "avg_risk_score": avg_risk_score,
        "high_risk_depts": sorted(
            [r.dept_name for r in dept_reports if r.risk_score >= 6.0],
            key=lambda x: next(r.risk_score for r in dept_reports if r.dept_name == x),
            reverse=True
        ),
        "dept_rankings": [(r.dept_name, r.risk_score, r.total_contradictions) for r in dept_reports],
    }

    return dept_reports, summary


def dept_report_to_markdown(
    contradictions: List[Contradiction],
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    historical_data: Optional[Dict[str, Dict[str, Any]]] = None,
    title: str = "科室矛盾聚合报告",
) -> str:
    """
    生成科室级别 Markdown 报告

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        historical_data: 历史数据（可选）
        title: 报告标题

    Returns:
        Markdown 格式的报告字符串
    """
    dept_reports, summary = generate_dept_report(contradictions, order_records, emr_records, historical_data)

    lines = []
    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")

    # 执行摘要
    lines.append("## 执行摘要")
    lines.append("")
    lines.append(f"- **涉及科室数**: {summary['total_depts']} 个")
    lines.append(f"- **总矛盾数**: {summary['total_contradictions']} 例")
    lines.append(f"- **平均风险评分**: {summary['avg_risk_score']:.1f}")
    lines.append(f"- **高风险科室数**: {len(summary['high_risk_depts'])} 个")
    if summary['high_risk_depts']:
        lines.append(f"  - {', '.join(summary['high_risk_depts'])}")
    lines.append("")

    # 科室排名
    lines.append("## 科室矛盾排名（按风险评分）")
    lines.append("")
    lines.append("| 排名 | 科室 | 矛盾数 | 风险评分 | 高危 | 中危 | 低危 |")
    lines.append("|------|------|--------|---------|------|------|------|")

    severity_names = {"high": "高危", "medium": "中危", "low": "低危"}

    for rank, (dept_name, risk_score, total) in enumerate(summary['dept_rankings'], 1):
        # 找到对应的报告获取详细数据
        report = next((r for r in dept_reports if r.dept_name == dept_name), None)
        high_count = report.by_severity.get('high', 0) if report else 0
        medium_count = report.by_severity.get('medium', 0) if report else 0
        low_count = report.by_severity.get('low', 0) if report else 0
        lines.append(f"| {rank} | {dept_name} | {total} | {risk_score:.1f} | {high_count} | {medium_count} | {low_count} |")

    lines.append("")

    # 按科室×矛盾类型交叉表
    if dept_reports:
        lines.append("## 科室×矛盾类型交叉表")
        lines.append("")

        # 获取所有矛盾类型
        all_types = set()
        for r in dept_reports:
            all_types.update(r.by_type.keys())
        type_names = sorted(all_types)

        # 表头
        header = "| 科室 | " + " | ".join([CONTRADICTION_TYPE_NAMES.get(t, t) for t in type_names]) + " |"
        separator = "|------|" + "|------|" * len(type_names)
        lines.append(header)
        lines.append(separator)

        # 数据行
        for r in dept_reports:
            row = [f"| {r.dept_name}"]
            for t in type_names:
                count = r.by_type.get(t, 0)
                row.append(f" | {count}")
            row.append(" |")
            lines.append("".join(row))

        lines.append("")

    # 高风险科室详情
    high_risk_reports = [r for r in dept_reports if r.risk_score >= 6.0]
    if high_risk_reports:
        lines.append("## 高风险科室详情")
        lines.append("")

        for report in high_risk_reports:
            risk_level = "极高" if report.risk_score >= 10 else "高"
            lines.append(f"### {report.dept_name}（{risk_level}风险）")
            lines.append("")
            lines.append(f"- **矛盾总数**: {report.total_contradictions} 例")
            lines.append(f"- **风险评分**: {report.risk_score:.1f}")
            lines.append(f"- **涉及患者**: {report.patient_count} 人 ({', '.join(report.patient_ids)})")
            lines.append("")

            # 矛盾类型分布
            lines.append("**矛盾类型分布**:")
            for ctype, count in sorted(report.by_type.items(), key=lambda x: x[1], reverse=True):
                type_name = CONTRADICTION_TYPE_NAMES.get(ctype, ctype)
                lines.append(f"- {type_name}: {count} 例")
            lines.append("")

            # 严重程度分布
            lines.append("**严重程度分布**:")
            for sev, count in report.by_severity.items():
                if count > 0:
                    sev_name = severity_names.get(sev, sev)
                    lines.append(f"- {sev_name}: {count} 例")
            lines.append("")

    # 月度趋势（如有）
    depts_with_trend = [r for r in dept_reports if r.monthly_trend and len(r.monthly_trend) > 1]
    if depts_with_trend:
        lines.append("## 月度矛盾趋势")
        lines.append("")

        for report in depts_with_trend[:5]:  # 只显示前5个科室
            lines.append(f"### {report.dept_name}")
            lines.append("")
            lines.append("| 月份 | 矛盾数 | 高危 | 中危 | 低危 |")
            lines.append("|------|--------|------|------|------|")

            for month in sorted(report.monthly_trend.keys()):
                data = report.monthly_trend[month]
                lines.append(f"| {month} | {data['total']} | {data.get('high', 0)} | {data.get('medium', 0)} | {data.get('low', 0)} |")
            lines.append("")

    # 页脚
    lines.append("---")
    lines.append("")
    lines.append("*本报告由医嘱-病历双向溯源验证器自动生成*")

    return "\n".join(lines)


def dept_report_to_dataframe(
    contradictions: List[Contradiction],
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
) -> 'pd.DataFrame':
    """
    生成科室报告 DataFrame 用于导出

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表

    Returns:
        科室报告 DataFrame
    """
    dept_reports, _ = generate_dept_report(contradictions, order_records, emr_records)

    if not dept_reports:
        import pandas as pd
        return pd.DataFrame()

    data = []
    for r in dept_reports:
        data.append({
            "科室": r.dept_name,
            "总矛盾数": r.total_contradictions,
            "风险评分": r.risk_score,
            "高危数": r.by_severity.get('high', 0),
            "中危数": r.by_severity.get('medium', 0),
            "低危数": r.by_severity.get('low', 0),
            "涉及患者数": r.patient_count,
            "患者IDs": ", ".join(r.patient_ids),
        })

    import pandas as pd
    return pd.DataFrame(data)


if __name__ == "__main__":
    import os

    print("=" * 60)
    print("报告生成器测试")
    print("=" * 60)

    # 加载示例数据
    data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    orders_file = os.path.join(data_dir, "sample_orders.csv")
    emr_file = os.path.join(data_dir, "sample_emr.csv")

    from src.order_loader import load_orders
    from src.emr_loader import load_emr
    from src.contradiction_detector import detect_all_contradictions

    # 加载数据
    orders = load_orders(orders_file)
    emr_records = load_emr(emr_file)

    print(f"\n加载医嘱记录: {len(orders)} 条")
    print(f"加载病历记录: {len(emr_records)} 条")

    # 检测矛盾
    contradictions = detect_all_contradictions(orders, emr_records)
    print(f"检测到矛盾: {len(contradictions)} 条")

    # 测试汇总报告
    print("\n【测试1】汇总报告:")
    header, stats = generate_summary_report(contradictions, orders, emr_records)
    print(f"  涉及患者: {header.patient_ids}")
    print(f"  风险评分: {stats['risk_score']:.1f}")
    print(f"  高风险患者: {stats['high_risk_patients']}")

    # 测试溯源路径
    print("\n【测试2】溯源路径:")
    trace_paths = generate_trace_report(contradictions, orders, emr_records)
    print(f"  生成 {len(trace_paths)} 条溯源路径")
    for path in trace_paths[:2]:
        print(f"  - 患者 {path.patient_id}: {path.event_type}")
        print(f"    步骤数: {len(path.trace_steps)}")

    # 测试 Markdown 报告
    print("\n【测试3】Markdown 报告:")
    md_report = to_markdown(contradictions, orders, emr_records, title="测试报告")
    print(f"  报告长度: {len(md_report)} 字符")
    print(f"  前200字符:\n{md_report[:200]}...")

    # 测试 DataFrame 导出
    print("\n【测试4】DataFrame 导出:")
    c_df, t_df, s_df = to_dataframe(contradictions, orders, emr_records)
    print(f"  矛盾 DataFrame: {c_df.shape if not c_df.empty else '空'}")
    print(f"  溯源路径 DataFrame: {t_df.shape if not t_df.empty else '空'}")
    print(f"  统计摘要 DataFrame: {s_df.shape}")

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)