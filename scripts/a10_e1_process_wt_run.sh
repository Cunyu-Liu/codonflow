#!/usr/bin/env bash
# Convert one registered yeast WT run into its codon counts, keeping full FASTQ/SAM out of storage.
set -euo pipefail
base=${1:?teams analysis directory}
run=${2:?SRA run accession}
dump=${3:?absolute path to NCBI fastq-dump}
python_bin=${4:?Python executable}
case "$run" in
  SRR6515961) expected=28905052 ;;
  SRR6515962) expected=37334344 ;;
  SRR6515963) expected=17505437 ;;
  SRR29550569) expected=14466272 ;;
  SRR29550568) expected=17456417 ;;
  *) echo "Unregistered accession: $run" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/.."
"$dump" --version
bowtie --version | sed -n '1,2p'
mkdir -p "$base/counts" "$base/logs"
"$dump" --stdout --split-spot --skip-technical "$base/raw/$run.sra" 2>"$base/logs/$run.sra.log" |
  "$python_bin" scripts/a10_e1_yeast_counts.py reads "$base" --run "$run" |
  bowtie -f -v 1 -m 1 --best --strata --norc -p 2 "$base/reference/yeast" - 2>"$base/logs/$run.bowtie.log" |
  "$python_bin" scripts/a10_e1_yeast_counts.py count "$base" --run "$run"
"$python_bin" - "$base" "$run" "$expected" <<'PY'
import json,sys
from pathlib import Path
base,run,expected=Path(sys.argv[1]),sys.argv[2],int(sys.argv[3])
trim=json.loads((base/"logs"/f"{run}.trim.json").read_text())
mapping=json.loads((base/"logs"/f"{run}.mapping.json").read_text())
if trim["total"] != expected or not (0 < mapping["within_cds"] <= mapping["unique_alignments"] <= trim["length_26_30"]):
    raise RuntimeError(f"Read accounting failed: {run} expected {expected}, trimmed {trim}, mapped {mapping}")
(base/"counts"/f"{run}.npz.part").replace(base/"counts"/f"{run}.npz")
print(run, trim["total"], mapping)
PY
