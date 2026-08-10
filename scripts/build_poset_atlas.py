#!/usr/bin/env python3
"""Build a deterministic research atlas of small unlabeled posets.

The input is one Hasse diagram per line in digraph6 format, as emitted by
``genposetg n o q``.  The output is JSON Lines, one self-contained record per
isomorphism class.  Records use an exact, label-independent identifier derived
from the lexicographically least strict-transitive-closure encoding.

Typical use, one order at a time:

    python3 scripts/build_poset_atlas.py 7 \
        --genposetg build/genposetg \
        --output data/poset-atlas-n7-v1.jsonl \
        --manifest data/poset-atlas-n7-v1-manifest.json

The published atlas covers orders 1 through 7; see data/poset-atlas-README.md
for the loop that rebuilds all of them.

The prototype canonicalizer enumerates every vertex labeling.  It is exact,
but deliberately refuses an input if ``n!`` exceeds the configured search
budget.  A larger atlas can replace that implementation with an exact
branch-and-bound implementation of the same lexicographic definition without
changing identifiers or the schema.
"""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction
import hashlib
from itertools import permutations
import json
from math import factorial
from pathlib import Path
import subprocess
import sys
from typing import Iterable


sys.path.insert(0, str(Path(__file__).resolve().parent))

import census_witness as cw  # noqa: E402
import gpc_certificate as gc  # noqa: E402


SCHEMA_VERSION = "poset-atlas-v1"
ID_VERSION = "poset-v1"
A000112 = {
    1: 1,
    2: 2,
    3: 5,
    4: 16,
    5: 63,
    6: 318,
    7: 2_045,
    8: 16_999,
    9: 183_231,
    10: 2_567_284,
    11: 46_749_427,
    12: 1_104_891_746,
    13: 33_823_827_452,
    14: 1_338_193_159_771,
}


class AtlasError(ValueError):
    pass


def decode_digraph6(text: str) -> tuple[int, ...]:
    """Decode one short-form digraph6 Hasse diagram and close it transitively."""
    record = text.rstrip("\r\n")
    if not record.startswith("&"):
        raise AtlasError("digraph6 record must start with '&'")
    values = [ord(character) - 63 for character in record[1:]]
    if not values:
        raise AtlasError("digraph6 record has no order")
    n = values[0]
    if not 1 <= n <= cw.MAX_ORDER:
        raise AtlasError(f"unsupported digraph6 order {n}")
    if any(not 0 <= value <= 63 for value in values[1:]):
        raise AtlasError("digraph6 record contains an invalid character")
    required_values = (n * n + 5) // 6
    if len(values) != required_values + 1:
        raise AtlasError(
            f"digraph6 order {n} needs {required_values} data characters, "
            f"found {len(values) - 1}"
        )

    stream = [
        (value >> shift) & 1
        for value in values[1:]
        for shift in range(5, -1, -1)
    ]
    if any(stream[n * n:]):
        raise AtlasError("digraph6 padding bits are nonzero")
    adjacency = [0] * n
    for source in range(n):
        for target in range(n):
            if stream[source * n + target]:
                adjacency[source] |= 1 << target

    closure = list(adjacency)
    for middle in range(n):
        for source in range(n):
            if (closure[source] >> middle) & 1:
                closure[source] |= closure[middle]
    up = tuple(closure)
    try:
        cw.validate_order(up)
    except cw.WitnessError as error:
        raise AtlasError(f"digraph6 record is not a poset: {error}") from error
    if cw.hasse(up) != adjacency:
        raise AtlasError("digraph6 input is not a transitively reduced Hasse diagram")
    return up


def canonical(up: tuple[int, ...], budget: int) -> tuple[int, ...]:
    search_width = factorial(len(up))
    if search_width > budget:
        raise AtlasError(
            f"exact canonicalization needs {search_width:,} labelings, "
            f"exceeding budget {budget:,} for {cw.encode(up)}"
        )
    best: tuple[int, ...] | None = None
    for permutation in permutations(range(len(up))):
        image = [0] * len(up)
        for old_source, targets in enumerate(up):
            new_source = permutation[old_source]
            image[new_source] = sum(
                1 << permutation[old_target]
                for old_target in cw.bits(targets)
            )
        candidate = tuple(image)
        if best is None or candidate < best:
            best = candidate
    assert best is not None
    return best


def poset_id(up: tuple[int, ...], budget: int) -> str:
    return f"{ID_VERSION}:{cw.encode(canonical(up, budget))}"


def dual(up: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(cw.downsets(up))


def underlying_connected(adjacency: list[int]) -> bool:
    n = len(adjacency)
    undirected = [0] * n
    for source, targets in enumerate(adjacency):
        for target in cw.bits(targets):
            undirected[source] |= 1 << target
            undirected[target] |= 1 << source
    reached = 1
    frontier = 1
    while frontier:
        source = (frontier & -frontier).bit_length() - 1
        frontier &= frontier - 1
        additions = undirected[source] & ~reached
        reached |= additions
        frontier |= additions
    return reached == (1 << n) - 1


def mask_hex(mask: int, n: int) -> str:
    digits = max(1, (n + 3) // 4)
    return f"{mask:0{digits}x}"


def fraction_object(value: Fraction | None) -> dict[str, int] | None:
    if value is None:
        return None
    return {"numerator": value.numerator, "denominator": value.denominator}


def edge_list(adjacency: list[int]) -> list[list[int]]:
    return [
        [source, target]
        for source, targets in enumerate(adjacency)
        for target in cw.bits(targets)
    ]


def build_record(up: tuple[int, ...], canonical_budget: int) -> dict:
    up = canonical(up, canonical_budget)
    n = len(up)
    witness = cw.encode(up)
    identifier = f"{ID_VERSION}:{witness}"
    hasse = cw.hasse(up)
    down = cw.downsets(up)
    analysis = cw.Analysis(up)
    full_majority = analysis.majority_digraph(True)
    incomparable_majority = analysis.majority_digraph(False)
    balance = analysis.balance()

    pair_probabilities = []
    balance_pairs = []
    for x, y in analysis.incomparable_pairs():
        x_before_y = analysis.precedence[(x, y)]
        y_before_x = analysis.precedence[(y, x)]
        minority = min(x_before_y, y_before_x)
        item = {
            "x": x,
            "y": y,
            "x_before_y": x_before_y,
            "y_before_x": y_before_x,
        }
        pair_probabilities.append(item)
        if balance is not None and Fraction(minority, analysis.extensions) == balance:
            balance_pairs.append([x, y])

    summands = cw.ordinal_summands(up)
    summand_ids = [
        poset_id(cw.induced(up, vertices), canonical_budget)
        for vertices in summands
    ]
    dual_canonical = canonical(dual(up), canonical_budget)
    dual_identifier = f"{ID_VERSION}:{cw.encode(dual_canonical)}"
    certificate = gc.classify(up)

    return {
        "schema_version": SCHEMA_VERSION,
        "poset_id": identifier,
        "order": n,
        "canonical_witness": witness,
        "dual_id": dual_identifier,
        "self_dual": identifier == dual_identifier,
        "encodings": {
            "strict_upper_masks": [mask_hex(mask, n) for mask in up],
            "cover_upper_masks": [mask_hex(mask, n) for mask in hasse],
            "hasse_digraph6": cw.digraph6(hasse),
        },
        "structure": {
            "comparable_pairs": sum(mask.bit_count() for mask in up),
            "cover_relations": sum(mask.bit_count() for mask in hasse),
            "minimal_elements": [
                vertex for vertex, mask in enumerate(down) if mask == 0
            ],
            "maximal_elements": [
                vertex for vertex, mask in enumerate(up) if mask == 0
            ],
            "width": cw.width(up),
            "height": cw.height(up),
            "hasse_connected": underlying_connected(hasse),
            "ordinal_indecomposable": len(summands) == 1,
            "ordinal_summand_sizes": [
                vertices.bit_count() for vertices in summands
            ],
            "ordinal_summand_ids": summand_ids,
            "equality_family": cw.is_equality_family(up),
        },
        "linear_extensions": analysis.extensions,
        "order_ideals": len(analysis.ideals),
        "balance": fraction_object(balance),
        "balance_pairs": balance_pairs,
        "pair_probabilities": pair_probabilities,
        "majority": {
            "full_edges": edge_list(full_majority),
            "incomparable_edges": edge_list(incomparable_majority),
            "full_cycle_spectrum": sorted(cw.cycle_lengths(full_majority)),
            "incomparable_cycle_spectrum": sorted(
                cw.cycle_lengths(incomparable_majority)
            ),
        },
        "gpc_certificate": {
            "detailed": certificate,
            "coarse": gc.coarse_kind(certificate),
        },
    }


def read_records(lines: Iterable[str]) -> Iterable[tuple[int, tuple[int, ...]]]:
    for number, line in enumerate(lines, 1):
        if not line or line == ">>digraph6<<":
            continue
        if not line.startswith("&"):
            raise AtlasError(
                f"input line {number}: expected a digraph6 record"
            )
        try:
            yield number, decode_digraph6(line)
        except AtlasError as error:
            raise AtlasError(f"input line {number}: {error}") from error


def run_genposetg(binary: Path, order: int) -> list[str]:
    result = subprocess.run(
        [str(binary), str(order), "o", "q"],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode:
        raise SystemExit(
            f"{binary} exited {result.returncode}:\n{result.stderr.rstrip()}"
        )
    return result.stdout.splitlines()


def dataset_summary(records: list[dict]) -> dict:
    return {
        "balance": dict(sorted(Counter(
            "chain" if row["balance"] is None
            else (
                f"{row['balance']['numerator']}/"
                f"{row['balance']['denominator']}"
            )
            for row in records
        ).items())),
        "gpc_certificate_coarse": dict(sorted(Counter(
            row["gpc_certificate"]["coarse"] for row in records
        ).items())),
        "majority_cycle_spectrum": dict(sorted(Counter(
            ",".join(map(str, row["majority"]["full_cycle_spectrum"]))
            or "acyclic"
            for row in records
        ).items())),
        "ordinal_indecomposable": dict(sorted(Counter(
            str(row["structure"]["ordinal_indecomposable"]).lower()
            for row in records
        ).items())),
    }


def write_dataset(
    output: Path,
    manifest: Path | None,
    records: list[dict],
    order: int,
) -> None:
    rendered = "".join(
        json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
        for record in records
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(rendered)
    if manifest is None:
        return
    digest = hashlib.sha256(rendered.encode()).hexdigest()
    metadata = {
        "schema_version": SCHEMA_VERSION,
        "dataset": f"complete atlas of unlabeled posets of order {order}",
        "order": order,
        "record_count": len(records),
        "expected_record_count": A000112.get(order),
        "data_file": output.name,
        "data_sha256": digest,
        "identifier_definition": (
            f"{ID_VERSION}: followed by the lexicographically least "
            "four-hex-digit-per-vertex strict-upper-set witness over all "
            "vertex labelings"
        ),
        "generator": "scripts/build_poset_atlas.py",
        "summary": dataset_summary(records),
    }
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("order", type=int)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path)
    source.add_argument("--genposetg", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--canonical-budget", type=int, default=1_000_000)
    args = parser.parse_args()
    if not 1 <= args.order <= cw.MAX_ORDER:
        parser.error(f"order must lie in 1..{cw.MAX_ORDER}")
    if args.canonical_budget < 1:
        parser.error("--canonical-budget must be positive")

    if args.input:
        lines = args.input.read_text().splitlines()
    else:
        lines = run_genposetg(args.genposetg, args.order)

    records = []
    for number, up in read_records(lines):
        if len(up) != args.order:
            raise SystemExit(
                f"input line {number}: order {len(up)}, expected {args.order}"
            )
        records.append(build_record(up, args.canonical_budget))
    records.sort(key=lambda row: row["poset_id"])

    identifiers = [row["poset_id"] for row in records]
    if len(set(identifiers)) != len(identifiers):
        raise SystemExit("input contains duplicate isomorphism classes")
    expected = A000112.get(args.order)
    if args.genposetg and expected is not None and len(records) != expected:
        raise SystemExit(
            f"order {args.order}: generated {len(records):,} records, "
            f"expected {expected:,}"
        )

    write_dataset(args.output, args.manifest, records, args.order)
    print(
        f"PASS: wrote {len(records):,} order-{args.order} records "
        f"to {args.output}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
