"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
from pathlib import Path

from chicago_air_quality.collection.winter import collect

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--sensors', type=int, nargs='+', required=True)
    parser.add_argument('--candidates', type=Path, default=Path('data/candidate_stations.csv'))
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--replay', type=Path)
    args = parser.parse_args()
    try:
        collect(args)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(1, f'Three-month collection stopped: {exc}\n')


if __name__ == '__main__':
    main()
