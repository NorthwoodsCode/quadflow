"""Order pricing. Saved buggy starting point: the threshold comparison is wrong."""


def discounted_total(total_cents: int) -> int:
    """Orders of $100 or more get 10% off. Money is integer cents."""
    if total_cents > 10000:
        return total_cents - total_cents // 10
    return total_cents
