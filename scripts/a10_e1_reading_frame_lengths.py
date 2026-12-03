"""Partition existing calibration-side reading-frame counts by archived footprint length."""
import argparse
import csv
import json
import sys
from pathlib import Path

from a10_e1_yeast_counts import FLANK, OFFSET, STUDY_RUNS, fasta


def summarize(base, run, stream):
    with (base / 'reference/gene_split.tsv').open() as handle:
        calibration = {r['gene'] for r in csv.DictReader(handle, delimiter='\t')
                       if r['split'] == 'calibration'}
    sizes = {g: len(seq)-2*FLANK for g, seq in fasta(base / 'reference/cds_flanked.fa')
             if g in calibration}
    frames = {n: [0, 0, 0] for n in range(26, 31)}
    for line in stream:
        fields = line.split(b'\t', 5)
        if fields[1] != b'+':
            raise ValueError('Expected forward-strand Bowtie alignments')
        size = sizes.get(fields[2].decode())
        if size is None:
            continue
        pos = int(fields[3]) - FLANK + OFFSET
        if 0 <= pos < size:
            frames[len(fields[4])][pos % 3] += 1
    total = [sum(row) for row in zip(*frames.values())]
    saved = json.loads((base / 'logs' / f'{run}.mapping.json').read_text())
    if total != saved['calibration_frame_counts']:
        raise ValueError(f'{run} totals by length disagree with the original mapping')
    without = {n: [a-b for a, b in zip(total, row)] for n, row in frames.items()}
    return {'run': run, 'scope': 'calibration genes only', 'frames_by_length': frames,
            'calibration_frame_counts': total, 'frames_leaving_out_length': without,
            'omissions_restoring_frame_zero': [n for n, row in without.items()
                                              if row[0] > max(row[1:])]}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('run', choices=STUDY_RUNS['GSE270790'])
    args = parser.parse_args()
    print(json.dumps(summarize(args.base, args.run, sys.stdin.buffer), indent=2))
