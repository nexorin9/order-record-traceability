"""矛盾检测算法 - 识别医嘱与病历之间的语义矛盾"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple

from src.config import (
    EventType,
    load_config,
    get_matching_config,
    get_severity,
)
from src.order_loader import OrderRecord
from src.emr_loader import EMRRecord
from src.event_extractor import (
    ExtractedEvent,
    extract_events_from_order,
    extract_events_from_emr,
)
from src.matching_engine import (
    MatchResult,
    batch_match_order_to_emr,
    batch_match_emr_to_order,
)


# 严重程度常量
SEVERITY_HIGH = "high"
SEVERITY_MEDIUM = "medium"
SEVERITY_LOW = "low"

# 矛盾类型常量
CONTRADICTION_TYPE_DISCHARGE = "discharge"
CONTRADICTION_TYPE_SURGERY = "surgery"
CONTRADICTION_TYPE_TRANSFER = "transfer"
CONTRADICTION_TYPE_DEATH = "death"
CONTRADICTION_TYPE_EXECUTION_STATUS = "execution_status"
CONTRADICTION_TYPE_TIMELINE_CROSSOVER = "timeline_crossover"
CONTRADICTION_TYPE_CROSS_PATIENT = "cross_patient"
CONTRADICTION_TYPE_IMPLIED_EVENT = "implied_event"


@dataclass
class Contradiction:
    """矛盾数据类"""
    patient_id: str
    event_type: str  # 事件类型，如 discharge, surgery, transfer, death
    contradiction_type: str  # 矛盾类型
    order_desc: str  # 医嘱描述
    emr_desc: str  # 病历描述
    order_time: Optional[datetime]  # 医嘱时间
    emr_time: Optional[datetime]  # 病历时间
    severity: str  # 严重程度: high, medium, low
    timestamp: datetime = field(default_factory=datetime.now)
    order_record: Optional[OrderRecord] = None  # 源医嘱记录
    emr_record: Optional[EMRRecord] = None  # 源病历记录
    match_result: Optional[MatchResult] = None  # 匹配结果
    description: str = ""  # 矛盾描述

    def to_dict(self) -> Dict:
        """转换为字典格式"""
        return {
            "patient_id": self.patient_id,
            "event_type": self.event_type,
            "contradiction_type": self.contradiction_type,
            "order_desc": self.order_desc,
            "emr_desc": self.emr_desc,
            "order_time": self.order_time.strftime("%Y-%m-%d %H:%M:%S") if self.order_time else None,
            "emr_time": self.emr_time.strftime("%Y-%m-%d %H:%M:%S") if self.emr_time else None,
            "severity": self.severity,
            "timestamp": self.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "description": self.description,
        }


def _classify_severity(event_type: str, config: Optional[Dict] = None) -> str:
    """
    根据事件类型分类严重程度

    Args:
        event_type: 事件类型
        config: 配置字典

    Returns:
        严重程度字符串
    """
    if config is None:
        config = load_config()
    return get_severity(event_type, config)


def _is_contradiction_discharge(emr_content: str) -> bool:
    """
    判断病历内容是否暗示"继续住院"（与出院医嘱矛盾）

    Args:
        emr_content: 病历内容

    Returns:
        True if contradiction detected
    """
    # 继续住院相关关键词
    continue_keywords = [
        "继续住院", "继续观察", "继续治疗", "住院治疗",
        "暂缓出院", "暂不出院", "不宜出院", "拒绝出院",
        "劝阻出院", "患者拒绝出院", "患者要求继续住院",
        "维持当前治疗", "继观", "继续抗感染", "继续补液",
    ]

    # 出院相关关键词（在病历中出现表示病历记录了出院）
    discharge_keywords = [
        "已出院", "办理出院", "出院回家", "出院休养",
        "出院后", "准予出院", "今日出院",
    ]

    emr_lower = emr_content.lower()

    # 如果包含"继续住院"类关键词，则矛盾
    for kw in continue_keywords:
        if kw in emr_content:
            return True

    # 如果同时包含"出院"相关词但不像是"继续住院"的意思，需要更细致判断
    # 例如 "继续内科治疗" 不是矛盾，但 "继续住院观察" 是矛盾
    for kw in discharge_keywords:
        if kw in emr_content:
            # 包含出院词但可能是"继续住院"的一部分，需要排除
            if "继续" in emr_content or "暂缓" in emr_content:
                return True

    return False


def _get_discharge_contradiction_reason(emr_content: str) -> str:
    """
    获取出院矛盾的具体描述

    Args:
        emr_content: 病历内容

    Returns:
        矛盾描述
    """
    if "继续住院" in emr_content:
        return "病程记录显示「继续住院观察」，与出院医嘱矛盾"
    if "继续观察" in emr_content:
        return "病程记录显示「继续观察」，与出院医嘱矛盾"
    if "继续治疗" in emr_content:
        return "病程记录显示「继续治疗」，与出院医嘱矛盾"
    if "暂缓出院" in emr_content or "暂不出院" in emr_content:
        return "病程记录显示「暂缓/暂不出院」，与出院医嘱矛盾"
    if "不宜出院" in emr_content:
        return "病程记录显示「不宜出院」，与出院医嘱矛盾"
    if "拒绝出院" in emr_content or "患者拒绝出院" in emr_content:
        return "患者拒绝出院，与出院医嘱矛盾"
    if "劝阻出院" in emr_content:
        return "医务人员在劝阻出院，与出院医嘱矛盾"
    return "病历描述与出院医嘱不符"


def _is_contradiction_surgery(order_content: str, emr_content: str) -> bool:
    """
    判断是否构成手术矛盾：医嘱有手术，但病历未提及手术

    Args:
        order_content: 医嘱内容
        emr_content: 病历内容

    Returns:
        True if potential contradiction
    """
    # 手术相关关键词
    surgery_keywords = [
        "手术", "外科手术", "腹腔镜", "开腹", "微创",
        "切除", "清扫", "根治", "姑息", "探查",
    ]

    # 检查病历中是否提及"未手术"或手术相关的否定
    negation_keywords = [
        "未行手术", "未手术", "未予手术", "未进行手术",
        "拒绝手术", "患者拒绝手术", "暂不手术",
        "非手术治疗", "保守治疗", "放弃手术",
    ]

    # 检查病历是否提及手术完成
    done_keywords = [
        "手术顺利", "手术结束", "手术完成", "手术中",
        "手术切除", "已手术", "行手术治疗",
    ]

    # 检查是否包含否定关键词
    for neg in negation_keywords:
        if neg in emr_content:
            return True

    # 检查病历中是否有"未提及手术"的情况
    # 即医嘱有手术，但病程记录中没有提到手术相关的内容
    order_has_surgery = any(kw in order_content for kw in surgery_keywords)
    emr_has_surgery = any(kw in emr_content for kw in surgery_keywords + done_keywords)

    if order_has_surgery and not emr_has_surgery:
        return True

    return False


def _get_surgery_contradiction_reason(emr_content: str, order_content: str) -> str:
    """
    获取手术矛盾的具体描述
    """
    negation_keywords = [
        "未行手术", "未手术", "未予手术", "未进行手术",
        "拒绝手术", "患者拒绝手术", "暂不手术",
    ]

    for neg in negation_keywords:
        if neg in emr_content:
            return f"病程记录显示「{neg}」，与手术医嘱矛盾"

    return "医嘱有手术安排，但病程记录中未见相关手术记录"


def _is_contradiction_transfer(emr_content: str) -> bool:
    """
    判断是否构成转科矛盾

    Args:
        emr_content: 病历内容

    Returns:
        True if contradiction
    """
    # 表示仍在原科室的关键词
    stay_keywords = [
        "继续本科治疗", "继续本科观察", "继续本院治疗",
        "留在本科", "仍在本科", "维持原科室",
        "本科继续", "本科观察", "本科治疗",
    ]

    for kw in stay_keywords:
        if kw in emr_content:
            return True

    return False


def _get_transfer_contradiction_reason(emr_content: str) -> str:
    """
    获取转科矛盾的具体描述
    """
    if "继续本科治疗" in emr_content:
        return "病程记录显示「继续本科治疗」，与转科医嘱矛盾"
    if "继续本科观察" in emr_content:
        return "病程记录显示「继续本科观察」，与转科医嘱矛盾"
    if "留在本科" in emr_content or "仍在本科" in emr_content:
        return "病程记录显示患者仍在原科室，与转科医嘱矛盾"
    if "维持原科室" in emr_content:
        return "病程记录显示维持原科室治疗，与转科医嘱矛盾"
    return "病历描述与转科医嘱存在矛盾"


def _is_contradiction_death(order_time: Optional[datetime], emr_time: Optional[datetime]) -> bool:
    """
    判断是否构成死亡时间矛盾

    Args:
        order_time: 死亡医嘱时间
        emr_time: 病历记录时间

    Returns:
        True if time contradiction
    """
    if order_time is None or emr_time is None:
        return False

    # 如果病历记录时间在"死亡医嘱"之后很长时间（如超过2小时），可能是矛盾
    time_diff = (emr_time - order_time).total_seconds() / 3600

    # 死亡后不应该有新的病程记录（除非是死亡记录）
    # 允许一定的容差（2小时），可能是死亡病例讨论等
    if time_diff > 2:
        return True

    return False


def _get_death_contradiction_reason(order_time: Optional[datetime], emr_time: Optional[datetime]) -> str:
    """
    获取死亡矛盾的具体描述
    """
    if order_time and emr_time:
        time_diff = (emr_time - order_time).total_seconds() / 3600
        if time_diff > 0:
            return f"病历记录时间({emr_time.strftime('%H:%M')})晚于死亡时间({order_time.strftime('%H:%M')})约 {time_diff:.1f} 小时"
    return "死亡时间存在矛盾"


def detect_discharge_contradiction(
    order: OrderRecord,
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测出院矛盾：出院医嘱 vs 病历「继续住院」矛盾

    Args:
        order: 医嘱记录
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    matching_config = get_matching_config(config)
    time_window_hours = matching_config.get('time_window_hours', 24)

    # 提取医嘱中的出院事件
    order_events = extract_events_from_order(
        order.content, order.order_time, order.patient_id, config
    )

    # 检查是否有出院医嘱
    has_discharge_order = any(e.event_type == EventType.DISCHARGE for e in order_events)

    if not has_discharge_order:
        return contradictions

    # 获取该患者时间窗口内的病历
    relevant_emr = []
    for emr in emr_records:
        if emr.patient_id != order.patient_id:
            continue
        if emr.record_time is None or order.order_time is None:
            continue
        time_diff = abs((emr.record_time - order.order_time).total_seconds() / 3600)
        if time_diff <= time_window_hours:
            relevant_emr.append(emr)

    # 检查是否有"继续住院"的矛盾
    for emr in relevant_emr:
        if _is_contradiction_discharge(emr.content):
            severity = _classify_severity(EventType.DISCHARGE, config)

            contradiction = Contradiction(
                patient_id=order.patient_id,
                event_type=EventType.DISCHARGE,
                contradiction_type=CONTRADICTION_TYPE_DISCHARGE,
                order_desc=order.content,
                emr_desc=emr.content,
                order_time=order.order_time,
                emr_time=emr.record_time,
                severity=severity,
                order_record=order,
                emr_record=emr,
                description=_get_discharge_contradiction_reason(emr.content),
            )
            contradictions.append(contradiction)

    return contradictions


def detect_surgery_contradiction(
    order: OrderRecord,
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测手术矛盾：手术医嘱 vs 病历「未提及手术」矛盾

    Args:
        order: 医嘱记录
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    matching_config = get_matching_config(config)
    time_window_hours = matching_config.get('time_window_hours', 24)

    # 提取医嘱中的手术事件
    order_events = extract_events_from_order(
        order.content, order.order_time, order.patient_id, config
    )

    # 检查是否有手术医嘱
    has_surgery_order = any(e.event_type == EventType.SURGERY for e in order_events)

    if not has_surgery_order:
        return contradictions

    # 获取该患者时间窗口内的病历
    relevant_emr = []
    for emr in emr_records:
        if emr.patient_id != order.patient_id:
            continue
        if emr.record_time is None or order.order_time is None:
            continue
        time_diff = abs((emr.record_time - order.order_time).total_seconds() / 3600)
        if time_diff <= time_window_hours:
            relevant_emr.append(emr)

    # 检查是否有手术矛盾
    for emr in relevant_emr:
        if _is_contradiction_surgery(order.content, emr.content):
            severity = _classify_severity(EventType.SURGERY, config)

            contradiction = Contradiction(
                patient_id=order.patient_id,
                event_type=EventType.SURGERY,
                contradiction_type=CONTRADICTION_TYPE_SURGERY,
                order_desc=order.content,
                emr_desc=emr.content,
                order_time=order.order_time,
                emr_time=emr.record_time,
                severity=severity,
                order_record=order,
                emr_record=emr,
                description=_get_surgery_contradiction_reason(emr.content, order.content),
            )
            contradictions.append(contradiction)

    return contradictions


def detect_transfer_contradiction(
    order: OrderRecord,
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测转科矛盾：转科医嘱 vs 病历描述矛盾

    Args:
        order: 医嘱记录
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
      矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    matching_config = get_matching_config(config)
    time_window_hours = matching_config.get('time_window_hours', 24)

    # 提取医嘱中的转科事件
    order_events = extract_events_from_order(
        order.content, order.order_time, order.patient_id, config
    )

    # 检查是否有转科医嘱
    has_transfer_order = any(e.event_type == EventType.TRANSFER for e in order_events)

    if not has_transfer_order:
        return contradictions

    # 获取该患者时间窗口内的病历
    relevant_emr = []
    for emr in emr_records:
        if emr.patient_id != order.patient_id:
            continue
        if emr.record_time is None or order.order_time is None:
            continue
        time_diff = abs((emr.record_time - order.order_time).total_seconds() / 3600)
        if time_diff <= time_window_hours:
            relevant_emr.append(emr)

    # 检查是否有转科矛盾
    for emr in relevant_emr:
        if _is_contradiction_transfer(emr.content):
            severity = _classify_severity(EventType.TRANSFER, config)

            contradiction = Contradiction(
                patient_id=order.patient_id,
                event_type=EventType.TRANSFER,
                contradiction_type=CONTRADICTION_TYPE_TRANSFER,
                order_desc=order.content,
                emr_desc=emr.content,
                order_time=order.order_time,
                emr_time=emr.record_time,
                severity=severity,
                order_record=order,
                emr_record=emr,
                description=_get_transfer_contradiction_reason(emr.content),
            )
            contradictions.append(contradiction)

    return contradictions


def detect_death_contradiction(
    order: OrderRecord,
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测死亡矛盾：死亡医嘱 vs 病历时间矛盾

    Args:
        order: 医嘱记录
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    matching_config = get_matching_config(config)
    time_window_hours = matching_config.get('time_window_hours', 24)

    # 提取医嘱中的死亡事件
    order_events = extract_events_from_order(
        order.content, order.order_time, order.patient_id, config
    )

    # 检查是否有死亡医嘱
    has_death_order = any(e.event_type == EventType.DEATH for e in order_events)

    if not has_death_order:
        return contradictions

    # 获取该患者时间窗口内的病历
    relevant_emr = []
    for emr in emr_records:
        if emr.patient_id != order.patient_id:
            continue
        if emr.record_time is None or order.order_time is None:
            continue
        time_diff = abs((emr.record_time - order.order_time).total_seconds() / 3600)
        if time_diff <= time_window_hours:
            relevant_emr.append(emr)

    # 检查是否有死亡时间矛盾
    for emr in relevant_emr:
        if _is_contradiction_death(order.order_time, emr.record_time):
            severity = _classify_severity(EventType.DEATH, config)

            contradiction = Contradiction(
                patient_id=order.patient_id,
                event_type=EventType.DEATH,
                contradiction_type=CONTRADICTION_TYPE_DEATH,
                order_desc=order.content,
                emr_desc=emr.content,
                order_time=order.order_time,
                emr_time=emr.record_time,
                severity=severity,
                order_record=order,
                emr_record=emr,
                description=_get_death_contradiction_reason(order.order_time, emr.record_time),
            )
            contradictions.append(contradiction)

    return contradictions


def detect_execution_status_contradiction(
    order: OrderRecord,
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测医嘱执行状态与病历描述不符的矛盾

    例如：医嘱显示"已执行"，但病历记载"未执行"或"拒绝执行"

    Args:
        order: 医嘱记录
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    matching_config = get_matching_config(config)
    time_window_hours = matching_config.get('time_window_hours', 24)

    # 执行状态相关关键词
    order_executed_keywords = ["已执行", "执行完毕", "完成", "已执行"]
    order_cancelled_keywords = ["取消", "作废", "停止", "已停"]

    emr_not_executed_keywords = [
        "未执行", "未予执行", "拒绝执行", "患者拒绝",
        "暂未执行", "因故未执行", "未进行", "未开展",
    ]
    emr_deferred_keywords = [
        "暂缓执行", "推迟执行", "择期执行", "延期执行",
        "因故推迟", "因患者原因未执行",
    ]

    # 检查医嘱是否标记为已执行
    order_executed = any(kw in order.content for kw in order_executed_keywords)
    order_cancelled = any(kw in order.content for kw in order_cancelled_keywords)

    if not order_executed or order_cancelled:
        return contradictions

    # 获取该患者时间窗口内的病历
    relevant_emr = []
    for emr in emr_records:
        if emr.patient_id != order.patient_id:
            continue
        if emr.record_time is None or order.order_time is None:
            continue
        time_diff = abs((emr.record_time - order.order_time).total_seconds() / 3600)
        if time_diff <= time_window_hours:
            relevant_emr.append(emr)

    # 检查病历中是否有"未执行"或"暂缓执行"的记载
    for emr in relevant_emr:
        # 直接矛盾：病历明确说未执行
        for kw in emr_not_executed_keywords:
            if kw in emr.content:
                contradiction = Contradiction(
                    patient_id=order.patient_id,
                    event_type="execution",
                    contradiction_type=CONTRADICTION_TYPE_EXECUTION_STATUS,
                    order_desc=order.content,
                    emr_desc=emr.content,
                    order_time=order.order_time,
                    emr_time=emr.record_time,
                    severity=SEVERITY_HIGH,
                    order_record=order,
                    emr_record=emr,
                    description=f"医嘱显示「已执行」，但病程记录显示「{kw}」",
                )
                contradictions.append(contradiction)
                break

        # 隐含矛盾：病历说暂缓或推迟执行
        for kw in emr_deferred_keywords:
            if kw in emr.content:
                contradiction = Contradiction(
                    patient_id=order.patient_id,
                    event_type="execution",
                    contradiction_type=CONTRADICTION_TYPE_EXECUTION_STATUS,
                    order_desc=order.content,
                    emr_desc=emr.content,
                    order_time=order.order_time,
                    emr_time=emr.record_time,
                    severity=SEVERITY_MEDIUM,
                    order_record=order,
                    emr_record=emr,
                    description=f"医嘱显示「已执行」，但病程记录显示「{kw}」",
                )
                contradictions.append(contradiction)
                break

    return contradictions


def detect_timeline_crossover(
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测时序交叉矛盾：如先死亡后有医嘱、手术后时间倒置等

    Args:
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    matching_config = get_matching_config(config)

    # 建立患者死亡/出院时间基准
    patient_death_times: Dict[str, datetime] = {}
    patient_discharge_times: Dict[str, datetime] = {}

    for order in order_records:
        if order.order_time is None:
            continue
        events = extract_events_from_order(
            order.content, order.order_time, order.patient_id, config
        )
        for event in events:
            if event.event_type == EventType.DEATH and event.event_time:
                patient_death_times[order.patient_id] = event.event_time
            elif event.event_type == EventType.DISCHARGE and event.event_time:
                patient_discharge_times[order.patient_id] = event.event_time

    # 检查死亡时间后的医嘱
    for order in order_records:
        if order.order_time is None:
            continue

        death_time = patient_death_times.get(order.patient_id)
        if death_time and order.order_time > death_time:
            # 死亡后还有医嘱
            time_diff = (order.order_time - death_time).total_seconds() / 3600
            contradiction = Contradiction(
                patient_id=order.patient_id,
                event_type="timeline",
                contradiction_type=CONTRADICTION_TYPE_TIMELINE_CROSSOVER,
                order_desc=order.content,
                emr_desc=f"死亡时间: {death_time.strftime('%Y-%m-%d %H:%M')}",
                order_time=order.order_time,
                emr_time=death_time,
                severity=SEVERITY_HIGH,
                order_record=order,
                description=f"死亡后 {time_diff:.1f} 小时仍有医嘱记录，时序矛盾",
            )
            contradictions.append(contradiction)

        discharge_time = patient_discharge_times.get(order.patient_id)
        if discharge_time and order.order_time > discharge_time:
            # 出院后短期（超过容差窗口）还有医嘱
            time_diff = (order.order_time - discharge_time).total_seconds() / 3600
            if time_diff > matching_config.get('time_window_hours', 24):
                contradiction = Contradiction(
                    patient_id=order.patient_id,
                    event_type="timeline",
                    contradiction_type=CONTRADICTION_TYPE_TIMELINE_CROSSOVER,
                    order_desc=order.content,
                    emr_desc=f"出院时间: {discharge_time.strftime('%Y-%m-%d %H:%M')}",
                    order_time=order.order_time,
                    emr_time=discharge_time,
                    severity=SEVERITY_MEDIUM,
                    order_record=order,
                    description=f"出院后 {time_diff:.1f} 小时仍有医嘱记录，超出正常容差",
                )
                contradictions.append(contradiction)

    # 检查病历时间交叉
    for emr in emr_records:
        if emr.record_time is None:
            continue

        death_time = patient_death_times.get(emr.patient_id)
        if death_time and emr.record_time > death_time:
            time_diff = (emr.record_time - death_time).total_seconds() / 3600
            # 死亡后病程记录（允许死亡讨论等）
            if time_diff > 24:
                contradiction = Contradiction(
                    patient_id=emr.patient_id,
                    event_type="timeline",
                    contradiction_type=CONTRADICTION_TYPE_TIMELINE_CROSSOVER,
                    order_desc=f"死亡时间: {death_time.strftime('%Y-%m-%d %H:%M')}",
                    emr_desc=emr.content,
                    order_time=death_time,
                    emr_time=emr.record_time,
                    severity=SEVERITY_MEDIUM,
                    emr_record=emr,
                    description=f"死亡后 {time_diff:.1f} 小时仍有病程记录，超出正常容差",
                )
                contradictions.append(contradiction)

    return contradictions


def detect_cross_patient(
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测患者ID混淆：张冠李戴型矛盾

    场景：医嘱中的患者ID与病历中的患者ID不一致，
    但姓名、科室等信息高度相似，可能是录入错误

    Args:
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    # 构建患者信息索引
    order_patient_info: Dict[str, Dict[str, str]] = {}
    for order in order_records:
        if order.patient_id:
            order_patient_info[order.patient_id] = {
                "dept": order.dept or "",
                "doctor": getattr(order, 'doctor', '') or "",
                "order_type": order.order_type or "",
            }

    emr_patient_info: Dict[str, Dict[str, str]] = {}
    for emr in emr_records:
        if emr.patient_id:
            emr_patient_info[emr.patient_id] = {
                "dept": emr.dept or "",
                "author": getattr(emr, 'author', '') or "",
                "record_type": emr.record_type or "",
            }

    # 查找高度相似但ID不同的患者记录
    for oid, oinfo in order_patient_info.items():
        for eid, einfo in emr_patient_info.items():
            if oid == eid:
                continue

            # 检查科室是否相同但ID不同
            if oinfo["dept"] and einfo["dept"] and oinfo["dept"] == einfo["dept"]:
                # 可能是ID混淆
                contradiction = Contradiction(
                    patient_id=f"{oid} / {eid}",
                    event_type="patient_id_confusion",
                    contradiction_type=CONTRADICTION_TYPE_CROSS_PATIENT,
                    order_desc=f"医嘱患者ID: {oid}, 科室: {oinfo['dept']}",
                    emr_desc=f"病历患者ID: {eid}, 科室: {einfo['dept']}",
                    order_time=None,
                    emr_time=None,
                    severity=SEVERITY_HIGH,
                    description=f"患者ID混淆：医嘱与病历科室相同但患者ID不同 ({oinfo['dept']})，需人工核实",
                )
                contradictions.append(contradiction)

    return contradictions


def detect_implied_event(
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测隐含事件矛盾：病历暗示了医嘱未记录的操作/手术

    例如：病历记载"手术顺利，术后恢复良好"，但医嘱中没有手术相关医嘱

    Args:
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        矛盾列表
    """
    contradictions = []

    if config is None:
        config = load_config()

    matching_config = get_matching_config(config)
    time_window_hours = matching_config.get('time_window_hours', 24)

    # 手术后隐含关键词
    post_surgery_keywords = [
        "手术顺利", "手术结束", "手术切除", "手术完成",
        "术后恢复", "术后第一天", "术后第二天", "术后第三天",
        "术后患者", "手术切口", "手术伤口", "术中",
        "全麻下行", "在局麻下行", "在硬膜外下行",
    ]

    # 按患者分组医嘱和病历
    patient_orders: Dict[str, List[OrderRecord]] = {}
    patient_emr: Dict[str, List[EMRRecord]] = {}

    for order in order_records:
        if order.patient_id:
            patient_orders.setdefault(order.patient_id, []).append(order)

    for emr in emr_records:
        if emr.patient_id:
            patient_emr.setdefault(emr.patient_id, []).append(emr)

    # 检查每个患者的隐含手术
    for patient_id in patient_emr:
        emr_list = patient_emr[patient_id]
        order_list = patient_orders.get(patient_id, [])

        # 检查病历中是否有手术后隐含关键词
        for emr in emr_list:
            if emr.record_time is None:
                continue

            has_surgery_implication = any(kw in emr.content for kw in post_surgery_keywords)
            if not has_surgery_implication:
                continue

            # 检查医嘱中是否有手术相关医嘱
            has_surgery_order = False
            for order in order_list:
                if order.order_time is None:
                    continue
                time_diff = abs((order.order_time - emr.record_time).total_seconds() / 3600)
                if time_diff > time_window_hours:
                    continue

                events = extract_events_from_order(
                    order.content, order.order_time, order.patient_id, config
                )
                if any(e.event_type == EventType.SURGERY for e in events):
                    has_surgery_order = True
                    break

            # 病历有手术暗示但医嘱无手术记录
            if not has_surgery_order:
                contradiction = Contradiction(
                    patient_id=patient_id,
                    event_type="implied_surgery",
                    contradiction_type=CONTRADICTION_TYPE_IMPLIED_EVENT,
                    order_desc="医嘱中未找到手术相关记录",
                    emr_desc=emr.content[:200] + "..." if len(emr.content) > 200 else emr.content,
                    order_time=None,
                    emr_time=emr.record_time,
                    severity=SEVERITY_MEDIUM,
                    emr_record=emr,
                    description="病程记录暗示有手术/操作，但医嘱中未找到对应手术医嘱",
                )
                contradictions.append(contradiction)

    return contradictions


def detect_all_contradictions(
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None,
) -> List[Contradiction]:
    """
    检测所有类型的矛盾

    Args:
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        所有矛盾列表
    """
    all_contradictions = []

    for order in order_records:
        # 出院矛盾
        discharge_c = detect_discharge_contradiction(order, emr_records, config)
        all_contradictions.extend(discharge_c)

        # 手术矛盾
        surgery_c = detect_surgery_contradiction(order, emr_records, config)
        all_contradictions.extend(surgery_c)

        # 转科矛盾
        transfer_c = detect_transfer_contradiction(order, emr_records, config)
        all_contradictions.extend(transfer_c)

        # 死亡矛盾
        death_c = detect_death_contradiction(order, emr_records, config)
        all_contradictions.extend(death_c)

        # 执行状态矛盾
        execution_c = detect_execution_status_contradiction(order, emr_records, config)
        all_contradictions.extend(execution_c)

    # 时序交叉矛盾（需要全局扫描）
    timeline_c = detect_timeline_crossover(order_records, emr_records, config)
    all_contradictions.extend(timeline_c)

    # 患者ID混淆矛盾（需要全局扫描）
    cross_patient_c = detect_cross_patient(order_records, emr_records, config)
    all_contradictions.extend(cross_patient_c)

    # 隐含事件矛盾（需要全局扫描）
    implied_event_c = detect_implied_event(order_records, emr_records, config)
    all_contradictions.extend(implied_event_c)

    # 去重：同一患者同一类型的矛盾只保留一条
    return _deduplicate_contradictions(all_contradictions)


def _deduplicate_contradictions(contradictions: List[Contradiction]) -> List[Contradiction]:
    """
    矛盾去重

    Args:
        contradictions: 矛盾列表

    Returns:
        去重后的矛盾列表
    """
    seen = {}
    result = []

    for c in contradictions:
        key = (c.patient_id, c.contradiction_type, c.order_time, c.emr_time)
        if key not in seen:
            seen[key] = True
            result.append(c)

    return result


def classify_contradiction_severity(contradictions: List[Contradiction]) -> Dict[str, List[Contradiction]]:
    """
    按严重程度分类矛盾

    Args:
        contradictions: 矛盾列表

    Returns:
        {severity: [contradictions]}
    """
    classified = {
        SEVERITY_HIGH: [],
        SEVERITY_MEDIUM: [],
        SEVERITY_LOW: [],
    }

    for c in contradictions:
        if c.severity == SEVERITY_HIGH:
            classified[SEVERITY_HIGH].append(c)
        elif c.severity == SEVERITY_MEDIUM:
            classified[SEVERITY_MEDIUM].append(c)
        else:
            classified[SEVERITY_LOW].append(c)

    return classified


def contradictions_to_dataframe(contradictions: List[Contradiction]) -> 'pd.DataFrame':
    """
    将矛盾列表转换为 DataFrame

    Args:
        contradictions: 矛盾列表

    Returns:
        DataFrame
    """
    import pandas as pd

    if not contradictions:
        return pd.DataFrame()

    data = [c.to_dict() for c in contradictions]
    return pd.DataFrame(data)


def generate_contradiction_summary(contradictions: List[Contradiction]) -> Dict[str, Any]:
    """
    生成矛盾统计摘要

    Args:
        contradictions: 矛盾列表

    Returns:
        统计摘要字典
    """
    if not contradictions:
        return {
            "total": 0,
            "by_type": {},
            "by_severity": {
                "high": 0,
                "medium": 0,
                "low": 0,
            },
            "by_patient": {},
        }

    # 按类型统计
    by_type = {}
    for c in contradictions:
        by_type[c.contradiction_type] = by_type.get(c.contradiction_type, 0) + 1

    # 按严重程度统计
    by_severity = {
        SEVERITY_HIGH: 0,
        SEVERITY_MEDIUM: 0,
        SEVERITY_LOW: 0,
    }
    for c in contradictions:
        by_severity[c.severity] = by_severity.get(c.severity, 0) + 1

    # 按患者统计
    by_patient = {}
    for c in contradictions:
        by_patient[c.patient_id] = by_patient.get(c.patient_id, 0) + 1

    return {
        "total": len(contradictions),
        "by_type": by_type,
        "by_severity": by_severity,
        "by_patient": by_patient,
    }


if __name__ == "__main__":
    import os
    from datetime import datetime

    print("=" * 60)
    print("矛盾检测算法测试")
    print("=" * 60)

    # 加载示例数据
    data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    orders_file = os.path.join(data_dir, "sample_orders.csv")
    emr_file = os.path.join(data_dir, "sample_emr.csv")

    from src.order_loader import load_orders
    from src.emr_loader import load_emr

    # 加载数据
    orders = load_orders(orders_file)
    emr_records = load_emr(emr_file)

    print(f"\n加载医嘱记录: {len(orders)} 条")
    print(f"加载病历记录: {len(emr_records)} 条")

    # 测试各类矛盾检测
    print("\n【测试1】出院矛盾检测:")
    test_order_discharge = OrderRecord(
        patient_id="P001",
        order_time=datetime(2024, 1, 16, 10, 0),
        content="今日出院，予办理",
        order_type="出院医嘱",
        dept="心内科",
    )
    contradictions = detect_discharge_contradiction(test_order_discharge, emr_records)
    print(f"  检测到 {len(contradictions)} 个出院矛盾")
    for c in contradictions:
        print(f"    - 患者 {c.patient_id}: {c.description}")
        print(f"      严重程度: {c.severity}")

    print("\n【测试2】手术矛盾检测:")
    test_order_surgery = OrderRecord(
        patient_id="P002",
        order_time=datetime(2024, 2, 1, 10, 0),
        content="拟行腹腔镜胆囊切除术",
        order_type="手术医嘱",
        dept="普外科",
    )
    contradictions = detect_surgery_contradiction(test_order_surgery, emr_records)
    print(f"  检测到 {len(contradictions)} 个手术矛盾")
    for c in contradictions:
        print(f"    - 患者 {c.patient_id}: {c.description}")

    print("\n【测试3】死亡矛盾检测:")
    test_order_death = OrderRecord(
        patient_id="P003",
        order_time=datetime(2024, 1, 21, 6, 30),
        content="患者死亡，抢救无效",
        order_type="死亡医嘱",
        dept="ICU",
    )
    contradictions = detect_death_contradiction(test_order_death, emr_records)
    print(f"  检测到 {len(contradictions)} 个死亡矛盾")
    for c in contradictions:
        print(f"    - 患者 {c.patient_id}: {c.description}")

    print("\n【测试4】全部矛盾检测:")
    all_contradictions = detect_all_contradictions(orders, emr_records)
    print(f"  共检测到 {len(all_contradictions)} 个矛盾")

    # 统计摘要
    summary = generate_contradiction_summary(all_contradictions)
    print(f"  按类型: {summary['by_type']}")
    print(f"  按严重程度: {summary['by_severity']}")
    print(f"  按患者: {summary['by_patient']}")

    # 转换为 DataFrame
    df = contradictions_to_dataframe(all_contradictions)
    if not df.empty:
        print(f"\n  DataFrame 形状: {df.shape}")
        print(f"  列名: {df.columns.tolist()}")

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)
