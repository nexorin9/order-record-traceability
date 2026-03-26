"""医嘱数据加载和解析模块"""

import os
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any

import pandas as pd


# 常见 HIS 系统字段名映射（不同系统可能使用不同列名）
FIELD_MAPPINGS: Dict[str, List[str]] = {
    "patient_id": ["patient_id", "patientid", "patient_no", "patientno", "patient_no", "id", "病例号", "患者ID", "患者编号"],
    "order_time": ["order_time", "ordertime", "order_date", "orderdate", "医嘱时间", "开立时间", "下达时间"],
    "order_type": ["order_type", "ordertype", "order_class", "orderclass", "医嘱类型", "类别"],
    "content": ["content", "order_content", "ordercontent", "order_text", "ordertext", "医嘱内容", "医嘱名称", "项目"],
    "dept": ["dept", "department", "dept_name", "deptname", "科室", "科室名称", "开立科室"],
    "doctor": ["doctor", "doctor_name", "doctorname", "physician", "医嘱医生", "开立医生", "医生"],
}

# 必填字段
REQUIRED_FIELDS: List[str] = ["patient_id", "order_time", "content"]

# 可选字段
OPTIONAL_FIELDS: List[str] = ["order_type", "dept", "doctor"]


@dataclass
class OrderRecord:
    """医嘱记录数据类"""
    patient_id: str
    order_time: datetime
    content: str
    order_type: Optional[str] = None
    dept: Optional[str] = None
    doctor: Optional[str] = None
    raw_data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """转换为字典格式"""
        return {
            "patient_id": self.patient_id,
            "order_time": self.order_time.strftime("%Y-%m-%d %H:%M:%S") if self.order_time else None,
            "order_type": self.order_type,
            "content": self.content,
            "dept": self.dept,
            "doctor": self.doctor,
        }


def _detect_field_name(df_columns: List[str]) -> Dict[str, str]:
    """
    自动识别 DataFrame 列名对应的标准字段名

    Args:
        df_columns: DataFrame 的列名列表

    Returns:
        标准字段名到实际列名的映射字典
    """
    detected = {}
    df_columns_lower = [str(col).lower().strip() for col in df_columns]

    for std_name, possible_names in FIELD_MAPPINGS.items():
        for i, col in enumerate(df_columns):
            col_lower = str(col).lower().strip()
            if col_lower in [name.lower() for name in possible_names]:
                detected[std_name] = col
                break
    return detected


def _parse_datetime(time_str: Any) -> Optional[datetime]:
    """
    解析时间字符串，支持多种格式

    Args:
        time_str: 时间字符串

    Returns:
        datetime 对象，如果解析失败返回 None
    """
    if pd.isna(time_str):
        return None

    if isinstance(time_str, datetime):
        return time_str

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

    # 尝试 pandas 自动解析
    try:
        return pd.to_datetime(time_str)
    except Exception:
        return None


def _validate_order_record(record: OrderRecord, row_index: int) -> List[str]:
    """
    验证单条医嘱记录的完整性

    Args:
        record: 医嘱记录对象
        row_index: 行索引（用于错误信息）

    Returns:
        警告信息列表（为空表示验证通过）
    """
    warnings_list = []

    if not record.patient_id or str(record.patient_id).strip() == "":
        warnings_list.append(f"行 {row_index + 1}: 患者ID为空")

    if record.order_time is None:
        warnings_list.append(f"行 {row_index + 1}: 医嘱时间为空或格式错误 (patient_id={record.patient_id})")

    if not record.content or str(record.content).strip() == "":
        warnings_list.append(f"行 {row_index + 1}: 医嘱内容为空 (patient_id={record.patient_id})")

    return warnings_list


def load_orders_from_csv(
    file_path: str,
    encoding: str = "utf-8",
    skip_rows: int = 0,
) -> List[OrderRecord]:
    """
    从 CSV 文件加载医嘱数据

    Args:
        file_path: CSV 文件路径
        encoding: 文件编码，默认 utf-8
        skip_rows: 跳过前 N 行（用于跳过表头行）

    Returns:
        医嘱记录列表

    Raises:
        FileNotFoundError: 文件不存在
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")

    # 读取 CSV
    try:
        df = pd.read_csv(file_path, encoding=encoding, skiprows=skip_rows)
    except UnicodeDecodeError:
        # 尝试其他常见编码
        for enc in ["gbk", "gb2312", "gb18030", "latin1"]:
            try:
                df = pd.read_csv(file_path, encoding=enc, skiprows=skip_rows)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError(f"无法解码文件，请检查编码格式: {file_path}")

    return _process_dataframe(df)


def load_orders_from_excel(
    file_path: str,
    sheet_name: Any = 0,
    skip_rows: int = 0,
) -> List[OrderRecord]:
    """
    从 Excel 文件加载医嘱数据

    Args:
        file_path: Excel 文件路径
        sheet_name: 工作表名称或索引，默认 0
        skip_rows: 跳过前 N 行

    Returns:
        医嘱记录列表

    Raises:
        FileNotFoundError: 文件不存在
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")

    try:
        df = pd.read_excel(file_path, sheet_name=sheet_name, skiprows=skip_rows)
    except Exception as e:
        raise ValueError(f"读取 Excel 文件失败: {file_path}, 错误: {e}")

    return _process_dataframe(df)


def _process_dataframe(df: pd.DataFrame) -> List[OrderRecord]:
    """
    处理 DataFrame，转换为 OrderRecord 列表

    Args:
        df: 医嘱数据 DataFrame

    Returns:
        医嘱记录列表
    """
    # 自动识别字段映射
    field_map = _detect_field_name(df.columns.tolist())

    # 检查必填字段
    missing_fields = [f for f in REQUIRED_FIELDS if f not in field_map]
    if missing_fields:
        raise ValueError(
            f"缺少必填字段: {missing_fields}。"
            f"检测到的字段映射: {field_map}。"
            f"请检查 CSV/Excel 列名是否包含: {REQUIRED_FIELDS}"
        )

    # 转换数据
    records = []
    all_warnings = []

    for idx, row in df.iterrows():
        try:
            # 提取各字段值
            patient_id = row.get(field_map.get("patient_id", ""))
            order_time = _parse_datetime(row.get(field_map.get("order_time", "")))
            content = row.get(field_map.get("content", ""))
            order_type = row.get(field_map.get("order_type", None)) if "order_type" in field_map else None
            dept = row.get(field_map.get("dept", None)) if "dept" in field_map else None
            doctor = row.get(field_map.get("doctor", None)) if "doctor" in field_map else None

            # 处理空值
            patient_id = str(patient_id).strip() if pd.notna(patient_id) else ""
            content = str(content).strip() if pd.notna(content) else ""
            order_type = str(order_type).strip() if pd.notna(order_type) else None
            dept = str(dept).strip() if pd.notna(dept) else None
            doctor = str(doctor).strip() if pd.notna(doctor) else None

            # 创建记录
            record = OrderRecord(
                patient_id=patient_id,
                order_time=order_time,
                content=content,
                order_type=order_type,
                dept=dept,
                doctor=doctor,
                raw_data=row.to_dict(),
            )

            # 验证记录
            warnings_list = _validate_order_record(record, idx)
            all_warnings.extend(warnings_list)

            if record.patient_id and record.content:  # 只添加有基本数据的记录
                records.append(record)

        except Exception as e:
            all_warnings.append(f"行 {idx + 1}: 解析错误 ({e})")

    # 输出警告
    if all_warnings:
        for warning in all_warnings:
            warnings.warn(warning)

    return records


def load_orders(file_path: str, **kwargs) -> List[OrderRecord]:
    """
    通用加载函数，自动根据文件扩展名选择加载方式

    Args:
        file_path: 文件路径
        **kwargs: 传递给具体加载函数的参数

    Returns:
        医嘱记录列表
    """
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".csv":
        return load_orders_from_csv(file_path, **kwargs)
    elif ext in [".xlsx", ".xls"]:
        return load_orders_from_excel(file_path, **kwargs)
    else:
        raise ValueError(f"不支持的文件格式: {ext}，仅支持 CSV 和 Excel 文件")


def orders_to_dataframe(records: List[OrderRecord]) -> pd.DataFrame:
    """
    将医嘱记录列表转换为 DataFrame

    Args:
        records: 医嘱记录列表

    Returns:
        DataFrame
    """
    if not records:
        return pd.DataFrame()

    data = [record.to_dict() for record in records]
    return pd.DataFrame(data)


if __name__ == "__main__":
    # 测试代码
    import sys

    # 尝试加载示例数据
    sample_file = os.path.join(os.path.dirname(__file__), "..", "data", "sample_orders.csv")

    if os.path.exists(sample_file):
        print(f"加载测试文件: {sample_file}")
        records = load_orders(sample_file)
        print(f"共加载 {len(records)} 条医嘱记录")

        for i, record in enumerate(records[:3]):
            print(f"\n记录 {i + 1}:")
            print(f"  患者ID: {record.patient_id}")
            print(f"  医嘱时间: {record.order_time}")
            print(f"  医嘱内容: {record.content}")
            print(f"  科室: {record.dept}")
            print(f"  医生: {record.doctor}")

        # 转换为 DataFrame
        df = orders_to_dataframe(records)
        print(f"\nDataFrame 形状: {df.shape}")
    else:
        print(f"示例文件不存在: {sample_file}")
        sys.exit(1)