"""Enterprise fit bands backed by positional peer evidence."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
import re
from typing import Literal

from sqlalchemy import text

from report_module.percentiles import ROLE_GROUP
from report_module.rate_evidence import apply_merged_rates
from similar_players_module.features import ALIASES, BUNDLES, eligible_roles, number, player_metrics
from similar_players_module.weights import feature_weights

VerdictKey = Literal['very_strong', 'strong', 'conditional', 'limited', 'weak']
VERDICT_LABELS = {
    'very_strong': {'tr': 'Üstün uyum', 'en': 'Superior fit'},
    'strong': {'tr': 'Yüksek uyum', 'en': 'High fit'},
    'conditional': {'tr': 'Koşullu uyum', 'en': 'Conditional fit'},
    'limited': {'tr': 'Sınırlı uyum', 'en': 'Limited fit'},
    'weak': {'tr': 'Zayıf uyum', 'en': 'Weak fit'},
}
METRICS = {name.lstrip('-') for names in BUNDLES.values() for name in names}
LOWER_IS_BETTER = {name[1:] for names in BUNDLES.values() for name in names if name.startswith('-')}
BANDS = ((60, 'strong'), (50, 'conditional'), (40, 'limited'), (0, 'weak'))

CLASSIFICATION_GUIDANCE = """
Choose one verdict key from the most important role responsibilities and the measured evidence.
very_strong: compelling fit across essential responsibilities with no material unresolved adjustment.
strong: clear complementary strengths outweigh manageable adjustments.
conditional: contribution depends on clearly defined usage, support or verification of a central responsibility.
limited: measured trade-offs substantially constrain contribution to essential responsibilities.
weak: measured evidence indicates a broad mismatch with essential responsibilities.
Missing evidence is not a measured weakness. Do not invent a benchmark, numeric score or probability.
Keep the verdict label out of the narrative; explain the evidence supporting it.
"""
FIXED_VERDICT_GUIDANCE = """
Explain the fixed_verdict consistently in the overall assessment. The verdict comes from role-weighted
positional percentiles, independently of the supporting tables. Do not reclassify it, reveal numerical
scores or coverage, or repeat its label in prose.
"""


def localized_verdict(key, language):
    return {'key': key, 'label': VERDICT_LABELS[key]['tr' if language == 'tr' else 'en']}


def verdict_for_score(score):
    score = round(score, 9)
    return 'very_strong' if score > 70 else next(key for floor, key in BANDS if score >= floor)


def metric_key(name):
    return re.sub(r'[^a-z0-9]', '', name.lower().replace('%', 'percentage').replace('&', 'and'))


CANONICAL = {metric_key(name): name for name in METRICS | {'Minutes Played'}}
CANONICAL.update({metric_key(alias): name for name, aliases in ALIASES.items() for alias in aliases})


def weighted_percentile_verdict(values, peers, roles, *, minimum_peers=1):
    distributions = defaultdict(list)
    for peer in peers:
        for metric, value in peer.items():
            if metric in values:
                distributions[metric].append(value)

    distributions = {metric: population for metric, population in distributions.items()
                     if len(population) >= minimum_peers}
    weights = feature_weights(values, distributions, roles)
    full_profile = dict.fromkeys(METRICS, 1)
    full_weights = feature_weights(full_profile, full_profile, roles)
    coverage = sum(full_weights[metric] for metric in weights)
    if not weights or coverage + 1e-9 < .70:
        return None

    score = 0.0
    for metric, weight in weights.items():
        population = sorted(distributions[metric])
        value = values[metric]
        rank = bisect_left(population, value - 1e-9) + bisect_right(population, value + 1e-9)
        percentile = rank / (2 * len(population)) * 100
        score += weight * (100 - percentile if metric in LOWER_IS_BETTER else percentile)
    return verdict_for_score(score)


def competition_profile(rows):
    """Combine a player's stints by appearances before converting to per-90 evidence."""
    totals, weights, positions = defaultdict(float), defaultdict(float), defaultdict(float)
    stats, matches = [], []
    for row in rows:
        sample = row['stats'] or {}
        weight = number(row['match_count']) or 0
        stats.append(sample)
        matches.append(weight)
        for role, raw_count in (row['position_counts'] or {}).items():
            positions[role] += number(raw_count) or 0
        if weight <= 0:
            continue
        for metric, raw_value in sample.items():
            value = number(raw_value)
            if value is not None:
                totals[metric] += value * weight
                weights[metric] += weight

    profile = {metric: total / weights[metric] for metric, total in totals.items()}
    apply_merged_rates(profile, stats, matches)
    profile['position_counts'] = dict(positions)
    profile['match_count'] = sum(matches)
    return profile


def scoring_metrics(profile, *, fixed_unit_metrics=()):
    canonical = {CANONICAL[metric_key(key)]: value for key, value in profile.items()
                 if metric_key(key) in CANONICAL}
    canonical['match_count'] = profile['match_count']
    return player_metrics(canonical, fixed_unit_metrics=fixed_unit_metrics)


def candidate_competition_profile(db, metadata, league_id, subtype):
    if not subtype or not metadata.get('player_id'):
        return None
    rows = db.execute(text("""
        SELECT league_id, team_id, match_count, stats, position_counts
        FROM player_comp_data
        WHERE player_id = :player AND league_sub_type = :subtype
    """), {'player': metadata['player_id'], 'subtype': subtype}).mappings()
    competitions = defaultdict(list)
    for row in rows:
        competitions[row['league_id']].append(row)
    if not competitions:
        return None

    def priority(competition):
        competition_id, records = competition
        return (
            competition_id == league_id,
            any(str(row['team_id']) == str(metadata.get('team_id')) for row in records),
            sum(number(row['match_count']) or 0 for row in records),
            -competition_id,
        )

    _, records = max(competitions.items(), key=priority)
    return competition_profile(records)


def competition_verdict(candidate, peer_rows, player_id, *, minimum_peers=1, fixed_unit_metrics=()):
    if not candidate:
        return None
    roles = eligible_roles(candidate)
    metrics = scoring_metrics(candidate, fixed_unit_metrics=fixed_unit_metrics)
    if not roles or not metrics:
        return None

    role_groups = {ROLE_GROUP.get(role, role) for role in roles}
    records_by_player = defaultdict(list)
    for row in peer_rows:
        if str(row['player_id']) != str(player_id):
            records_by_player[row['player_id']].append(row)

    peers = []
    for records in records_by_player.values():
        profile = competition_profile(records)
        if role_groups.intersection(ROLE_GROUP.get(role, role) for role in eligible_roles(profile)):
            values = scoring_metrics(profile, fixed_unit_metrics=fixed_unit_metrics)
            if values:
                peers.append(values)
    return weighted_percentile_verdict(metrics, peers, roles, minimum_peers=minimum_peers)
