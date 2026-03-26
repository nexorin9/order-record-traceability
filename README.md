# 医嘱-病历双向溯源验证器

## 项目简介

双向验证医嘱与病历文书的一致性：给定患者和时间范围，自动发现「医嘱说X，病历说Y」类型的跨系统语义矛盾，输出矛盾清单和溯源路径，帮助减少医疗差错。

## 功能特性

- **双向溯源**：支持医嘱→病历和病历→医嘱双向验证
- **关键事件检测**：自动识别出院、手术、转科、死亡、会诊、抢救等关键事件
- **矛盾检测**：发现医嘱与病历描述不一致的情况
- **风险评分**：对矛盾进行分类（高危/中危/低危）
- **可视化报告**：生成矛盾热力图、风险趋势图、溯源路径图
- **数据质量检查**：在分析前检查数据完整性
- **CLI 界面**：命令行操作，简洁高效

## 技术栈

- Python 3.10+
- pandas - 数据处理
- matplotlib/plotly - 可视化
- PyYAML - 配置管理
- openpyxl - Excel 支持

## 安装

```bash
pip install -r requirements.txt
```

## 使用方法

### 基本用法

```bash
python main.py --orders data/sample_orders.csv --emr data/sample_emr.csv --output output/
```

### 参数说明

| 参数 | 说明 |
|------|------|
| --orders | 医嘱数据文件路径（CSV/Excel） |
| --emr | 病历数据文件路径（CSV/Excel） |
| --output | 输出目录路径 |
| --config | 配置文件路径（可选） |

### 输出报告

程序运行后会生成：

- `summary_report.md` - 矛盾汇总报告
- `trace_report.md` - 溯源路径详情
- `dept_report.md` - 科室聚合报告
- `visualizations/` - 可视化图表

## 项目结构

```
order-record-traceability/
├── data/                    # 示例数据
├── src/                     # 源代码
│   ├── config.py           # 配置管理
│   ├── order_loader.py     # 医嘱加载
│   ├── emr_loader.py        # 病历加载
│   ├── event_extractor.py   # 事件提取
│   ├── matching_engine.py  # 匹配引擎
│   ├── contradiction_detector.py  # 矛盾检测
│   ├── report_generator.py # 报告生成
│   ├── visualizer.py       # 可视化
│   ├── data_quality.py     # 数据质量
│   └── llm_explainer.py    # LLM 辅助解释
├── main.py                  # CLI 入口
├── requirements.txt        # 依赖清单
├── .gitignore              # Git 忽略配置
├── README.md               # 本文件
└── buymeacoffee.png        # 打赏图片
```

## 示例数据

`data/` 目录包含示例数据集：

- `sample_orders.csv` - 示例医嘱数据
- `sample_emr.csv` - 示例病历数据
- `sample_patients.csv` - 测试用患者数据

示例数据均为模拟数据，仅供测试使用。

## 适用场景

- 医务科、病案室日常质控
- 医保对账前的数据核查
- 等级评审前的数据自查
- 信息科系统集成验证

## 注意事项

- 请确保导入的 CSV/Excel 文件包含必要的字段（患者ID、时间、内容等）
- 矛盾检测结果仅供参考，最终判断需人工复核
- 建议定期备份原始数据

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
