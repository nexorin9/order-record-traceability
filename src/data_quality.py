"""数据质量检查模块"""

import warnings
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any, Set, Tuple

from src.order_loader import OrderRecord
from src.emr_loader import EMRRecord


@dataclass
class QualityIssue:
    """数据质量问题"""
    issue_type: str  # missing_field, invalid_date, duplicate_id, cross_reference等
    severity: str  # high, medium, low
    category: str  # order, emr, cross_reference
    description: str
    affected_count: int
    sample_patient_ids: List[str] = field(default_factory=list)
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class QualityReport:
    """数据质量报告"""
    total_orders: int
    total_emr_records: int
    total_patients: int
    order_issues: List[QualityIssue]
    emr_issues: List[QualityIssue]
    cross_reference_issues: List[QualityIssue]
    order_patient_ids: Set[str]
    emr_patient_ids: Set[str]
    common_patient_ids: Set[str]
    orders_only_patients: Set[str]
    emr_only_patients: Set[str]
    timestamp: datetime = field(default_factory=datetime.now)

    def get_total_issues(self) -> int:
        """获取问题总数"""
        return len(self.order_issues) + len(self.emr_issues) + len(self.cross_reference_issues)

    def get_high_severity_issues(self) -> int:
        """获取高严重程度问题数"""
        return sum(
            1 for issue in self.order_issues + self.emr_issues + self.cross_reference_issues
            if issue.severity == "high"
        )

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "timestamp": self.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "total_orders": self.total_orders,
            "total_emr_records": self.total_emr_records,
            "total_patients": self.total_patients,
            "total_issues": self.get_total_issues(),
            "high_severity_issues": self.get_high_severity_issues(),
            "patient_coverage": {
                "order_patients": len(self.order_patient_ids),
                "emr_patients": len(self.emr_patient_ids),
                "common_patients": len(self.common_patient_ids),
                "orders_only_patients": len(self.orders_only_patients),
                "emr_only_patients": len(self.emr_only_patients),
                "coverage_rate": f"{len(self.common_patient_ids) / max(len(self.order_patient_ids), 1) * 100:.1f}%",
            },
            "order_issues": [
                {
                    "type": i.issue_type,
                    "severity": i.severity,
                    "description": i.description,
                    "affected_count": i.affected_count,
                    "sample_patient_ids": i.sample_patient_ids[:5],
                }
                for i in self.order_issues
            ],
            "emr_issues": [
                {
                    "type": i.issue_type,
                    "severity": i.severity,
                    "description": i.description,
                    "affected_count": i.affected_count,
                    "sample_patient_ids": i.sample_patient_ids[:5],
                }
                for i in self.emr_issues
            ],
            "cross_reference_issues": [
                {
                    "type": i.issue_type,
                    "severity": i.severity,
                    "description": i.description,
                    "affected_count": i.affected_count,
                    "sample_patient_ids": i.sample_patient_ids[:5],
                }
                for i in self.cross_reference_issues
            ],
        }


def check_order_quality(orders: List[OrderRecord]) -> List[QualityIssue]:
    """
    检查医嘱数据质量

    Args:
        orders: 医嘱记录列表

    Returns:
        问题列表
    """
    issues: List[QualityIssue] = []

    if not orders:
        issues.append(QualityIssue(
            issue_type="empty_data",
            severity="high",
            category="order",
            description="医嘱数据为空",
            affected_count=0,
            sample_patient_ids=[],
        ))
        return issues

    # 统计各字段缺失情况
    missing_patient_id: List[str] = []
    missing_order_time: List[str] = []
    missing_content: List[str] = []
    missing_dept: List[str] = []
    missing_doctor: List[str] = []
    missing_order_type: List[str] = []
    invalid_date_format: List[str] = []

    for order in orders:
        patient_id = order.patient_id

        if not patient_id or str(patient_id).strip() == "":
            missing_patient_id.append(patient_id or "空")
        if order.order_time is None:
            missing_order_time.append(patient_id)
        if not order.content or str(order.content).strip() == "":
            missing_content.append(patient_id)
        if not order.dept:
            missing_dept.append(patient_id)
        if not order.doctor:
            missing_doctor.append(patient_id)
        if not order.order_type:
            missing_order_type.append(patient_id)

        # 检查日期格式异常（日期过于久远或未来）
        if order.order_time is not None:
            now = datetime.now()
            if order.order_time.year < 2000 or order.order_time.year > now.year + 1:
                invalid_date_format.append(patient_id)

    # 生成问题报告
    total = len(orders)

    if missing_patient_id:
        issues.append(QualityIssue(
            issue_type="missing_patient_id",
            severity="high",
            category="order",
            description=f"患者ID缺失或为空",
            affected_count=len(missing_patient_id),
            sample_patient_ids=list(set(missing_patient_id))[:5],
            details={"missing_count": len(missing_patient_id), "total": total},
        ))

    if missing_order_time:
        issues.append(QualityIssue(
            issue_type="missing_order_time",
            severity="high",
            category="order",
            description=f"医嘱时间缺失或格式错误",
            affected_count=len(missing_order_time),
            sample_patient_ids=list(set(missing_order_time))[:5],
            details={"missing_count": len(missing_order_time), "total": total},
        ))

    if missing_content:
        issues.append(QualityIssue(
            issue_type="missing_content",
            severity="high",
            category="order",
            description=f"医嘱内容缺失或为空",
            affected_count=len(missing_content),
            sample_patient_ids=list(set(missing_content))[:5],
            details={"missing_count": len(missing_content), "total": total},
        ))

    if len(missing_dept) > total * 0.5:
        issues.append(QualityIssue(
            issue_type="missing_dept",
            severity="medium",
            category="order",
            description=f"科室信息大面积缺失（{len(missing_dept)}/{total}）",
            affected_count=len(missing_dept),
            sample_patient_ids=list(set(missing_dept))[:5],
            details={"missing_count": len(missing_dept), "total": total},
        ))

    if len(missing_doctor) > total * 0.5:
        issues.append(QualityIssue(
            issue_type="missing_doctor",
            severity="medium",
            category="order",
            description=f"医生信息大面积缺失（{len(missing_doctor)}/{total}）",
            affected_count=len(missing_doctor),
            sample_patient_ids=list(set(missing_doctor))[:5],
            details={"missing_count": len(missing_doctor), "total": total},
        ))

    if len(missing_order_type) > total * 0.5:
        issues.append(QualityIssue(
            issue_type="missing_order_type",
            severity="low",
            category="order",
            description=f"医嘱类型大面积缺失（{len(missing_order_type)}/{total}）",
            affected_count=len(missing_order_type),
            sample_patient_ids=list(set(missing_order_type))[:5],
            details={"missing_count": len(missing_order_type), "total": total},
        ))

    if invalid_date_format:
        issues.append(QualityIssue(
            issue_type="invalid_date_format",
            severity="medium",
            category="order",
            description=f"日期格式异常（过于久远或未来）",
            affected_count=len(invalid_date_format),
            sample_patient_ids=list(set(invalid_date_format))[:5],
            details={"count": len(invalid_date_format)},
        ))

    # 检查重复记录
    seen: Set[Tuple[str, str, str]] = set()
    duplicates: List[str] = []
    for order in orders:
        key = (order.patient_id, order.order_time.strftime("%Y-%m-%d %H:%M") if order.order_time else "", order.content)
        if key in seen:
            duplicates.append(order.patient_id)
        else:
            seen.add(key)

    if duplicates:
        issues.append(QualityIssue(
            issue_type="duplicate_records",
            severity="low",
            category="order",
            description=f"存在疑似重复记录",
            affected_count=len(duplicates),
            sample_patient_ids=list(set(duplicates))[:5],
            details={"count": len(duplicates)},
        ))

    return issues


def check_emr_quality(emr_records: List[EMRRecord]) -> List[QualityIssue]:
    """
    检查病历数据质量

    Args:
        emr_records: 病历记录列表

    Returns:
        问题列表
    """
    issues: List[QualityIssue] = []

    if not emr_records:
        issues.append(QualityIssue(
            issue_type="empty_data",
            severity="high",
            category="emr",
            description="病历数据为空",
            affected_count=0,
            sample_patient_ids=[],
        ))
        return issues

    # 统计各字段缺失情况
    missing_patient_id: List[str] = []
    missing_record_time: List[str] = []
    missing_content: List[str] = []
    missing_dept: List[str] = []
    missing_author: List[str] = []
    missing_record_type: List[str] = []
    invalid_date_format: List[str] = []

    for record in emr_records:
        patient_id = record.patient_id

        if not patient_id or str(patient_id).strip() == "":
            missing_patient_id.append(patient_id or "空")
        if record.record_time is None:
            missing_record_time.append(patient_id)
        if not record.content or str(record.content).strip() == "":
            missing_content.append(patient_id)
        if not record.dept:
            missing_dept.append(patient_id)
        if not record.author:
            missing_author.append(patient_id)
        if not record.record_type:
            missing_record_type.append(patient_id)

        # 检查日期格式异常
        if record.record_time is not None:
            now = datetime.now()
            if record.record_time.year < 2000 or record.record_time.year > now.year + 1:
                invalid_date_format.append(patient_id)

    # 生成问题报告
    total = len(emr_records)

    if missing_patient_id:
        issues.append(QualityIssue(
            issue_type="missing_patient_id",
            severity="high",
            category="emr",
            description=f"患者ID缺失或为空",
            affected_count=len(missing_patient_id),
            sample_patient_ids=list(set(missing_patient_id))[:5],
            details={"missing_count": len(missing_patient_id), "total": total},
        ))

    if missing_record_time:
        issues.append(QualityIssue(
            issue_type="missing_record_time",
            severity="high",
            category="emr",
            description=f"病历时间缺失或格式错误",
            affected_count=len(missing_record_time),
            sample_patient_ids=list(set(missing_record_time))[:5],
            details={"missing_count": len(missing_record_time), "total": total},
        ))

    if missing_content:
        issues.append(QualityIssue(
            issue_type="missing_content",
            severity="high",
            category="emr",
            description=f"病历内容缺失或为空",
            affected_count=len(missing_content),
            sample_patient_ids=list(set(missing_content))[:5],
            details={"missing_count": len(missing_content), "total": total},
        ))

    if len(missing_dept) > total * 0.5:
        issues.append(QualityIssue(
            issue_type="missing_dept",
            severity="medium",
            category="emr",
            description=f"科室信息大面积缺失（{len(missing_dept)}/{total}）",
            affected_count=len(missing_dept),
            sample_patient_ids=list(set(missing_dept))[:5],
            details={"missing_count": len(missing_dept), "total": total},
        ))

    if len(missing_author) > total * 0.5:
        issues.append(QualityIssue(
            issue_type="missing_author",
            severity="medium",
            category="emr",
            description=f"作者/医生信息大面积缺失（{len(missing_author)}/{total}）",
            affected_count=len(missing_author),
            sample_patient_ids=list(set(missing_author))[:5],
            details={"missing_count": len(missing_author), "total": total},
        ))

    if len(missing_record_type) > total * 0.5:
        issues.append(QualityIssue(
            issue_type="missing_record_type",
            severity="low",
            category="emr",
            description=f"病历类型大面积缺失（{len(missing_record_type)}/{total}）",
            affected_count=len(missing_record_type),
            sample_patient_ids=list(set(missing_record_type))[:5],
            details={"missing_count": len(missing_record_type), "total": total},
        ))

    if invalid_date_format:
        issues.append(QualityIssue(
            issue_type="invalid_date_format",
            severity="medium",
            category="emr",
            description=f"日期格式异常（过于久远或未来）",
            affected_count=len(invalid_date_format),
            sample_patient_ids=list(set(invalid_date_format))[:5],
            details={"count": len(invalid_date_format)},
        ))

    # 检查重复记录
    seen: Set[Tuple[str, str, str]] = set()
    duplicates: List[str] = []
    for record in emr_records:
        key = (record.patient_id, record.record_time.strftime("%Y-%m-%d %H:%M") if record.record_time else "", record.content)
        if key in seen:
            duplicates.append(record.patient_id)
        else:
            seen.add(key)

    if duplicates:
        issues.append(QualityIssue(
            issue_type="duplicate_records",
            severity="low",
            category="emr",
            description=f"存在疑似重复记录",
            affected_count=len(duplicates),
            sample_patient_ids=list(set(duplicates))[:5],
            details={"count": len(duplicates)},
        ))

    return issues


def cross_reference_quality(
    orders: List[OrderRecord],
    emr_records: List[EMRRecord],
) -> List[QualityIssue]:
    """
    检查医嘱与病历之间的交叉引用质量

    Args:
        orders: 医嘱记录列表
        emr_records: 病历记录列表

    Returns:
        问题列表
    """
    issues: List[QualityIssue] = []

    # 提取患者ID集合
    order_patient_ids = set(o.patient_id for o in orders if o.patient_id)
    emr_patient_ids = set(r.patient_id for r in emr_records if r.patient_id)

    # 计算交集和差集
    common_patients = order_patient_ids & emr_patient_ids
    orders_only_patients = order_patient_ids - emr_patient_ids
    emr_only_patients = emr_patient_ids - order_patient_ids

    # 计算匹配率
    if order_patient_ids:
        match_rate = len(common_patients) / len(order_patient_ids) * 100
    else:
        match_rate = 0

    # 生成交叉引用问题
    if orders_only_patients:
        issues.append(QualityIssue(
            issue_type="orders_without_emr",
            severity="medium",
            category="cross_reference",
            description=f"有医嘱记录但无病历记录的患者",
            affected_count=len(orders_only_patients),
            sample_patient_ids=list(orders_only_patients)[:5],
            details={
                "orders_only_count": len(orders_only_patients),
                "emr_only_count": len(emr_only_patients),
                "common_count": len(common_patients),
                "match_rate": f"{match_rate:.1f}%",
            },
        ))

    if emr_only_patients:
        issues.append(QualityIssue(
            issue_type="emr_without_orders",
            severity="medium",
            category="cross_reference",
            description=f"有病历记录但无医嘱记录的患者",
            affected_count=len(emr_only_patients),
            sample_patient_ids=list(emr_only_patients)[:5],
            details={
                "orders_only_count": len(orders_only_patients),
                "emr_only_count": len(emr_only_patients),
                "common_count": len(common_patients),
                "match_rate": f"{match_rate:.1f}%",
            },
        ))

    if match_rate < 50 and (order_patient_ids or emr_patient_ids):
        issues.append(QualityIssue(
            issue_type="low_match_rate",
            severity="high",
            category="cross_reference",
            description=f"医嘱与病历患者匹配率过低",
            affected_count=len(common_patients),
            sample_patient_ids=list(common_patients)[:5],
            details={
                "common_patients": len(common_patients),
                "total_order_patients": len(order_patient_ids),
                "total_emr_patients": len(emr_patient_ids),
                "match_rate": f"{match_rate:.1f}%",
            },
        ))

    return issues


def generate_quality_report(
    orders: List[OrderRecord],
    emr_records: List[EMRRecord],
    verbose: bool = False,
) -> QualityReport:
    """
    生成完整的数据质量报告

    Args:
        orders: 医嘱记录列表
        emr_records: 病历记录列表
        verbose: 是否输出详细信息

    Returns:
        QualityReport 对象
    """
    # 执行各项检查
    order_issues = check_order_quality(orders)
    emr_issues = check_emr_quality(emr_records)
    cross_issues = cross_reference_quality(orders, emr_records)

    # 提取患者ID集合
    order_patient_ids = set(o.patient_id for o in orders if o.patient_id)
    emr_patient_ids = set(r.patient_id for r in emr_records if r.patient_id)
    common_patients = order_patient_ids & emr_patient_ids
    orders_only_patients = order_patient_ids - emr_patient_ids
    emr_only_patients = emr_patient_ids - order_patient_ids

    # 构建报告
    report = QualityReport(
        total_orders=len(orders),
        total_emr_records=len(emr_records),
        total_patients=len(order_patient_ids | emr_patient_ids),
        order_issues=order_issues,
        emr_issues=emr_issues,
        cross_reference_issues=cross_issues,
        order_patient_ids=order_patient_ids,
        emr_patient_ids=emr_patient_ids,
        common_patient_ids=common_patients,
        orders_only_patients=orders_only_patients,
        emr_only_patients=emr_only_patients,
    )

    # 输出警告信息（不阻断流程）
    if order_issues:
        for issue in order_issues:
            severity_tag = f"[{issue.severity.upper()}]"
            warnings.warn(f"医嘱数据质量 - {severity_tag} {issue.description} ({issue.affected_count}条)")

    if emr_issues:
        for issue in emr_issues:
            severity_tag = f"[{issue.severity.upper()}]"
            warnings.warn(f"病历数据质量 - {severity_tag} {issue.description} ({issue.affected_count}条)")

    if cross_issues:
        for issue in cross_issues:
            severity_tag = f"[{issue.severity.upper()}]"
            warnings.warn(f"交叉引用 - {severity_tag} {issue.description} ({issue.affected_count}条)")

    # 详细输出
    if verbose:
        print(f"\n  === 数据质量摘要 ===")
        print(f"  医嘱记录: {report.total_orders} 条")
        print(f"  病历记录: {report.total_emr_records} 条")
        print(f"  涉及患者: {report.total_patients} 人")
        print(f"  数据问题: {report.get_total_issues()} 个")
        if report.get_high_severity_issues() > 0:
            print(f"  高危问题: {report.get_high_severity_issues()} 个")

        if order_patient_ids or emr_patient_ids:
            match_rate = len(common_patients) / max(len(order_patient_ids), len(emr_patient_ids)) * 100
            print(f"\n  === 患者覆盖 ===")
            print(f"  医嘱患者: {len(order_patient_ids)} 人")
            print(f"  病历患者: {len(emr_patient_ids)} 人")
            print(f"  重叠患者: {len(common_patients)} 人")
            print(f"  匹配率: {match_rate:.1f}%")

        if report.get_total_issues() > 0:
            print(f"\n  === 问题详情 ===")
            for category, issues in [("医嘱", order_issues), ("病历", emr_issues), ("交叉", cross_issues)]:
                if issues:
                    print(f"\n  [{category}]")
                    for issue in issues:
                        print(f"    - [{issue.severity.upper()}] {issue.description} ({issue.affected_count}条)")

    return report


def quality_report_to_markdown(report: QualityReport) -> str:
    """
    将质量报告转换为 Markdown 格式

    Args:
        report: QualityReport 对象

    Returns:
        Markdown 格式字符串
    """
    lines = [
        "# 数据质量报告",
        "",
        f"**生成时间**: {report.timestamp.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## 基本统计",
        "",
        f"| 指标 | 值 |",
        f"|------|-----|",
        f"| 医嘱记录 | {report.total_orders} |",
        f"| 病历记录 | {report.total_emr_records} |",
        f"| 涉及患者 | {report.total_patients} |",
        f"| 数据问题 | {report.get_total_issues()} |",
        f"| 高危问题 | {report.get_high_severity_issues()} |",
        "",
        "## 患者覆盖",
        "",
    ]

    if report.order_patient_ids or report.emr_patient_ids:
        match_rate = len(report.common_patient_ids) / max(len(report.order_patient_ids), len(report.emr_patient_ids)) * 100
        lines.extend([
            f"| 指标 | 值 |",
            f"|------|-----|",
            f"| 医嘱患者 | {len(report.order_patient_ids)} |",
            f"| 病历患者 | {len(report.emr_patient_ids)} |",
            f"| 重叠患者 | {len(report.common_patient_ids)} |",
            f"| 匹配率 | {match_rate:.1f}% |",
            "",
        ])

        if report.orders_only_patients:
            lines.append(f"**仅在医嘱中出现**: {len(report.orders_only_patients)} 人")
            lines.append(f"示例: {', '.join(list(report.orders_only_patients)[:5])}")
            lines.append("")

        if report.emr_only_patients:
            lines.append(f"**仅在病历中出现**: {len(report.emr_only_patients)} 人")
            lines.append(f"示例: {', '.join(list(report.emr_only_patients)[:5])}")
            lines.append("")

    # 问题汇总
    all_issues = report.order_issues + report.emr_issues + report.cross_reference_issues
    if all_issues:
        lines.extend(["", "## 问题汇总", ""])

        high_issues = [i for i in all_issues if i.severity == "high"]
        medium_issues = [i for i in all_issues if i.severity == "medium"]
        low_issues = [i for i in all_issues if i.severity == "low"]

        if high_issues:
            lines.extend(["", "### 高危问题", ""])
            for issue in high_issues:
                lines.append(f"- **[{issue.category.upper()}]** {issue.description} (影响 {issue.affected_count} 条)")
                if issue.sample_patient_ids:
                    lines.append(f"  - 患者示例: {', '.join(issue.sample_patient_ids[:3])}")

        if medium_issues:
            lines.extend(["", "### 中危问题", ""])
            for issue in medium_issues:
                lines.append(f"- **[{issue.category.upper()}]** {issue.description} (影响 {issue.affected_count} 条)")

        if low_issues:
            lines.extend(["", "### 低危问题", ""])
            for issue in low_issues:
                lines.append(f"- **[{issue.category.upper()}]** {issue.description} (影响 {issue.affected_count} 条)")

    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    # 测试代码
    import sys
    import os

    # 尝试加载示例数据
    sys.path.insert(0, os.path.dirname(__file__))
    from order_loader import load_orders
    from emr_loader import load_emr

    orders_file = os.path.join(os.path.dirname(__file__), "..", "data", "sample_orders.csv")
    emr_file = os.path.join(os.path.dirname(__file__), "..", "data", "sample_emr.csv")

    if os.path.exists(orders_file) and os.path.exists(emr_file):
        print("加载示例数据...")
        orders = load_orders(orders_file)
        emr_records = load_emr(emr_file)

        print(f"医嘱: {len(orders)} 条")
        print(f"病历: {len(emr_records)} 条")

        print("\n生成数据质量报告...")
        report = generate_quality_report(orders, emr_records, verbose=True)

        print("\n\nMarkdown 格式报告:")
        print("-" * 60)
        print(quality_report_to_markdown(report))
    else:
        print("示例文件不存在")
        sys.exit(1)