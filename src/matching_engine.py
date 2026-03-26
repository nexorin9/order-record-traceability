"""双向溯源匹配引擎 - 实现医嘱与病历之间的双向匹配"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, Any

from src.config import (
    load_config,
    get_matching_config,
    get_event_priority,
    EventType,
)
from src.order_loader import OrderRecord
from src.emr_loader import EMRRecord
from src.event_extractor import ExtractedEvent, extract_events_from_order, extract_events_from_emr


# 匹配结果数据类
@dataclass
class MatchResult:
    """匹配结果数据类"""
    source_type: str  # 'order' 或 'emr'
    source_record: Any  # 源记录（OrderRecord 或 EMRRecord）
    matched_record: Any  # 匹配的记录
    source_event: Optional[ExtractedEvent] = None  # 源提取的事件
    matched_event: Optional[ExtractedEvent] = None  # 匹配记录中的事件
    match_score: float = 0.0  # 匹配分数（0-1）
    match_reason: str = ""  # 匹配原因
    time_diff_hours: float = 0.0  # 时间差（小时）
    keyword_overlap: List[str] = field(default_factory=list)  # 关键词重叠列表
    is_confident: bool = False  # 是否高置信度匹配

    def to_dict(self) -> Dict:
        """转换为字典格式"""
        return {
            "source_type": self.source_type,
            "source_patient_id": self.source_record.patient_id if hasattr(self.source_record, 'patient_id') else None,
            "matched_patient_id": self.matched_record.patient_id if hasattr(self.matched_record, 'patient_id') else None,
            "source_time": self.source_record.order_time.strftime("%Y-%m-%d %H:%M:%S") if hasattr(self.source_record, 'order_time') and self.source_record.order_time else (
                self.source_record.record_time.strftime("%Y-%m-%d %H:%M:%S") if hasattr(self.source_record, 'record_time') and self.source_record.record_time else None
            ),
            "matched_time": self.matched_record.record_time.strftime("%Y-%m-%d %H:%M:%S") if hasattr(self.matched_record, 'record_time') and self.matched_record.record_time else (
                self.matched_record.order_time.strftime("%Y-%m-%d %H:%M:%S") if hasattr(self.matched_record, 'order_time') and self.matched_record.order_time else None
            ),
            "match_score": self.match_score,
            "match_reason": self.match_reason,
            "time_diff_hours": self.time_diff_hours,
            "keyword_overlap": self.keyword_overlap,
            "is_confident": self.is_confident,
        }


class OrderToEMRMatcher:
    """医嘱 -> 病历 匹配器"""

    def __init__(self, config: Optional[Dict] = None):
        """
        初始化匹配器

        Args:
            config: 配置字典
        """
        self.config = config if config is not None else load_config()
        matching_config = get_matching_config(self.config)
        self.time_window_hours = matching_config.get('time_window_hours', 24)
        self.min_keyword_overlap = matching_config.get('min_keyword_overlap', 1)

    def _calculate_time_diff(self, order_time: datetime, emr_time: datetime) -> float:
        """计算时间差（小时）"""
        if order_time is None or emr_time is None:
            return float('inf')
        diff = abs((order_time - emr_time).total_seconds() / 3600)
        return diff

    def _calculate_keyword_overlap(
        self,
        order_keywords: List[str],
        emr_content: str,
        emr_keywords: List[str] = None
    ) -> List[str]:
        """
        计算关键词重叠

        Args:
            order_keywords: 医嘱匹配到的关键词
            emr_content: 病历内容
            emr_keywords: 病历匹配到的关键词（可选）

        Returns:
            重叠的关键词列表
        """
        overlap = []
        emr_content_lower = emr_content.lower()

        for kw in order_keywords:
            if kw in emr_content_lower:
                overlap.append(kw)

        # 如果提供了病历关键词，也检查
        if emr_keywords:
            for kw in emr_keywords:
                if kw in emr_content_lower and kw not in overlap:
                    overlap.append(kw)

        return overlap

    def _calculate_match_score(
        self,
        keyword_overlap: List[str],
        time_diff_hours: float,
        event_priority: int
    ) -> float:
        """
        计算匹配分数

        Args:
            keyword_overlap: 关键词重叠列表
            time_diff_hours: 时间差（小时）
            event_priority: 事件优先级

        Returns:
            匹配分数（0-1）
        """
        # 关键词权重（占60%）
        keyword_score = min(len(keyword_overlap) / 3.0, 1.0) * 0.6

        # 时间权重（占30%）：时间越近分数越高
        if time_diff_hours <= self.time_window_hours:
            time_score = (1 - time_diff_hours / self.time_window_hours) * 0.3
        else:
            time_score = 0

        # 优先级权重（占10%）
        priority_score = min(event_priority / 5.0, 1.0) * 0.1

        return keyword_score + time_score + priority_score

    def match_order_to_emr(
        self,
        order: OrderRecord,
        emr_records: List[EMRRecord],
        order_events: Optional[List[ExtractedEvent]] = None,
    ) -> List[MatchResult]:
        """
        给定医嘱，在病历中找到对应的记录段落

        Args:
            order: 医嘱记录
            emr_records: 病历记录列表
            order_events: 医嘱对应的事件列表（可选，如果为None则重新提取）

        Returns:
            匹配结果列表
        """
        if order_events is None:
            order_events = extract_events_from_order(
                order.content,
                order.order_time,
                order.patient_id,
                self.config
            )

        # 如果医嘱没有提取到事件，尝试基于内容的简单匹配
        if not order_events:
            # 使用关键词匹配查找可能的病历
            return self._match_by_content_fallback(order, emr_records)

        results = []

        # 按患者ID过滤病历记录
        relevant_emr = [emr for emr in emr_records if emr.patient_id == order.patient_id]

        for order_event in order_events:
            # 查找时间窗口内的病历
            matched_emr = []

            for emr in relevant_emr:
                if emr.record_time is None:
                    continue

                time_diff = self._calculate_time_diff(order_event.event_time, emr.record_time)

                if time_diff <= self.time_window_hours:
                    # 提取病历中的事件
                    emr_events = extract_events_from_emr(
                        emr.content,
                        emr.record_time,
                        emr.patient_id,
                        emr.record_type,
                        self.config
                    )

                    # 检查事件类型是否匹配
                    for emr_event in emr_events:
                        if emr_event.event_type == order_event.event_type:
                            # 计算关键词重叠
                            keyword_overlap = self._calculate_keyword_overlap(
                                order_event.matched_keywords,
                                emr.content,
                                emr_event.matched_keywords
                            )

                            # 计算匹配分数
                            match_score = self._calculate_match_score(
                                keyword_overlap,
                                time_diff,
                                order_event.priority
                            )

                            # 判断是否高置信度（分数>0.5且有关键词重叠）
                            is_confident = (
                                match_score > 0.5 and
                                len(keyword_overlap) >= self.min_keyword_overlap
                            )

                            result = MatchResult(
                                source_type='order',
                                source_record=order,
                                source_event=order_event,
                                matched_record=emr,
                                matched_event=emr_event,
                                match_score=match_score,
                                match_reason=f"事件类型匹配: {order_event.event_type}",
                                time_diff_hours=time_diff,
                                keyword_overlap=keyword_overlap,
                                is_confident=is_confident
                            )
                            matched_emr.append(result)

            # 如果没有找到事件级别的匹配，尝试内容匹配
            if not matched_emr:
                for emr in relevant_emr:
                    if emr.record_time is None:
                        continue

                    time_diff = self._calculate_time_diff(order_event.event_time, emr.record_time)

                    if time_diff <= self.time_window_hours:
                        keyword_overlap = self._calculate_keyword_overlap(
                            order_event.matched_keywords,
                            emr.content
                        )

                        if keyword_overlap:
                            match_score = self._calculate_match_score(
                                keyword_overlap,
                                time_diff,
                                order_event.priority
                            )

                            result = MatchResult(
                                source_type='order',
                                source_record=order,
                                source_event=order_event,
                                matched_record=emr,
                                matched_event=None,
                                match_score=match_score,
                                match_reason=f"内容关键词匹配: {', '.join(keyword_overlap)}",
                                time_diff_hours=time_diff,
                                keyword_overlap=keyword_overlap,
                                is_confident=match_score > 0.5 and len(keyword_overlap) >= 2
                            )
                            matched_emr.append(result)

            results.extend(matched_emr)

        # 去重：同一医嘱匹配到同一病历只保留分数最高的
        return self._deduplicate_results(results)

    def _match_by_content_fallback(
        self,
        order: OrderRecord,
        emr_records: List[EMRRecord]
    ) -> List[MatchResult]:
        """
        基于内容的降级匹配（当没有提取到事件时使用）

        Args:
            order: 医嘱记录
            emr_records: 病历记录列表

        Returns:
            匹配结果列表
        """
        results = []
        relevant_emr = [emr for emr in emr_records if emr.patient_id == order.patient_id]

        for emr in relevant_emr:
            if emr.record_time is None or order.order_time is None:
                continue

            time_diff = self._calculate_time_diff(order.order_time, emr.record_time)

            if time_diff <= self.time_window_hours:
                # 简单关键词匹配
                keyword_overlap = self._calculate_keyword_overlap(
                    [order.content],
                    emr.content
                )

                if keyword_overlap:
                    match_score = self._calculate_match_score(
                        keyword_overlap,
                        time_diff,
                        1  # 默认优先级
                    )

                    result = MatchResult(
                        source_type='order',
                        source_record=order,
                        source_event=None,
                        matched_record=emr,
                        matched_event=None,
                        match_score=match_score,
                        match_reason=f"内容模糊匹配",
                        time_diff_hours=time_diff,
                        keyword_overlap=keyword_overlap,
                        is_confident=False
                    )
                    results.append(result)

        return results

    def _deduplicate_results(self, results: List[MatchResult]) -> List[MatchResult]:
        """去重：同一医嘱匹配到同一病历只保留分数最高的"""
        seen = {}
        for result in results:
            key = (
                result.source_record.patient_id,
                result.source_event.event_type if result.source_event else 'none',
                result.matched_record.patient_id,
                id(result.matched_record)
            )
            if key not in seen or result.match_score > seen[key].match_score:
                seen[key] = result
        return list(seen.values())


class EMRToOrderMatcher:
    """病历 -> 医嘱 匹配器"""

    def __init__(self, config: Optional[Dict] = None):
        """
        初始化匹配器

        Args:
            config: 配置字典
        """
        self.config = config if config is not None else load_config()
        matching_config = get_matching_config(self.config)
        self.time_window_hours = matching_config.get('time_window_hours', 24)
        self.min_keyword_overlap = matching_config.get('min_keyword_overlap', 1)

    def _calculate_time_diff(self, emr_time: datetime, order_time: datetime) -> float:
        """计算时间差（小时）"""
        if emr_time is None or order_time is None:
            return float('inf')
        diff = abs((emr_time - order_time).total_seconds() / 3600)
        return diff

    def _calculate_keyword_overlap(
        self,
        emr_keywords: List[str],
        order_content: str
    ) -> List[str]:
        """
        计算关键词重叠

        Args:
            emr_keywords: 病历匹配到的关键词
            order_content: 医嘱内容

        Returns:
            重叠的关键词列表
        """
        overlap = []
        order_content_lower = order_content.lower()

        for kw in emr_keywords:
            if kw in order_content_lower:
                overlap.append(kw)

        return overlap

    def _calculate_match_score(
        self,
        keyword_overlap: List[str],
        time_diff_hours: float,
        event_priority: int
    ) -> float:
        """
        计算匹配分数

        Args:
            keyword_overlap: 关键词重叠列表
            time_diff_hours: 时间差（小时）
            event_priority: 事件优先级

        Returns:
            匹配分数（0-1）
        """
        # 关键词权重（占60%）
        keyword_score = min(len(keyword_overlap) / 3.0, 1.0) * 0.6

        # 时间权重（占30%）
        if time_diff_hours <= self.time_window_hours:
            time_score = (1 - time_diff_hours / self.time_window_hours) * 0.3
        else:
            time_score = 0

        # 优先级权重（占10%）
        priority_score = min(event_priority / 5.0, 1.0) * 0.1

        return keyword_score + time_score + priority_score

    def match_emr_to_order(
        self,
        emr: EMRRecord,
        order_records: List[OrderRecord],
        emr_events: Optional[List[ExtractedEvent]] = None,
    ) -> List[MatchResult]:
        """
        给定病历事件，在医嘱中找到对应的记录

        Args:
            emr: 病历记录
            order_records: 医嘱记录列表
            emr_events: 病历对应的事件列表（可选）

        Returns:
            匹配结果列表
        """
        if emr_events is None:
            emr_events = extract_events_from_emr(
                emr.content,
                emr.record_time,
                emr.patient_id,
                emr.record_type,
                self.config
            )

        # 如果病历没有提取到事件，尝试基于内容的简单匹配
        if not emr_events:
            return self._match_by_content_fallback(emr, order_records)

        results = []

        # 按患者ID过滤医嘱记录
        relevant_orders = [order for order in order_records if order.patient_id == emr.patient_id]

        for emr_event in emr_events:
            matched_orders = []

            for order in relevant_orders:
                if order.order_time is None:
                    continue

                time_diff = self._calculate_time_diff(emr_event.event_time, order.order_time)

                if time_diff <= self.time_window_hours:
                    # 提取医嘱中的事件
                    order_events = extract_events_from_order(
                        order.content,
                        order.order_time,
                        order.patient_id,
                        self.config
                    )

                    # 检查事件类型是否匹配
                    for order_event in order_events:
                        if order_event.event_type == emr_event.event_type:
                            # 计算关键词重叠
                            keyword_overlap = self._calculate_keyword_overlap(
                                emr_event.matched_keywords,
                                order.content
                            )

                            # 计算匹配分数
                            match_score = self._calculate_match_score(
                                keyword_overlap,
                                time_diff,
                                emr_event.priority
                            )

                            # 判断是否高置信度
                            is_confident = (
                                match_score > 0.5 and
                                len(keyword_overlap) >= self.min_keyword_overlap
                            )

                            result = MatchResult(
                                source_type='emr',
                                source_record=emr,
                                source_event=emr_event,
                                matched_record=order,
                                matched_event=order_event,
                                match_score=match_score,
                                match_reason=f"事件类型匹配: {emr_event.event_type}",
                                time_diff_hours=time_diff,
                                keyword_overlap=keyword_overlap,
                                is_confident=is_confident
                            )
                            matched_orders.append(result)

            # 如果没有找到事件级别的匹配，尝试内容匹配
            if not matched_orders:
                for order in relevant_orders:
                    if order.order_time is None:
                        continue

                    time_diff = self._calculate_time_diff(emr_event.event_time, order.order_time)

                    if time_diff <= self.time_window_hours:
                        keyword_overlap = self._calculate_keyword_overlap(
                            emr_event.matched_keywords,
                            order.content
                        )

                        if keyword_overlap:
                            match_score = self._calculate_match_score(
                                keyword_overlap,
                                time_diff,
                                emr_event.priority
                            )

                            result = MatchResult(
                                source_type='emr',
                                source_record=emr,
                                source_event=emr_event,
                                matched_record=order,
                                matched_event=None,
                                match_score=match_score,
                                match_reason=f"内容关键词匹配: {', '.join(keyword_overlap)}",
                                time_diff_hours=time_diff,
                                keyword_overlap=keyword_overlap,
                                is_confident=match_score > 0.5 and len(keyword_overlap) >= 2
                            )
                            matched_orders.append(result)

            results.extend(matched_orders)

        # 去重
        return self._deduplicate_results(results)

    def _match_by_content_fallback(
        self,
        emr: EMRRecord,
        order_records: List[OrderRecord]
    ) -> List[MatchResult]:
        """
        基于内容的降级匹配（当没有提取到事件时使用）
        """
        results = []
        relevant_orders = [order for order in order_records if order.patient_id == emr.patient_id]

        for order in relevant_orders:
            if order.order_time is None or emr.record_time is None:
                continue

            time_diff = self._calculate_time_diff(emr.record_time, order.order_time)

            if time_diff <= self.time_window_hours:
                # 简单关键词匹配
                keyword_overlap = self._calculate_keyword_overlap(
                    [emr.content],
                    order.content
                )

                if keyword_overlap:
                    match_score = self._calculate_match_score(
                        keyword_overlap,
                        time_diff,
                        1
                    )

                    result = MatchResult(
                        source_type='emr',
                        source_record=emr,
                        source_event=None,
                        matched_record=order,
                        matched_event=None,
                        match_score=match_score,
                        match_reason=f"内容模糊匹配",
                        time_diff_hours=time_diff,
                        keyword_overlap=keyword_overlap,
                        is_confident=False
                    )
                    results.append(result)

        return results

    def _deduplicate_results(self, results: List[MatchResult]) -> List[MatchResult]:
        """去重：同一病历匹配到同一医嘱只保留分数最高的"""
        seen = {}
        for result in results:
            key = (
                result.source_record.patient_id,
                result.source_event.event_type if result.source_event else 'none',
                result.matched_record.patient_id,
                id(result.matched_record)
            )
            if key not in seen or result.match_score > seen[key].match_score:
                seen[key] = result
        return list(seen.values())


def match_order_to_emr(
    order: OrderRecord,
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None
) -> List[MatchResult]:
    """
    给定医嘱事件，在病历中找到对应记录段落

    Args:
        order: 医嘱记录
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        匹配结果列表
    """
    matcher = OrderToEMRMatcher(config)
    return matcher.match_order_to_emr(order, emr_records)


def match_emr_to_order(
    emr: EMRRecord,
    order_records: List[OrderRecord],
    config: Optional[Dict] = None
) -> List[MatchResult]:
    """
    给定病历事件，在医嘱中找到对应记录

    Args:
        emr: 病历记录
        order_records: 医嘱记录列表
        config: 配置字典

    Returns:
        匹配结果列表
    """
    matcher = EMRToOrderMatcher(config)
    return matcher.match_emr_to_order(emr, order_records)


def batch_match_order_to_emr(
    order_records: List[OrderRecord],
    emr_records: List[EMRRecord],
    config: Optional[Dict] = None
) -> List[MatchResult]:
    """
    批量匹配：所有医嘱到病历

    Args:
        order_records: 医嘱记录列表
        emr_records: 病历记录列表
        config: 配置字典

    Returns:
        所有匹配结果列表
    """
    matcher = OrderToEMRMatcher(config)
    all_results = []

    for order in order_records:
        results = matcher.match_order_to_emr(order, emr_records)
        all_results.extend(results)

    return all_results


def batch_match_emr_to_order(
    emr_records: List[EMRRecord],
    order_records: List[OrderRecord],
    config: Optional[Dict] = None
) -> List[MatchResult]:
    """
    批量匹配：所有病历到医嘱

    Args:
        emr_records: 病历记录列表
        order_records: 医嘱记录列表
        config: 配置字典

    Returns:
        所有匹配结果列表
    """
    matcher = EMRToOrderMatcher(config)
    all_results = []

    for emr in emr_records:
        results = matcher.match_emr_to_order(emr, order_records)
        all_results.extend(results)

    return all_results


def match_results_to_dataframe(results: List[MatchResult]) -> 'pd.DataFrame':
    """
    将匹配结果列表转换为 DataFrame

    Args:
        results: 匹配结果列表

    Returns:
        DataFrame
    """
    import pandas as pd

    if not results:
        return pd.DataFrame()

    data = [result.to_dict() for result in results]
    return pd.DataFrame(data)


if __name__ == "__main__":
    # 测试代码
    import os
    from datetime import datetime

    print("=" * 60)
    print("双向溯源匹配引擎测试")
    print("=" * 60)

    # 加载示例数据
    data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    orders_file = os.path.join(data_dir, "sample_orders.csv")
    emr_file = os.path.join(data_dir, "sample_emr.csv")

    # 导入加载器
    from src.order_loader import load_orders
    from src.emr_loader import load_emr

    # 加载数据
    orders = load_orders(orders_file)
    emr_records = load_emr(emr_file)

    print(f"\n加载医嘱记录: {len(orders)} 条")
    print(f"加载病历记录: {len(emr_records)} 条")

    # 测试1：Order -> EMR 匹配
    print("\n【测试1】Order -> EMR 匹配:")
    for order in orders[:5]:
        events = extract_events_from_order(order.content, order.order_time, order.patient_id)
        if events:
            print(f"\n  医嘱: {order.content} (时间: {order.order_time})")
            print(f"    提取事件: {[e.event_type for e in events]}")

            results = match_order_to_emr(order, emr_records)
            if results:
                for r in results[:2]:  # 只显示前2个
                    print(f"    -> 匹配病历: {r.matched_record.content[:30]}...")
                    print(f"       分数: {r.match_score:.2f}, 时间差: {r.time_diff_hours:.1f}h, 置信度: {r.is_confident}")
            else:
                print(f"    -> 无匹配病历")

    # 测试2：EMR -> Order 匹配
    print("\n【测试2】EMR -> Order 匹配:")
    for emr in emr_records[:5]:
        events = extract_events_from_emr(emr.content, emr.record_time, emr.patient_id, emr.record_type)
        if events:
            print(f"\n  病历: {emr.content[:30]}... (时间: {emr.record_time})")
            print(f"    提取事件: {[e.event_type for e in events]}")

            results = match_emr_to_order(emr, orders)
            if results:
                for r in results[:2]:
                    print(f"    -> 匹配医嘱: {r.matched_record.content}")
                    print(f"       分数: {r.match_score:.2f}, 时间差: {r.time_diff_hours:.1f}h, 置信度: {r.is_confident}")
            else:
                print(f"    -> 无匹配医嘱")

    # 测试3：批量匹配
    print("\n【测试3】批量匹配:")
    order_to_emr_results = batch_match_order_to_emr(orders, emr_records)
    emr_to_order_results = batch_match_emr_to_order(emr_records, orders)

    print(f"  Order -> EMR 匹配结果: {len(order_to_emr_results)} 条")
    print(f"  EMR -> Order 匹配结果: {len(emr_to_order_results)} 条")

    # 转换为 DataFrame
    df = match_results_to_dataframe(order_to_emr_results)
    print(f"  匹配结果 DataFrame 形状: {df.shape}")
    print(f"  高置信度匹配: {(df['is_confident'] == True).sum() if not df.empty else 0} 条")

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)