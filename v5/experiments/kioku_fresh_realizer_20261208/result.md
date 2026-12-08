# Fresh Kioku speech-realization LoRA

The pilot trained a newly initialized PEFT adapter from the local unadapted Gemma 4 snapshot. The harness supplied ordered memory. The teacher targets used 58 verbatim transcript lines from one stream in 16 hand-bounded samples, with one independent topic transition. Some memory labels were supplemented from the same transcript. Rank 16, alpha 32, learning rate 1e-4, two epochs, eight updates. The loss covered the transcript tokens and EOS. No previous adapter was loaded. All 184 LoRA B matrices started at zero and changed. Training took 930.84 seconds, excluding model load and held-out scoring.

Evaluation used four contiguous excerpts in two separately held-out streams. Conditions used one and the same trained adapter: A elements, B attribute plus elements, C core plus attribute and elements, D C plus the actual preceding generated speech in the same stream. D reused C when no history existed. Fourteen generations, 16 displayed condition outputs, all stopped at EOS. Token IDs, exact prompt construction, history provenance, and the full HTML transcript were verified. The educational runner requires private dataset.json and preflight.json beside the results and does not ship them.

Held-out teacher-forced mean loss decreased from 3.000733 to 2.462216 over 129 target tokens with the C format. A demonstrated conversational address. C preserved ordered details in one scene and repeated a comparison in another. All three first-turn inputs of one scene elicited invented answers to an audience question before corresponding memory was offered. D recovered some concrete details in one continuation and changed the timing or certainty in the other. A structured-format control marker appeared in one output. This is a one-draw textual audit. The pilot includes no blind human scoring, audio assessment, or pre-training free-generation control. The test streams are held out from this SFT; inclusion in Base pretraining is unknown. Adoption and live deployment remain untested.

The dataset, prompts, verbatim transcripts, generation outputs, reports containing full text, and adapter remain local.

## Follow-up experiments

The same adapter was used throughout. The following results are from the local reports. Retention is a qualitative text review of the assigned element. A fully retained element can appear alongside unsupported additions. These are small tests, with one generation per two-topic condition.

| Test | Outcome |
| --- | --- |
| Two-topic generation | Compared one-pass generation, per-topic generation with the preceding output, and the same per-topic method with an explicit bridge cue. Preceding output alone gave the clearest topic switch in this run. The bridge cue did not improve continuity. Unsupported details remained. |
| 6, 10 and 14 elements | Fully retained 0/6, 0/10 and 4/14 respectively. The 6- and 10-element runs entered repetition loops and hit the token limit. The 14-element run stopped at EOS. These runs used a bulleted list. Training and the earlier two-topic run used numbering, so the format difference limits cross-run comparisons. |
| One element per call | Two scenes from the same held-out stream, two seeds each. Three of four outputs fully retained the element and two of four also avoided unsupported additions. All four ended at EOS. |
| Fourteen sequential single-element calls | With the previous generated speech in the prompt, 7 full, 4 partial, 3 missing. Five bodies contained the output heading and three adjacent pairs matched verbatim. Ten finished at EOS. |
| Same fourteen calls in training format | Removing the previous-speech field kept the model, element text, order, seed and generation settings fixed. Results were 6 full, 6 partial, 2 missing. Output headings and adjacent verbatim echoes dropped to zero. Thirteen finished at EOS. Factual substitutions and connective repetition remained. |
| Tagged TTS listening | The user reported a favorable listening impression on a rendering of the final run with inline Eleven v4 performance cues. No paired comparison with untagged audio was conducted. |

## Current decision

Use **one memory element per generation call** as the working research baseline. Use the training prompt format with core topic, attribute, numbered element and speech marker. Omit previous generated speech and explicit transition cues. The harness owns memory selection and order. The model verbalizes the assigned element.

Evaluate semantic retention and spoken naturalness separately on more scenes and seeds. The single-element choice is a research baseline. Stability, multi-element use, and production deployment remain unverified.
