#!/usr/bin/env python3
"""Check the atlas identifier graph across every published order.

``validate_poset_atlas.py`` independently recomputes one order at a time and
resolves dual identifiers inside that order.  It cannot check the references
that leave an order: an ordinal summand of an n-element poset has fewer than n
elements, so its identifier names a row in a different file.

This check loads every published atlas together and verifies that the union
behaves like one relational table:

- identifiers are globally unique, not merely unique per order;
- every ordinal summand identifier resolves to a published row whose order
  equals the recorded summand size, and the summand sizes total the order;
- an indecomposable poset is its own only summand, and a decomposable one has
  at least two summands, none of them the whole poset;
- duality is an involution that preserves order, and ``self_dual`` holds
  exactly when a row is its own dual;
- each file's record count is A000112 for its order.

Run it from the repository root after the per-order validations.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys


ORDERS = range(1, 8)
A000112 = {1: 1, 2: 2, 3: 5, 4: 16, 5: 63, 6: 318, 7: 2045}
DATA = Path("data")


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def load() -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for order in ORDERS:
        path = DATA / f"poset-atlas-n{order}-v1.jsonl"
        if not path.is_file():
            fail(f"missing atlas file: {path}")
        count = 0
        for number, line in enumerate(path.read_text().splitlines(), 1):
            row = json.loads(line)
            if row["order"] != order:
                fail(f"{path}:{number}: order {row['order']} in order-{order} file")
            identifier = row["poset_id"]
            if identifier in rows:
                fail(f"{path}:{number}: duplicate identifier {identifier}")
            rows[identifier] = row
            count += 1
        if count != A000112[order]:
            fail(f"{path}: {count} rows, expected A000112({order}) = {A000112[order]}")
    return rows


def main() -> None:
    rows = load()

    summand_references = 0
    cross_order_references = 0
    for identifier, row in rows.items():
        structure = row["structure"]
        summands = structure["ordinal_summand_ids"]
        sizes = structure["ordinal_summand_sizes"]

        if len(summands) != len(sizes):
            fail(f"{identifier}: {len(summands)} summand ids, {len(sizes)} sizes")
        if sum(sizes) != row["order"]:
            fail(f"{identifier}: summand sizes total {sum(sizes)}, order {row['order']}")

        if structure["ordinal_indecomposable"]:
            if summands != [identifier]:
                fail(f"{identifier}: indecomposable but summands are {summands}")
        else:
            if len(summands) < 2:
                fail(f"{identifier}: decomposable with {len(summands)} summand(s)")
            if identifier in summands:
                fail(f"{identifier}: decomposable but is its own summand")

        for summand, size in zip(summands, sizes):
            summand_references += 1
            target = rows.get(summand)
            if target is None:
                fail(f"{identifier}: summand {summand} resolves to no published row")
            if target["order"] != size:
                fail(
                    f"{identifier}: summand {summand} has order "
                    f"{target['order']}, recorded size {size}"
                )
            if size != row["order"]:
                cross_order_references += 1

        dual = rows.get(row["dual_id"])
        if dual is None:
            fail(f"{identifier}: dual {row['dual_id']} resolves to no published row")
        if dual["order"] != row["order"]:
            fail(f"{identifier}: dual has order {dual['order']}, not {row['order']}")
        if dual["dual_id"] != identifier:
            fail(f"{identifier}: duality is not an involution")
        if row["self_dual"] != (row["dual_id"] == identifier):
            fail(f"{identifier}: self_dual flag disagrees with dual_id")

    if cross_order_references == 0:
        fail("no cross-order summand references found; the check proves nothing")

    print(
        f"PASS: {len(rows)} rows across orders {ORDERS.start}-{ORDERS.stop - 1}; "
        f"{summand_references} summand references resolve "
        f"({cross_order_references} across orders); "
        "duality is an order-preserving involution"
    )


if __name__ == "__main__":
    main()
