#!/usr/bin/env python3
"""Concatenate directly adjacent biallelic VCF records with identical GT vectors.

Addresses pangenome/pggb#496, where vg deconstruct emits adjacent single-bubble
records sharing the exact same genotype vector across all samples.
"""

import argparse
import sys
from typing import List, Optional, Tuple


def _extract_gt_vector(fields: List[str]) -> Optional[Tuple[str, ...]]:
    """Return the tuple of GT subfields for all samples, or None if absent."""
    if len(fields) < 10:
        return None
    fmt_keys = fields[8].split(":")
    try:
        gt_idx = fmt_keys.index("GT")
    except ValueError:
        return None
    gts = []
    for sample in fields[9:]:
        parts = sample.split(":")
        if gt_idx >= len(parts):
            return None
        gts.append(parts[gt_idx])
    return tuple(gts)


def _is_mergeable_biallelic(fields: List[str]) -> bool:
    """Return True if the VCF record is biallelic with a concrete ALT allele."""
    if len(fields) < 10:
        return False
    alt = fields[4]
    if alt == "." or "," in alt:
        return False
    return True


def _merge_ids(id_a: str, id_b: str) -> str:
    """Join two VCF ID fields using ';', preserving '.' when both are missing."""
    parts = [x for x in (id_a, id_b) if x and x != "."]
    if not parts:
        return "."
    return ";".join(parts)


def _merge_info(info_a: str, info_b: str) -> str:
    """Keep the INFO entries shared by both records. LEN and AT describe a single record, so they are always dropped."""
    entries_b = set(info_b.split(";"))
    kept = [x for x in info_a.split(";") if x in entries_b and x.split("=")[0] not in ("LEN", "AT")]
    return ";".join(kept) or "."


def concat_vcf_lines(lines):
    """Yield header lines unchanged and merge adjacent identical-GT records."""
    pending_fields: Optional[List[str]] = None
    pending_gt: Optional[Tuple[str, ...]] = None
    pending_pos: int = -1

    def flush():
        nonlocal pending_fields, pending_gt, pending_pos
        if pending_fields is not None:
            out = "\t".join(pending_fields) + "\n"
            pending_fields = None
            pending_gt = None
            pending_pos = -1
            return out
        return None

    for raw in lines:
        if raw.startswith("#") or not raw.strip():
            flushed = flush()
            if flushed is not None:
                yield flushed
            yield raw if raw.endswith("\n") else raw + "\n"
            continue

        fields = raw.rstrip("\r\n").split("\t")
        if len(fields) < 8:
            flushed = flush()
            if flushed is not None:
                yield flushed
            yield raw if raw.endswith("\n") else raw + "\n"
            continue

        try:
            pos = int(fields[1])
        except ValueError:
            flushed = flush()
            if flushed is not None:
                yield flushed
            yield raw if raw.endswith("\n") else raw + "\n"
            continue

        gt = _extract_gt_vector(fields)
        mergeable = _is_mergeable_biallelic(fields) and gt is not None

        if (
            pending_fields is not None
            and mergeable
            and fields[0] == pending_fields[0]
            and pos == pending_pos + len(pending_fields[3])
            and gt == pending_gt
        ):
            pending_fields[2] = _merge_ids(pending_fields[2], fields[2])
            pending_fields[3] = pending_fields[3] + fields[3]
            pending_fields[4] = pending_fields[4] + fields[4]
            pending_fields[7] = _merge_info(pending_fields[7], fields[7])
            continue

        flushed = flush()
        if flushed is not None:
            yield flushed

        if mergeable:
            pending_fields = fields
            pending_gt = gt
            pending_pos = pos
        else:
            yield raw if raw.endswith("\n") else raw + "\n"

    flushed = flush()
    if flushed is not None:
        yield flushed


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Concatenate directly adjacent biallelic VCF records that share "
            "the exact same GT vector across all samples."
        )
    )
    parser.add_argument("-i", "--input", default="-", help="Input VCF path (default: stdin)")
    parser.add_argument("-o", "--output", default="-", help="Output VCF path (default: stdout)")
    args = parser.parse_args(argv)

    in_fh = sys.stdin if args.input == "-" else open(args.input, "r", encoding="utf-8")
    out_fh = sys.stdout if args.output == "-" else open(args.output, "w", encoding="utf-8")
    num_in = num_out = 0

    def count_records(lines):
        nonlocal num_in
        for line in lines:
            num_in += not line.startswith("#")
            yield line

    try:
        for line in concat_vcf_lines(count_records(in_fh)):
            num_out += not line.startswith("#")
            out_fh.write(line)
    finally:
        if in_fh is not sys.stdin:
            in_fh.close()
        if out_fh is not sys.stdout:
            out_fh.close()
    print(f"[concat_same_gt_vcf] {args.input}: {num_in} records in, {num_out} out", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
