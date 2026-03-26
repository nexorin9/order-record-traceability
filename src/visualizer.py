"""可视化模块 - 生成矛盾分布热力图、风险趋势图、溯源路径图和事件时间线"""

import os
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import pandas as pd
import numpy as np

# 设置中文字体支持
def _setup_chinese_font():
    """配置 matplotlib 中文字体"""
    # 尝试设置中文字体
    font_list = ['SimHei', 'Microsoft YaHei', 'WenQuanYi Micro Hei', 'Noto Sans CJK SC',
                 'Source Han Sans CN', 'PingFang SC', 'STHeiti', 'DejaVu Sans']
    for font in font_list:
        try:
            matplotlib.rcParams['font.sans-serif'] = [font]
            matplotlib.rcParams['axes.unicode_minus'] = False
            break
        except:
            continue

_setup_chinese_font()

# 矛盾类型中文名称
CONTRADICTION_TYPE_NAMES = {
    "discharge": "出院矛盾",
    "surgery": "手术矛盾",
    "transfer": "转科矛盾",
    "death": "死亡矛盾",
}

# 事件类型中文名称
EVENT_TYPE_NAMES = {
    "discharge": "出院",
    "surgery": "手术",
    "transfer": "转科",
    "death": "死亡",
    "consultation": "会诊",
    "rescue": "抢救",
}

# 严重程度中文名称
SEVERITY_NAMES = {
    "high": "高危",
    "medium": "中危",
    "low": "低危",
}

# 严重程度颜色
SEVERITY_COLORS = {
    "high": "#DC2626",    # 红色
    "medium": "#F59E0B",  # 橙色
    "low": "#10B981",     # 绿色
}


def plot_contradiction_heatmap(
    contradictions: List['Contradiction'],
    order_records: List['OrderRecord'],
    emr_records: List['EMRRecord'],
    output_path: Optional[str] = None,
    figsize: Tuple[int, int] = (12, 8),
) -> str:
    """
    按科室×事件类型展示矛盾分布热力图

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        output_path: 输出文件路径（可选）
        figsize: 图形尺寸

    Returns:
        保存的文件路径或临时文件路径
    """
    if not contradictions:
        # 创建空图
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, "无矛盾数据", ha='center', va='center', fontsize=16)
        ax.axis('off')
        output = output_path or "contradiction_heatmap.png"
        fig.savefig(output, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return output

    # 构建科室-事件类型矩阵
    # 首先收集所有科室
    dept_set = set()
    for order in order_records:
        if order.dept:
            dept_set.add(order.dept)
    for emr in emr_records:
        if emr.dept:
            dept_set.add(emr.dept)
    for c in contradictions:
        if c.order_record and c.order_record.dept:
            dept_set.add(c.order_record.dept)
        if c.emr_record and c.emr_record.dept:
            dept_set.add(c.emr_record.dept)

    depts = sorted(list(dept_set)) if dept_set else ["未知科室"]
    event_types = list(EVENT_TYPE_NAMES.keys())

    # 创建矩阵
    matrix = np.zeros((len(event_types), len(depts)))

    # 填充矩阵
    for c in contradictions:
        event_type = c.event_type
        # 获取科室信息
        dept = None
        if c.order_record and c.order_record.dept:
            dept = c.order_record.dept
        elif c.emr_record and c.emr_record.dept:
            dept = c.emr_record.dept
        else:
            dept = "未知科室"

        if event_type in EVENT_TYPE_NAMES and dept in depts:
            row_idx = event_types.index(event_type)
            col_idx = depts.index(dept)
            matrix[row_idx, col_idx] += 1

    # 创建热力图
    fig, ax = plt.subplots(figsize=figsize)

    # 使用数值颜色映射
    cmap = plt.cm.YlOrRd
    im = ax.imshow(matrix, cmap=cmap, aspect='auto')

    # 设置坐标轴
    ax.set_xticks(np.arange(len(depts)))
    ax.set_yticks(np.arange(len(event_types)))
    ax.set_xticklabels(depts, rotation=45, ha='right')
    ax.set_yticklabels([EVENT_TYPE_NAMES.get(et, et) for et in event_types])

    # 在格子中显示数值
    for i in range(len(event_types)):
        for j in range(len(depts)):
            value = int(matrix[i, j])
            color = "white" if value > matrix.max() / 2 else "black"
            ax.text(j, i, str(value), ha='center', va='center', color=color, fontsize=10)

    # 添加颜色条
    cbar = ax.figure.colorbar(im, ax=ax)
    cbar.set_label('矛盾数量', fontsize=12)

    # 标题和标签
    ax.set_title('矛盾分布热力图（按科室 × 事件类型）', fontsize=14, pad=20)
    ax.set_xlabel('科室', fontsize=12)
    ax.set_ylabel('事件类型', fontsize=12)

    plt.tight_layout()

    # 保存
    output = output_path or "contradiction_heatmap.png"
    fig.savefig(output, dpi=150, bbox_inches='tight')
    plt.close(fig)

    return output


def plot_risk_trend(
    contradictions: List['Contradiction'],
    order_records: List['OrderRecord'],
    emr_records: List['EMRRecord'],
    output_path: Optional[str] = None,
    figsize: Tuple[int, int] = (12, 6),
) -> str:
    """
    按月展示矛盾风险趋势

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        output_path: 输出文件路径（可选）
        figsize: 图形尺寸

    Returns:
        保存的文件路径或临时文件路径
    """
    if not contradictions:
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, "无矛盾数据", ha='center', va='center', fontsize=16)
        ax.axis('off')
        output = output_path or "risk_trend.png"
        fig.savefig(output, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return output

    # 按月统计矛盾数量和风险评分
    monthly_data = {}

    for c in contradictions:
        # 使用医嘱时间或病历时间来确定月份
        timestamp = c.order_time or c.emr_time or c.timestamp
        if timestamp:
            month_key = timestamp.strftime('%Y-%m')
            if month_key not in monthly_data:
                monthly_data[month_key] = {
                    'total': 0,
                    'high': 0,
                    'medium': 0,
                    'low': 0,
                    'risk_score': 0.0
                }

            monthly_data[month_key]['total'] += 1
            severity_weight = {"high": 3.0, "medium": 2.0, "low": 1.0}.get(c.severity, 1.0)
            monthly_data[month_key][c.severity] += 1
            monthly_data[month_key]['risk_score'] += severity_weight

    # 排序月份
    sorted_months = sorted(monthly_data.keys())

    if not sorted_months:
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, "无法解析矛盾时间", ha='center', va='center', fontsize=16)
        ax.axis('off')
        output = output_path or "risk_trend.png"
        fig.savefig(output, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return output

    # 准备绘图数据
    months = sorted_months
    total_counts = [monthly_data[m]['total'] for m in months]
    high_counts = [monthly_data[m]['high'] for m in months]
    medium_counts = [monthly_data[m]['medium'] for m in months]
    low_counts = [monthly_data[m]['low'] for m in months]
    risk_scores = [monthly_data[m]['risk_score'] for m in months]

    # 创建双Y轴图表
    fig, ax1 = plt.subplots(figsize=figsize)

    # 柱状图 - 矛盾数量
    x = np.arange(len(months))
    width = 0.6

    bars1 = ax1.bar(x, total_counts, width, label='总矛盾数',
                    color='#3B82F6', alpha=0.8)

    # 叠加柱状图显示严重程度分布
    bottom = np.zeros(len(months))
    for severity, counts, color in [('high', high_counts, SEVERITY_COLORS['high']),
                                     ('medium', medium_counts, SEVERITY_COLORS['medium']),
                                     ('low', low_counts, SEVERITY_COLORS['low'])]:
        ax1.bar(x, counts, width, bottom=bottom, label=f'{SEVERITY_NAMES[severity]}',
               color=color, alpha=0.9)
        bottom += np.array(counts)

    ax1.set_xlabel('月份', fontsize=12)
    ax1.set_ylabel('矛盾数量', fontsize=12, color='#3B82F6')
    ax1.tick_params(axis='y', labelcolor='#3B82F6')
    ax1.set_xticks(x)
    ax1.set_xticklabels(months, rotation=45, ha='right')

    # 折线图 - 风险评分
    ax2 = ax1.twinx()
    line1, = ax2.plot(x, risk_scores, 'o-', color='#EF4444', linewidth=2,
                       markersize=8, label='风险评分')
    ax2.set_ylabel('风险评分', fontsize=12, color='#EF4444')
    ax2.tick_params(axis='y', labelcolor='#EF4444')

    # 合并图例
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + [line1], labels1 + ['风险评分'], loc='upper left', fontsize=9)

    ax1.set_title('矛盾风险趋势图（月度统计）', fontsize=14, pad=20)

    plt.tight_layout()

    output = output_path or "risk_trend.png"
    fig.savefig(output, dpi=150, bbox_inches='tight')
    plt.close(fig)

    return output


def plot_trace_path(
    contradiction: 'Contradiction',
    order_records: List['OrderRecord'],
    emr_records: List['EMRRecord'],
    output_path: Optional[str] = None,
    format: str = "mermaid",
) -> str:
    """
    为单个患者生成溯源路径图

    Args:
        contradiction: 矛盾对象
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        output_path: 输出文件路径（可选）
        format: 输出格式，"mermaid" 或 "matplotlib"

    Returns:
        保存的文件路径或临时文件路径
    """
    patient_id = contradiction.patient_id

    if format == "mermaid":
        # 生成 Mermaid 格式的流程图
        mermaid_lines = ["flowchart TB"]

        # 定义节点样式
        mermaid_lines.append(f'    Patient["👤 患者: {patient_id}"]')
        mermaid_lines.append(f'    Contradiction["⚠️ {CONTRADICTION_TYPE_NAMES.get(contradiction.contradiction_type, contradiction.contradiction_type)}"]')
        mermaid_lines.append(f'    Severity["🔴 严重程度: {SEVERITY_NAMES.get(contradiction.severity, contradiction.severity)}"]')

        # 医嘱节点
        order_content = contradiction.order_desc[:30] + "..." if len(contradiction.order_desc) > 30 else contradiction.order_desc
        order_time = contradiction.order_time.strftime('%Y-%m-%d %H:%M') if contradiction.order_time else "未知"
        mermaid_lines.append(f'    OrderNode["📋 医嘱\n{order_content}\n时间: {order_time}"]')

        # 病历节点
        emr_content = contradiction.emr_desc[:30] + "..." if len(contradiction.emr_desc) > 30 else contradiction.emr_desc
        emr_time = contradiction.emr_time.strftime('%Y-%m-%d %H:%M') if contradiction.emr_time else "未知"
        mermaid_lines.append(f'    EMRNode["📄 病历\n{emr_content}\n时间: {emr_time}"]')

        # 添加描述节点
        desc_text = contradiction.description[:40] + "..." if len(contradiction.description) > 40 else contradiction.description
        mermaid_lines.append(f'    DescNode["💬 {desc_text}"]')

        # 定义连接
        mermaid_lines.append(f'    Patient --> Contradiction')
        mermaid_lines.append(f'    Contradiction --> Severity')
        mermaid_lines.append(f'    Contradiction --> OrderNode')
        mermaid_lines.append(f'    Contradiction --> EMRNode')
        mermaid_lines.append(f'    OrderNode --> EMRNode')
        mermaid_lines.append(f'    EMRNode --> DescNode')

        mermaid_output = "\n".join(mermaid_lines)

        # 保存到文件
        output = output_path or f"trace_path_{patient_id}.mmd"
        with open(output, 'w', encoding='utf-8') as f:
            f.write(mermaid_output)

        return output

    else:
        # 使用 matplotlib 绘制溯源路径图
        fig, ax = plt.subplots(figsize=(12, 8))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.axis('off')

        # 标题
        ax.text(5, 9.5, f'患者 {patient_id} 溯源路径', ha='center', va='center',
               fontsize=16, fontweight='bold')

        # 矛盾信息框
        contradiction_text = (
            f"矛盾类型: {CONTRADICTION_TYPE_NAMES.get(contradiction.contradiction_type, contradiction.contradiction_type)}\n"
            f"严重程度: {SEVERITY_NAMES.get(contradiction.severity, contradiction.severity)}\n"
            f"描述: {contradiction.description}"
        )
        contradiction_box = mpatches.FancyBboxPatch(
            (3, 6.5), 4, 2, boxstyle="round,pad=0.1",
            facecolor='#FEE2E2', edgecolor='#DC2626', linewidth=2
        )
        ax.add_patch(contradiction_box)
        ax.text(5, 7.5, '⚠️ 矛盾检测', ha='center', va='center', fontsize=12, fontweight='bold')
        ax.text(5, 7.0, contradiction_text, ha='center', va='center', fontsize=9)

        # 医嘱框
        order_time = contradiction.order_time.strftime('%Y-%m-%d %H:%M') if contradiction.order_time else "未知"
        order_box = mpatches.FancyBboxPatch(
            (0.5, 3), 4, 2.5, boxstyle="round,pad=0.1",
            facecolor='#DBEAFE', edgecolor='#3B82F6', linewidth=2
        )
        ax.add_patch(order_box)
        ax.text(2.5, 5.0, '📋 医嘱来源', ha='center', va='center', fontsize=12, fontweight='bold')
        ax.text(2.5, 4.5, f'时间: {order_time}', ha='center', va='center', fontsize=9)
        order_desc = contradiction.order_desc[:50] + "..." if len(contradiction.order_desc) > 50 else contradiction.order_desc
        ax.text(2.5, 3.8, order_desc, ha='center', va='center', fontsize=8, wrap=True)

        # 病历框
        emr_time = contradiction.emr_time.strftime('%Y-%m-%d %H:%M') if contradiction.emr_time else "未知"
        emr_box = mpatches.FancyBboxPatch(
            (5.5, 3), 4, 2.5, boxstyle="round,pad=0.1",
            facecolor='#D1FAE5', edgecolor='#10B981', linewidth=2
        )
        ax.add_patch(emr_box)
        ax.text(7.5, 5.0, '📄 病历来源', ha='center', va='center', fontsize=12, fontweight='bold')
        ax.text(7.5, 4.5, f'时间: {emr_time}', ha='center', va='center', fontsize=9)
        emr_desc = contradiction.emr_desc[:50] + "..." if len(contradiction.emr_desc) > 50 else contradiction.emr_desc
        ax.text(7.5, 3.8, emr_desc, ha='center', va='center', fontsize=8, wrap=True)

        # 箭头
        ax.annotate('', xy=(5.5, 4.25), xytext=(4.5, 4.25),
                   arrowprops=dict(arrowstyle='->', color='#6B7280', lw=2))
        ax.annotate('', xy=(3, 4.25), xytext=(1.5, 7.5),
                   arrowprops=dict(arrowstyle='->', color='#6B7280', lw=2, connectionstyle='arc3,rad=0.2'))
        ax.annotate('', xy=(7, 7.5), xytext=(5, 7.5),
                   arrowprops=dict(arrowstyle='->', color='#6B7280', lw=2))

        # 患者信息
        ax.text(5, 1.5, f'患者ID: {patient_id}', ha='center', va='center', fontsize=12)
        ax.text(5, 1.0, f'矛盾时间: {contradiction.timestamp.strftime("%Y-%m-%d %H:%M:%S")}',
               ha='center', va='center', fontsize=10, color='#6B7280')

        plt.tight_layout()

        output = output_path or f"trace_path_{patient_id}.png"
        fig.savefig(output, dpi=150, bbox_inches='tight')
        plt.close(fig)

        return output


def plot_event_timeline(
    patient_id: str,
    order_records: List['OrderRecord'],
    emr_records: List['EMRRecord'],
    contradictions: Optional[List['Contradiction']] = None,
    output_path: Optional[str] = None,
    figsize: Tuple[int, int] = (14, 8),
) -> str:
    """
    同一患者关键事件时间线（医嘱 vs 病历对齐）

    Args:
        patient_id: 患者ID
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        contradictions: 矛盾列表（可选，用于标记矛盾）
        output_path: 输出文件路径（可选）
        figsize: 图形尺寸

    Returns:
        保存的文件路径或临时文件路径
    """
    # 筛选该患者的数据
    patient_orders = [o for o in order_records if o.patient_id == patient_id]
    patient_emr = [e for e in emr_records if e.patient_id == patient_id]

    if not patient_orders and not patient_emr:
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, f"患者 {patient_id} 无数据", ha='center', va='center', fontsize=16)
        ax.axis('off')
        output = output_path or f"timeline_{patient_id}.png"
        fig.savefig(output, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return output

    # 收集所有事件
    events = []

    for order in patient_orders:
        if order.order_time:
            event_type = None
            for kw in ["出院", "手术", "转科", "死亡", "会诊", "抢救"]:
                if kw in order.content:
                    event_type = kw
                    break
            if not event_type:
                event_type = "其他"
            events.append({
                'time': order.order_time,
                'type': '医嘱',
                'content': order.content[:50] + "..." if len(order.content) > 50 else order.content,
                'source': 'order',
                'dept': order.dept,
                'event_type': event_type,
            })

    for emr in patient_emr:
        if emr.record_time:
            event_type = None
            for kw in ["出院", "手术", "转科", "死亡", "会诊", "抢救"]:
                if kw in emr.content:
                    event_type = kw
                    break
            if not event_type:
                event_type = "其他"
            events.append({
                'time': emr.record_time,
                'type': '病历',
                'content': emr.content[:50] + "..." if len(emr.content) > 50 else emr.content,
                'source': 'emr',
                'dept': emr.dept,
                'event_type': event_type,
            })

    # 按时间排序
    events.sort(key=lambda x: x['time'])

    if not events:
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, f"患者 {patient_id} 无法解析时间", ha='center', va='center', fontsize=16)
        ax.axis('off')
        output = output_path or f"timeline_{patient_id}.png"
        fig.savefig(output, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return output

    # 创建时间线图
    fig, ax = plt.subplots(figsize=figsize)

    # 绘制时间线
    ax.set_xlim(-0.5, len(events) + 0.5)
    ax.set_ylim(-2, 3)

    # 绘制主线
    ax.axhline(y=0, color='#9CA3AF', linewidth=2, zorder=0)

    # 获取矛盾标记
    contradiction_times = set()
    if contradictions:
        for c in contradictions:
            if c.patient_id == patient_id:
                if c.order_time:
                    contradiction_times.add(c.order_time)
                if c.emr_time:
                    contradiction_times.add(c.emr_time)

    # 绘制事件点
    for i, event in enumerate(events):
        is_contradiction = event['time'] in contradiction_times

        # 选择颜色
        if is_contradiction:
            color = '#EF4444'  # 红色表示矛盾
            marker = 'X'
        elif event['source'] == 'order':
            color = '#3B82F6'  # 蓝色表示医嘱
            marker = 'o'
        else:
            color = '#10B981'  # 绿色表示病历
            marker = 's'

        # 绘制事件点
        y_offset = 0.5 if event['source'] == 'order' else -0.5
        ax.scatter(i, y_offset, s=200, c=color, marker=marker, zorder=5, edgecolors='white', linewidths=2)

        # 绘制垂直连接线
        ax.plot([i, i], [0, y_offset], color=color, linewidth=1.5, alpha=0.5, zorder=1)

        # 时间标签
        time_str = event['time'].strftime('%m-%d\n%H:%M')
        ax.text(i, -1.5, time_str, ha='center', va='top', fontsize=8, color='#6B7280')

        # 内容标签
        content_preview = event['content'][:15] + "..." if len(event['content']) > 15 else event['content']
        label_y = 1.2 if event['source'] == 'order' else -1.2
        ax.text(i, label_y, content_preview, ha='center', va='center', fontsize=7,
               rotation=0, wrap=True)

        # 事件类型标签
        event_label = f"{event['event_type']}"
        ax.text(i, 1.8 if event['source'] == 'order' else -1.8, event_label,
               ha='center', va='center', fontsize=8, fontweight='bold',
               color=color)

    # 图例
    order_patch = mpatches.Patch(color='#3B82F6', label='医嘱事件')
    emr_patch = mpatches.Patch(color='#10B981', label='病历事件')
    contradiction_patch = mpatches.Patch(color='#EF4444', label='矛盾标记')
    ax.legend(handles=[order_patch, emr_patch, contradiction_patch],
              loc='upper right', fontsize=10)

    # 设置Y轴
    ax.set_yticks([])
    ax.set_xticks([])

    # 标题
    ax.set_title(f'患者 {patient_id} 关键事件时间线', fontsize=14, fontweight='bold', pad=20)

    # 添加说明
    ax.text(len(events) / 2, -2.3, '上方为医嘱事件，下方为病历事件，红X标记为矛盾时间点',
           ha='center', va='bottom', fontsize=10, color='#6B7280', style='italic')

    plt.tight_layout()

    output = output_path or f"timeline_{patient_id}.png"
    fig.savefig(output, dpi=150, bbox_inches='tight')
    plt.close(fig)

    return output


def plot_dept_heatmap(
    contradictions: List['Contradiction'],
    order_records: List['OrderRecord'],
    emr_records: List['EMRRecord'],
    output_path: Optional[str] = None,
    figsize: Tuple[int, int] = (14, 6),
) -> str:
    """
    科室矛盾热力图 - 按科室统计矛盾数量和严重程度

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        output_path: 输出文件路径（可选）
        figsize: 图形尺寸

    Returns:
        保存的文件路径或临时文件路径
    """
    if not contradictions:
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, "无矛盾数据", ha='center', va='center', fontsize=16)
        ax.axis('off')
        output = output_path or "dept_heatmap.png"
        fig.savefig(output, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return output

    # 收集所有科室
    dept_data = {}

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
                'high': 0,
                'medium': 0,
                'low': 0,
                'risk_score': 0.0
            }

        dept_data[dept]['total'] += 1
        weight = {"high": 3.0, "medium": 2.0, "low": 1.0}.get(c.severity, 1.0)
        dept_data[dept][c.severity] += 1
        dept_data[dept]['risk_score'] += weight

    # 按总矛盾数排序
    sorted_depts = sorted(dept_data.keys(), key=lambda x: dept_data[x]['total'], reverse=True)

    # 创建图表
    fig, axes = plt.subplots(1, 2, figsize=figsize)

    # 左图：科室矛盾数量柱状图
    ax1 = axes[0]
    depts = sorted_depts
    totals = [dept_data[d]['total'] for d in depts]
    high_vals = [dept_data[d]['high'] for d in depts]
    medium_vals = [dept_data[d]['medium'] for d in depts]
    low_vals = [dept_data[d]['low'] for d in depts]

    x = np.arange(len(depts))
    width = 0.6

    ax1.bar(x, totals, width, label='总矛盾数', color='#3B82F6', alpha=0.8)

    # 堆叠严重程度
    bottom = np.zeros(len(depts))
    for severity, vals, color in [('high', high_vals, SEVERITY_COLORS['high']),
                                   ('medium', medium_vals, SEVERITY_COLORS['medium']),
                                   ('low', low_vals, SEVERITY_COLORS['low'])]:
        ax1.bar(x, vals, width, bottom=bottom, label=SEVERITY_NAMES[severity],
               color=color, alpha=0.9)
        bottom += np.array(vals)

    ax1.set_xlabel('科室', fontsize=12)
    ax1.set_ylabel('矛盾数量', fontsize=12)
    ax1.set_title('各科室矛盾数量统计', fontsize=12, fontweight='bold')
    ax1.set_xticks(x)
    ax1.set_xticklabels(depts, rotation=45, ha='right', fontsize=9)
    ax1.legend(loc='upper right', fontsize=8)

    # 右图：科室风险评分
    ax2 = axes[1]
    risk_scores = [dept_data[d]['risk_score'] for d in depts]

    colors = [SEVERITY_COLORS['high'] if s >= 6 else SEVERITY_COLORS['medium'] if s >= 3 else SEVERITY_COLORS['low']
              for s in risk_scores]

    bars = ax2.barh(x, risk_scores, color=colors, alpha=0.8)
    ax2.set_yticks(x)
    ax2.set_yticklabels(depts, fontsize=9)
    ax2.set_xlabel('风险评分', fontsize=12)
    ax2.set_title('各科室风险评分排名', fontsize=12, fontweight='bold')

    # 添加数值标签
    for bar, score in zip(bars, risk_scores):
        ax2.text(bar.get_width() + 0.1, bar.get_y() + bar.get_height()/2,
                f'{score:.1f}', va='center', fontsize=9)

    plt.tight_layout()

    output = output_path or "dept_heatmap.png"
    fig.savefig(output, dpi=150, bbox_inches='tight')
    plt.close(fig)

    return output


def generate_all_visualizations(
    contradictions: List['Contradiction'],
    order_records: List['OrderRecord'],
    emr_records: List['EMRRecord'],
    output_dir: str,
) -> Dict[str, str]:
    """
    生成所有可视化图表

    Args:
        contradictions: 矛盾列表
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        output_dir: 输出目录

    Returns:
        {图表名称: 文件路径} 字典
    """
    os.makedirs(output_dir, exist_ok=True)

    results = {}

    # 1. 矛盾分布热力图
    heatmap_path = os.path.join(output_dir, "contradiction_heatmap.png")
    results['heatmap'] = plot_contradiction_heatmap(
        contradictions, order_records, emr_records, heatmap_path
    )

    # 2. 风险趋势图
    trend_path = os.path.join(output_dir, "risk_trend.png")
    results['trend'] = plot_risk_trend(
        contradictions, order_records, emr_records, trend_path
    )

    # 3. 科室热力图
    dept_path = os.path.join(output_dir, "dept_heatmap.png")
    results['dept_heatmap'] = plot_dept_heatmap(
        contradictions, order_records, emr_records, dept_path
    )

    # 4. 每个患者的溯源路径图
    patient_ids = set(c.patient_id for c in contradictions)
    trace_paths = {}
    for pid in patient_ids:
        pid_contradictions = [c for c in contradictions if c.patient_id == pid]
        if pid_contradictions:
            # 使用第一个矛盾生成溯源路径
            trace_path = os.path.join(output_dir, f"trace_path_{pid}.mmd")
            trace_paths[pid] = plot_trace_path(
                pid_contradictions[0], order_records, emr_records,
                trace_path, format="mermaid"
            )
    results['trace_paths'] = trace_paths

    # 5. 每个患者的事件时间线
    all_patient_ids = set()
    for order in order_records:
        all_patient_ids.add(order.patient_id)
    for emr in emr_records:
        all_patient_ids.add(emr.patient_id)

    timelines = {}
    for pid in all_patient_ids:
        timeline_path = os.path.join(output_dir, f"timeline_{pid}.png")
        timelines[pid] = plot_event_timeline(
            pid, order_records, emr_records, contradictions,
            timeline_path
        )
    results['timelines'] = timelines

    return results


if __name__ == "__main__":
    import os
    from src.order_loader import load_orders
    from src.emr_loader import load_emr
    from src.contradiction_detector import detect_all_contradictions

    print("=" * 60)
    print("可视化模块测试")
    print("=" * 60)

    # 加载示例数据
    data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    orders_file = os.path.join(data_dir, "sample_orders.csv")
    emr_file = os.path.join(data_dir, "sample_emr.csv")

    orders = load_orders(orders_file)
    emr_records = load_emr(emr_file)

    print(f"\n加载医嘱记录: {len(orders)} 条")
    print(f"加载病历记录: {len(emr_records)} 条")

    # 检测矛盾
    contradictions = detect_all_contradictions(orders, emr_records)
    print(f"检测到矛盾: {len(contradictions)} 条")

    # 创建输出目录
    output_dir = os.path.join(os.path.dirname(__file__), "..", "output", "visualizations")
    os.makedirs(output_dir, exist_ok=True)

    # 测试各个可视化函数
    print("\n【测试1】矛盾分布热力图:")
    heatmap_path = plot_contradiction_heatmap(contradictions, orders, emr_records)
    print(f"  保存至: {heatmap_path}")

    print("\n【测试2】风险趋势图:")
    trend_path = plot_risk_trend(contradictions, orders, emr_records)
    print(f"  保存至: {trend_path}")

    if contradictions:
        print("\n【测试3】溯源路径图 (Mermaid):")
        trace_path = plot_trace_path(contradictions[0], orders, emr_records, format="mermaid")
        print(f"  保存至: {trace_path}")

        print("\n【测试4】溯源路径图 (Matplotlib):")
        trace_path_png = plot_trace_path(contradictions[0], orders, emr_records, format="matplotlib")
        print(f"  保存至: {trace_path_png}")

    print("\n【测试5】患者事件时间线:")
    if orders:
        sample_patient = orders[0].patient_id
        timeline_path = plot_event_timeline(sample_patient, orders, emr_records, contradictions)
        print(f"  患者 {sample_patient} 时间线保存至: {timeline_path}")

    print("\n【测试6】科室矛盾热力图:")
    dept_path = plot_dept_heatmap(contradictions, orders, emr_records)
    print(f"  保存至: {dept_path}")

    print("\n【测试7】生成所有可视化:")
    all_results = generate_all_visualizations(contradictions, orders, emr_records, output_dir)
    print(f"  生成 {len(all_results)} 类图表")
    for key, value in all_results.items():
        if isinstance(value, dict):
            print(f"    {key}: {len(value)} 个文件")
        else:
            print(f"    {key}: {value}")

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)