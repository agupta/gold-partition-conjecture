# Poset atlas, schema version 1

`poset-atlas-n<n>-v1.jsonl` is a complete atlas of the isomorphism classes of
posets on `n` elements, for every order from 1 through 7.  Each line is one
JSON object conforming to `poset-atlas-schema-v1.json`.

| order | classes | bytes |
|---|---|---|
| 1 | 1 | 772 |
| 2 | 2 | 1,697 |
| 3 | 5 | 4,720 |
| 4 | 16 | 16,934 |
| 5 | 63 | 76,354 |
| 6 | 318 | 442,839 |
| 7 | 2,045 | 3,304,866 |

The class counts are A000112(1) through A000112(7); each file's generator
refuses to write a different number.  2,450 rows in total, under 4 MB.

This is a Release 2.1 schema and usability prototype.  It is intentionally
small enough to inspect, load into a notebook, and recompute locally.  It is
not a sample from the order-14 census and makes no new order-14 claim.

Orders 1 through 5 are included deliberately.  They are the degenerate cases —
the singleton, the two-element chain and antichain, the first poset with a
nontrivial balance constant — and they are what breaks code that assumes every
poset has an incomparable pair, a nontrivial dual, or a defined balance
constant.

## Stable identifiers

Every row has an identifier of the form:

```text
poset-v1:<n>:<four hexadecimal digits per vertex>
```

The hexadecimal payload is the lexicographically least strict-upper-set
encoding over all labelings of the poset.  Bit `y` of the four-digit mask in
position `x` is set exactly when `x < y`.  The identifier is therefore:

- independent of the labels used by the input generator;
- collision-free rather than a truncated hash;
- reversible to the complete strict order relation;
- stable across atlas releases that use `poset-v1`.

Identifiers are unique across the whole published range, not merely within one
file, so the seven files can be concatenated and treated as one table.

`dual_id` uses the same rule for the dual poset and always names a row of the
same order.  Ordinal summands are joined by the same identifier scheme, and a
summand of an `n`-element poset has fewer than `n` elements, so those
references generally point into a *different* file.  All 3,784 summand
references resolve within orders 1 through 7, 2,207 of them across orders.

## Data dictionary

Top-level identity and encodings:

- `poset_id`, `canonical_witness`, `order`, and `schema_version`;
- `dual_id` and `self_dual`;
- strict upper-set masks, cover masks, and Hasse `digraph6`.

Structural fields:

- comparable-pair and cover counts;
- minimal and maximal vertices in the canonical labeling;
- width, height, number of order ideals, and Hasse connectivity;
- finest ordinal-sum decomposition, including summand identifiers;
- membership in the ordinal-sum equality family.

Exact linear-extension fields:

- total number of linear extensions;
- balance constant as a reduced numerator and denominator, or `null` for the
  chain;
- every incomparable pair attaining the balance constant;
- for every incomparable canonical pair `(x,y)`, the integer counts of
  extensions with `x` before `y` and with `y` before `x`.

Pair data are exact integer counts, never floating point.  A probability is
the quotient of the two recorded counts, whose sum is `linear_extensions`.

Majority and Gold Partition fields:

- edges and simple-cycle spectra in both the full LEM relation and its
  incomparable-pairs restriction;
- detailed certificate returned by the documented cascade;
- invariant coarse class `chain`, `pair`, `triple`, or `open`.

The detailed split among `bilateral`, `low-slave`, and `half-balanced` follows
the classifier's search cascade.  Researchers comparing populations should
use the coarse `pair` union unless their question specifically concerns that
algorithm.

No poset of order 7 or below carries a majority cycle; the first appear at
order 9.  The cycle-spectrum fields are present and empty throughout this
range, which is what makes them useful for testing code.

## Rebuild

After building `genposetg` as described in the repository README:

```sh
for n in 1 2 3 4 5 6 7; do
  python3 scripts/build_poset_atlas.py "$n" \
    --genposetg build/genposetg \
    --output "data/poset-atlas-n$n-v1.jsonl" \
    --manifest "data/poset-atlas-n$n-v1-manifest.json"
done
```

The output and manifest are deterministic; a second run is byte-identical.
Validate each order with the independent maximal-element generator and
brute-force linear-extension enumerator:

```sh
for n in 1 2 3 4 5 6 7; do
  python3 tests/validate_poset_atlas.py \
    "data/poset-atlas-n$n-v1.jsonl" \
    "data/poset-atlas-n$n-v1-manifest.json"
done
```

That checker works one order at a time.  Then check the references that leave
an order:

```sh
python3 tests/check_atlas_cross_order.py
```

The committed JSONL SHA-256 for each order is recorded in its manifest.  The
per-order checker requires exactly A000112(n) unique identifiers and resolves
every dual join; the cross-order checker requires global identifier
uniqueness, resolves every ordinal summand against the order its size names,
and requires duality to be an order-preserving involution.

Order 7 takes about a minute to generate and about two to validate on a
current laptop.  The canonicalizer minimizes over all `n!` labelings and
refuses any input where `n!` exceeds `--canonical-budget`, default 1,000,000.
Order 8 is feasible but slow, roughly sixty times order 7; beyond that a
faster canonicalizer is needed.  Any such implementation must reproduce the
same defined lexicographic minimum, since the identifier is defined
mathematically and not by the program.

## Scope limits

The order-14 shards preserve aggregates and selected witnesses, not a record
for every enumerated class.  A complete order-14 atlas cannot be extracted
from them.  It would require another enumeration and, at more than 1.3
trillion rows, would not be a useful single downloadable table.  Any later
retained-witness dataset must publish its deterministic, nonuniform retention
rules and must not be presented as a random or population-representative
sample.
