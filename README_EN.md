# Order-Record Bidirectional Traceability Verifier

## Project Overview

Bidirectionally verifies the consistency between medical orders and clinical records: given a patient and time range, automatically detects cross-system semantic contradictions of the type "order says X, record says Y", outputs contradiction lists and traceability paths, helping reduce medical errors.

## Features

- **Bidirectional Traceability**: Supports both order-to-record and record-to-order verification
- **Key Event Detection**: Automatically identifies critical events such as discharge, surgery, transfer, death, consultation, and rescue
- **Contradiction Detection**: Detects inconsistencies between orders and record descriptions
- **Risk Scoring**: Classifies contradictions (high/medium/low risk)
- **Visual Reports**: Generates contradiction heatmaps, risk trend charts, and traceability path diagrams
- **Data Quality Check**: Validates data integrity before analysis
- **CLI Interface**: Command-line operation, clean and efficient

## Tech Stack

- Python 3.10+
- pandas - Data processing
- matplotlib/plotly - Visualization
- PyYAML - Configuration management
- openpyxl - Excel support

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### Basic Usage

```bash
python main.py --orders data/sample_orders.csv --emr data/sample_emr.csv --output output/
```

### Parameter Description

| Parameter | Description |
|-----------|-------------|
| --orders | Path to orders data file (CSV/Excel) |
| --emr | Path to EMR data file (CSV/Excel) |
| --output | Output directory path |
| --config | Config file path (optional) |

### Output Reports

After running, the program generates:

- `summary_report.md` - Contradiction summary report
- `trace_report.md` - Traceability path details
- `dept_report.md` - Department aggregation report
- `visualizations/` - Visualization charts

## Project Structure

```
order-record-traceability/
├── data/                    # Sample data
├── src/                     # Source code
│   ├── config.py           # Configuration management
│   ├── order_loader.py     # Order loader
│   ├── emr_loader.py        # EMR loader
│   ├── event_extractor.py   # Event extractor
│   ├── matching_engine.py  # Matching engine
│   ├── contradiction_detector.py  # Contradiction detector
│   ├── report_generator.py # Report generator
│   ├── visualizer.py       # Visualizer
│   ├── data_quality.py     # Data quality
│   └── llm_explainer.py    # LLM auxiliary explanation
├── main.py                  # CLI entry point
├── requirements.txt        # Dependencies
├── .gitignore              # Git ignore config
├── README.md               # This file
└── buymeacoffee.png        # Donation image
```

## Sample Data

The `data/` directory contains sample datasets:

- `sample_orders.csv` - Sample orders data
- `sample_emr.csv` - Sample EMR data
- `sample_patients.csv` - Test patient data

All sample data is simulated data for testing purposes only.

## Use Cases

- Daily quality control by medical affairs and medical records departments
- Data verification before medical insurance reconciliation
- Self-inspection before hospital grade review/assessment
- Information system integration verification by IT department

## Notes

- Ensure imported CSV/Excel files contain required fields (patient ID, time, content, etc.)
- Contradiction detection results are for reference only; final judgment requires manual review
- Regular backup of original data is recommended
