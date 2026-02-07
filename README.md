# salsa-demo

Simple Python demo of Salsa-style incremental computation with explicit:

- `Database`
- `query` memoization
- global revision counter
- per-query `changed_at`
- per-query `last_validated_at`

Project layout:

- `salsa.py`: core Salsa runtime with `@memoized`
- `main.py`: spreadsheet-style function graph that uses memoized functions

Core usage:

```python
from salsa import memoized

@memoized
def myfunc(x):
    return x * 2
```

The demo builds a larger graph of memoized functions with arguments
(`final_total(order_id, region, zone, tier) -> pre_discount_total(...) -> ... -> cell(name)`)
to show how only affected call keys recompute.

## Run

```bash
uv run main.py
```

The output shows which queries were recomputed vs just revalidated after edits.
