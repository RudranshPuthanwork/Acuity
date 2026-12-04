# Mutation report

**12 of 12 injected bugs caught.** Un-mutated control acceptance: gauge 100%, counting 100%

| Mutant | Injected bug | Designed to be caught by | Rejected | Gates that fired | Caught |
|---|---|---|---|---|---|
| `gauge_answer_off_by_one_tick` | answer() adds one minor step | rederive | 8/8 | rederive×8 | yes |
| `gauge_needle_drawn_at_wrong_tick` | renderer draws the needle one tick late | rederive | 8/8 | rederive×8 | yes |
| `gauge_labels_shifted` | scale labels shifted by one major step | rederive | 8/8 | rederive×8 | yes |
| `gauge_ticks_too_dense` | 600 divisions: ticks under the 3 px floor | legibility | 8/8 | legibility×8, needs_image×1 | yes |
| `gauge_needle_between_ticks` | needle drawn half-way between two ticks | unambiguous | 8/8 | unambiguous×8, rederive×4 | yes |
| `gauge_answer_leaked_in_question` | question text contains the answer | needs_image | 8/8 | needs_image×8 | yes |
| `gauge_theme_leaks_into_layout` | dark themes draw the needle one tick off | look_invariant | 8/8 | rederive×6, look_invariant×8 | yes |
| `gauge_seed_ignored` | generator ignores the seed: every task identical | not_duplicate | 7/8 | not_duplicate×7 | yes |
| `counting_answer_off_by_one` | answer() returns count + 1 | rederive | 8/8 | rederive×8 | yes |
| `counting_hidden_target_counted` | an invisible target is still counted | rederive | 8/8 | rederive×8 | yes |
| `counting_lookalike_same_colour` | look-alikes painted in the target colour | legibility | 8/8 | rederive×8, legibility×8 | yes |
| `counting_target_fully_occluded` | a target is covered by another item | legibility | 8/8 | rederive×8, legibility×8 | yes |
