# Report notes (raw material, appended each session)

## S0: Planning
- Grading insight: code isn't reviewed, so effort is spent only where evaluators look (live link, report, video).
- Key trade-off: rules on every event (deterministic, testable, free) vs LLM only on triggers and questions (judgement, language). Cost scales with incidents, not with frames.
- Safety over security: a code guard overrides LLM drone actions when battery, geofence or RTD feasibility is at risk. The LLM never has the last word on drone safety.
- Data constraint: no own footage → a simulated patrol day from stock clips. The replayed segment is disclosed, plus a negative re-ID check with a similar-colour different vehicle.
- AI caught its own plan contradiction: v1 said "no torch online" but needed MiniLM at query time → fixed with Gemini embeddings plus numpy cosine.
