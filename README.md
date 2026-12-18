# Cognitive Warfare Severity Index (CWSI): Supplementary material

Version 1.0, December 2026.

This repository holds the supplementary material of the master's dissertation:

> Capão, P. M. M. (2026). *Quantifying the fog: Developing a severity index for cognitive warfare campaigns* [Master's dissertation, Portuguese Air Force Academy].

It contains the prototype of the CWSI (the CWSI Analyst Console), the module of its AI assistant, the scripts that reproduce the figures of the dissertation, and the files of the bibliometric analysis. All material is based on open sources; no classified information is included.

## Contents

### `console_and_ai_module/` (Appendices G and H)

| File | Description |
|---|---|
| `cwsi-console.html` | CWSI Analyst Console. It opens in any current web browser without installation; the computation, demonstration cases, rubrics, anchor indices and report work offline. |
| `cwsi_ia.py` | Module of the AI assistant (Python 3.8 or later, standard library only). Run `python cwsi_ia.py servidor` in this folder and open http://127.0.0.1:8765. |
| `prompt_cwsi_v4.md` | Prompt frozen on 10 November 2026 (SHA-256 starting `ccc43f737e51`); the module refuses proposals if the prompt differs. |
| `casos.json` | The four cases of the AI test (Section 5.6 and Appendix H) with their reference vectors. |

The AI module needs a file named `.env` in the same folder with the user's own keys, `TAVILY_API_KEY` and `NEBIUS_API_KEY`. That file is never shared and is excluded by `.gitignore`. Comments and messages are in English; the names of commands, folders and record fields are in Portuguese, as the console reads them.

### `appendix_F_robustness/` (Appendix F)

| File | Description |
|---|---|
| `cwsi_robustness.py` | Enumeration, verification and robustness analysis. Run `python3 cwsi_robustness.py` (Python 3.8 or later, standard library only). |
| `cwsi_anchors.py` | Terciles of the anchors and levels of the Environmental Modifiers; imported by `cwsi_robustness.py`. |
| `cwsi_anchor_data.csv` | Values of the 36 reference countries for the 16 anchor editions, with their sources (Appendix D). |
| `results_2026-12-04.txt` | Output of `python3 cwsi_robustness.py`. The output is deterministic and identical to Section F.4. |

### `appendix_A_corpus/` (Chapter 2 and Appendix A)

| File | Description |
|---|---|
| `build_corpus.py` | Applies the two rules of Chapter 2 to a Scopus export and prints the numbers of the co-occurrence network. Run `python3 build_corpus.py <export.csv> <output folder>`. |
| `decision_register.csv` | Decision and reason for each of the 3,624 records retrieved (2,708 included), identified by Scopus EID and DOI. |
| `domain_lexicon.txt` | Lexicon of rule 2. |
| `vosviewer_thesaurus.txt` | Thesaurus used in VOSviewer (233 variants). |

Scopus data may not be redistributed. For this reason, the Scopus export is not included, and the decision register keeps only the EID, the DOI, the decision and its reason for each record. Run on an export of the search of Chapter 2, `build_corpus.py` writes the full register, with the year, title and source of each record.

## Not included

The records of the AI runs (folders `fontes` and `propostas`) are not included, since they contain the text of the sources retrieved and, for earlier runs, personal profiles of private individuals (Appendix H, Section H.6).

## How to cite

Capão, P. M. M. (2026). *Cognitive Warfare Severity Index (CWSI): Supplementary material* (Version 1.0) [Computer software]. https://github.com/PedroMMCapao/CWSI
