#!/usr/bin/env python3
"""Regression tests for scripts/concat_same_gt_vcf.py (pangenome/pggb#496)."""

import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import concat_same_gt_vcf as mod


ISSUE_496_HEADER = [
    "##fileformat=VCFv4.2\n",
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t"
    + "\t".join(f"S{i}" for i in range(1, 15))
    + "\n",
]


def _rec(pos, vid, ref, alt, gts):
    return (
        f"NC011900#1#00\t{pos}\t{vid}\t{ref}\t{alt}\t60\t.\tLV=0\tGT\t"
        + "\t".join(gts)
        + "\n"
    )


class TestConcatSameGtVcf(unittest.TestCase):
    def _run(self, records, header=None):
        lines = list(header if header is not None else ISSUE_496_HEADER) + list(records)
        out = list(mod.concat_vcf_lines(lines))
        hdr = [l for l in out if l.startswith("#")]
        body = [l.rstrip("\n").split("\t") for l in out if not l.startswith("#") and l.strip()]
        return hdr, body

    def test_issue_496_adjacent_pair_merges(self):
        gt_14 = ["0", "0", "0", "0", "0", "0", ".", "0", ".", ".", "0", "0", "0", "1"]
        gt_other = ["0", "0", "0", "0", "0", "0", ".", "0", ".", ".", "1", "0", "0", "0"]
        records = [
            _rec(23144, ">53916>53918", "G", "GTGTTCTGCTCTCAAGAACAGTTATGATAT", gt_other),
            _rec(23146, ">53914>53916", "G", "GAGC", gt_14),
            _rec(23147, ">53912>53914", "T", "TTA", gt_14),
            _rec(23148, ">53910>53912", "T", "TCAAAGTC", gt_other),
        ]
        hdr, body = self._run(records)
        self.assertEqual(hdr, ISSUE_496_HEADER)
        self.assertEqual(len(body), 3)
        self.assertEqual(body[1][1], "23146")
        self.assertEqual(body[1][2], ">53914>53916;>53912>53914")
        self.assertEqual(body[1][3], "GT")
        self.assertEqual(body[1][4], "GAGCTTA")

    def test_issue_496_five_record_run_merges(self):
        gt = ["0", "0", "0", "0", "0", "0", ".", "0", ".", ".", "0", "0", "0", "1"]
        records = [
            _rec(23157, ">53900>53902", "A", "ATCTCC", gt),
            _rec(23158, ">53898>53900", "A", "ATCTCCC", gt),
            _rec(23159, ">53896>53898", "G", "GATTGA", gt),
            _rec(23160, ">53894>53896", "A", "AAC", gt),
            _rec(23161, ">53892>53894", "A", "AGT", gt),
        ]
        _, body = self._run(records)
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0][1], "23157")
        self.assertEqual(body[0][3], "AAGAA")
        self.assertEqual(body[0][4], "ATCTCCATCTCCCGATTGAAACAGT")

    def test_issue_496_gap_kept_separate(self):
        gt = ["0"] * 13 + ["1"]
        records = [
            _rec(23172, ">53874>53876", "A", "ATGC", gt),
            _rec(23173, ">53872>53874", "T", "TCAAAG", gt),
            _rec(23175, ">53870>53872", "G", "GAAAN", gt),
        ]
        _, body = self._run(records)
        self.assertEqual(len(body), 2)
        self.assertEqual(body[0][1], "23172")
        self.assertEqual(body[0][3], "AT")
        self.assertEqual(body[0][4], "ATGCTCAAAG")
        self.assertEqual(body[1][1], "23175")
        self.assertEqual(body[1][3], "G")
        self.assertEqual(body[1][4], "GAAAN")

    def test_multiallelic_not_merged(self):
        gt = ["0", "0", "0", "1", "0", "0", ".", "0", "2", "0", "0", "0", "0", "0"]
        records = [
            _rec(23153, ">53902>53906", "TC", "TT,TAAAGC", gt),
            _rec(23155, ">53900>53902", "A", "AT", gt),
        ]
        _, body = self._run(records)
        self.assertEqual(len(body), 2)

    def test_different_gt_not_merged(self):
        gt_a = ["0"] * 13 + ["1"]
        gt_b = ["0"] * 12 + ["1", "0"]
        records = [
            _rec(100, "v1", "A", "AT", gt_a),
            _rec(101, "v2", "G", "GC", gt_b),
        ]
        _, body = self._run(records)
        self.assertEqual(len(body), 2)

    def test_different_chrom_not_merged(self):
        gt = ["0"] * 13 + ["1"]
        header = ["##fileformat=VCFv4.2\n", "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\n"]
        records = [
            "chr1\t10\tv1\tA\tAT\t60\t.\t.\tGT\t1\n",
            "chr2\t11\tv2\tG\tGC\t60\t.\t.\tGT\t1\n",
        ]
        _, body = self._run(records, header=header)
        self.assertEqual(len(body), 2)

    def test_missing_gt_field_not_merged(self):
        header = ["##fileformat=VCFv4.2\n", "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\n"]
        records = [
            "chr1\t10\tv1\tA\tAT\t60\t.\t.\tDP\t10\n",
            "chr1\t11\tv2\tG\tGC\t60\t.\t.\tDP\t10\n",
        ]
        _, body = self._run(records, header=header)
        self.assertEqual(len(body), 2)

    def test_info_keeps_only_shared_entries(self):
        gt = ["0"] * 13 + ["1"]
        records = [
            _rec(100, "v1", "A", "AT", gt).replace("LV=0", "AC=1;AT=>1>3,>1>2>3;LV=0;LEN=1"),
            _rec(101, "v2", "G", "GC", gt).replace("LV=0", "AC=1;AT=>3>5,>3>4>5;LV=0;LEN=1"),
        ]
        _, body = self._run(records)
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0][7], "AC=1;LV=0")

    def test_cli_io_flags(self):
        script = os.path.join(SCRIPT_DIR, "concat_same_gt_vcf.py")
        gt = ["0"] * 13 + ["1"]
        content = "".join(
            ISSUE_496_HEADER
            + [
                _rec(23146, "a", "G", "GAGC", gt),
                _rec(23147, "b", "T", "TTA", gt),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            in_path = os.path.join(tmp, "in.vcf")
            out_path = os.path.join(tmp, "out.vcf")
            with open(in_path, "w", encoding="utf-8") as fh:
                fh.write(content)
            subprocess.run(
                [sys.executable, script, "-i", in_path, "-o", out_path],
                check=True,
            )
            with open(out_path, "r", encoding="utf-8") as fh:
                body = [l.rstrip("\n").split("\t") for l in fh if not l.startswith("#")]
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0][3], "GT")
        self.assertEqual(body[0][4], "GAGCTTA")


if __name__ == "__main__":
    unittest.main()
