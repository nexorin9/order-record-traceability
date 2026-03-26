#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
医嘱-病历双向溯源验证器 - CLI 入口

双向验证医嘱与病历文书的一致性：给定患者和时间范围，
自动发现「医嘱说X，病历说Y」类型的跨系统语义矛盾，
输出矛盾清单和溯源路径，帮助减少医疗差错。

用法:
    python main.py --orders data/sample_orders.csv --emr data/sample_emr.csv --output output/

参数:
    --orders      医嘱数据文件路径（CSV 或 Excel）
    --emr         病历数据文件路径（CSV 或 Excel）
    --output      输出目录路径（默认: output/）
    --config      配置文件路径（可选，默认使用内置配置）
    --no-viz      跳过可视化图表生成
    --verbose     显示详细输出
"""

import argparse
import os
import sys
import json
from datetime import datetime
from typing import Optional

from tqdm import tqdm

# 版本信息
__version__ = "1.0.0"
__author__ = "医嘱-病历双向溯源验证器"

# 导入核心模块
from src.order_loader import load_orders
from src.emr_loader import load_emr
from src.config import load_config
from src.event_extractor import extract_all_events, events_to_dataframe
from src.matching_engine import batch_match_order_to_emr, batch_match_emr_to_order, match_results_to_dataframe
from src.contradiction_detector import (
    detect_all_contradictions,
    contradictions_to_dataframe,
    generate_contradiction_summary,
    classify_contradiction_severity,
)
from src.report_generator import (
    to_markdown,
    to_dataframe,
    generate_summary_report,
    calculate_risk_score,
    dept_report_to_markdown,
    dept_report_to_dataframe,
)
from src.visualizer import generate_all_visualizations
from src.llm_explainer import (
    check_api_key,
    batch_explain_contradictions,
    add_explanations_to_contradictions,
)
from src.data_quality import (
    generate_quality_report,
    quality_report_to_markdown,
)


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        prog="order-record-traceability",
        description="医嘱-病历双向溯源验证器 - 双向验证医嘱与病历文书的一致性",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s --orders data/orders.csv --emr data/emr.csv --output output/
  %(prog)s --orders data/orders.csv --emr data/emr.csv --config config.yaml --verbose
  %(prog)s --orders data/orders.xlsx --emr data/emr.xlsx --output report/ --no-viz
        """
    )

    parser.add_argument(
        "--orders",
        required=True,
        help="医嘱数据文件路径（CSV 或 Excel）"
    )

    parser.add_argument(
        "--emr",
        required=True,
        help="病历数据文件路径（CSV 或 Excel）"
    )

    parser.add_argument(
        "--output",
        default="output/",
        help="输出目录路径（默认: output/）"
    )

    parser.add_argument(
        "--config",
        default=None,
        help="配置文件路径（可选，默认使用内置配置）"
    )

    parser.add_argument(
        "--no-viz",
        action="store_true",
        help="跳过可视化图表生成"
    )

    parser.add_argument(
        "--llm-explain",
        action="store_true",
        help="使用 LLM 生成矛盾的自然语言解释（需要配置 ANTHROPIC_API_KEY）"
    )

    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="显示详细输出"
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}"
    )

    return parser.parse_args()


def print_section(title: str, verbose: bool = False):
    """打印分节标题"""
    if verbose:
        print(f"\n{'=' * 60}")
        print(f"  {title}")
        print(f"{'=' * 60}")


def print_step(step: str, verbose: bool = False):
    """打印步骤信息"""
    if verbose:
        print(f"\n>>> {step}...")


def main():
    """主函数"""
    args = parse_args()
    verbose = args.verbose

    print(f"""
╔══════════════════════════════════════════════════════════════╗
║          医嘱-病历双向溯源验证器 v{__version__}                      ║
║   Order-Record Traceability Verifier                        ║
╚══════════════════════════════════════════════════════════════╝
    """)

    # 创建输出目录
    output_dir = args.output
    os.makedirs(output_dir, exist_ok=True)
    print(f"[INFO] 输出目录: {output_dir}")

    # ========== 步骤1: 加载配置 ==========
    print_step("加载配置", verbose)
    config = load_config(args.config)
    if verbose:
        print(f"  - 匹配时间窗口: {config.get('matching', {}).get('time_window_hours', 24)} 小时")
        print(f"  - 严重程度配置: {config.get('severity', {})}")

    # ========== 步骤2: 加载医嘱数据 ==========
    print_step("加载医嘱数据", verbose)
    if not os.path.exists(args.orders):
        print(f"[ERROR] 医嘱文件不存在: {args.orders}")
        sys.exit(1)

    print(f"  读取文件: {args.orders}")
    orders = load_orders(args.orders)
    print(f"  -> 成功加载 {len(orders)} 条医嘱记录")

    # ========== 步骤3: 加载病历数据 ==========
    print_step("加载病历数据", verbose)
    if not os.path.exists(args.emr):
        print(f"[ERROR] 病历文件不存在: {args.emr}")
        sys.exit(1)

    print(f"  读取文件: {args.emr}")
    emr_records = load_emr(args.emr)
    print(f"  -> 成功加载 {len(emr_records)} 条病历记录")

    # ========== 步骤4: 数据质量检查 ==========
    print_step("数据质量检查", verbose)
    quality_report = generate_quality_report(orders, emr_records, verbose=verbose)
    print(f"  数据质量检查完成: {quality_report.get_total_issues()} 个问题")
    if quality_report.get_high_severity_issues() > 0:
        print(f"  [WARNING] 高危问题: {quality_report.get_high_severity_issues()} 个")

    # ========== 步骤5: 提取事件 ==========
    print_step("提取关键事件", verbose)
    print("  正在从医嘱和病历中提取关键事件...")

    with tqdm(total=len(orders) + len(emr_records), desc="  事件提取", disable=not verbose) as pbar:
        all_events = extract_all_events(orders, emr_records, config)
        pbar.update(len(orders) + len(emr_records))

    print(f"  -> 共提取 {len(all_events)} 个关键事件")

    # ========== 步骤6: 双向匹配 ==========
    print_step("执行双向匹配", verbose)
    print("  正在进行医嘱→病历匹配...")

    with tqdm(total=len(orders), desc="  Order→EMR", disable=not verbose) as pbar:
        order_to_emr_results = batch_match_order_to_emr(orders, emr_records, config)
        pbar.update(len(orders))

    print(f"  -> Order→EMR 匹配: {len(order_to_emr_results)} 条结果")

    print("  正在进行病历→医嘱匹配...")

    with tqdm(total=len(emr_records), desc="  EMR→Order", disable=not verbose) as pbar:
        emr_to_order_results = batch_match_emr_to_order(emr_records, orders, config)
        pbar.update(len(emr_records))

    print(f"  -> EMR→Order 匹配: {len(emr_to_order_results)} 条结果")

    # ========== 步骤7: 矛盾检测 ==========
    print_step("检测语义矛盾", verbose)
    print("  正在分析医嘱与病历之间的语义矛盾...")

    contradictions = detect_all_contradictions(orders, emr_records, config)
    print(f"  -> 检测到 {len(contradictions)} 个矛盾")

    # 按严重程度分类
    classified = classify_contradiction_severity(contradictions)
    high_count = len(classified.get("high", []))
    medium_count = len(classified.get("medium", []))
    low_count = len(classified.get("low", []))

    if high_count > 0:
        print(f"     [高危] {high_count} 个")
    if medium_count > 0:
        print(f"     [中危] {medium_count} 个")
    if low_count > 0:
        print(f"     [低危] {low_count} 个")

    # ========== 步骤7.5: LLM 辅助解释 ==========
    if args.llm_explain and contradictions:
        print_step("生成 LLM 质控建议", verbose)
        if check_api_key():
            print("  正在调用 LLM 生成矛盾解释...")
            explanations = batch_explain_contradictions(
                contradictions,
                batch_size=5,
                delay_between_batches=1.0,
            )
            contradictions = add_explanations_to_contradictions(contradictions, explanations)
            success_count = sum(1 for e in explanations if e.success)
            print(f"  -> LLM 解释完成: {success_count}/{len(explanations)} 条成功")
        else:
            print("  [WARNING] 未配置 ANTHROPIC_API_KEY，跳过 LLM 解释")
            print("  -> 如需 LLM 解释，请设置环境变量: export ANTHROPIC_API_KEY=your_key")

    # ========== 步骤8: 生成报告 ==========
    print_step("生成分析报告", verbose)

    # 8.1 Markdown 报告
    md_report = to_markdown(
        contradictions,
        orders,
        emr_records,
        title="医嘱-病历矛盾检测报告"
    )
    md_path = os.path.join(output_dir, "contradiction_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_report)
    print(f"  -> Markdown 报告: {md_path}")

    # 8.2 DataFrame 导出
    contradiction_df, trace_df, summary_df = to_dataframe(contradictions, orders, emr_records)

    # 保存矛盾详情 CSV
    if not contradiction_df.empty:
        contradiction_csv_path = os.path.join(output_dir, "contradictions.csv")
        contradiction_df.to_csv(contradiction_csv_path, index=False, encoding="utf-8-sig")
        print(f"  -> 矛盾数据 CSV: {contradiction_csv_path}")

    # 保存溯源路径 CSV
    if not trace_df.empty:
        trace_csv_path = os.path.join(output_dir, "trace_paths.csv")
        trace_df.to_csv(trace_csv_path, index=False, encoding="utf-8-sig")
        print(f"  -> 溯源路径 CSV: {trace_csv_path}")

    # 保存统计摘要
    summary_json_path = os.path.join(output_dir, "summary.json")
    header, stats = generate_summary_report(contradictions, orders, emr_records)
    summary_data = {
        "report_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_contradictions": stats.get("total", 0),
        "risk_score": stats.get("risk_score", 0.0),
        "by_type": stats.get("by_type", {}),
        "by_severity": stats.get("by_severity", {}),
        "high_risk_patients": stats.get("high_risk_patients", []),
        "patient_risk_scores": stats.get("patient_risk_scores", {}),
        "total_orders": len(orders),
        "total_emr_records": len(emr_records),
    }
    with open(summary_json_path, "w", encoding="utf-8") as f:
        json.dump(summary_data, f, ensure_ascii=False, indent=2)
    print(f"  -> 统计摘要 JSON: {summary_json_path}")

    # 保存数据质量报告
    quality_markdown = quality_report_to_markdown(quality_report)
    quality_md_path = os.path.join(output_dir, "quality_report.md")
    with open(quality_md_path, "w", encoding="utf-8") as f:
        f.write(quality_markdown)
    print(f"  -> 数据质量报告: {quality_md_path}")

    # 8.6 科室聚合报告
    print_step("生成科室聚合报告", verbose)
    dept_markdown = dept_report_to_markdown(
        contradictions,
        orders,
        emr_records,
        title="科室矛盾聚合报告"
    )
    dept_md_path = os.path.join(output_dir, "dept_report.md")
    with open(dept_md_path, "w", encoding="utf-8") as f:
        f.write(dept_markdown)
    print(f"  -> 科室聚合报告: {dept_md_path}")

    # 保存科室报告 CSV
    dept_df = dept_report_to_dataframe(contradictions, orders, emr_records)
    if not dept_df.empty:
        dept_csv_path = os.path.join(output_dir, "dept_report.csv")
        dept_df.to_csv(dept_csv_path, index=False, encoding="utf-8-sig")
        print(f"  -> 科室报告 CSV: {dept_csv_path}")

    # ========== 步骤9: 生成可视化 ==========
    if not args.no_viz:
        print_step("生成可视化图表", verbose)
        print("  正在生成可视化图表...")

        viz_output_dir = os.path.join(output_dir, "visualizations")
        viz_results = generate_all_visualizations(contradictions, orders, emr_records, viz_output_dir)

        print(f"  -> 图表目录: {viz_output_dir}")
        if verbose:
            for key, value in viz_results.items():
                if isinstance(value, dict):
                    print(f"     {key}: {len(value)} 个文件")
                else:
                    print(f"     {key}: {os.path.basename(value)}")

    # ========== 完成 ==========
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║                        分析完成                              ║
╠══════════════════════════════════════════════════════════════╣
║  总矛盾数: {len(contradictions):>6}                                       ║
║  风险评分: {calculate_risk_score(contradictions):>6.1f}                                       ║
║  输出目录: {output_dir:<46} ║
╚══════════════════════════════════════════════════════════════╝
    """)

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[INFO] 用户中断操作")
        sys.exit(130)
    except Exception as e:
        print(f"\n[ERROR] 程序异常退出: {e}")
        if "--verbose" in sys.argv or "-v" in sys.argv:
            import traceback
            traceback.print_exc()
        sys.exit(1)
