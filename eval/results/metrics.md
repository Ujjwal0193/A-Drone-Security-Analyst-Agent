| Metric | Value | Target |
|---|---|---|
| Generated scenarios valid | 15/15 | all |
| Alert precision, rules only | 1.0 (16 TP, 0 FP) | ≥ 0.90 |
| Alert recall, rules only | 1.0 (0 FN) | ≥ 0.90 |
| Alert precision / recall, rules + triage | 0.938 / 0.938 | — |
| Triage changed the drone action | 4 alerts | — |
| Action appropriateness (security alerts) | 1.0 | — |
| Code guard changed the agent's decision | 0 | — |
| Q&A accuracy (present objects) | 0.8 | — |
| "No evidence" rate, absent objects | 1.0 | ≥ 0.80 |
| Rule-compiler accuracy | 0.933 (15 rules) | ≥ 0.80 |
| Rule engine latency | 0.31 ms/frame | — |
| Mean triage / answer / compile time | 0.0 s / 0.01 s / 0.0 s | — |
| LLM requests (live, this run) | 0 | — |

| Scenario | Miss | Cause |
|---|---|---|
| gen_14_bicycle_restricted | after triage (rule, severity, time): missing RESTRICTED_ZONE HIGH 16:30:00 None | LLM |
| gen_14_bicycle_restricted | after triage (rule, severity, time): unexpected RESTRICTED_ZONE MED 16:30:00 None | LLM |
| video day | Q&A: When was the low battery alert raised? | LLM |
| video day | Q&A: When was the red SUV first seen? | LLM |
| rule set | rule: Watch the perimeter fence for people after 9pm -> {'classes': ['person'], 'zones': ['perimeter_fence'], 'start': '21:00', 'end': '23:59', 'days': None, 'min_dwell_s': None} | LLM |
