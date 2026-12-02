# Fixed-candidate likelihood under a memory value change

Measured the same existing Base adapter on two previously held-out topics. Each topic used three pairs of fixed continuation strings and three memory values: original, reversed, or explicitly unknown. The recent speech, unfinished opening, remaining memory, and headings stayed constant within each topic. The target token sequences were identical across memory values, including the leading punctuation. Scores sum the causal token log-probabilities without sampling transformations.

| Primary pair | Original memory | Reversed memory | Unknown value | Shift |
| --- | ---: | ---: | ---: | ---: |
| Physical attribute | +3.6428 | −11.7146 | −4.1061 | +15.3573 |
| Outcome of an attempt | +4.6467 | −5.0487 | −1.1203 | +9.6954 |

Entries are the log-probability difference of the original-consistent candidate minus its alternative, in natural log units. Both primary pairs reversed preference, including when using each candidate's mean log-probability per token. The four supplementary paraphrase pairs moved in the expected direction; one reversed. These are alternative phrasings of the same two topics.

The initial shared-prefix calculation exceeded a preset per-token discrepancy tolerance in the overlap check. Both primary pairs were scored individually over all three memory values, and those scores anchor the result. The remaining four pairs are labelled as supplementary shared-prefix measurements. The local comparison records all 36 scores, token boundaries, the numerical check, and audited HTML values.

This shows prompt-value sensitivity for fixed candidate strings under this model and layout. Whether that preference carries into free speech, whether it survives a different presentation, and the effect of training remain open. No new sampled output or training. Forty-eight CPU tests passed. Verbatim prompts, candidate texts, token traces and the detailed report remain local.
