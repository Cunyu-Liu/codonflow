"""Describe submitted read lengths and possible retained sample tags without occupancy labels."""
import collections
import json
import sys

lengths = collections.Counter()
distinct = set()
for name in sys.stdin.buffer:
    seq = sys.stdin.buffer.readline().strip()
    plus = sys.stdin.buffer.readline()
    qual = sys.stdin.buffer.readline().strip()
    if not name.startswith(b'@') or not plus.startswith(b'+') or len(seq) != len(qual):
        raise ValueError('incomplete accession FASTQ')
    lengths[len(seq)] += 1
    if 26 <= len(seq) <= 30:
        distinct.add(seq)
ends = {}
for end in ('left', 'right'):
    shares = []
    for offset in range(8):
        tags = collections.Counter((s if end == 'left' else s[::-1])[offset:offset+5] for s in distinct)
        shares.append(tags.most_common(1)[0][1] / len(distinct) if tags else None)
    ends[end] = shares
print(json.dumps({'reads':sum(lengths.values()), 'lengths':dict(sorted(lengths.items())),
                  'distinct_in_window':len(distinct), 'most_common_5mer_fraction_by_end_offset':ends}, indent=2))
