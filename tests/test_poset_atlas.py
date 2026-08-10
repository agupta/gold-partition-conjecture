#!/usr/bin/env python3
"""Tests for the deterministic small-order poset atlas."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_poset_atlas as atlas  # noqa: E402
import census_witness as cw  # noqa: E402
from tests import reference_gpc  # noqa: E402


def relabel(up: tuple[int, ...], permutation: tuple[int, ...]) -> tuple[int, ...]:
    image = [0] * len(up)
    for old_source, targets in enumerate(up):
        new_source = permutation[old_source]
        image[new_source] = sum(
            1 << permutation[old_target] for old_target in cw.bits(targets)
        )
    return tuple(image)


class PosetAtlasTest(unittest.TestCase):
    def test_digraph6_round_trip(self) -> None:
        posets = reference_gpc.generate_posets(4)[4]
        for up in posets:
            encoded = cw.digraph6(cw.hasse(up))
            self.assertEqual(
                cw.canonical(atlas.decode_digraph6(encoded)),
                cw.canonical(up),
            )

    def test_identifier_and_record_ignore_input_labels(self) -> None:
        up = reference_gpc.generate_posets(4)[4][-2]
        permutation = (2, 0, 3, 1)
        other = relabel(up, permutation)
        first = atlas.build_record(up, 1_000_000)
        second = atlas.build_record(other, 1_000_000)
        self.assertEqual(first, second)
        self.assertTrue(first["poset_id"].startswith("poset-v1:4:"))
        self.assertEqual(first["dual_id"], atlas.poset_id(atlas.dual(up), 1_000_000))

    def test_identifier_uses_global_lexicographic_minimum(self) -> None:
        # Color-normalized canonical forms can leave the single relation at
        # bit 1.  The atlas definition minimizes over every labeling and must
        # move it to bit 0.
        up = cw.decode("3:000000000002")
        self.assertEqual(
            cw.encode(atlas.canonical(up, 1_000_000)),
            "3:000000000001",
        )

    def test_refuses_incomplete_canonical_search_or_nonrecords(self) -> None:
        antichain = (0,) * 6
        with self.assertRaisesRegex(atlas.AtlasError, "needs 720 labelings"):
            atlas.canonical(antichain, 719)
        with self.assertRaisesRegex(atlas.AtlasError, "expected a digraph6"):
            list(atlas.read_records(["not a record"]))

    def test_complete_order_four_records(self) -> None:
        posets = reference_gpc.generate_posets(4)[4]
        records = [atlas.build_record(up, 1_000_000) for up in posets]
        self.assertEqual(len(records), 16)
        self.assertEqual(len({row["poset_id"] for row in records}), 16)
        self.assertEqual(
            sum(row["gpc_certificate"]["coarse"] == "chain" for row in records),
            1,
        )
        for row in records:
            self.assertEqual(row["schema_version"], "poset-atlas-v1")
            self.assertEqual(row["order"], 4)
            self.assertEqual(
                sum(
                    pair["x_before_y"] + pair["y_before_x"]
                    == row["linear_extensions"]
                    for pair in row["pair_probabilities"]
                ),
                len(row["pair_probabilities"]),
            )

    def test_dataset_and_manifest_are_deterministic(self) -> None:
        records = [
            atlas.build_record(up, 1_000_000)
            for up in reference_gpc.generate_posets(3)[3]
        ]
        records.sort(key=lambda row: row["poset_id"])
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            first = directory / "first.jsonl"
            second = directory / "second.jsonl"
            manifest = directory / "manifest.json"
            atlas.write_dataset(first, manifest, records, 3)
            atlas.write_dataset(second, None, records, 3)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            metadata = json.loads(manifest.read_text())
            self.assertEqual(metadata["record_count"], 5)
            self.assertEqual(metadata["expected_record_count"], 5)
            self.assertEqual(len(metadata["data_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
