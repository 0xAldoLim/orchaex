def inclusive_sum(start, end):
    """Return the sum of all integers from start to end, both included."""
    total = 0
    for value in range(start, end):
        total += value
    return total
