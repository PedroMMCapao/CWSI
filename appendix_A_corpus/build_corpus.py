"""Final corpus of the bibliometric analysis (Chapter 2 and Appendix A).

Applies the two mechanical rules of Section 2.1 to a Scopus export (CSV, all fields) and writes:
  scopus_corpus_final.csv   the records kept (the final corpus; not distributed, since Scopus data may not be shared)
  decision_register.csv     the decision and the reason for every record retrieved
  domain_lexicon.txt        the fixed lexicon of rule 2
It then prints the numbers of the keyword co-occurrence network that VOSviewer should reproduce
(author keywords, full counting, thesaurus vosviewer_thesaurus.txt, threshold of 5 occurrences).

Usage: python3 build_corpus.py <Scopus export.csv> <output folder>   (Python 3.8 or later, standard library only)
Rule 1: a record is kept only if at least one search expression appears as a contiguous phrase in its title,
        abstract or keywords (Scopus phrase search ignores punctuation, and "operation*" also matches "operational").
Rule 2: a record retrieved only by ambiguous expressions is kept only if its title, abstract or keywords contain
        at least one term of the domain lexicon. Duplicates (same DOI) are removed.
"""
import csv, sys, re, collections, itertools, os
SRC = sys.argv[1]; OUT = sys.argv[2]
raw = list(csv.DictReader(open(SRC, encoding='utf-8-sig')))
def clean(u): return re.sub(r'[‐-—−]','-',re.sub(r'\s+',' ',u.replace('\xa0',' '))).lower()
PHR={'cognitive warfare':r'cognitive[ -]warfares?','information warfare':r'information[ -]warfares?',
'information operations':r'information[ -]operations?','influence operations':r'influence[ -]operations?','influence campaigns':r'influence[ -]campaigns?',
'foreign information manipulation':r'foreign[ -]information[ -]manipulations?','psychological warfare':r'psychological[ -]warfares?',
'psychological operations':r'psychological[ -]operations?','computational propaganda':r'computational[ -]propagandas?',
'disinformation campaigns':r'disinformation[ -]campaigns?','coordinated inauthentic behaviour':r'coordinated[ -]inauthentic[ -]behaviou?rs?'}
AMB={'information operations','influence operations','influence campaigns','psychological operations'}
def units(r): return [r['Title'],r['Abstract']]+r['Author Keywords'].split(';')+r['Index Keywords'].split(';')
def phrases(r): return [k for k,p in PHR.items() if any(re.search(r'(^|[^a-z0-9])'+p+r'($|[^a-z0-9])',clean(u)) for u in units(r))]
LEX_TERMS=['military','militar*','war','wars','warfare','wartime','defence','defense','armed forces','army','navy','soldier(s)','troops','combat','battlefield*','propaganda*','disinformation','misinformation','manipulat*','deception','psyop(s)','adversar*','enemy','enemies','hostile','insurgen*','counterinsurgen*','terroris*','extremis*','jihad*','state-sponsored','state-backed','state-linked','inauthentic','troll(s)','bots','covert','election(s)','geopolit*','nato','cold war','intelligence agenc*','national security','cognitive warfare','information warfare','psychological warfare','hybrid war*','hybrid threat(s)','public diplomacy','strategic communication*','perception management','narrative(s)']
CORE=r'military|militar\w*|war|wars|warfare|wartime|defen[cs]e|armed forces|army|navy|soldiers?|troops|combat|battlefield\w*|propaganda\w*|disinformation|misinformation|manipulat\w*|deception|psyops?|adversar\w*|enem(y|ies)|hostile|insurgen\w*|counterinsurgen\w*|terroris\w*|extremis\w*|jihad\w*|state[- ](sponsored|backed|linked)|inauthentic|trolls?|bots|covert|elections?|geopolit\w*|nato|cold war|intelligence agenc\w*|national security|cognitive warfare|information warfare|psychological warfare|hybrid (war\w*|threats?)|public diplomacy|strategic communication\w*|perception management|narratives?'
LEX=re.compile(r'\b('+CORE+r')\b',re.I)
def ctx(r): return ' '.join([r['Title'],r['Abstract'],r['Author Keywords'],r['Index Keywords']])
seen = {}; recs = []
for r in raw:
    ph = phrases(r); doi = r['DOI'].strip().lower()
    if not ph: d, why = 'excluded', 'no search expression appears as a contiguous phrase in the title, the abstract or a keyword'
    elif set(ph) <= AMB and not LEX.search(ctx(r)): d, why = 'excluded', 'only ambiguous expressions (' + '; '.join(ph) + ') and no term of the domain lexicon'
    elif doi and doi in seen: d, why = 'excluded', 'duplicate record (same DOI as ' + seen[doi] + ')'
    else:
        d = 'included'; why = 'expression(s): ' + '; '.join(ph)
        if doi: seen[doi] = r['EID']
    recs.append((r, d, why, ph))
inc = [r for r, d, _, _ in recs if d == 'included']
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, 'scopus_corpus_final.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(raw[0].keys()), quoting=csv.QUOTE_ALL); w.writeheader(); w.writerows(inc)
with open(os.path.join(OUT, 'decision_register.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f); w.writerow(['EID', 'Year', 'Title', 'Source', 'DOI', 'Decision', 'Reason'])
    for r, d, why, _ in recs: w.writerow([r['EID'], r['Year'], r['Title'], r['Source title'], r['DOI'], d, why])
with open(os.path.join(OUT, 'domain_lexicon.txt'), 'w', encoding='utf-8') as f:
    f.write('Domain lexicon (a record retrieved only by ambiguous expressions stays in the corpus if its title, abstract or keywords contain at least one of these terms; * = any ending)\n' + '\n'.join(LEX_TERMS) + '\n')
print(collections.Counter(why.split(' (')[0] if d == 'excluded' else 'included' for _, d, why, _ in recs))
# numbers that VOSviewer should reproduce
th = {}
for i, l in enumerate(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vosviewer_thesaurus.txt'), encoding='utf-8')):
    if i: a, b = l.rstrip('\n').split('\t'); th[a] = b
def kws(r): return {th.get(k, k) for k in (re.sub(r'\s+', ' ', x).strip().lower() for x in r['Author Keywords'].split(';')) if k}
occ = collections.Counter(k for r in inc for k in kws(r)); sel = {k for k, v in occ.items() if v >= 5}
co = collections.Counter()
for r in inc:
    for a, b in itertools.combinations(sorted(kws(r) & sel), 2): co[(a, b)] += 1
print('corpus', len(inc), '| distinct keywords', len(occ), '| at least 5 occurrences', len(sel), '| links', len(co), '| total link strength', sum(co.values()), '| without author keywords', sum(1 for r in inc if not r['Author Keywords'].strip()))
