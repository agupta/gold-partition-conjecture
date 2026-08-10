#!/usr/bin/env python3
"""Independently validate the committed small-order poset atlas.

This checker generates the unlabeled universe by the separate maximal-element
construction in ``reference_gpc.py`` and enumerates every linear extension.
It does not use the atlas builder or ``census_witness.Analysis``.
"""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
import hashlib
from itertools import permutations
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests import reference_census as rc  # noqa: E402
from tests import reference_gpc as rg  # noqa: E402


ID_PATTERN = re.compile(r"^poset-v1:([1-9][0-9]?):([0-9a-f]+)$")


def encode(up: tuple[int, ...]) -> str:
    return f"{len(up)}:" + "".join(f"{mask:04x}" for mask in up)


def exact_canonical(up: tuple[int, ...]) -> tuple[int, ...]:
    best = None
    n = len(up)
    for permutation in permutations(range(n)):
        image = [0] * n
        for old_source, targets in enumerate(up):
            new_source = permutation[old_source]
            image[new_source] = sum(
                1 << permutation[old_target]
                for old_target in rg.bits(targets)
            )
        candidate = tuple(image)
        if best is None or candidate < best:
            best = candidate
    assert best is not None
    return best


def identifier(up: tuple[int, ...]) -> str:
    return f"poset-v1:{encode(exact_canonical(up))}"


def dual(up: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(rg.downsets_from_up(up))


def ordinal_indecomposable(up: tuple[int, ...]) -> bool:
    n = len(up)
    full = (1 << n) - 1
    down = rg.downsets_from_up(up)
    reached = 1
    frontier = 1
    while frontier:
        source = (frontier & -frontier).bit_length() - 1
        frontier &= frontier - 1
        incomparable = full & ~(up[source] | down[source] | (1 << source))
        additions = incomparable & ~reached
        reached |= additions
        frontier |= additions
    return reached == full


def expected_record_core(up: tuple[int, ...]) -> dict:
    up = exact_canonical(up)
    n = len(up)
    extensions = rg.linear_extensions(up)
    positions = [
        {vertex: index for index, vertex in enumerate(extension)}
        for extension in extensions
    ]
    pair_rows = []
    balance = None
    full = [0] * n
    incomparable_majority = [0] * n
    for x in range(n):
        for y in range(x + 1, n):
            comparable = ((up[x] >> y) & 1) or ((up[y] >> x) & 1)
            x_before_y = sum(position[x] < position[y] for position in positions)
            y_before_x = len(extensions) - x_before_y
            if not comparable:
                pair_rows.append({
                    "x": x,
                    "y": y,
                    "x_before_y": x_before_y,
                    "y_before_x": y_before_x,
                })
                value = Fraction(min(x_before_y, y_before_x), len(extensions))
                balance = value if balance is None else max(balance, value)
            if 2 * x_before_y > len(extensions):
                full[x] |= 1 << y
                if not comparable:
                    incomparable_majority[x] |= 1 << y
            elif 2 * y_before_x > len(extensions):
                full[y] |= 1 << x
                if not comparable:
                    incomparable_majority[y] |= 1 << x

    def spectrum(adjacency: list[int]) -> list[int]:
        mask = rc.cycle_mask(adjacency)
        return [length for length in range(3, n + 1) if (mask >> length) & 1]

    return {
        "poset_id": f"poset-v1:{encode(up)}",
        "dual_id": identifier(dual(up)),
        "linear_extensions": len(extensions),
        "order_ideals": len(rg.order_ideals(up)),
        "balance": (
            None if balance is None else {
                "numerator": balance.numerator,
                "denominator": balance.denominator,
            }
        ),
        "pair_probabilities": pair_rows,
        "full_edges": [
            [x, y] for x in range(n) for y in rg.bits(full[x])
        ],
        "incomparable_edges": [
            [x, y] for x in range(n) for y in rg.bits(incomparable_majority[x])
        ],
        "full_cycle_spectrum": spectrum(full),
        "incomparable_cycle_spectrum": spectrum(incomparable_majority),
        "gpc_coarse": rg.certificate_kind(up),
    }


def fail(message: str) -> None:
    raise SystemExit(message)


def main() -> None:
    if len(sys.argv) != 3:
        fail("usage: validate_poset_atlas.py DATA.jsonl MANIFEST.json")
    data_path, manifest_path = map(Path, sys.argv[1:])
    raw = data_path.read_bytes()
    manifest = json.loads(manifest_path.read_text())
    rows = [json.loads(line) for line in raw.splitlines()]
    order = manifest["order"]

    if hashlib.sha256(raw).hexdigest() != manifest["data_sha256"]:
        fail("atlas SHA-256 does not match manifest")
    if len(rows) != manifest["record_count"]:
        fail("atlas record count does not match manifest")
    if len(rows) != rg.A000112[order]:
        fail(f"atlas has {len(rows)} rows, expected A000112({order})")
    by_id = {row["poset_id"]: row for row in rows}
    if len(by_id) != len(rows):
        fail("atlas identifiers are not unique")
    if any(not ID_PATTERN.fullmatch(key) for key in by_id):
        fail("atlas contains malformed identifiers")

    universe = rg.generate_posets(order)[order]
    expected_ids = {identifier(up) for up in universe}
    if set(by_id) != expected_ids:
        fail("atlas identifiers do not equal the independent unlabeled universe")

    balance_counts: Counter[str] = Counter()
    certificate_counts: Counter[str] = Counter()
    spectrum_counts: Counter[str] = Counter()
    indecomposable_counts: Counter[str] = Counter()
    for index, up in enumerate(universe, 1):
        expected = expected_record_core(up)
        row = by_id[expected["poset_id"]]
        for key in (
            "dual_id",
            "linear_extensions",
            "order_ideals",
            "balance",
            "pair_probabilities",
        ):
            if row[key] != expected[key]:
                fail(f"{row['poset_id']}: mismatch in {key}")
        for key in (
            "full_edges",
            "incomparable_edges",
            "full_cycle_spectrum",
            "incomparable_cycle_spectrum",
        ):
            if row["majority"][key] != expected[key]:
                fail(f"{row['poset_id']}: mismatch in majority.{key}")
        if row["gpc_certificate"]["coarse"] != expected["gpc_coarse"]:
            fail(f"{row['poset_id']}: mismatch in coarse GPC certificate")
        if row["dual_id"] not in by_id:
            fail(f"{row['poset_id']}: dual identifier does not resolve")
        balance_counts[
            "chain" if expected["balance"] is None
            else (
                f"{expected['balance']['numerator']}/"
                f"{expected['balance']['denominator']}"
            )
        ] += 1
        certificate_counts[expected["gpc_coarse"]] += 1
        spectrum_counts[
            ",".join(map(str, expected["full_cycle_spectrum"])) or "acyclic"
        ] += 1
        indecomposable_counts[
            str(ordinal_indecomposable(exact_canonical(up))).lower()
        ] += 1
        if index % 100 == 0:
            print(f"checked {index}/{len(universe)}", file=sys.stderr)

    expected_summary = {
        "balance": dict(sorted(balance_counts.items())),
        "gpc_certificate_coarse": dict(sorted(certificate_counts.items())),
        "majority_cycle_spectrum": dict(sorted(spectrum_counts.items())),
        "ordinal_indecomposable": dict(sorted(indecomposable_counts.items())),
    }
    if manifest["summary"] != expected_summary:
        fail("manifest summary does not match independent recomputation")

    print(
        f"PASS: independently validated all {len(rows)} order-{order} "
        "atlas records"
    )


if __name__ == "__main__":
    main()
