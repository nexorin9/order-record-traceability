"""配置管理模块 - 管理关键事件类型和关键词配置"""

import os
from typing import Dict, List, Optional
import yaml


# 事件类型枚举
class EventType:
    DISCHARGE = "discharge"          # 出院
    SURGERY = "surgery"              # 手术
    TRANSFER = "transfer"            # 转科
    DEATH = "death"                  # 死亡
    CONSULTATION = "consultation"    # 会诊
    RESCUE = "rescue"                # 抢救


# 事件类型优先级（数字越大优先级越高）
EVENT_PRIORITY: Dict[str, int] = {
    EventType.DEATH: 5,
    EventType.RESCUE: 4,
    EventType.SURGERY: 3,
    EventType.TRANSFER: 2,
    EventType.DISCHARGE: 1,
    EventType.CONSULTATION: 1,
}

# 默认关键词配置
DEFAULT_KEYWORDS: Dict[str, List[str]] = {
    EventType.DISCHARGE: [
        "出院", "今日出院", "准予出院", "办理出院", "出院医嘱",
        "出院带药", "出院小结", "自动出院", "劝其出院"
    ],
    EventType.SURGERY: [
        "手术", "外科手术", "腹腔镜手术", "开腹手术", "微创手术",
        "手术中", "手术后", "手术医嘱", "拟行手术", "急诊手术",
        "择期手术", "限期手术"
    ],
    EventType.TRANSFER: [
        "转科", "转出", "转入", "转院", "转科医嘱",
        "转往", "转入科室", "转科治疗", "转科记录"
    ],
    EventType.DEATH: [
        "死亡", "死亡医嘱", "宣告死亡", "抢救无效", "病危死亡",
        "意外死亡", "突然死亡", "死亡时间", "死亡记录", "死亡病例讨论"
    ],
    EventType.CONSULTATION: [
        "会诊", "会诊医嘱", "申请会诊", "多学科会诊", "MDT会诊",
        "远程会诊", "院外会诊", "科间会诊"
    ],
    EventType.RESCUE: [
        "抢救", "抢救医嘱", "心肺复苏", "气管插管", "电除颤",
        "深静脉穿刺", "抢救中", "积极抢救", "抢救无效"
    ],
}

# 默认配置
DEFAULT_CONFIG: Dict = {
    "event_types": list(EventType.__dict__.keys()),
    "keywords": DEFAULT_KEYWORDS,
    "event_priority": EVENT_PRIORITY,
    "matching": {
        "time_window_hours": 24,       # 匹配时间窗口（小时）
        "min_keyword_overlap": 1,      # 最少关键词重叠数
    },
    "severity": {
        "death": "high",               # 死亡相关为高危
        "surgery": "high",             # 手术相关为高危
        "rescue": "high",              # 抢救相关为高危
        "transfer": "medium",          # 转科为中危
        "discharge": "medium",         # 出院为中危
        "consultation": "low",          # 会诊为低危
    }
}


def load_config(config_path: Optional[str] = None) -> Dict:
    """
    从 YAML 文件加载配置，如果文件不存在或加载失败则返回默认配置

    Args:
        config_path: 配置文件路径，如果为 None 则返回默认配置

    Returns:
        配置字典
    """
    if config_path is None or not os.path.exists(config_path):
        return DEFAULT_CONFIG.copy()

    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            user_config = yaml.safe_load(f)

        # 合并默认配置和用户配置
        merged_config = DEFAULT_CONFIG.copy()
        if user_config:
            # 深度合并关键词
            if 'keywords' in user_config:
                merged_config['keywords'] = {
                    **DEFAULT_KEYWORDS,
                    **user_config.get('keywords', {})
                }
            # 更新其他配置
            merged_config.update({k: v for k, v in user_config.items() if k != 'keywords'})

        return merged_config
    except Exception as e:
        print(f"Warning: 加载配置文件失败 ({config_path}): {e}，使用默认配置")
        return DEFAULT_CONFIG.copy()


def map_keyword_to_event_type(keyword: str, config: Optional[Dict] = None) -> List[str]:
    """
    将关键词映射到事件类型

    Args:
        keyword: 关键词文本
        config: 配置字典，如果为 None 则使用默认配置

    Returns:
        匹配的事件类型列表（按优先级排序）
    """
    if config is None:
        config = DEFAULT_CONFIG

    keywords_dict = config.get('keywords', DEFAULT_KEYWORDS)
    matched_types = []

    for event_type, keywords in keywords_dict.items():
        for kw in keywords:
            if kw in keyword:
                matched_types.append(event_type)
                break

    # 按优先级排序
    priority = config.get('event_priority', EVENT_PRIORITY)
    matched_types.sort(key=lambda x: priority.get(x, 0), reverse=True)

    return matched_types


def get_event_priority(event_type: str, config: Optional[Dict] = None) -> int:
    """获取事件类型的优先级"""
    if config is None:
        config = DEFAULT_CONFIG
    return config.get('event_priority', EVENT_PRIORITY).get(event_type, 0)


def get_severity(event_type: str, config: Optional[Dict] = None) -> str:
    """获取事件类型的严重程度"""
    if config is None:
        config = DEFAULT_CONFIG
    return config.get('severity', {}).get(event_type, "low")


def get_matching_config(config: Optional[Dict] = None) -> Dict:
    """获取匹配相关配置"""
    if config is None:
        config = DEFAULT_CONFIG
    return config.get('matching', {
        "time_window_hours": 24,
        "min_keyword_overlap": 1,
    })


if __name__ == "__main__":
    # 测试配置加载
    print("默认配置加载测试:")
    config = load_config()
    print(f"  事件类型: {list(config.get('keywords', {}).keys())}")
    print(f"  匹配时间窗口: {config.get('matching', {}).get('time_window_hours')} 小时")

    print("\n关键词映射测试:")
    test_texts = [
        "今日出院，予办理",
        "拟行腹腔镜手术",
        "患者死亡，抢救无效",
        "转往心内科继续治疗",
        "请ICU会诊"
    ]
    for text in test_texts:
        matched = map_keyword_to_event_type(text, config)
        print(f"  「{text}」 -> {matched if matched else '未匹配'}")