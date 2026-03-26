"""LLM 辅助矛盾解释模块 - 使用 Claude API 生成矛盾的自然语言解释"""

import os
import time
import logging
from typing import List, Optional, Dict, Any
from dataclasses import dataclass

# 配置日志
logger = logging.getLogger(__name__)

# API 配置
DEFAULT_MODEL = "claude-sonnet-4-20250514"
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_DELAY = 2.0  # 秒


@dataclass
class LLMExplanation:
    """LLM 解释结果"""
    contradiction_id: str  # 矛盾标识
    explanation: str  # 解释文本
    raw_response: Optional[str] = None  # 原始响应
    tokens_used: Optional[int] = None  # 使用的 token 数
    success: bool = True  # 是否成功
    error: Optional[str] = None  # 错误信息


def check_api_key() -> bool:
    """
    检测 ANTHROPIC_API_KEY 是否存在

    Returns:
        True if API key exists, False otherwise
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    return bool(api_key)


def _build_prompt(contradiction: 'Contradiction') -> str:
    """
    构建用于 LLM 解释的矛盾描述 prompt

    Args:
        contradiction: 矛盾对象

    Returns:
        格式化的 prompt 字符串
    """
    # 矛盾类型映射
    type_names = {
        "discharge": "出院",
        "surgery": "手术",
        "transfer": "转科",
        "death": "死亡",
    }

    # 严重程度映射
    severity_names = {
        "high": "高危",
        "medium": "中危",
        "low": "低危",
    }

    event_type = type_names.get(contradiction.contradiction_type, contradiction.contradiction_type)
    severity = severity_names.get(contradiction.severity, contradiction.severity)

    # 格式化时间
    order_time_str = contradiction.order_time.strftime("%Y-%m-%d %H:%M") if contradiction.order_time else "未知"
    emr_time_str = contradiction.emr_time.strftime("%Y-%m-%d %H:%M") if contradiction.emr_time else "未知"

    prompt = f"""你是一位医疗质控专家，负责解释医嘱与病历之间的语义矛盾。

## 矛盾基本信息
- 患者ID: {contradiction.patient_id}
- 矛盾类型: {event_type}矛盾
- 严重程度: {severity}
- 医嘱时间: {order_time_str}
- 病历时间: {emr_time_str}

## 医嘱记录
{contradiction.order_desc}

## 病历记录
{contradiction.emr_desc}

## 系统判断的矛盾描述
{contradiction.description}

## 任务
请用简洁、专业的语言解释这个矛盾：
1. 矛盾的核心问题是什么？
2. 可能的原因是什么？（如操作疏漏、时间判断差异、系统数据不同步等）
3. 建议的核实方向是什么？

请用中文回答，控制在 150 字以内。"""
    return prompt


def _call_claude_api(api_key: str, prompt: str, model: str = DEFAULT_MODEL) -> Dict[str, Any]:
    """
    调用 Claude API

    Args:
        api_key: API 密钥
        prompt: 提示词
        model: 模型名称

    Returns:
        API 响应字典
    """
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)

    response = client.messages.create(
        model=model,
        max_tokens=300,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    return {
        "text": response.content[0].text,
        "tokens": response.usage.input_tokens + response.usage.output_tokens,
    }


def explain_contradiction(
    contradiction: 'Contradiction',
    api_key: Optional[str] = None,
    model: str = DEFAULT_MODEL,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
) -> LLMExplanation:
    """
    对单个矛盾生成 LLM 解释

    Args:
        contradiction: 矛盾对象
        api_key: API 密钥（如果为 None，将从环境变量读取）
        model: Claude 模型名称
        max_retries: 最大重试次数
        retry_delay: 重试间隔（秒）

    Returns:
        LLMExplanation 解释结果
    """
    # 如果没有提供 api_key，从环境变量读取
    if api_key is None:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()

    # 如果仍然没有 API key，返回降级解释
    if not api_key:
        return LLMExplanation(
            contradiction_id=f"{contradiction.patient_id}_{contradiction.contradiction_type}",
            explanation=_get_fallback_explanation(contradiction),
            success=False,
            error="API key not found"
        )

    # 构建矛盾标识
    contradiction_id = f"{contradiction.patient_id}_{contradiction.contradiction_type}"

    # 构建 prompt
    prompt = _build_prompt(contradiction)

    # 带重试的 API 调用
    last_error = None
    for attempt in range(max_retries):
        try:
            result = _call_claude_api(api_key, prompt, model)
            return LLMExplanation(
                contradiction_id=contradiction_id,
                explanation=result["text"].strip(),
                raw_response=result["text"],
                tokens_used=result["tokens"],
                success=True,
            )
        except Exception as e:
            last_error = str(e)
            logger.warning(f"API 调用失败（尝试 {attempt + 1}/{max_retries}）: {e}")
            if attempt < max_retries - 1:
                time.sleep(retry_delay)

    # 所有重试都失败，返回降级解释
    return LLMExplanation(
        contradiction_id=contradiction_id,
        explanation=_get_fallback_explanation(contradiction),
        success=False,
        error=last_error
    )


def _get_fallback_explanation(contradiction: 'Contradiction') -> str:
    """
    获取降级解释（当 API 不可用时使用规则描述）

    Args:
        contradiction: 矛盾对象

    Returns:
        降级解释文本
    """
    type_names = {
        "discharge": "出院",
        "surgery": "手术",
        "transfer": "转科",
        "death": "死亡",
    }

    severity_names = {
        "high": "高危",
        "medium": "中危",
        "low": "低危",
    }

    event_type = type_names.get(contradiction.contradiction_type, contradiction.contradiction_type)
    severity = severity_names.get(contradiction.severity, contradiction.severity)

    return f"【{severity}】{event_type}矛盾：{contradiction.description}（LLM 解释暂不可用）"


def batch_explain_contradictions(
    contradictions: List['Contradiction'],
    api_key: Optional[str] = None,
    model: str = DEFAULT_MODEL,
    batch_size: int = 5,
    delay_between_batches: float = 1.0,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> List[LLMExplanation]:
    """
    批量生成矛盾解释（带批次控制，避免频繁 API 调用）

    Args:
        contradictions: 矛盾列表
        api_key: API 密钥
        model: Claude 模型名称
        batch_size: 每批处理的矛盾数量
        delay_between_batches: 批次之间的延迟（秒）
        max_retries: 最大重试次数

    Returns:
        解释结果列表
    """
    # 检查 API key 是否可用
    if api_key is None:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()

    if not api_key:
        # API key 不可用，所有矛盾返回降级解释
        logger.info("API key 未配置，所有矛盾使用降级解释")
        return [
            LLMExplanation(
                contradiction_id=f"{c.patient_id}_{c.contradiction_type}",
                explanation=_get_fallback_explanation(c),
                success=False,
                error="API key not found"
            )
            for c in contradictions
        ]

    explanations = []

    # 分批处理
    for i in range(0, len(contradictions), batch_size):
        batch = contradictions[i:i + batch_size]

        for contradiction in batch:
            explanation = explain_contradiction(
                contradiction,
                api_key=api_key,
                model=model,
                max_retries=max_retries,
            )
            explanations.append(explanation)

        # 批次之间添加延迟，避免 API 限流
        if i + batch_size < len(contradictions):
            time.sleep(delay_between_batches)

    return explanations


def enrich_contradiction_with_explanation(
    contradiction: 'Contradiction',
    explanation: str,
) -> 'Contradiction':
    """
    将解释结果 enrichment 到矛盾对象

    Args:
        contradiction: 原始矛盾对象
        explanation: LLM 解释文本

    Returns:
        enrichment 后的矛盾对象副本
    """
    # 创建副本以避免修改原始对象
    from copy import copy
    enriched = copy(contradiction)

    # 在 description 后面追加 LLM 解释
    if enriched.description:
        enriched.description = f"{enriched.description}\n\n【LLM 质控建议】{explanation}"
    else:
        enriched.description = f"【LLM 质控建议】{explanation}"

    return enriched


def add_explanations_to_contradictions(
    contradictions: List['Contradiction'],
    explanations: List[LLMExplanation],
) -> List['Contradiction']:
    """
    将 LLM 解释添加到矛盾列表

    Args:
        contradictions: 矛盾列表
        explanations: 解释列表

    Returns:
        enrichment 后的矛盾列表
    """
    # 建立 ID 到解释的映射
    explanation_map = {e.contradiction_id: e for e in explanations}

    enriched_contradictions = []
    for c in contradictions:
        cid = f"{c.patient_id}_{c.contradiction_type}"
        if cid in explanation_map:
            exp = explanation_map[cid]
            enriched = enrich_contradiction_with_explanation(c, exp.explanation)
            enriched_contradictions.append(enriched)
        else:
            enriched_contradictions.append(c)

    return enriched_contradictions


# 为方便导入，引用 Contradiction 类型
from src.contradiction_detector import Contradiction


if __name__ == "__main__":
    import os
    import sys
    from datetime import datetime

    # 添加父目录到 path 以便导入 src 模块
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    # 设置日志
    logging.basicConfig(level=logging.INFO)

    print("=" * 60)
    print("LLM 辅助矛盾解释模块测试")
    print("=" * 60)

    # 检查 API key
    has_api_key = check_api_key()
    status = '已配置' if has_api_key else '未配置'
    print(f"\nAPI Key 配置状态: {status}")

    # 创建测试矛盾
    from src.contradiction_detector import Contradiction
    from src.order_loader import OrderRecord
    from src.emr_loader import EMRRecord

    test_contradiction = Contradiction(
        patient_id="P001",
        event_type="discharge",
        contradiction_type="discharge",
        order_desc="今日出院，予办理出院手续",
        emr_desc="患者病情稳定，继续住院观察，继续抗感染治疗",
        order_time=datetime(2024, 1, 16, 10, 0),
        emr_time=datetime(2024, 1, 16, 14, 0),
        severity="medium",
        description="病程记录显示「继续住院观察」，与出院医嘱矛盾",
    )

    print(f"\n测试矛盾:")
    print(f"  患者: {test_contradiction.patient_id}")
    print(f"  类型: {test_contradiction.contradiction_type}")
    print(f"  描述: {test_contradiction.description}")

    # 测试单个解释
    print("\n【测试】单个矛盾解释:")
    explanation = explain_contradiction(test_contradiction)
    print(f"  成功: {explanation.success}")
    print(f"  解释: {explanation.explanation}")
    if explanation.error:
        print(f"  错误: {explanation.error}")

    # 测试批量解释
    print("\n【测试】批量矛盾解释:")
    test_contradictions = [
        test_contradiction,
        Contradiction(
            patient_id="P002",
            event_type="surgery",
            contradiction_type="surgery",
            order_desc="拟行腹腔镜胆囊切除术",
            emr_desc="患者拒绝手术，要求保守治疗，继续抗感染",
            order_time=datetime(2024, 2, 1, 10, 0),
            emr_time=datetime(2024, 2, 1, 15, 0),
            severity="high",
            description="病程记录显示患者拒绝手术，与手术医嘱矛盾",
        ),
    ]

    explanations = batch_explain_contradictions(
        test_contradictions,
        batch_size=2,
        delay_between_batches=0.5,
    )

    for exp in explanations:
        print(f"  [{exp.contradiction_id}] 成功: {exp.success}")
        print(f"    解释: {exp.explanation[:80]}...")

    # 测试 enrichment
    print("\n【测试】矛盾 enrichment:")
    enriched = add_explanations_to_contradictions(test_contradictions, explanations)
    for e in enriched:
        print(f"  {e.patient_id}: {e.description[:100]}...")

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)