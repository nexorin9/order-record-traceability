"""关键事件结构化提取模块 - 从医嘱和病历文本中提取关键事件"""

from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Dict, List, Optional, Tuple, Any

from src.config import (
    EventType,
    DEFAULT_KEYWORDS,
    EVENT_PRIORITY,
    load_config,
    map_keyword_to_event_type,
    get_event_priority,
    get_severity,
)


@dataclass
class ExtractedEvent:
    """提取的事件数据类"""
    event_type: str  # 事件类型，如 discharge, surgery, transfer 等
    event_time: datetime  # 事件发生时间
    source_text: str  # 来源文本
    source_type: str  # 来源类型：'order' 或 'emr'
    patient_id: Optional[str] = None  # 患者ID
    matched_keywords: List[str] = field(default_factory=list)  # 匹配的关键词列表
    priority: int = 0  # 事件优先级
    severity: str = "low"  # 严重程度

    def to_dict(self) -> Dict:
        """转换为字典格式"""
        return {
            "event_type": self.event_type,
            "event_time": self.event_time.strftime("%Y-%m-%d %H:%M:%S") if self.event_time else None,
            "source_text": self.source_text,
            "source_type": self.source_type,
            "patient_id": self.patient_id,
            "matched_keywords": self.matched_keywords,
            "priority": self.priority,
            "severity": self.severity,
        }


def _parse_event_time(time_str: Any, base_time: Optional[datetime] = None) -> Optional[datetime]:
    """
    解析事件时间字符串，支持多种格式

    Args:
        time_str: 时间字符串或 datetime 对象
        base_time: 基准时间（当时间字符串只包含日期时使用）

    Returns:
        datetime 对象，如果解析失败返回 None
    """
    if time_str is None:
        return None

    if isinstance(time_str, datetime):
        return time_str

    if isinstance(time_str, date) and not isinstance(time_str, datetime):
        return datetime.combine(time_str, datetime.min.time())

    time_str = str(time_str).strip()

    # 支持的日期时间格式
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y/%m/%d",
        "%Y年%m月%d日 %H:%M:%S",
        "%Y年%m月%d日 %H:%M",
        "%Y年%m月%d日",
        "%Y年%m月%d日 %H时%M分%S秒",
        "%Y年%m月%d日 %H时%M分",
        "%Y年%m月%d日 %H时",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(time_str, fmt)
        except ValueError:
            continue

    # 如果解析失败但有基准时间，尝试只解析日期部分
    if base_time is not None:
        for fmt in ["%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日"]:
            try:
                parsed_date = datetime.strptime(time_str, fmt)
                return datetime.combine(parsed_date.date(), base_time.time())
            except ValueError:
                continue

    return None


def _extract_keywords_from_text(
    text: str,
    keywords_dict: Optional[Dict[str, List[str]]] = None
) -> List[Tuple[str, List[str]]]:
    """
    从文本中提取匹配的关键词及其对应的事件类型

    Args:
        text: 待分析的文本
        keywords_dict: 关键词字典，如果为 None 使用默认配置

    Returns:
        [(event_type, [matched_keywords]), ...] 列表
    """
    if keywords_dict is None:
        keywords_dict = DEFAULT_KEYWORDS

    results = []
    text_lower = text.lower()

    for event_type, keywords in keywords_dict.items():
        matched = []
        for kw in keywords:
            if kw in text:
                matched.append(kw)
        if matched:
            results.append((event_type, matched))

    # 按优先级排序
    results.sort(key=lambda x: EVENT_PRIORITY.get(x[0], 0), reverse=True)
    return results


def extract_events_from_order(
    order_content: str,
    order_time: Optional[datetime] = None,
    patient_id: Optional[str] = None,
    config: Optional[Dict] = None,
) -> List[ExtractedEvent]:
    """
    从医嘱内容中提取关键事件

    Args:
        order_content: 医嘱内容文本
        order_time: 医嘱时间（用于事件时间）
        patient_id: 患者ID
        config: 配置字典

    Returns:
        提取的事件列表
    """
    if not order_content or not order_content.strip():
        return []

    if config is None:
        config = load_config()

    keywords_dict = config.get('keywords', DEFAULT_KEYWORDS)
    events = []

    # 提取匹配的关键词和事件类型
    matched = _extract_keywords_from_text(order_content, keywords_dict)

    for event_type, matched_keywords in matched:
        event_time = order_time if order_time else datetime.now()
        priority = get_event_priority(event_type, config)
        severity = get_severity(event_type, config)

        event = ExtractedEvent(
            event_type=event_type,
            event_time=event_time,
            source_text=order_content,
            source_type='order',
            patient_id=patient_id,
            matched_keywords=matched_keywords,
            priority=priority,
            severity=severity,
        )
        events.append(event)

    return events


def extract_events_from_emr(
    emr_content: str,
    record_time: Optional[datetime] = None,
    patient_id: Optional[str] = None,
    record_type: Optional[str] = None,
    config: Optional[Dict] = None,
) -> List[ExtractedEvent]:
    """
    从病历文本中提取关键事件

    Args:
        emr_content: 病历内容文本
        record_time: 病历记录时间（用于事件时间）
        patient_id: 患者ID
        record_type: 病历类型（如入院记录、病程记录等）
        config: 配置字典

    Returns:
        提取的事件列表
    """
    if not emr_content or not emr_content.strip():
        return []

    if config is None:
        config = load_config()

    keywords_dict = config.get('keywords', DEFAULT_KEYWORDS)
    events = []

    # 提取匹配的关键词和事件类型
    matched = _extract_keywords_from_text(emr_content, keywords_dict)

    for event_type, matched_keywords in matched:
        event_time = record_time if record_time else datetime.now()
        priority = get_event_priority(event_type, config)
        severity = get_severity(event_type, config)

        event = ExtractedEvent(
            event_type=event_type,
            event_time=event_time,
            source_text=emr_content,
            source_type='emr',
            patient_id=patient_id,
            matched_keywords=matched_keywords,
            priority=priority,
            severity=severity,
        )
        events.append(event)

    # 特殊处理：根据病历类型推断事件
    # 避免重复：如果关键词已提取了某事件类型，不重复添加
    extracted_types = {e.event_type for e in events}
    if record_type:
        inferred = _infer_events_from_record_type(
            record_type, record_time, patient_id, config, extracted_types
        )
        events.extend(inferred)

    return events


def _infer_events_from_record_type(
    record_type: str,
    record_time: Optional[datetime],
    patient_id: Optional[str],
    config: Optional[Dict],
    skip_types: Optional[set] = None,
) -> List[ExtractedEvent]:
    """
    根据病历类型推断事件类型

    Args:
        record_type: 病历类型
        record_time: 记录时间
        patient_id: 患者ID
        config: 配置字典
        skip_types: 需要跳过的已提取事件类型集合

    Returns:
        推断的事件列表
    """
    events = []
    record_type_lower = record_type.lower()

    if config is None:
        config = load_config()

    if skip_types is None:
        skip_types = set()

    # 根据病历类型映射事件
    type_to_event = {
        "入院记录": EventType.DISCHARGE,  # 入院
        "出院记录": EventType.DISCHARGE,
        "死亡记录": EventType.DEATH,
        "死亡病例讨论": EventType.DEATH,
        "抢救记录": EventType.RESCUE,
        "手术记录": EventType.SURGERY,
        "术前小结": EventType.SURGERY,
        "术后首次病程": EventType.SURGERY,
        "转科记录": EventType.TRANSFER,
        "转入记录": EventType.TRANSFER,
        "转出记录": EventType.TRANSFER,
        "会诊记录": EventType.CONSULTATION,
    }

    for type_key, event_type in type_to_event.items():
        if type_key in record_type:
            # 跳过已提取的事件类型，避免重复
            if event_type in skip_types:
                continue
            event_time = record_time if record_time else datetime.now()
            priority = get_event_priority(event_type, config)
            severity = get_severity(event_type, config)

            event = ExtractedEvent(
                event_type=event_type,
                event_time=event_time,
                source_text=f"[根据病历类型推断] {record_type}",
                source_type='emr',
                patient_id=patient_id,
                matched_keywords=[type_key],
                priority=priority,
                severity=severity,
            )
            events.append(event)
            break  # 只匹配一个最具体的类型

    return events


def deduplicate_events(
    events: List[ExtractedEvent],
    time_window_hours: int = 24,
) -> List[ExtractedEvent]:
    """
    对事件列表进行去重，保留最高优先级事件

    同一患者在同一时间段内的同一类型事件，只保留优先级最高的

    Args:
        events: 事件列表
        time_window_hours: 时间窗口（小时），同一事件落在此窗口内视为同一事件

    Returns:
        去重后的事件列表
    """
    if not events:
        return []

    # 按患者ID、事件类型分组
    from collections import defaultdict

    # 事件分组：(patient_id, event_type) -> [(event_time, event)]
    event_groups: Dict[Tuple[str, str], List[Tuple[datetime, ExtractedEvent]]] = defaultdict(list)

    for event in events:
        if event.event_time is None:
            continue
        key = (event.patient_id or "", event.event_type)
        event_groups[key].append((event.event_time, event))

    # 对每组选择最高优先级事件
    deduplicated = []

    for (patient_id, event_type), time_events in event_groups.items():
        # 按时间排序
        time_events.sort(key=lambda x: x[0])

        # 使用时间窗口分组
        selected = []
        for event_time, event in time_events:
            # 检查是否与已选择的事件时间重叠
            is_duplicate = False
            for sel_time, _ in selected:
                time_diff = abs((event_time - sel_time).total_seconds() / 3600)
                if time_diff <= time_window_hours:
                    is_duplicate = True
                    break

            if not is_duplicate:
                selected.append((event_time, event))

        deduplicated.extend([e for _, e in selected])

    # 再次按优先级排序，保留每组优先级最高的事件
    result = []
    seen: Dict[Tuple[str, str, datetime], bool] = {}

    # 按优先级降序排序
    sorted_events = sorted(deduplicated, key=lambda x: x.priority, reverse=True)

    for event in sorted_events:
        if event.event_time is None:
            continue
        # 取日期部分作为去重键（同一患者同一事件类型同一天只保留一个）
        date_key = (
            event.patient_id or "",
            event.event_type,
            event.event_time.date(),
        )

        if date_key not in seen:
            seen[date_key] = True
            result.append(event)

    # 按时间升序排序返回
    result.sort(key=lambda x: x.event_time or datetime.min)
    return result


def extract_all_events(
    order_records: List[Any],
    emr_records: List[Any],
    config: Optional[Dict] = None,
) -> List[ExtractedEvent]:
    """
    从医嘱和病历记录中提取所有事件

    Args:
        order_records: 医嘱记录列表 (OrderRecord)
        emr_records: 病历记录列表 (EMRRecord)
        config: 配置字典

    Returns:
        所有提取的事件列表
    """
    from src.order_loader import OrderRecord
    from src.emr_loader import EMRRecord

    all_events = []

    # 从医嘱中提取
    for order in order_records:
        if isinstance(order, OrderRecord):
            events = extract_events_from_order(
                order.content,
                order.order_time,
                order.patient_id,
                config,
            )
            all_events.extend(events)

    # 从病历中提取
    for emr in emr_records:
        if isinstance(emr, EMRRecord):
            events = extract_events_from_emr(
                emr.content,
                emr.record_time,
                emr.patient_id,
                emr.record_type,
                config,
            )
            all_events.extend(events)

    # 去重
    return deduplicate_events(all_events)


def events_to_dataframe(events: List[ExtractedEvent]) -> 'pd.DataFrame':
    """
    将事件列表转换为 DataFrame

    Args:
        events: 事件列表

    Returns:
        DataFrame
    """
    import pandas as pd

    if not events:
        return pd.DataFrame()

    data = [event.to_dict() for event in events]
    return pd.DataFrame(data)


if __name__ == "__main__":
    # 测试代码
    print("=" * 60)
    print("关键事件提取模块测试")
    print("=" * 60)

    # 测试1：医嘱事件提取
    print("\n【测试1】医嘱事件提取:")
    test_orders = [
        ("今日出院，予办理", datetime(2024, 1, 16, 10, 0)),
        ("拟行腹腔镜胆囊切除术", datetime(2024, 2, 1, 10, 0)),
        ("患者死亡，抢救无效", datetime(2024, 1, 21, 6, 30)),
        ("转往心内科继续治疗", datetime(2024, 1, 12, 9, 0)),
        ("请ICU会诊", datetime(2024, 1, 15, 14, 0)),
        ("继续当前治疗，无特殊", None),
    ]

    for content, order_time in test_orders:
        events = extract_events_from_order(content, order_time, "TEST001")
        print(f"\n  文本: 「{content}」")
        if events:
            for e in events:
                print(f"    -> 事件类型: {e.event_type}, 优先级: {e.priority}, 严重程度: {e.severity}")
                print(f"       匹配关键词: {e.matched_keywords}")
        else:
            print(f"    -> 未匹配到事件")

    # 测试2：病历事件提取
    print("\n【测试2】病历事件提取:")
    test_emrs = [
        ("患者要求出院，签字后办理出院", datetime(2024, 1, 17, 8, 0), "病程记录"),
        ("患者突发心脏骤停，予以心肺复苏，抢救无效死亡", datetime(2024, 1, 21, 6, 30), "抢救记录"),
        ("患者转入消化科继续治疗", datetime(2024, 1, 12, 10, 0), "转科记录"),
        ("手术顺利，术后生命体征平稳", datetime(2024, 2, 3, 10, 0), "术后首次病程"),
    ]

    for content, record_time, record_type in test_emrs:
        events = extract_events_from_emr(content, record_time, "TEST002", record_type)
        print(f"\n  文本: 「{content[:30]}...」")
        print(f"  病历类型: {record_type}")
        if events:
            for e in events:
                print(f"    -> 事件类型: {e.event_type}, 优先级: {e.priority}, 严重程度: {e.severity}")
                print(f"       匹配关键词: {e.matched_keywords}")
        else:
            print(f"    -> 未匹配到事件")

    # 测试3：事件去重
    print("\n【测试3】事件去重:")
    test_events = [
        ExtractedEvent("discharge", datetime(2024, 1, 16, 10, 0), "今日出院", "order", "P001", ["出院"], 1, "medium"),
        ExtractedEvent("discharge", datetime(2024, 1, 16, 14, 0), "出院带药", "order", "P001", ["出院"], 1, "medium"),
        ExtractedEvent("surgery", datetime(2024, 2, 1, 10, 0), "拟行手术", "order", "P001", ["手术"], 3, "high"),
        ExtractedEvent("surgery", datetime(2024, 2, 1, 11, 0), "术前检查", "order", "P001", ["手术"], 3, "high"),
    ]

    deduplicated = deduplicate_events(test_events)
    print(f"  去重前: {len(test_events)} 个事件")
    print(f"  去重后: {len(deduplicated)} 个事件")
    for e in deduplicated:
        print(f"    - {e.event_type} @ {e.event_time.strftime('%Y-%m-%d %H:%M')}")

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)