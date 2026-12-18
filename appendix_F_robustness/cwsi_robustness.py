#!/usr/bin/env python3
"""CWSI: enumeration, verification and robustness analysis (Appendix F).

Reproduces every figure quoted in Section 4.3 and in Chapter 5.
Equations follow Section 4.3 (CVSS v3.1 Base/Environmental form, unchanged scope).
The levels of the Environmental Modifiers for the projection onto Portugal are derived from the
anchor data of Appendix D by cwsi_anchors.py (same folder).
Usage: python3 cwsi_robustness.py   (Python 3.8 or later, standard library only)
"""
import itertools, math, random, json, statistics
from decimal import Decimal, ROUND_CEILING

# ------------------------------------------------------------------ CVSS v3.1 Roundup (Appendix A of the spec)
def roundup(x):
    i = int(round(x * 100000))
    if i % 10000 == 0:
        return i / 100000.0
    return (math.floor(i / 10000) + 1) / 10.0

# ------------------------------------------------------------------ parameters (Table F-1)
P0 = dict(
    wE={'L': 0.27, 'M': 0.62, 'H': 0.85},
    wI={'N': 0.0, 'L': 0.22, 'M': 0.40, 'H': 0.56},
    cI=6.42,
    Emax=8.22 * 0.85 * 0.77 * 0.85 * 0.85,
    cap=0.915,
)
P0['cE'] = P0['Emax'] / P0['wE']['H'] ** 3
AMP = {'L': 0.5, 'M': 1.0, 'H': 1.5, 'X': 1.0}   # Social Polarisation
ATT = {'L': 1.5, 'M': 1.0, 'H': 0.5, 'X': 1.0}   # Media Literacy, Institutional Resilience

def es(v, P=P0, form='product'):
    w = [P['wE'][v[k]] for k in ('Vo', 'Ve', 'Co')]
    if form == 'product':
        return P['cE'] * w[0] * w[1] * w[2]
    if form == 'arith':
        return P['Emax'] * (sum(w) / 3) / P['wE']['H']
    if form == 'geo':
        return P['Emax'] * (w[0] * w[1] * w[2]) ** (1 / 3) / P['wE']['H']

def iss(v, P=P0, env=False):
    pi, bi, iti = (P['wI'][v[k]] for k in ('PI', 'BI', 'ITI'))
    if env:
        pi *= ATT[v.get('ML', 'X')]; bi *= AMP[v.get('SP', 'X')]; iti *= ATT[v.get('IR', 'X')]
        return min(1 - (1 - pi) * (1 - bi) * (1 - iti), P['cap'])
    return 1 - (1 - pi) * (1 - bi) * (1 - iti)

def score(v, P=P0, env=False, form='product'):
    e = es(v, P, form); c = P['cI'] * iss(v, P, env)
    return roundup(min(e + c, 10)), e, c

def band(s):
    if s == 0: return 'None'
    if s <= 3.9: return 'Low'
    if s <= 6.9: return 'Medium'
    if s <= 8.9: return 'High'
    return 'Critical'

BANDS = ['None', 'Low', 'Medium', 'High', 'Critical']
E3, I4, M4 = 'LMH', 'NLMH', 'LMHX'

def base_space():
    for vo, ve, co, pi, bi, iti in itertools.product(E3, E3, E3, I4, I4, I4):
        yield dict(Vo=vo, Ve=ve, Co=co, PI=pi, BI=bi, ITI=iti)

def occupancy(P=P0, form='product'):
    cnt = {b: 0 for b in BANDS}; scores = set(); n = 0
    for v in base_space():
        s, _, _ = score(v, P, form=form); cnt[band(s)] += 1; scores.add(s); n += 1
    return {b: round(100 * cnt[b] / n, 1) for b in BANDS}, n, len(scores), cnt

# ------------------------------------------------------------------ CVSS v3.1 reference enumeration
def cvss_space():
    AV = {'N': .85, 'A': .62, 'L': .55, 'P': .2}; AC = {'L': .77, 'H': .44}
    PRu = {'N': .85, 'L': .62, 'H': .27}; PRc = {'N': .85, 'L': .68, 'H': .5}
    UI = {'N': .85, 'R': .62}; CIA = {'H': .56, 'L': .22, 'N': 0}
    out = []
    for av, ac, pr, ui, s, c, i, a in itertools.product(AV, AC, PRu, UI, 'UC', CIA, CIA, CIA):
        issv = 1 - (1 - CIA[c]) * (1 - CIA[i]) * (1 - CIA[a])
        if s == 'U':
            imp = 6.42 * issv; ex = 8.22 * AV[av] * AC[ac] * PRu[pr] * UI[ui]
            base = 0 if imp <= 0 else roundup(min(imp + ex, 10))
        else:
            imp = 7.52 * (issv - 0.029) - 3.25 * (issv - 0.02) ** 15
            ex = 8.22 * AV[av] * AC[ac] * PRc[pr] * UI[ui]
            base = 0 if imp <= 0 else roundup(min(1.08 * (imp + ex), 10))
        out.append((s, base))
    return out

def cvss_occupancy(only_unchanged=False):
    cnt = {b: 0 for b in BANDS}; n = 0
    for s, b in cvss_space():
        if only_unchanged and s != 'U': continue
        cnt[band(b)] += 1; n += 1
    return {b: round(100 * cnt[b] / n, 1) for b in BANDS}, n

# ------------------------------------------------------------------ monotonicity (R1)
def monotonicity():
    viol = 0; n = 0
    order = {'Vo': E3, 'Ve': E3, 'Co': E3, 'PI': I4, 'BI': I4, 'ITI': I4}
    envord = {'SP': ('L', 'M', 'H', +1), 'ML': ('L', 'M', 'H', -1), 'IR': ('L', 'M', 'H', -1)}
    for v in base_space():
        for sp, ml, ir in itertools.product(M4, M4, M4):
            w = dict(v, SP=sp, ML=ml, IR=ir); n += 1
            s0 = score(w, env=True)[0]
            for k, levels in order.items():
                i = levels.index(w[k])
                if i + 1 < len(levels):
                    s1 = score(dict(w, **{k: levels[i + 1]}), env=True)[0]
                    if s1 < s0: viol += 1
            for k, (lo, mid, hi, d) in envord.items():
                seq = [lo, mid, hi]
                if w[k] in seq and seq.index(w[k]) < 2:
                    s1 = score(dict(w, **{k: seq[seq.index(w[k]) + 1]}), env=True)[0]
                    if (d > 0 and s1 < s0) or (d < 0 and s1 > s0): viol += 1
    return n, viol

# ------------------------------------------------------------------ cases (Chapter 5)
CASES = {
    # Romania: PI is Not Defined (X); the provisional vector uses its lowest level (None), Section 4.2.2
    'Romania 2024': dict(Vo='H', Ve='H', Co='H', PI='N', BI='M', ITI='H'),
    'Macron Leaks 2017': dict(Vo='H', Ve='M', Co='H', PI='L', BI='N', ITI='N'),
    'Secondary Infektion (reference)': dict(Vo='M', Ve='L', Co='M', PI='L', BI='N', ITI='N'),
}
# Environmental projection onto Portugal 2025 (Section 5.5): levels derived from Appendix D
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cwsi_anchors
_DATA = cwsi_anchors.load()
ENV_PROV = {
    'Romania 2024': {k: v[0] for k, v in cwsi_anchors.level('PRT2025', 'ROU2023', _DATA).items()},
    'Macron Leaks 2017': {k: v[0] for k, v in cwsi_anchors.level('PRT2025', 'FRA2016', _DATA).items()},
}

def provisional_interval(v):
    """Metrics set to X: provisional score with the lowest admissible level; interval over all admissible levels."""
    xs = [k for k in v if v[k] == 'X']
    choices = []
    for k in xs:
        choices.append(E3 if k in ('Vo', 'Ve', 'Co') else I4)
    vals = []
    for combo in itertools.product(*choices):
        w = dict(v); w.update(dict(zip(xs, combo))); vals.append(score(w)[0])
    low = dict(v); low.update({k: ('L' if k in ('Vo', 'Ve', 'Co') else 'N') for k in xs})
    return score(low)[0], min(vals), max(vals)

def one_level(v):
    """All vectors at one-level distance (single metric moved up or down)."""
    out = []
    for k, levels in (('Vo', E3), ('Ve', E3), ('Co', E3), ('PI', I4), ('BI', I4), ('ITI', I4)):
        i = levels.index(v[k])
        for j in (i - 1, i + 1):
            if 0 <= j < len(levels):
                out.append((k, levels[j], score(dict(v, **{k: levels[j]}))[0]))
    return out

def with_params(**kw):
    P = json.loads(json.dumps(P0))
    for k, val in kw.items():
        if k == 'wE_L': P['wE']['L'] = val
        elif k == 'wI_M': P['wI']['M'] = val
        elif k == 'ratio':          # execution share of the maximal contributions
            cmax = P['cI'] * (1 - (1 - P['wI']['H']) ** 3)
            P['Emax'] = val / (1 - val) * cmax
    P['cE'] = P['Emax'] / P['wE']['H'] ** 3
    return P

def monte_carlo(n=10000, spread=0.2, seed=2026):
    # c_E is rescaled in every draw so that HHH keeps E_max (the invariant of Section 4.3.2)
    rnd = random.Random(seed)
    order_ok = 0; bands = {c: {b: 0 for b in BANDS} for c in CASES}; occ_med = []
    names = list(CASES)
    for _ in range(n):
        P = json.loads(json.dumps(P0))
        # independent weights per metric, perturbed within +/- spread, monotone order preserved
        def draw(base):
            while True:
                d = {k: (v * (1 + rnd.uniform(-spread, spread)) if v > 0 else 0.0) for k, v in base.items()}
                vals = [d[k] for k in base]
                if all(vals[i] < vals[i + 1] for i in range(len(vals) - 1)):
                    return d
        wE = {m: draw(P0['wE']) for m in ('Vo', 'Ve', 'Co')}
        wI = {m: draw(P0['wI']) for m in ('PI', 'BI', 'ITI')}
        cE = P0['Emax'] / (wE['Vo']['H'] * wE['Ve']['H'] * wE['Co']['H'])
        def sc(v):
            e = cE * wE['Vo'][v['Vo']] * wE['Ve'][v['Ve']] * wE['Co'][v['Co']]
            i = 1 - (1 - wI['PI'][v['PI']]) * (1 - wI['BI'][v['BI']]) * (1 - wI['ITI'][v['ITI']])
            return roundup(min(e + P0['cI'] * i, 10))
        s = [sc(CASES[c]) for c in names]
        if s[0] > s[1] > s[2]: order_ok += 1
        for c, x in zip(names, s): bands[c][band(x)] += 1
    return order_ok / n, {c: {b: round(100 * k / n, 1) for b, k in d.items() if k} for c, d in bands.items()}

if __name__ == '__main__':
    R = {}
    print('cE = %.4f  Emax = %.4f  max score = %.3f' % (P0['cE'], P0['Emax'], P0['Emax'] + 6.42 * (1 - 0.44 ** 3)))
    occ, n, ndist, cnt = occupancy(); R['occupancy'] = occ
    print('Base space', n, 'vectors; distinct scores', ndist, occ, cnt)
    for f in ('arith', 'geo'):
        o, _, nd, _ = occupancy(form=f); R['occ_' + f] = o
        print('Alternative', f, o, 'distinct', nd)
    print('CVSS v3.1 all', cvss_occupancy(), ' unchanged scope', cvss_occupancy(True))
    # Medium band thirds
    meds = [score(v)[0] for v in base_space() if band(score(v)[0]) == 'Medium']
    print('Medium thirds: 4.0-4.9 %.1f%%  5.0-5.9 %.1f%%  6.0-6.9 %.1f%%' % tuple(100 * sum(lo <= s <= hi for s in meds) / 1728 for lo, hi in ((4.0, 4.95), (5.0, 5.95), (6.0, 6.95))))
    crit = [v for v in base_space() if band(score(v)[0]) == 'Critical']
    print('Critical vectors', len(crit), 'all HHH:', all(v['Vo'] == v['Ve'] == v['Co'] == 'H' for v in crit),
          'min CIS %.3f' % min(score(v)[2] for v in crit))
    lowimp = [v for v in base_space() if band(score(v)[0]) == 'Low' and any(v[k] in 'MH' for k in ('PI', 'BI', 'ITI'))]
    print('Low with >=1 M/H impact:', len(lowimp))
    for k, lab in ((1, 'one M'), (2, 'two M'), (3, 'three M')):
        mx = max(score(v)[0] for v in base_space() if sum(v[x] == 'M' for x in ('Vo', 'Ve', 'Co')) == k and all(v[x] in 'MH' for x in ('Vo', 'Ve', 'Co')))
        print('max with', lab, 'execution:', mx)
    print('LLL + HHH impact:', score(dict(Vo='L', Ve='L', Co='L', PI='H', BI='H', ITI='H')))
    print('HHH + no impact:', score(dict(Vo='H', Ve='H', Co='H', PI='N', BI='N', ITI='N')))
    print('LLL + none:', score(dict(Vo='L', Ve='L', Co='L', PI='N', BI='N', ITI='N')))
    for f in ('arith', 'geo'):
        print('LLL + HHH impact,', f, score(dict(Vo='L', Ve='L', Co='L', PI='H', BI='H', ITI='H'), form=f))
    n, viol = monotonicity(); print('Monotonicity: vectors', n, 'violations', viol); R['mono'] = (n, viol)
    # EM moves across a band: share of base vectors whose band changes for at least one EM configuration
    moved = 0; cross = 0; total = 0
    for v in base_space():
        b0 = band(score(v)[0]); total += 1
        bs = {band(score(dict(v, SP=a, ML=b, IR=c), env=True)[0]) for a, b, c in itertools.product('LMH', 'LMH', 'LMH')}
        if bs - {b0}: cross += 1
    print('Base vectors whose band can change with the environment: %.1f%%' % (100 * cross / total))
    print('\nCASES')
    for c, v in CASES.items():
        s, e, ci = score(v)
        print(f'{c}: base {s} ({band(s)})  ES {e:.2f}  CIS {ci:.2f}  vector CWSI:1.0/' + '/'.join(f'{k}:{v[k]}' for k in v))
        if c in ENV_PROV:
            w = dict(v, **ENV_PROV[c]); se, _, ce = score(w, env=True)
            print(f'   environmental (provisional {ENV_PROV[c]}): {se} ({band(se)})  CIS_E {ce:.2f}')
            # environment range across all 27 configurations
            rng = [score(dict(v, SP=a, ML=b, IR=cc), env=True)[0] for a, b, cc in itertools.product('LMH', 'LMH', 'LMH')]
            print(f'   environmental range over all 27 EM configurations: {min(rng)} to {max(rng)}')
            for k in ('SP', 'ML', 'IR'):
                lv = ENV_PROV[c][k]; seq = 'LMH'
                if lv not in seq: continue
                i = seq.index(lv)
                alt = [score(dict(w, **{k: seq[j]}), env=True)[0] for j in (i - 1, i + 1) if 0 <= j < 3]
                print(f'     one-level change of {k}: {alt}')
        ol = one_level(v)
        print('   one-level perturbations: min %.1f max %.1f; bands %s' % (min(x[2] for x in ol), max(x[2] for x in ol), sorted({band(x[2]) for x in ol})))
        print('   ', ol)
    # interval of the Romanian projection: PI over its admissible levels under the projected modifiers
    env_r = ENV_PROV['Romania 2024']
    rng_pi = [score(dict(CASES['Romania 2024'], PI=p, **env_r), env=True)[0] for p in I4]
    print('Romania projected onto Portugal 2025', env_r, ': provisional %.1f, interval %.1f to %.1f' % (rng_pi[0], min(rng_pi), max(rng_pi)))
    print('Macron Leaks projected onto Portugal 2025', ENV_PROV['Macron Leaks 2017'], ':', score(dict(CASES['Macron Leaks 2017'], **ENV_PROV['Macron Leaks 2017']), env=True)[0])
    # Section 5.7: one-level perturbation of the conversion procedure (one tercile error in a modifier)
    for c in ('Romania 2024', 'Macron Leaks 2017'):
        base_env = ENV_PROV[c]; alts = []
        for k in ('SP', 'ML', 'IR'):
            lv = base_env[k]
            nbrs = {'L': ['M'], 'M': ['L', 'H'], 'H': ['M'], 'X': ['L', 'H']}[lv]
            for nb in nbrs:
                alts.append((k, nb, score(dict(CASES[c], **dict(base_env, **{k: nb})), env=True)[0]))
        print('Conversion perturbation', c, alts, 'range %.1f to %.1f' % (min(a[2] for a in alts), max(a[2] for a in alts)))
    # Section 5.8: two campaigns with the same score and different profiles
    for v in (dict(Vo='L', Ve='L', Co='M', PI='H', BI='H', ITI='N'), dict(Vo='H', Ve='M', Co='H', PI='M', BI='N', ITI='N')):
        s, e, c = score(v); print('Section 5.8 example', v, s, 'ES %.2f CIS %.2f' % (e, c))
    final = dict(Vo='H', Ve='H', Co='H', PI='X', BI='M', ITI='H')
    print('Romania, epoch 1 Oct 2026 (PI:X):', provisional_interval(final))
    early = dict(Vo='X', Ve='H', Co='M', PI='X', BI='X', ITI='X')
    print('Romania, epoch 22 Nov 2024 (provisional):', provisional_interval(early), 'ES provisional %.2f' % es(dict(Vo='L', Ve='H', Co='M')))
    for c, v in CASES.items():
        rng = [score(dict(v, SP=a, ML=b, IR=cc), env=True)[0] for a, b, cc in itertools.product('LMH', 'LMH', 'LMH')]
        print(f'{c}: environmental range over 27 configurations {min(rng)} to {max(rng)}')
    print('\nPARAMETER VARIATION (case scores, base)')
    for lab, kw in (('reference', {}), ('wE_L=0.20', dict(wE_L=0.20)), ('wE_L=0.44', dict(wE_L=0.44)),
                    ('wI_M=0.33', dict(wI_M=0.33)), ('wI_M=0.47', dict(wI_M=0.47)),
                    ('ratio 0.30', dict(ratio=0.30)), ('ratio 0.50', dict(ratio=0.50))):
        P = with_params(**kw)
        sc = {c: score(v, P)[0] for c, v in CASES.items()}
        occ, _, _, _ = occupancy(P)
        print(lab, sc, {c: band(s) for c, s in sc.items()}, 'occ', occ)
    ok, bands = monte_carlo()
    print('\nMonte Carlo (10,000 draws, +/-20%% independent weights): ordering preserved %.1f%%' % (100 * ok))
    print(bands)
