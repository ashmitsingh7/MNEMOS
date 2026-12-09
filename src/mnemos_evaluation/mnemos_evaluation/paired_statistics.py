"""Predeclared paired analysis for the hard-scenario study."""
from math import isfinite
import random


def _percentile(values: list[float], fraction: float) -> float:
    values = sorted(values)
    position = (len(values) - 1) * fraction
    lower = int(position)
    weight = position - lower
    return values[lower] * (1 - weight) + values[min(lower + 1, len(values) - 1)] * weight


def paired_comparison(baseline: list[float], memory: list[float], *, seed: int,
                      bootstrap_iterations: int = 10000) -> dict:
    """D minus A, exact two-sided signed-rank p, and bootstrap CI of mean difference."""
    if len(baseline) != len(memory) or not baseline or bootstrap_iterations < 1:
        raise ValueError('matched nonempty samples and positive bootstrap count required')
    if any(not isfinite(value) for value in (*baseline, *memory)):
        raise ValueError('all paired values must be finite')
    differences = [d - a for a, d in zip(baseline, memory)]
    nonzero = sorted((abs(value), value > 0) for value in differences if value != 0)
    ranks_twice = []
    positive_sum = 0
    cursor = 0
    while cursor < len(nonzero):
        end = cursor + 1
        while end < len(nonzero) and nonzero[end][0] == nonzero[cursor][0]:
            end += 1
        # Average rank of a tied block, multiplied by two for exact integer DP.
        rank_twice = (cursor + 1) + end
        for _, positive in nonzero[cursor:end]:
            ranks_twice.append(rank_twice)
            if positive:
                positive_sum += rank_twice
        cursor = end
    distribution = {0: 1}
    for rank in ranks_twice:
        next_distribution = distribution.copy()
        for total, count in distribution.items():
            next_distribution[total + rank] = next_distribution.get(total + rank, 0) + count
        distribution = next_distribution
    total_rank = sum(ranks_twice)
    if nonzero:
        denominator = 2 ** len(nonzero)
        lower = sum(count for score, count in distribution.items() if score <= positive_sum) / denominator
        upper = sum(count for score, count in distribution.items() if score >= positive_sum) / denominator
        p_value = min(1.0, 2 * min(lower, upper))
        rank_biserial = (2 * positive_sum - total_rank) / total_rank
    else:
        p_value = 1.0
        rank_biserial = 0.0
    rng = random.Random(seed)
    n = len(differences)
    estimates = [sum(differences[rng.randrange(n)] for _ in range(n)) / n
                 for _ in range(bootstrap_iterations)]
    return {
        'paired_count': n,
        'nonzero_pair_count': len(nonzero),
        'mean_difference_D_minus_A': sum(differences) / n,
        'median_difference_D_minus_A': _percentile(differences, 0.5),
        'bootstrap_mean_difference_95pct_CI': [_percentile(estimates, 0.025),
                                                _percentile(estimates, 0.975)],
        'wilcoxon_signed_rank_two_sided_exact_p': p_value,
        'rank_biserial_effect_size': rank_biserial,
        'paired_differences_D_minus_A': differences,
    }
