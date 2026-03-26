"""病历数据加载和解析模块"""

import os
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any

import pandas as pd


# 常见 EMR 系统字段名映射（不同系统可能使用不同列名）
FIELD_MAPPINGS: Dict[str, List[str]] = {
    "patient_id": ["patient_id", "patientid", "patient_no", "patientno", "patient_no", "id", "病例号", "患者ID", "患者编号"],
    "record_time": ["record_time", "recordtime", "record_date", "recorddate", "病历时间", "记录时间", "文书时间", "时间"],
    "record_type": ["record_type", "recordtype", "record_class", "recordclass", "文书类型", "病历类型", "类型", "记录类型"],
    "content": ["content", "record_content", "recordcontent", "record_text", "recordtext", "病历内容", "文书内容", "内容", "描述"],
    "dept": ["dept", "department", "dept_name", "deptname", "科室", "科室名称", "记录科室"],
    "author": ["author", "author_name", "authorname", "doctor", "physician", "病历作者", "书写医生", "记录人", "医生"],
}

# 必填字段
REQUIRED_FIELDS: List[str] = ["patient_id", "record_time", "content"]

# 可选字段
OPTIONAL_FIELDS: List[str] = ["record_type", "dept", "author"]


@dataclass
class EMRRecord:
    """病历记录数据类"""
    patient_id: str
    record_time: datetime
    content: str
    record_type: Optional[str] = None
    dept: Optional[str] = None
    author: Optional[str] = None
    raw_data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """转换为字典格式"""
        return {
            "patient_id": self.patient_id,
            "record_time": self.record_time.strftime("%Y-%m-%d %H:%M:%S") if self.record_time else None,
            "record_type": self.record_type,
            "content": self.content,
            "dept": self.dept,
            "author": self.author,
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


def _validate_emr_record(record: EMRRecord, row_index: int) -> List[str]:
    """
    验证单条病历记录的完整性

    Args:
        record: 病历记录对象
        row_index: 行索引（用于错误信息）

    Returns:
        警告信息列表（为空表示验证通过）
    """
    warnings_list = []

    if not record.patient_id or str(record.patient_id).strip() == "":
        warnings_list.append(f"行 {row_index + 1}: 患者ID为空")

    if record.record_time is None:
        warnings_list.append(f"行 {row_index + 1}: 病历时间为空或格式错误 (patient_id={record.patient_id})")

    if not record.content or str(record.content).strip() == "":
        warnings_list.append(f"行 {row_index + 1}: 病历内容为空 (patient_id={record.patient_id})")

    return warnings_list


def load_emr_from_csv(
    file_path: str,
    encoding: str = "utf-8",
    skip_rows: int = 0,
) -> List[EMRRecord]:
    """
    从 CSV 文件加载病历数据

    Args:
        file_path: CSV 文件路径
        encoding: 文件编码，默认 utf-8
        skip_rows: 跳过前 N 行（用于跳过表头行）

    Returns:
        病历记录列表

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


def load_emr_from_excel(
    file_path: str,
    sheet_name: Any = 0,
    skip_rows: int = 0,
) -> List[EMRRecord]:
    """
    从 Excel 文件加载病历数据

    Args:
        file_path: Excel 文件路径
        sheet_name: 工作表名称或索引，默认 0
        skip_rows: 跳过前 N 行

    Returns:
        病历记录列表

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


def _process_dataframe(df: pd.DataFrame) -> List[EMRRecord]:
    """
    处理 DataFrame，转换为 EMRRecord 列表

    Args:
        df: 病历数据 DataFrame

    Returns:
        病历记录列表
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
            record_time = _parse_datetime(row.get(field_map.get("record_time", "")))
            content = row.get(field_map.get("content", ""))
            record_type = row.get(field_map.get("record_type", None)) if "record_type" in field_map else None
            dept = row.get(field_map.get("dept", None)) if "dept" in field_map else None
            author = row.get(field_map.get("author", None)) if "author" in field_map else None

            # 处理空值
            patient_id = str(patient_id).strip() if pd.notna(patient_id) else ""
            content = str(content).strip() if pd.notna(content) else ""
            record_type = str(record_type).strip() if pd.notna(record_type) else None
            dept = str(dept).strip() if pd.notna(dept) else None
            author = str(author).strip() if pd.notna(author) else None

            # 创建记录
            record = EMRRecord(
                patient_id=patient_id,
                record_time=record_time,
                content=content,
                record_type=record_type,
                dept=dept,
                author=author,
                raw_data=row.to_dict(),
            )

            # 验证记录
            warnings_list = _validate_emr_record(record, idx)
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


def load_emr(file_path: str, **kwargs) -> List[EMRRecord]:
    """
    通用加载函数，自动根据文件扩展名选择加载方式

    Args:
        file_path: 文件路径
        **kwargs: 传递给具体加载函数的参数

    Returns:
        病历记录列表
    """
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".csv":
        return load_emr_from_csv(file_path, **kwargs)
    elif ext in [".xlsx", ".xls"]:
        return load_emr_from_excel(file_path, **kwargs)
    else:
        raise ValueError(f"不支持的文件格式: {ext}，仅支持 CSV 和 Excel 文件")


def emr_to_dataframe(records: List[EMRRecord]) -> pd.DataFrame:
    """
    将病历记录列表转换为 DataFrame

    Args:
        records: 病历记录列表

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
    sample_file = os.path.join(os.path.dirname(__file__), "..", "data", "sample_emr.csv")

    if os.path.exists(sample_file):
        print(f"加载测试文件: {sample_file}")
        records = load_emr(sample_file)
        print(f"共加载 {len(records)} 条病历记录")

        for i, record in enumerate(records[:3]):
            print(f"\n记录 {i + 1}:")
            print(f"  患者ID: {record.patient_id}")
            print(f"  病历时间: {record.record_time}")
            print(f"  病历类型: {record.record_type}")
            print(f"  病历内容: {record.content[:50]}...")
            print(f"  科室: {record.dept}")
            print(f"  作者: {record.author}")

        # 转换为 DataFrame
        df = emr_to_dataframe(records)
        print(f"\nDataFrame 形状: {df.shape}")
    else:
        print(f"示例文件不存在: {sample_file}")
        sys.exit(1)