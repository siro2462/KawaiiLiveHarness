# Reference-derived spoken harness pilot

An opt-in harness compiles aligned reference spans into grounded speaking moves, preserves existing Memory DB operation evidence through an adapter, and commits exact speech through an SQLite handoff. It can build the next model request from the actual accepted first utterance and render exact reference and generated text for review.

The first local Luna pilot ran seven sessions and committed eight model replies. The same memory was used for a plain control and a delivery-move candidate in three scenes, with one extra staged trial. Masked text ratings registered more movement in the memory correction and audience reveal than in the plain control. One physical transition still sounded explanatory. The staged trial referred to the actual first utterance but shifted the speaker perspective in one phrase. Word anchors and receipt checks did not establish semantic correctness.

Forty CPU tests passed, including six for this harness. The comparison verified fourteen independent text blocks. The text came from one source stream, each condition received one draw, and neither human nor audio evaluation was performed. The implementation is available for further iteration.
