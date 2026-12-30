# Issues and interpretations (rule R2)

No protocol element of plan v0.1 (splits, metrics, thresholds, budgets, prompts) was changed in S0.
The points below are places where the plan leaves room, or where a choice made for the toy will
matter for Lean. Each says what was done and what a human may want to decide.

## ToyEq (Appendix C)

1. **IH generalisation (C.2).** "IH equal to the original goal with x replaced by y" does not say whether
   the other variables are fixed or universally quantified. Implemented: the IH is universally quantified
   over the goal's other variables that occur free in no hypothesis, and `induct x` is refused when x
   occurs free in a hypothesis (that IH would need the hypothesis as a premise, which the grammar cannot
   express). With fixed variables, accumulator lemmas such as `qrev(xs, ys) = app(rev(xs), ys)` have no
   proof in the grammar. Soundness of this choice is what T1 tests.
2. **`rw` rewrites one occurrence**, the leftmost-outermost match, as C.2 says (Lean's `rw` rewrites
   every instance of the instantiated pattern). `rw` fails if the right side would keep a pattern
   variable that the match did not fix, and pattern variables match only subterms of their own type.
3. **Definitions (C.1)** are restricted to matching on one argument with flat constructor patterns,
   one equation per constructor in declaration order (or a single all-variable equation for wrappers),
   and calls only to earlier functions or structural self-calls. This is a sufficient condition for
   "exhaustive, non-overlapping, structurally recursive"; two-argument matching needs a helper function.
4. **Fresh names** after `cases`/`induct`: the recursive child keeps the split variable's name
   (two recursive children of Node: `<x>l`, `<x>r`); other arguments are `h` (Cons) or `v` (Node),
   with a numeric suffix on clashes. Models will have to learn this convention.
5. **simp fuel**: running out of the 10,000 rewrites is a step error (rejection).
6. **check_statement context** for ToyEq: `""` means every lemma of the snapshot is available;
   `"before NAME"` means only lemmas that precede NAME. The Lean backend will take a file prefix instead.
7. **Baseline closing tactics (section 7)** for the toy are `refl` and `simp refl`; they set
   `closed_by_baseline_tactics`.
8. **One template seed was not proved**: `sumt_mirror` in toy-trees needs more than six non-simp steps
   for the reference prover, so it is not in the library (C.3: only lemmas with a found proof enter).
9. **The toy libraries are easy**: about a fifth of the lemmas close by `simp refl`, and most proofs follow
   a few shapes. That is S1's calibration question, not S0's.

## Acceptance test T1

10. **Mutating only proofs cannot reveal unsoundness.** A mutated proof of an unchanged, true statement
    can never be "accepted with a statement that fails on an instance". So that T1 has something to
    catch, 500 of the 1,000 mutants also mutate the statement (argument swap, function replacement,
    base constructor, variable swap, wrapping, side swap), 300 further mutants pair a mutated statement
    with the ground-truth proof (reported separately), and a planted checker bug (refl accepting two
    sides with the same head symbol) is run on the same mutants as a canary. The report gives the
    rejection reasons. A proposal to word T1 this way is in CHANGES.md.

## Hold-out guard (R4, L1-L7)

11. **"Text overlap with a test proof".** Toy proofs are short and generic: most test proofs are
    identical to proofs of non-test lemmas (for example `induct xs { simp refl } { simp rw IH refl }`),
    so raising on any textual overlap would reject almost all legitimate training data. Implemented:
    free-text overlap raises only for *distinctive* test proofs (at least 8 tokens and not the proof of
    any non-test lemma; 5 of 240 test proofs in this stream), and distinctive intermediate proof states of
    test proofs raise anywhere. Every proof-derived example (wake, premise, nextstate, diag, repair,
    plan, aux) and every dream must carry the statement it is about; the guard raises when that
    statement is a test statement (alpha- and orientation-insensitive). That rule, not text overlap,
    catches the five leaks of T3. A non-distinctive test proof placed under a different statement is not
    detectable by text and is not a leak of information specific to the test obligation. Lean proofs are
    longer and more specific, so the distinctiveness threshold should be revisited in C1.
12. **"Raises on any test identifier"** is read as obligation identifiers (`<repo>@<commit>:<decl>`) in
    identifier fields or text. Declaration names of test lemmas are *not* treated as leaks: later proofs
    legitimately cite earlier lemmas by name (`rw <lemma>`), as Lean proofs do.
13. **File prefixes (Stage C, needs a decision).** In ToyEq `src_up_to_decl` holds definitions and earlier
    lemma *statements* only. In a Lean repository the file prefix of a later obligation contains the
    proofs of earlier test obligations, so prompts built from `src_up_to_decl` for wake training would
    carry test proofs and violate L1. Stage C needs a rule (for example: strip test proofs from prefixes
    used in training) before C1.
14. **L4-L7 in the toy.** L4 is a check on the order of train and eval events (`check_eval_order`); L5 is
    `split_by_release` (no base release date exists for the toy); L6 treats all toy projects as
    development projects unless a list is given; L7 rejects examples whose source is a frontier model.
    None of these is exercised by data in S0 beyond unit tests.

## Harness

15. **R5 timeouts.** "A cached verdict is never recomputed with a different timeout" is implemented as:
    a lookup with another timeout returns the cached verdict and increments a mismatch counter; writing
    a second verdict for a cached key raises.
16. **Benchmark field names (5.3).** They must be read from `data/verisoftbench.jsonl`, which is S5's job.
    `data/schemas.py` uses the plan's illustrative names, and `BENCHMARK_FIELD_MAP` is empty until S5.
17. **G0's interface condition** is shown with `backends/mock.py` and the evaluator (`eval/runner.py`,
    `eval/metrics.py`). The trainer (`dt/`, `train/`) does not exist before S1; the same import rule
    (only `backends/base.py`) should be tested for it then.

## S1 (baselines on the toy stream)

No protocol element was changed in S1. The calibration steps are in CHANGES.md ("S1 calibration").

18. **Full-parameter training instead of adapters.** Table 3 gives B2, B5 and B6 low-rank adapters on the
    base. With the toy's 0.83M-parameter model on two cores, LoRA r=16 underfits (it cannot even reproduce
    its own training proofs; CHANGES.md step 1), so S1 trains all weights, which the S1 order allows for
    the toy. The trainer keeps both modes (`adapt.mode`). For S2 the cap of A.4 is again a set of trainable
    blocks on a frozen base, so the B2 reference in S2 may need to be the cap-only arm B2c, or a larger
    adapter, for GC to compare like with like. Human decision wanted before S2.
19. **B0's "curated context" in the toy is the obligation's statement only.** The model's window
    (192 tokens) cannot hold a snapshot's file prefix, and no lemma statements are added to the prompt.
    Consequence: FWD in reports/S1.md is measured with no snapshot context, not with "the snapshot of
    stage j as context" as section 7 defines it; a model learns a project's lemma names only by training
    on that project. The S1 targets (gap on ACC, forgetting F) do not involve FWD. If FWD is to be a
    primary S2 metric, a toy context (for example the statements of the k lemmas whose left-hand side
    matches a subterm of the goal, which needs no proof information) should be decided first.
20. **B1 is not an S1 arm.** The order's acceptance says "B6 minus max(B0, B1-equivalent)"; plan 8.1
    lists B0, B2, B5-10 and B6 for S1, and a retrieval-context B1 has no meaning for a base trained
    without context (item 19). The gap is therefore B6 minus B0.
21. **Gate metric for the gap.** 8.1 says "joint retraining should beat the frozen base by at least 20
    points" without naming the metric. The report evaluates it on ACC (end-of-stream accuracy over all
    in-window test sets, the quantity GC uses) and also shows LA.
22. **Base material excluded by the guard.** One prelude lemma (`pre_d174`, proof
    `simp induct xs { simp refl } { simp rw IH refl }`) is rejected by HoldoutGuard because the same
    generic proof is the "distinctive" proof of a test obligation (`fm_d278`): the free-text rule of
    item 11 has false positives on generic proofs. The lemma is left out of base pretraining
    (conservative) and listed in meta.json. Wake examples of the stream are never filtered; a guard raise
    during an arm aborts the run.
23. **The prelude shares the lists template with the stream project toy-lists** (S0 design, `PRELUDE_TEMPLATE`).
    Part of B0's accuracy on toy-lists can come from the analogy `pre_*` to `al_*` names; this
    favours B0 and so makes the gap conservative.
24. **One training seed.** Stage S uses one seed; the intervals are bootstrap intervals over obligations
    (section 7) and do not include training-seed variance. Test sets are small (15 to 25 obligations per
    stage), so single cells a[t, j] are noisy.
25. **Sampling seeds and batches.** R6 is implemented with a per-sample Gumbel-noise generator seeded by
    sha256(run|stage|obligation|sample), so a sample depends only on the model, the prompt and its seed,
    not on batch composition (tests/test_G0_trainer.py). Bit-identical reruns additionally need the same
    torch build and thread count (logged in meta.json).

## S2 (DT-ref on the toy stream)

No protocol element was changed in S2. DT-ref's free parameters and the cap size are in CHANGES.md ("S2").

26. **A.4's cap underfits on the toy.** With S1's base (pretrained on 159 prelude lemmas) frozen, residual MLP
    adapters on the top third plus a head cannot fit even the training proofs (CHANGES.md probes: 0
    non-trivial test proofs after 30 epochs on the whole stream). The cap was sized up as the order allows;
    see CHANGES.md for the rule and the probe that decided it. Consequence: S2 measures DT-ref with a
    larger cap than A.4 states, and still a much weaker learner than S1's full-parameter B2. Whether this is a
    property of A.4's design or of a base pretrained on so little is not separable here; on Colab the base is
    a real pretrained prover, so this toy result says little about Stage C.
27. **Conjecture sleep needs a statement-writing skill.** A.4 prompts the model with three store statements;
    a model trained only to map statements to proofs answers with a proof. DT-ref therefore trains an
    auxiliary wake task on the window's own statements (no proofs). The S1 model's 192-token context forces
    the three prompt statements to be short. A human may prefer conjectures from the channels only (S3).
28. **D2 definition.** "Without the kernel filter" is implemented as: every generated candidate (deduplicated,
    guard-passed) is learned, and the learner never sees a verdict (no fading term, no negatives, no dream
    library). Verdicts are still computed and logged so that the share of wrong proofs D2 trains on is
    measured. Another reading (verdicts used for fading or the library, only the training filter removed)
    would make D2 closer to D1.
29. **GC reference.** GC uses S1's B2 and B6, which train all weights (item 18), while every D arm trains a
    cap on a frozen base. The supplementary B2c (cap-only sequential fine-tuning, S1's recipe) is reported
    alongside so that D1 can be compared with a sequential learner of the same capacity.
30. **D3 budget.** D3 removes conjecture sleep without giving its 160 attempts to re-derivation; it has 240
    attempts per stage against D1's 400. An NSDT-style equal-budget D3 would reallocate them.
31. **Guard on dreams.** HoldoutGuard.check runs on every dream candidate before checking; refused candidates
    count as failed attempts and are never learned. The L1 free-text rule has false positives on generic
    proofs (item 22): a model-written generic proof that happens to equal a "distinctive" test proof is
    refused. The counts are in reports/S2.md.
32. **Seeds.** Seed 1 of a D arm uses S1's seed-1 base (as S1's replicate did), so seed-1 rows compare with
    S1's seed-1 B0 and B2; S1 has no seed-1 B6, so GC of seed-1 rows uses the seed-0 B2 and B6.

## S3 (channels A-E on the toy)

No protocol element (splits, metrics, thresholds, the S1 toy, the base, the S2 cap) was changed in S3. The channel
choices are in CHANGES.md ("S3").

33. **D1x vs B2c is confounded by the auxiliary statement task** (from S2's review). D1x's 30-epoch wake trains on
    the window's proofs plus the auxiliary statement task of item 27 (three window statements -> a fourth); B2c
    trains on the window's proofs only. D1x - B2c (F 0 vs 9.0 in reports/S2.md) therefore mixes the effect of the
    sleep phases with the effect of the auxiliary task, which may itself regularise the cap and protect the base's
    trivial competence. It is also a single seed. A clean contrast needs B2c with the same auxiliary examples, or
    D1x without them; neither was run (S3 is channels only).
34. **Arithmetic slip in S2's result summary.** The S2 DT runs with dream logs are D1-D4 and D1x at seed 0 and D1, D2
    at seed 1: seven runs of 2,880 re-derivation candidates each, 20,160 dream candidates in all (recounted from the
    seven dreams.jsonl.gz files), not 17,280 (six runs). The generated per-run tables of reports/S2.md are correct.
35. **Toy readings of the channels.** C.5 fixes the operations; how their output reaches D1 is a reading of
    Table 2 and A.3 (details in CHANGES.md): A, B and C emit statements, which feed conjecture sleep after the
    model's own conjectures inside D1's budget of 40 statements per stage; A, D and E emit auxiliary wake
    examples of the window they come from; D and E emit re-derivation priorities. D and E emit no new statements
    (C.5 gives them none: D mutates proofs, E abstracts them), so "channel statements also feed conjecture sleep"
    applies to A, B and C only. E's "dreams that instantiate a method on a new statement" is read as: an
    instantiation accepted on a store statement makes that statement a re-derivation priority (the
    instantiated proof is not trained on).
36. **D's repair target is a machine proof.** C.5 defines the repair as the reference prover's; D's REPAIR wake
    examples therefore train on machine proofs, the one exception in S3 to section 4's default that machine proofs
    are not training targets (X5).
37. **Annotations unused.** A.3's annotate() returns "" for every channel: annotating evaluation prompts would change
    the S1 evaluation inputs (T4 compares obligation sets, not prompts, but the order fixes evaluation as in S1/S2).
    Channel A's and E's prompt-annotation route (Table 2) is not measured.
38. **Channel C evaluates with the independent ground evaluator** (backends/toyeq_oracle) rather than through
    CheckerBackend.evaluate_term, for speed (about 10^6 function applications per stage). On Lean the A.3
    evaluate_term interface is the route; G0's "no change to trainer or evaluator" is unaffected (channels are
    neither). C's enumeration budget (4,000 terms per stage) stops before size 7 in some stages; the size reached
    is in reports/S3.md.
39. **Budget accounting.** N arms have D1's dream budget (C5): 240 re-derivation and at most 160 conjecture-sleep
    candidates per stage. D1 itself spent only the 240 (none of its conjectures parsed, S2), so N-A, N-B and N-C
    attempt up to 160 more candidates per stage than D1 actually did. Channel wake examples add optimizer steps
    to the wake epoch (step and token counts in reports/S3.md, Cost). Neither is compensated.
40. **Common random numbers.** Every S3 arm draws its sampling seeds from S2's D1 run identifier, so differences
    between arms come from training, not from sampling noise; the paired bootstrap is over obligations only, as
    before, and one training seed is run (item 24).
41. **Store duplicates are arm-dependent.** The 'dup' column counts statements equal to a store statement, and the
    store includes the arm's own dream library, so a channel's yield is measured inside its N arm, not stand-alone.

## S4 (PLN reference on the toy property tables)

42. **Where the shapes come from.** The plan names HasProperty(f, T) and "lemma shapes (templates with holes)" but no
    shape list for the toy. S4 takes them from channel C's S3 output (as S3's notes suggested), abstracted at one
    function each. The vocabulary therefore inherits C's enumeration limits (terms up to size 6-7, 4,000 terms per
    stage) and C's bias toward equations among small terms; a hand-written shape catalogue (involution, idempotence,
    commutativity, homomorphism over app, length preservation, ...) would give a different, smaller table.
43. **Template functions are shared across projects.** A shape names template functions by their template name
    (len, app, add, ...), and functions with the same template name have the same definition in every project
    (checked). Functions such as add appear in several projects; their rows are near-identical, which helps every
    ranker that uses other functions' rows (PLN transfer, nearest neighbour, frequency) through near-duplicates
    rather than analogy. The per-project table in reports/S4.md shows the overlap; a cross-project-disjoint variant
    was not run.
44. **"True" is "proved within budget", not "holds".** A cell is positive iff the checker accepts a proof the baseline
    tactics or the reference prover (2,000 nodes) find; true but unproved instances count as negatives, as in the
    plan's PLN metric. The random-test column shows how many negatives have no counterexample.
45. **Positive-unlabelled setting.** The rankers see the visible true cells and nothing about the candidates (no
    refutations, no test counts), so a non-visible cell is "not known true" to them; the calibration population (the
    candidates) has fewer positives than the table as a whole, because 80% of the true cells are visible and not
    candidates. Calibration against the checker is measured on that population, as the order asks; it is not the
    calibration a deployed PLN would face, where refutations and test evidence are in the store.
46. **Implies by direct evaluation.** Implies(T1, T) is the share of T1-holders that hold T in the visible table (plan
    9.3's "induction over the property table"); Appendix E's per-instance induction (inversion then deduction) is in
    ref.py and T11 but not used for the table (CHANGES.md, S4).
47. **Overlap discount.** "The smaller count is discounted by the overlap of their premise sets" is read as
    n_small * (1 - |P1 & P2| / |P_small|). Every transfer conclusion for f reads f's own row (for Similar(f, g)), so
    transfer conclusions overlap heavily and the discount removes most of their combined weight; revision order is
    fixed (decreasing count) because the discounted revision is not associative. T11's associativity check is on
    independent evidence (disjoint premises), as A.5 states it "on counts".
48. **First run aborted.** Labelling workers died with a segmentation fault (C-stack overflow in the ground evaluator
    on deep unary recursions such as tri(tri(tri(n))) under ToyEq's recursion limit of 20,000) and the process pool
    hung; logs in runs/S4/logs/aborted/. Labelling now runs each job in a thread with a 1 GiB stack; evaluator or
    prover RecursionErrors are recorded (counterexample 'limit', how 'prover_recursion'), never raised.

## S5 (benchmark files, G0)

49. **Benchmark field names are not yet our record names.** BENCHMARK_FIELD_MAP (data/schemas.py) records the five
    benchmark fields with the same meaning (lean_root, thm_name, thm_stmt, transitive_dep_count, ground_truth_proof).
    Plan 5.3 says to adopt the benchmark's names. Renaming our obligation fields would change the toy's data files,
    which S5 may not do, so the rename (or an adapter in the prompt builder) is left to C1.
50. **The provisional shortlist fails 5.1 on the checkable criteria.** veil has 6 benchmark tasks, fewer than 10, and
    iris-lean, loom and veil share the category Framework. "Topic category" is read as the task file's `category`
    (5 values). A list with one repository per category needs LeroyCompilerVerificationCourse for Compiler. Suggested
    C0 timing list: iris-lean, loom, clean, capless-lean, LeroyCompilerVerificationCourse, juvix-lean or
    lean-formal-reasoning-program. This is an owner decision because it changes the plan's list (reports/S5_notes.md).
51. **The hold-out guard and the stream builder are ToyEq-specific.** data/holdout.py parses ToyEq statements and
    replays ToyEq proofs (for goal states); data/stream.py builds ToyEq projects. Neither is the trainer or the
    evaluator, and the trainer takes the guard as a callable. The G0 stub run therefore passes a minimal
    identifier/statement/proof-text guard (gate/g0_stub_run.StubGuard). A Lean guard (L1 needs Lean proof states and
    premise lists; L3 needs Lean statement normalisation) and a Lean stream builder are C1 work.
52. **The tiny model's tokenizer is ASCII-only.** train/model.Tokenizer maps characters outside printable ASCII
    (ℕ, →, ⟨, ∀, Unicode subscripts) to <unk>, and most VeriSoftBench statements contain such characters. This does not
    affect Stage C, whose bases bring their own tokenizers, but the Stage S model cannot be pointed at real benchmark
    text. The G0 stub stream is ASCII Lean.
53. **Regular/large is inferred.** Neither file marks a task as large. The split (ArkLib and lean-mlir, 119 tasks) comes
    from the pinned commit's prompts/full_limited/ listing, which has one prompt per task of those two repositories
    and agrees with the README. The 200k-token threshold was not checked.
54. **target_theorem is truncated on 38 tasks** at the first `:=` inside the statement (let-bindings, named
    arguments). The statement is taken from thm_stmt.

## C1prep

55. **All declaration counts are source-level estimates.** bench/vsb_history.py finds 'theorem'/'lemma' at line start
    with a namespace/section/mutual stack; macros, Prop-valued defs, instances, 'open ... in' prefixes and generated
    names are missed or misnamed. Canary: 488 of the 500 benchmark thm_names are found live at c* (misses: clean 9,
    iris-lean 1, lean-formal-reasoning-program 2; runs/C1prep/canary.json). The Lean extractor decides at C1.
56. **lean-mlir is the only Compiler repository that reaches 300 estimated obligations**, and it is one of the two
    'large' repositories (benchmark prompts over 200k tokens), on a nightly toolchain, with 77% of its keys under
    test-like paths (generated InstCombine/LLVM tests). If its build exceeds 30 minutes at C0, no set of five
    categories satisfies 5.1 (LeroyCompilerVerificationCourse has an estimated 166 window obligations, 114 at c*).
    That case needs a decision (relax the 300 threshold for one category, accept four categories, or count only
    non-test paths of lean-mlir).
57. **lean-formal-reasoning-program is borderline** (estimated 307 window obligations net of benchmark names, 325 at
    c*); a Lean count a little lower would fail 5.1. Semantics has no other eligible repository.
58. **The plan's provisional shortlist does not satisfy 5.1 on the estimates**: loom 279/252 and veil 75/57 estimated
    obligations, veil 6 tasks, and iris-lean, loom and veil share one category. Chosen instead (rule in
    eval/c1prep.shortlist): clean, lean-mlir, iris-lean, lean-formal-reasoning-program, capless-lean; alternates
    VCV-io, splean (both only replace Applied verif./Framework).
59. **Histories are first-parent and therefore coarse where projects squash or merge** (max keys entering in one commit:
    lean-mlir 7861, FVIntmax 279 of 316 entries, verified-compiler all 27 in its first commit;
    runs/C1prep/history_summary.json). verified-compiler's window 2 is empty.
60. **thm_stmt carries the whole proof on 36 benchmark tasks** (term-mode proofs after the signature). The stream uses
    data/stream.benchmark_statement, which cuts thm_stmt at the start of ground_truth_proof; any other consumer of
    thm_stmt must do the same or the statement view leaks the proof.
61. **Equal statement texts in different namespaces** (e.g. clean's Gadgets.*.completeness / soundness: 4 benchmark
    tasks share one statement text) are one statement for the source-level guard key, which has no elaborated
    constants. The stream builder resolves such collisions conservatively (data/stream.resolve_statement_collisions:
    benchmark or first-held-out wins, wake copies dropped); counts are in the T3 summaries. At C1 the key should use
    the elaborated type.
62. **The same declaration can be both wake and held out** when it is deleted and re-added (by name and statement), or
    renamed: 5.2's "absent from the previous snapshot" makes it new again. Rule chosen: the first appearance decides
    (a re-added test declaration becomes wake; a re-added forward declaration is dropped).
63. **Benchmark-named declarations are held out in every window**, not only in the last: their proofs at c* usually
    already exist in window 1, so training on window 1 would train on benchmark ground truth (5.4). 'bench' column of
    the windows table.
64. **Forward sets are large for active repositories** (VCV-io 17873 new keys after c*, ArkLib 12597, iris-lean 5170,
    clean 3920; capless-lean and lean-formal-reasoning-program have none): forward metrics will rest on clean,
    iris-lean and lean-mlir among the chosen five.
65. **Proof states are not available without Lean**, so the Lean guard's L1 check on intermediate goal states only
    runs when obligations carry 'proof_states' (C1 extractor). Proof text is matched by 12-token shingles that occur
    in no non-held-out proof, statement or wake file prefix; held-out proofs of 8-11 tokens are whole needles.
66. **Residuals of the real-source T3 run** (texts from the local clones, cut by the regex scanner; counts in
    runs/C1prep/t3_real_summary.json): 4 of 65,432 dream injections not raised (2 forward obligations whose scanned
    statement the alpha-variant does not preserve), and 41 of 134,357 legitimate examples raised (L1: a short
    distinctive held-out proof, or a 12-token shingle of one, occurring inside a longer wake text; conservative, the
    example is dropped). On the placeholder texts that the tests use, all 327,290 injections raise and none of the
    203,494 controls do. Both residuals come from source-level text; at C1 the extractor's statements, proof terms
    and goal states replace them.

## C1

67. **Window-2 snapshots are the benchmark's environment.** c* is built with VeriSoftBench's build_repo.sh (its
    build_config overlay of lakefile, manifest and toolchain), as at C0. Of the benchmark's post-build patches only the
    one clean needs to compile at all is applied (Equality.lean's simps! attribute, c1/patch.clean@w2.sh); its other
    patches add files that are not part of commit c* (clean SourceSinkPath.lean, iris-lean DFrac.lean), so benchmark
    tasks on those theorems are not found in the extraction (they stay benchmark obligations from the task file).
    Correction (2026-12-30): SourceSinkPath.lean is in the clean@w2 snapshot after all, in the repository root:
    build_repo.sh copies the files of build_config/clean/ there, and runs/C1/extract/clean@w2/build_all.json lists the
    module SourceSinkPath. The task file names it Clean.Utils.SourceSinkPath, so a lookup by module path misses it.
    D1's view (d1/view.py) searches every file for such obligations.
68. **ntp-toolkit does not build everywhere.** The toolkit imports Mathlib (iris-lean has none), its versions before
    v4.9.1 import Std (capless-lean@w1 uses Batteries), later ones use Lean API newer than v4.8, and from about v4.23
    full_proof_training_data/training_data import doc-gen4, which clean does not depend on; declarations needs doc-gen4
    in every version. Each snapshot/mode records the toolkit commit that built or 'fallback' (runs/C1/toolkit_builds.csv,
    data card). Where full_proof_training_data falls back, obligations are cut from the source by declaration ranges
    and have no proof states (training_data has no fallback equivalent).
69. **Obligations are source-level theorems** (constants of kind theorem with a declaration range, not auxiliary). A
    theorem whose range text has no body (generated declarations whose range is a name) is skipped and counted
    ('unsplit' in runs/C1/stream_summary.json).
70. **5.2's key uses the whole statement with whitespace removed.** A first run normalised only whitespace runs, so a
    reformatted signature ('{n: ℕ}' -> '{n : ℕ}') made an old declaration 'new' in window 2 and let a window-1 test proof
    stand unredacted in window-2 wake prefixes; the guard raised on them (reports/C1.md, A2).
71. **Held-out proofs are redacted from wake prefixes twice**: by declaration span (this window's test set, earlier
    windows' test sets, benchmark-named declarations) and then by text (any held-out proof of the repository whose
    declaration name occurs in the prefix). Wake obligations on which the guard still raises are listed and dropped.
72. **Re-entered test declarations** (ISSUES 62): a declaration held out in window 1 whose statement changes in window 2
    is an obligation of window 2 again, and if it falls in window 2's wake set its proof (often unchanged) is trained
    after window 1 was scored. L4 holds, but backward-transfer scores on window 1 would then be optimistic; counts per
    snapshot are in stream_summary.json (reentered_test_names). A decision for C3 (drop them, or keep and report).
73. **Baseline tactic list**: each of rfl, simp, simp_all, omega, decide, grind, aesop is tried alone as the whole proof,
    in that order, until one closes the goal, within a 30 s budget for the list; a tactic missing from the toolchain or
    the file's imports fails like any other. Obligations inside a mutual block cannot be checked alone and are counted
    separately.
74. **Channel C reach is a static measure**: a user-written definition (not an instance or projection) counts as
    executable if the compiler produced code for it and its explicit arguments and result are data (not propositions,
    types or functions). Nothing was evaluated; a definition can pass and still lack a random generator for its
    argument types.
75. **Build and extraction times were measured under concurrent load** (builds, extractions and the checker overlapped
    on the 12-CPU quota); they are wall times, not isolated measurements.
76. **Forward sets are not extracted** (no snapshot after c* is in this order); the stream has no forward obligations.
77. **Theorems proved by sorry/admit are not obligations.** lean-formal-reasoning-program is course material whose
    exercises are stated with 'sorry' proofs (and capless-lean has a few). 5.3 needs a ground-truth proof, so they
    stay declarations of their snapshot (their keys count for 5.2) but enter no wake or test set; counts per window are
    in the data card ('sorry/admit proofs (excluded)'). This lowers lean-formal-reasoning-program's obligation count,
    which was borderline for 5.1's 300 (ISSUES 57).
78. **Entry commits are not resolved for every obligation.** The wake/test order uses the commit that introduced a
    declaration: C1-prep's history (regex scan, by name), else 'git log -S <short name>' over the window's commits,
    else the window's last commit. iris-lean@w2 has 239 of its 785 new theorems in the last case (files moved and
    reformatted in that window, so neither the scan nor -S finds them), and they sort to the end of the window, so
    its test set is drawn mostly from them; clean@w1 has 17 and clean@w2 8 (runs/C1/stream_summary.json,
    window_details.entry_sources). Before C2 uses iris-lean@w2's test set, a better entry rule is needed (follow file
    renames, or use the first commit whose snapshot elaborates the declaration).
79. **Shared second-request seed in reasoning mode (N2, C3).** c3_gen.py gave every answer request the config seed. When a model's reasoning is empty (B6), the 8 attempts on an item collapse into roughly one sample. Fixed in 2afe63b (per-attempt seed, recorded, guarded). N2's G1 was re-measured in reports/N2fix.md (fail -> pass). C3's B6 runs have the same defect (pod counts in runs/N2fix/pod/other_runs_counts.json) and are not corrected.
