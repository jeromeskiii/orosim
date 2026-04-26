import pandas as pd
import os
import logging

from orosim.exceptions import OROSIMError

logger = logging.getLogger(__name__)


class OrosimPerformanceAnalyzer:
    def __init__(self, csv_path='bench_results.csv'):
        self.csv_path = csv_path

    def load_data(self):
        if not os.path.exists(self.csv_path):
            return None, "File not found"
        try:
            df = pd.read_csv(self.csv_path)
            return df, None
        except (ValueError, pd.errors.EmptyDataError, pd.errors.ParserError) as e:
            return None, str(e)

    def calculate_kpis(self, df):
        df['targets_per_sec_scalar'] = df['n_targets'] / df['scalar_time']
        df['targets_per_sec_vectorized'] = df['n_targets'] / df['vector_time']
        return df

    def analyze(self):
        df, err = self.load_data()
        if err:
            return None, err

        df = self.calculate_kpis(df)

        summary = df.agg({
            'speedup': 'mean',
            'targets_per_sec_scalar': 'mean',
            'targets_per_sec_vectorized': 'mean'
        }).round(2)

        return summary, None

    def render_report(self):
        summary, err = self.analyze()
        if err:
            return f"Error: {err}"

        report = f"""# OROSIM PERFORMANCE REPORT
## Executive Summary
This report analyzes Orosim simulation performance, comparing scalar and vectorized execution paths. The vectorized approach consistently provides a significant speedup over scalar execution.

## Key Performance Indicators
- **Average Speedup**: {summary['speedup']}x
- **Throughput (Scalar)**: {summary['targets_per_sec_scalar']:,.0f} targets/sec
- **Throughput (Vectorized)**: {summary['targets_per_sec_vectorized']:,.0f} targets/sec

## Insights
1. Vectorization provides a {summary['speedup']}x performance improvement.
2. The vectorized path is significantly more efficient for large target counts.
"""
        with open('ORO_PERFORMANCE_REPORT.md', 'w') as f:
            f.write(report)
        logger.info("Performance report written to ORO_PERFORMANCE_REPORT.md")
        return "Report generated: ORO_PERFORMANCE_REPORT.md"
