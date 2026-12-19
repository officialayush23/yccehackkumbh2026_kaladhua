"""Print every measured accuracy number (precision, recall, F1, false-positive reduction):  python -m scripts.show_metrics"""
from spectra.metrics_summary import summary

if __name__ == "__main__":
    print(summary())
