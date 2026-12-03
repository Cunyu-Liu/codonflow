"""Reference and read counting for the three registered GSE109734 wild-type libraries."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re
import sys

import numpy as np

RUNS = ("SRR6515961", "SRR6515962", "SRR6515963")
STUDY_RUNS = {"GSE109734": RUNS, "GSE270790": ("SRR29550569", "SRR29550568")}
DECOY = "ncRNA_"
FLANK = 18
OFFSET = 15
ADAPTER = "CTGTAGGCACCATCAAT"
COMPLEMENT = str.maketrans("ACGTN", "TGCAN")


def fasta(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as handle:
        header = None
        seq = []
        for line in handle:
            if line.startswith(">"):
                if header is not None:
                    yield header, "".join(seq)
                header, seq = line[1:].strip(), []
            else:
                seq.append(line.strip().upper())
        if header is not None:
            yield header, "".join(seq)


def build_reference(base, cds_path):
    root = base / "reference"
    chromosomes = {h.split()[0]: s for h, s in fasta(root / "genomic.fna.gz")}
    genes = {}
    for header, sequence in fasta(cds_path):
        fields = dict(re.findall(r"\[([a-zA-Z_]+)=([^\]]+)\]", header))
        gene = fields.get("locus_tag", "")
        if not re.fullmatch(r"Y[A-P][LR]\d{3}[WC](?:-[A-Z]+)?", gene):
            continue
        if set(sequence) - set("ACGT") or len(sequence) % 3:
            continue
        if sequence[:3] != "ATG" or sequence[-3:] not in ("TAG", "TGA", "TAA"):
            continue
        if any(sequence[i:i+3] in ("TAG", "TGA", "TAA") for i in range(3,len(sequence)-3,3)):
            continue
        location = fields["location"]
        if "<" in location or ">" in location:
            continue
        coordinates = [int(i) for i in re.findall(r"\d+", location)]
        chromosome = re.search(r"(NC_\d+\.\d+)_cds", header)[1]
        genome = chromosomes[chromosome]
        first, last = min(coordinates)-1, max(coordinates)
        if first < FLANK or last + FLANK > len(genome):
            continue
        left, right = genome[first-FLANK:first], genome[last:last+FLANK]
        if location.startswith("complement"):
            left, right = right.translate(COMPLEMENT)[::-1], left.translate(COMPLEMENT)[::-1]
        padded = left+sequence+right
        if gene in genes and genes[gene] != padded:
            raise ValueError(f"Multiple distinct reference CDS for {gene}")
        genes[gene] = padded
    if not genes:
        raise ValueError("No reference genes")
    with (root/"cds_flanked.fa").open("w") as f, (root/"bowtie_reference.fa").open("w") as joint:
        for gene, seq in sorted(genes.items()):
            record = f">{gene}\n{seq}\n"
            f.write(record)
            joint.write(record)
        decoys = 0
        for header, seq in fasta(root/"rna_from_genomic.fna.gz"):
            if "[gbkey=mRNA]" in header:
                continue
            for strand, s in (("f", seq), ("r", seq.translate(COMPLEMENT)[::-1])):
                joint.write(f">{DECOY}{decoys}_{strand}\n{s}\n")
            decoys += 1
        if not decoys:
            raise ValueError("No ncRNA decoys in R64 RNA archive")
    ids = sorted(genes)
    shuffled = np.random.default_rng(20261203).permutation(ids)
    assignment = {gene: ("calibration" if i < len(ids)//2 else "evaluation") for i,gene in enumerate(shuffled)}
    with (root/"gene_split.tsv").open("w") as f:
        f.write("gene\tsplit\n")
        for gene in ids:
            f.write(f"{gene}\t{assignment[gene]}\n")
    print(f"Reference comprises {len(genes)} nuclear ORFs and {decoys} ncRNA decoys.")


def prepare_reads(base, run):
    # FASTA is sufficient for the fixed Bowtie -v mismatch criterion.
    lengths = Counter()
    total = kept = trimmed = input_bases = 0
    # The W303 public deposit contains variable-length fragments, not the 100 nt instrument reads.
    trim_adapter = run in STUDY_RUNS["GSE109734"]
    adapter = ADAPTER.encode()
    prefix = adapter[:8]
    for header in sys.stdin.buffer:
        sequence = sys.stdin.buffer.readline().rstrip()
        plus = sys.stdin.buffer.readline()
        quality = sys.stdin.buffer.readline().rstrip()
        if not header.startswith(b"@") or not plus.startswith(b"+") or len(sequence) != len(quality):
            raise ValueError(f"Malformed FASTQ entry after {total} reads")
        total += 1
        input_bases += len(sequence)
        index = sequence.find(prefix) if trim_adapter else -1
        if index >= 0 and adapter.startswith(sequence[index:index+len(adapter)]):
            sequence = sequence[:index]
            trimmed += 1
        lengths[len(sequence)] += 1
        if 26 <= len(sequence) <= 30:
            sys.stdout.buffer.write(b">"+str(total).encode()+b"\n"+sequence+b"\n")
            kept += 1
    (base/"logs"/f"{run}.trim.json").write_text(json.dumps(
        {"total": total, "input_bases": input_bases, "adapter_trimmed": trimmed, "length_26_30": kept, "lengths": lengths}, indent=2)+"\n")


def count(base, run):
    genes = {h:np.zeros((len(seq)-2*FLANK)//3, np.int64) for h,seq in fasta(base/"reference/cds_flanked.fa")}
    calibration = {row.split()[0] for row in (base/"reference/gene_split.tsv").read_text().splitlines()[1:]
                   if row.endswith("\tcalibration")}
    frames = [0]*3
    n_aligned = n_decoy = n_cds = 0
    for line in sys.stdin.buffer:
        fields = line.split(b"\t",4)
        if len(fields)<5 or fields[1] != b"+":
            raise ValueError("Unexpected alignment strand or Bowtie field layout")
        n_aligned += 1
        gene = fields[2].decode()
        if gene.startswith(DECOY):
            n_decoy += 1
            continue
        position = int(fields[3])-FLANK+OFFSET
        vector = genes[gene]
        if 0 <= position < 3*len(vector):
            vector[position//3] += 1
            n_cds += 1
            if gene in calibration:
                frames[position%3] += 1
    with (base/"counts"/f"{run}.npz.part").open("wb") as out:
        np.savez_compressed(out, **genes)
    qc = {"unique_alignments":n_aligned, "unique_decoys":n_decoy, "within_cds":n_cds,
          "calibration_frame_counts":frames,
          "frame_zero_dominant":frames[0] > max(frames[1:])}
    (base/"logs"/f"{run}.mapping.json").write_text(json.dumps(qc, indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task",choices=["reference","reads","count"])
    parser.add_argument("base",type=Path)
    parser.add_argument("--run",choices=(*RUNS, *STUDY_RUNS["GSE270790"]))
    parser.add_argument("--cds",type=Path)
    args=parser.parse_args()
    if args.task=="reference":
        build_reference(args.base, args.cds)
    elif args.task=="reads":
        prepare_reads(args.base,args.run)
    else:
        count(args.base,args.run)
