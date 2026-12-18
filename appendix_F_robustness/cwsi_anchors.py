#!/usr/bin/env python3
"""CWSI: anchoring of the Environmental Modifiers (Appendix D) and projection onto Portugal (Section 5.5).

Reads cwsi_anchor_data.csv (one row per country, anchor and edition), computes the terciles of
each edition over the countries of the reference set that it covers, and derives the level of
each modifier for an assessed environment relative to an observed environment (Section 4.3.4),
applying the eligibility and agreement rules of Section 4.2.5.

Tercile rule (Appendix D): countries are ordered by increasing value of the condition; with n
countries covered, positions up to n/3 form T1, up to 2n/3 form T2, and the rest T3. Ties are
broken by the unrounded values published by the source; where tied values straddle a cut-point,
all tied countries take the lower tercile.
"""
import csv, os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'cwsi_anchor_data.csv')

# Reference set: members of NATO and of the European Union (36 countries, ISO 3166-1 alpha-3)
REFERENCE_SET = ['ALB', 'AUT', 'BEL', 'BGR', 'CAN', 'HRV', 'CYP', 'CZE', 'DNK', 'EST', 'FIN', 'FRA',
                 'DEU', 'GRC', 'HUN', 'ISL', 'IRL', 'ITA', 'LVA', 'LTU', 'LUX', 'MLT', 'MNE', 'NLD',
                 'MKD', 'NOR', 'POL', 'PRT', 'ROU', 'SVK', 'SVN', 'ESP', 'SWE', 'TUR', 'GBR', 'USA']

# Anchor set used in the demonstration (Table D-1). Values are oriented so that a higher value means
# more of the condition: more polarisation, more media literacy, more institutional resilience.
ANCHORS = {
    'SP1': ('SP', 'V-Dem DSP, polarisation of society (v2smpolsoc, sign inverted)'),
    'SP2': ('SP', 'V-Dem, political polarisation (v2cacamps)'),
    'ML1': ('ML', 'Media Literacy Index (score)'),
    'ML2': ('ML', 'PISA, share of students at reading Level 5 or above (%)'),
    'IR1': ('IR', 'World Press Freedom Index (score)'),
    'IR2': ('IR', 'V-Dem, freedom of expression and alternative sources of information (v2x_freexp_altinf)'),
}

# Edition of each anchor that describes each environment (Section 4.2.5). None = no eligible edition.
EDITIONS = {
    'ROU2023': {'SP1': '2023', 'SP2': '2023', 'ML1': 'MLI2023', 'ML2': 'PISA2022', 'IR1': 'RSF2024', 'IR2': '2023'},
    'FRA2016': {'SP1': '2016', 'SP2': '2016', 'ML1': 'MLI2017', 'ML2': None, 'IR1': 'RSF2017', 'IR2': '2016'},
    'PRT2025': {'SP1': '2025', 'SP2': '2025', 'ML1': 'MLI2023', 'ML2': 'PISA2025', 'IR1': 'RSF2026', 'IR2': '2025'},
}
COUNTRY = {'ROU2023': 'ROU', 'FRA2016': 'FRA', 'PRT2025': 'PRT'}


def load(path=DATA):
    """Return {(anchor, edition): {iso: value}} for the countries of the reference set."""
    data = defaultdict(dict)
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['iso'] in REFERENCE_SET and row['value'] != '':
                data[(row['anchor'], row['edition'])][row['iso']] = float(row['value'])
    return data


def terciles(values):
    """values: {iso: value}. Return {iso: (tercile, position, n)} and the cut-points."""
    items = sorted(values.items(), key=lambda kv: kv[1])
    n = len(items)
    t = {}
    for pos, (iso, v) in enumerate(items, start=1):
        t[iso] = 1 if pos <= n / 3 else (2 if pos <= 2 * n / 3 else 3)
    # tie rule: tied values that straddle a cut-point all take the lower tercile
    by_value = defaultdict(list)
    for iso, v in items:
        by_value[v].append(iso)
    for v, group in by_value.items():
        if len(group) > 1:
            low = min(t[iso] for iso in group)
            for iso in group:
                t[iso] = low
    pos = {iso: p for p, (iso, _) in enumerate(items, start=1)}
    cuts = (max(v for iso, v in items if t[iso] == 1), max(v for iso, v in items if t[iso] <= 2))
    return {iso: (t[iso], pos[iso], n) for iso in values}, cuts


def level(assessed, observed, data):
    """Level of each modifier for the assessed environment relative to the observed one."""
    out = {}
    for mod in ('SP', 'ML', 'IR'):
        per_anchor = []
        for a, (m, _) in ANCHORS.items():
            if m != mod:
                continue
            ea, eo = EDITIONS[assessed][a], EDITIONS[observed][a]
            if ea is None or eo is None:
                per_anchor.append((a, None, 'not eligible'))
                continue
            ta, _ = terciles(data[(a, ea)])
            to, _ = terciles(data[(a, eo)])
            ca, co = COUNTRY[assessed], COUNTRY[observed]
            if ca not in ta or co not in to:
                per_anchor.append((a, None, 'not covered'))
                continue
            d = ta[ca][0] - to[co][0]
            lv = 'H' if d > 0 else ('M' if d == 0 else 'L')
            per_anchor.append((a, lv, f'T{to[co][0]} -> T{ta[ca][0]}'))
        lv = [x[1] for x in per_anchor]
        if None in lv:
            out[mod] = ('X', per_anchor, 'single eligible anchor')
        elif lv[0] == lv[1]:
            out[mod] = (lv[0], per_anchor, 'anchors agree')
        else:
            out[mod] = ('X', per_anchor, 'anchors disagree')
    return out


if __name__ == '__main__':
    data = load()
    for (a, e), vals in sorted(data.items()):
        t, cuts = terciles(vals)
        marks = {c: t[c] for c in ('ROU', 'FRA', 'PRT') if c in t}
        print(f'{a} {e}: n={len(vals)} cut-points T1<= {cuts[0]:g}, T2<= {cuts[1]:g}; ' +
              ', '.join(f'{c} T{v[0]} ({v[1]}/{v[2]})' for c, v in marks.items()))
    for obs in ('ROU2023', 'FRA2016'):
        print(f'\nProjection {obs} -> PRT2025')
        for mod, (lv, per, why) in level('PRT2025', obs, data).items():
            print(f'  {mod}: {lv} ({why}); ' + '; '.join(f'{a} {x}' for a, _, x in per))
