from __future__ import annotations

from typing import Callable

from salsa import current_revision, execute_count, memo_entry, memoized, read_input, reset_runtime, set_input


ORDER_LINES: dict[str, tuple[tuple[str, str], ...]] = {
    "ORDER_1": (
        ("A", "PRODUCE"),
        ("B", "GROCERY"),
        ("C", "GROCERY"),
    )
}


@memoized
def cell(name: str) -> float:
    return read_input(name)


@memoized
def item_price(item_id: str) -> float:
    return cell(f"{item_id}_PRICE")


@memoized
def item_quantity(item_id: str) -> float:
    return cell(f"{item_id}_QTY")


@memoized
def item_subtotal(item_id: str) -> float:
    return item_price(item_id) * item_quantity(item_id)


@memoized
def category_discount_rate(category: str) -> float:
    return cell(f"DISCOUNT_{category}")


@memoized
def item_discount(item_id: str, category: str) -> float:
    return item_subtotal(item_id) * category_discount_rate(category)


@memoized
def line_total(item_id: str, category: str) -> float:
    return item_subtotal(item_id) - item_discount(item_id, category)


@memoized
def order_subtotal(order_id: str) -> float:
    lines = ORDER_LINES[order_id]
    return sum(line_total(item_id, category) for item_id, category in lines)


@memoized
def promo_credit(order_id: str) -> float:
    return cell(f"{order_id}_PROMO_CREDIT")


@memoized
def taxable_subtotal(order_id: str) -> float:
    return order_subtotal(order_id) - promo_credit(order_id)


@memoized
def tax_rate(region: str) -> float:
    return cell(f"TAX_RATE_{region}")


@memoized
def tax_amount(order_id: str, region: str) -> float:
    return taxable_subtotal(order_id) * tax_rate(region)


@memoized
def shipping_base(zone: str) -> float:
    return cell(f"SHIPPING_{zone}")


@memoized
def fuel_surcharge(zone: str) -> float:
    return shipping_base(zone) * cell("FUEL_SURCHARGE_RATE")


@memoized
def shipping_total(zone: str) -> float:
    return shipping_base(zone) + fuel_surcharge(zone)


@memoized
def pre_discount_total(order_id: str, region: str, zone: str) -> float:
    return taxable_subtotal(order_id) + tax_amount(order_id, region) + shipping_total(zone)


@memoized
def loyalty_bonus(order_id: str) -> float:
    return cell(f"{order_id}_LOYALTY_BONUS")


@memoized
def order_discount_rate(tier: str) -> float:
    return cell(f"DISCOUNT_TIER_{tier}")


@memoized
def discount_amount(order_id: str, region: str, zone: str, tier: str) -> float:
    return pre_discount_total(order_id, region, zone) * order_discount_rate(tier) + loyalty_bonus(order_id)


@memoized
def final_total(order_id: str, region: str, zone: str, tier: str) -> float:
    return pre_discount_total(order_id, region, zone) - discount_amount(order_id, region, zone, tier)


@memoized
def unused_metric(input_name: str) -> float:
    return cell(input_name) * 3.0


def print_query_state(calls: list[tuple[str, Callable[..., float], tuple[object, ...]]]) -> None:
    print(f"global revision = {current_revision()}")
    for label, fn, args in calls:
        memo = memo_entry(fn, *args)
        if memo is None:
            print(f"  {label}: <no memo>")
            continue
        print(
            f"  {label}: value={float(memo.value):.2f} "
            f"changed_at={memo.changed_at} "
            f"last_validated_at={memo.last_validated_at} "
            f"execs={execute_count(fn, *args)}"
        )


def main() -> None:
    reset_runtime()

    set_input("A_PRICE", 10.0)
    set_input("A_QTY", 1.0)
    set_input("B_PRICE", 5.0)
    set_input("B_QTY", 1.0)
    set_input("C_PRICE", 7.0)
    set_input("C_QTY", 1.0)
    set_input("DISCOUNT_PRODUCE", 0.05)
    set_input("DISCOUNT_GROCERY", 0.02)
    set_input("ORDER_1_PROMO_CREDIT", 2.0)
    set_input("TAX_RATE_CA", 0.08)
    set_input("SHIPPING_LOCAL", 3.0)
    set_input("FUEL_SURCHARGE_RATE", 0.10)
    set_input("DISCOUNT_TIER_GOLD", 0.10)
    set_input("ORDER_1_LOYALTY_BONUS", 1.0)
    set_input("UNUSED", 42.0)

    order_id = "ORDER_1"
    region = "CA"
    zone = "LOCAL"
    tier = "GOLD"

    tracked = [
        ("item_subtotal(A)", item_subtotal, ("A",)),
        ("line_total(A, PRODUCE)", line_total, ("A", "PRODUCE")),
        ("order_subtotal(ORDER_1)", order_subtotal, (order_id,)),
        ("tax_amount(ORDER_1, CA)", tax_amount, (order_id, region)),
        ("shipping_total(LOCAL)", shipping_total, (zone,)),
        (
            "pre_discount_total(ORDER_1, CA, LOCAL)",
            pre_discount_total,
            (order_id, region, zone),
        ),
        (
            "discount_amount(ORDER_1, CA, LOCAL, GOLD)",
            discount_amount,
            (order_id, region, zone, tier),
        ),
        (
            "final_total(ORDER_1, CA, LOCAL, GOLD)",
            final_total,
            (order_id, region, zone, tier),
        ),
    ]

    print("Initial query")
    print(f"FINAL = {final_total(order_id, region, zone, tier):.2f}")
    print_query_state(tracked)

    print("\nSecond query (no edits)")
    print(f"FINAL = {final_total(order_id, region, zone, tier):.2f}")
    print_query_state(tracked)

    print("\nEdit unrelated input: UNUSED")
    set_input("UNUSED", 100.0)
    print(f"FINAL = {final_total(order_id, region, zone, tier):.2f}")
    print_query_state(tracked)

    print("\nEdit SHIPPING_LOCAL (affects shipping path only)")
    set_input("SHIPPING_LOCAL", 10.0)
    print(f"FINAL = {final_total(order_id, region, zone, tier):.2f}")
    print_query_state(tracked)

    print("\nEdit A_PRICE (affects item and order chain)")
    set_input("A_PRICE", 15.0)
    print(f"FINAL = {final_total(order_id, region, zone, tier):.2f}")
    print_query_state(tracked)

    print("\nQuery unused branch")
    print(f"UNUSED_METRIC = {unused_metric('UNUSED'):.2f}")


if __name__ == "__main__":
    main()
