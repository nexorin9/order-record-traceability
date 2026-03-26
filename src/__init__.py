"""医嘱-病历双向溯源验证器 - 源代码包"""

from .config import (
    EventType,
    DEFAULT_CONFIG,
    DEFAULT_KEYWORDS,
    EVENT_PRIORITY,
    load_config,
    map_keyword_to_event_type,
    get_event_priority,
    get_severity,
    get_matching_config,
)

from .order_loader import (
    OrderRecord,
    load_orders,
    load_orders_from_csv,
    load_orders_from_excel,
    orders_to_dataframe,
)

from .emr_loader import (
    EMRRecord,
    load_emr,
    load_emr_from_csv,
    load_emr_from_excel,
    emr_to_dataframe,
)

from .event_extractor import (
    ExtractedEvent,
    extract_events_from_order,
    extract_events_from_emr,
    extract_all_events,
    deduplicate_events,
    events_to_dataframe,
)

from .report_generator import (
    ReportHeader,
    TracePath,
    DeptReport,
    calculate_risk_score,
    calculate_patient_risk_scores,
    generate_summary_report,
    generate_trace_report,
    generate_dept_report,
    to_markdown,
    to_dataframe,
    dept_report_to_markdown,
    dept_report_to_dataframe,
)

from .visualizer import (
    plot_contradiction_heatmap,
    plot_risk_trend,
    plot_trace_path,
    plot_event_timeline,
    plot_dept_heatmap,
    generate_all_visualizations,
)

from .llm_explainer import (
    check_api_key,
    explain_contradiction,
    batch_explain_contradictions,
    add_explanations_to_contradictions,
    LLMExplanation,
)

from .data_quality import (
    QualityIssue,
    QualityReport,
    check_order_quality,
    check_emr_quality,
    cross_reference_quality,
    generate_quality_report,
    quality_report_to_markdown,
)

__all__ = [
    "EventType",
    "DEFAULT_CONFIG",
    "DEFAULT_KEYWORDS",
    "EVENT_PRIORITY",
    "load_config",
    "map_keyword_to_event_type",
    "get_event_priority",
    "get_severity",
    "get_matching_config",
    "OrderRecord",
    "load_orders",
    "load_orders_from_csv",
    "load_orders_from_excel",
    "orders_to_dataframe",
    "EMRRecord",
    "load_emr",
    "load_emr_from_csv",
    "load_emr_from_excel",
    "emr_to_dataframe",
    "ExtractedEvent",
    "extract_events_from_order",
    "extract_events_from_emr",
    "extract_all_events",
    "deduplicate_events",
    "events_to_dataframe",
    "ReportHeader",
    "TracePath",
    "DeptReport",
    "calculate_risk_score",
    "calculate_patient_risk_scores",
    "generate_summary_report",
    "generate_trace_report",
    "generate_dept_report",
    "to_markdown",
    "to_dataframe",
    "dept_report_to_markdown",
    "dept_report_to_dataframe",
    "plot_contradiction_heatmap",
    "plot_risk_trend",
    "plot_trace_path",
    "plot_event_timeline",
    "plot_dept_heatmap",
    "generate_all_visualizations",
    "check_api_key",
    "explain_contradiction",
    "batch_explain_contradictions",
    "add_explanations_to_contradictions",
    "LLMExplanation",
    "QualityIssue",
    "QualityReport",
    "check_order_quality",
    "check_emr_quality",
    "cross_reference_quality",
    "generate_quality_report",
    "quality_report_to_markdown",
]