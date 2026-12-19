"""Reproducible read-only 3-condition comparative quality audit (C1 vs C2 vs C3).

Compares frozen Condition 1 (flan-t5-base), Stage A Condition 2 (flan-t5-large),
and Stage A Condition 3 (facebook/bart-large-cnn) across all 35 chunks of
MIT 6.0002 Fall 2016 Lecture 4 without modifying any pipeline outputs.

Strictly separates:
  1. Automated telemetry (loaded from execution logs / output JSONs)
  2. Manually verified concept-level judgments (64 concepts across 35 chunks)
  3. ASR provenance caveats (audio-verified clips vs AUDIO_VERIFICATION_REQUIRED)
"""

from collections import Counter
import csv
import json
from pathlib import Path

CAL_ROOT = Path(r"D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking")
RES_ROOT = CAL_ROOT / "results"
LEC_ROOT = RES_ROOT / "6.0002_L04"

ALLOWED_STATUSES = {
    "Preserved",
    "Partially_preserved",
    "Omitted",
    "Distorted",
    "Hallucinated",
}

def c(
    cid: str,
    chunk: int,
    category: str,
    concept: str,
    asr_note: str,
    c1: tuple[str, str],
    c2: tuple[str, str],
    c3: tuple[str, str],
) -> dict:
    """Construct and validate a manually coded concept audit entry."""
    for label, (st, ev) in (("C1", c1), ("C2", c2), ("C3", c3)):
        if st not in ALLOWED_STATUSES:
            raise ValueError(f"{cid} {label}: invalid status {st!r}")
        if not ev.strip():
            raise ValueError(f"{cid} {label}: empty evidence")
    return {
        "concept_id": cid,
        "chunk_index": chunk,
        "category": category,
        "concept": concept,
        "asr_provenance_note": asr_note,
        "c1_status": c1[0],
        "c1_evidence": c1[1],
        "c2_status": c2[0],
        "c2_evidence": c2[1],
        "c3_status": c3[0],
        "c3_evidence": c3[1],
    }

CONCEPTS = [
    c(
        "C00_1", 0, "Problem_Framing",
        "Grimson's question: whether all ancestral relationships can be represented as a family tree",
        "Clean ASR",
        ("Omitted", "Outputs only: \"I'm glad to say that it's not a plot summary.\""),
        ("Preserved", "Verbatim question retained: \"raised the question, was it actually possible to represent all ancestral relationships as a tree?\""),
        ("Omitted", "Outputs only MIT OCW boilerplate header."),
    ),
    c(
        "C00_2", 0, "Example",
        "Oedipus Rex as non-tree ancestral counterexample [ASR phantom clause verified absent in ch00_oedipus.wav]",
        "Verified ASR hallucination on clause 'Oedipus rex is a tree that was created by a man named Oedipus'",
        ("Omitted", "\"not a plot summary\" drops Oedipus Rex completely."),
        ("Distorted", "Propagates ASR phantom clause verbatim: \"Oe dipus is a family tree that was created by a man named Oedipus.\""),
        ("Omitted", "Outputs only MIT OCW boilerplate header."),
    ),
    c(
        "C01_1", 1, "Core_Topic",
        "Lecture topic is uncertainty and modeling a hard-to-understand world",
        "Clean ASR",
        ("Omitted", "Outputs fabricated meta-framing: \"The book is a good starting point for a student.\""),
        ("Preserved", "Captures topic directly: \"The topic of today is really uncertainty. And the fact that the world is really annoyingly hard to understand.\""),
        ("Omitted", "Lead-extracted Tom Lehrer song/Oedipus story; truncated before topic sentence."),
    ),
    c(
        "C01_2", 1, "Course_Design",
        "Non-sequential reading order (Chapter 14 & later sections aligned to problem sets)",
        "Clean ASR",
        ("Distorted", "Misrepresents reading order as \"The book is a good starting point for a student.\""),
        ("Omitted", "Omits textbook reading strategy completely."),
        ("Partially_preserved", "Retains \"We're not actually going through the book in order.\" but omits Chapter 14 and problem-set reason."),
    ),
    c(
        "C02_1", 2, "Distinction",
        "6.0002 diverges from introductory functional CS (same input -> same predictable output) to face uncertainty",
        "Clean ASR",
        ("Omitted", "Outputs 4w collapse: \"Newtonian mechanics was introduced.\""),
        ("Omitted", "Calls Newtonian mechanics an analogy without explaining CS determinism vs uncertainty."),
        ("Partially_preserved", "Notes divergence (\"diverges from the typical introductory computer science course\") but omits functional input/output explanation."),
    ),
    c(
        "C02_2", 2, "Analogy",
        "Newtonian mechanics as deterministic causal physics analogy until early 20th century",
        "Minor unverified token '801' (AUDIO_VERIFICATION_REQUIRED; main analogy clean)",
        ("Distorted", "\"Newtonian mechanics was introduced\" misstates historical causal belief."),
        ("Partially_preserved", "Names \"Newtonian mechanics is an analogy\" without causal-determinism explanation."),
        ("Omitted", "Truncated before Newtonian mechanics."),
    ),
    c(
        "C03_1", 3, "Named_Model",
        "Copenhagen Doctrine (Bohr & Heisenberg) proposing causal non-determinism",
        "Clean ASR",
        ("Distorted", "\"argued that the Copenhagen Doctrine was a false and untrue statement\" lacks subject and flips nuance."),
        ("Preserved", "Retains Copenhagen Doctrine, Bohr, Heisenberg, and \"causal non-determinism\"."),
        ("Preserved", "Retains Copenhagen Doctrine, Bohr, Heisenberg, and \"causal non-determinism\"."),
    ),
    c(
        "C03_2", 3, "Rule",
        "Fundamental unpredictability: nothing has probability 1; Einstein & Schrodinger opposition",
        "Clean ASR",
        ("Omitted", "No statement of unpredictability, p<1, or Einstein/Schrodinger."),
        ("Partially_preserved", "Keeps \"behaves in a way that you cannot predict\"; omits probability<1 and Einstein/Schrodinger."),
        ("Omitted", "Omits unpredictability rule and Einstein/Schrodinger."),
    ),
    c(
        "C04_1", 4, "Experiment",
        "Two-quarter coin demonstration (HH, TT, or HT) and probabilistic majority choice",
        "ASR phrase 'Indians fan' unverified (AUDIO_VERIFICATION_REQUIRED)",
        ("Omitted", "Only asks: \"The question is: Does it really matter?\""),
        ("Distorted", "8w collapse \"The Indians fan made the most probabilistic decision.\" omits coin outcomes and reverses ASR \"everyone except... Indians fan\"."),
        ("Partially_preserved", "Keeps setup \"to illustrate that, I need two coins\" but omits HH/TT/HT outcomes and decision."),
    ),
    c(
        "C05_1", 5, "Definition",
        "Predictive non-determinism: incomplete world knowledge makes treating it as inherently unpredictable valid",
        "Clean ASR",
        ("Omitted", "Hallucinated filler: \"I'm done with the work, I'm going to be able to do a lot of computation.\""),
        ("Distorted", "Severe polarity inversion: flips \"inherently unpredictable\" to \"treat it as inherently predictable\" and drops term name."),
        ("Partially_preserved", "Preserves core logic accurately (\"treat it as inherently unpredictable\") without inversion, drops term \"predictive non-determinism\"."),
    ),
    c(
        "C05_2", 5, "Definition",
        "Stochastic process: ongoing process where next state depends on previous states plus a random element",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Omitted", "Truncated before stochastic process definition."),
        ("Omitted", "Lead-truncated before stochastic process definition."),
    ),
    c(
        "C05_3", 5, "Distinction",
        "Two coins are epistemically uncertain to observers, not causally non-deterministic",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Partially_preserved", "Retains \"The answer is quite clear. But you don't know the answer\" without causal non-determinism contrast."),
        ("Preserved", "Retains \"there's no non-determinism here. I know the answer... doesn't matter whether it's deterministic.\""),
    ),
    c(
        "C06_1", 6, "Distinction",
        "Underdetermined die specification (no randomness required) vs stochastic implementation (random choice required)",
        "Clean ASR",
        ("Omitted", "2w collapse: \"Random library.\""),
        ("Omitted", "Starts at Python import, omitting die specification distinction."),
        ("Partially_preserved", "Notes \"Here we're going to have randomness... two specifications of rolling a die\" but truncates the definitions."),
    ),
    c(
        "C06_2", 6, "Code",
        "Python random library implementation (import random)",
        "Verified ASR error 'report' for 'import' in ch06_import_random.wav (chunk also contains 'importing. The library random')",
        ("Partially_preserved", "Fragment \"Random library.\" only."),
        ("Preserved", "Retains \"a random process in Python. We start by importing. The library random.\" despite trailing filler."),
        ("Omitted", "Truncated before Python import."),
    ),
    c(
        "C07_1", 7, "Code",
        "random.choice(sequence) chooses one sequence/list member at random",
        "Clean ASR",
        ("Preserved", "Verbatim capture of random.choice and sequence/list argument."),
        ("Preserved", "Captures random.choice taking sequence/list argument."),
        ("Preserved", "Captures random.choice taking sequence/list argument."),
    ),
    c(
        "C07_2", 7, "Definition",
        "Uniform distribution: every element equally probable (contrasted with later weighted distributions)",
        "Clean ASR",
        ("Preserved", "Captures uniform distribution and weighted contrast (minor typo \"probabile\")."),
        ("Preserved", "Captures uniform distribution, equally probable, and weighted contrast."),
        ("Partially_preserved", "Defines uniform/equally probable accurately; drops weighted contrast."),
    ),
    c(
        "C07_3", 7, "Example",
        "testRoll(n) test function rolling n=5 times to query probability of five 1s",
        "'test role' inconclusive in ch07_testroll.wav; '6041' unverified (AUDIO_VERIFICATION_REQUIRED)",
        ("Partially_preserved", "Retains test role description but drops n=5 and five-1s question."),
        ("Omitted", "Drops testRoll and five-1s question."),
        ("Omitted", "Lead-truncated before testRoll and five-1s question."),
    ),
    c(
        "C08_1", 8, "Formula",
        "Discrete probability = count(desired events) / count(all possible events)",
        "Clean ASR",
        ("Omitted", "Conflates with binary knapsack vector."),
        ("Partially_preserved", "Keeps \"Count the number of events that have the property of interest and divide one by the other\" but drops denominator \"number of possible events\"."),
        ("Partially_preserved", "Notes \"probability... is all about counting, especially discrete probability\" without division rule."),
    ),
    c(
        "C08_2", 8, "Example",
        "Enumerating all possible 5-roll die outcomes (five 1s to all 6s)",
        "Clean ASR",
        ("Distorted", "\"probability of a roll by a vector of 0s\" distorts binary analogy."),
        ("Preserved", "Retains enumerating all possible outcomes of five rolls."),
        ("Partially_preserved", "Mentions enumerating 5-roll outcomes + optimization binary-vector reference."),
    ),
    c(
        "C09_1", 9, "Calculation",
        "Base-6 state space (6^5 outcomes) gives P(five 1s) = 1 / 6^5",
        "Clean ASR",
        ("Omitted", "4w fragment: \"Probability of five 1s.\""),
        ("Omitted", "Says \"very small\" without 1 / 6^5 or base-6 state space."),
        ("Partially_preserved", "Captures \"instead of base 2, it's base 6\" and high outcome count, but omits 1 / 6^5."),
    ),
    c(
        "C09_2", 9, "Principle",
        "Every specific outcome combination (e.g., 5,3,4,2,1 vs 1,1,1,1,1) is equally probable",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Partially_preserved", "States \"The probability for any combination is equally probable\" (drops 5,3,4,2,1 contrast; cuts mid-clause \"simply a\")."),
        ("Omitted", "Lead-truncated before equiprobability principle."),
    ),
    c(
        "C10_1", 10, "Axiom",
        "Probabilities always range from 0 to 1 because numerator is a subset of denominator",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Omitted", "Omits [0, 1] bounds completely."),
        ("Preserved", "Accurately retains numerator/denominator subset proof of [0, 1] range."),
    ),
    c(
        "C10_2", 10, "Rule",
        "Complement rule: P(not event) = 1 - p (often easier to compute than direct probability)",
        "Clean ASR",
        ("Omitted", "Only vague \"simple trick\"; omits 1 - p."),
        ("Preserved", "Retains P(not occurring) = 1 - p and \"trick\" utility."),
        ("Omitted", "Lead-truncated before 1 - p complement rule."),
    ),
    c(
        "C11_1", 11, "Rule",
        "Multiplicative law for independent events: P(all) = product of individual probabilities only if independent",
        "Clean ASR",
        ("Distorted", "Merged \"not happening\" from Chunk 10 into product rule and entered 256-cap repetition loop."),
        ("Distorted", "Corrupts rule to \"probability of the first event is equal to the product\" and cuts mid-clause \"only holds if\"."),
        ("Preserved", "Cleanly captures multiplicative law and strict independence requirement."),
    ),
    c(
        "C11_2", 11, "Calculation",
        "Example: P(A)=0.5 and P(B)=0.4 -> P(A and B) = 0.5 * 0.4 = 0.2",
        "Clean ASR",
        ("Distorted", "Emits contradictory values: \"P(A and B) is 0.5... 0.4... 0.2\"."),
        ("Distorted", "Corrupts P(A and B) to 0.50 (\"probability for A and B is 0.50. If the probability is 0.2\")."),
        ("Omitted", "Cleanly omits the numerical example."),
    ),
    c(
        "C12_1", 12, "Distinction",
        "Danger of assuming independence when events are dependent (contrasted with independent coin flips)",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Omitted", "Drops independence caveat completely."),
        ("Preserved", "Captures warning against false independence assumptions and coin analogy."),
    ),
    c(
        "C12_2", 12, "Example",
        "Patriots (7/8) & Broncos (6/8) both winning -> (7/8)*(6/8) under independence assumption",
        "Clean ASR",
        ("Distorted", "Flips winning to \"probability of a loss is seven over eight times six over\"."),
        ("Distorted", "Changes \"both winning\" to \"one team winning next Sunday is seven over eight times six over eight\"."),
        ("Omitted", "Lead-truncated before football example."),
    ),
    c(
        "C13_1", 13, "Rule_Calculation",
        "'One minus rule': P(at least one loses) = 1 - (42/64) = 22/64 (~1/3)",
        "Clean ASR",
        ("Omitted", "5w fragment \"Probabilities of winning and losing.\""),
        ("Distorted", "Hallucinates \"one ++ rule\" instead of \"one minus rule\" and drops 42/64, 22/64, ~1/3."),
        ("Partially_preserved", "Retains \"probability of at least one of them losing is one minus that\" but drops \"one minus rule\" label and fractions."),
    ),
    c(
        "C13_2", 13, "Counterexample",
        "Dec 18 Patriots vs. Broncos direct game breaks independence, shifting probability toward 1",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Partially_preserved", "Notes Patriots playing Broncos on Dec 18, omits causal dependence and shift toward 1."),
        ("Partially_preserved", "Notes Patriots playing Broncos on that day, omits causal dependence and shift toward 1."),
    ),
    c(
        "C14_1", 14, "Causal_Consequence",
        "Violating independence produces wrong answer (~1/3 vs ~1 for Broncos losing)",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Distorted", "Hallucinates \"simulate a football game... roll a die... add a third to that probability\"."),
        ("Preserved", "Retains \"If you get it wrong, you get a totally bogus answer... A third versus one is a pretty big difference\"."),
    ),
    c(
        "C14_2", 14, "Code_Design",
        "Python die simulation design: goal (five 1s), trial length 5, 1,000 trials (easier than football)",
        "Clean ASR",
        ("Distorted", "256-cap repetition loop on 1,000 rolls without goal/simulation framing."),
        ("Distorted", "Preserves goal=five ones, length 5, 1,000 trials, but falsely attaches them to simulating a football game."),
        ("Omitted", "Lead-truncated before die simulation code setup."),
    ),
    c(
        "C15_1", 15, "Code_Structure",
        "Trial loop logic: init total=0, roll die N times per trial, increment total if equal to goal, then divide",
        "Verified ASR insertion 'betweenbed' in ch15_betweenbed_wide.wav (skipped by all conditions or replaced by loop)",
        ("Hallucinated", "Fabricates 9-step list (\"The first step is to determine the length of the goal...\") hitting 256-cap."),
        ("Partially_preserved", "Keeps variable init, trial loop, and goal=\"five ones\", copies disfluency and cuts at \"in this ...\" before division."),
        ("Omitted", "Retains only generic meta filler (\"Some text as to what I'm going to print... run some number of trials\")."),
    ),
    c(
        "C16_1", 16, "Code_Architecture",
        "Monte Carlo loop pattern (outer trials loop, optional inner trial loop) + total/numTrials division",
        "Clean ASR",
        ("Hallucinated", "256-cap repetition loop of \"simple\" (~125x)."),
        ("Omitted", "Drops outer/inner loop structure and division formula."),
        ("Partially_preserved", "Retains \"goal by the number of trials\" division but omits outer/inner loop architecture."),
    ),
    c(
        "C16_2", 16, "Distinction",
        "Comparing estimated (simulated) probability vs actual probability (close but not identical)",
        "Clean ASR",
        ("Omitted", "Lost in \"simple\" loop."),
        ("Preserved", "Accurately states simulation estimates probability close to, but not identical to, actual probability."),
        ("Preserved", "Accurately states \"The estimated probability is pretty close to the actual probability, but not the same.\""),
    ),
    c(
        "C17_1", 17, "Theorem",
        "random.choice is not truly random; computers cannot generate truly random numbers",
        "Clean ASR",
        ("Distorted", "256-cap loop \"probability of a random number being printed is a random number\"."),
        ("Omitted", "Omits impossibility of true computer randomness."),
        ("Preserved", "Preserves \"Random.choice is not actually random\" and impossibility proof (with leading stub \"this result.\")."),
    ),
    c(
        "C17_2", 17, "Mechanism",
        "Pseudorandom sequence algorithm initialized by a seed (from computer clock microseconds)",
        "Clean ASR",
        ("Omitted", "Lost in tautology loop."),
        ("Preserved", "Cleanly defines pseudorandom algorithm, seed, and clock microseconds."),
        ("Omitted", "Truncated completely before pseudorandomness, seed, and clock."),
    ),
    c(
        "C18_1", 18, "Mechanism",
        "Elapsed clock microseconds yield unpredictable start states ('predictably non-deterministic'), hindering debugging",
        "Clean ASR",
        ("Omitted", "6w collapse: \"0 is the most likely value.\""),
        ("Partially_preserved", "Captures unknown clock microseconds and unpredictable sequence, omits debugging motive."),
        ("Partially_preserved", "Captures unknown clock microseconds and differing runs, omits debugging/non-determinism terms."),
    ),
    c(
        "C18_2", 18, "Code",
        "random.seed(0) sets an explicit seed for deterministic replay",
        "Clean ASR",
        ("Distorted", "Hallucinates \"0 is the most likely value.\""),
        ("Omitted", "Truncated before random.seed(0)."),
        ("Omitted", "Truncated before random.seed(0)."),
    ),
    c(
        "C19_1", 19, "Practice",
        "Setting random.seed makes debugging reproducible, but tests must vary seed values",
        "Clean ASR",
        ("Omitted", "6w collapse: \"The simulation gives the wrong answer.\""),
        ("Preserved", "Captures random.seed debugging benefit and warning to test multiple seeds."),
        ("Partially_preserved", "Captures \"For the same seed, you always get the same sequence\" but omits debugging and multiple-seed warning."),
    ),
    c(
        "C19_2", 19, "Numerical_Observation",
        "1,000 trials yielded sample estimate 0 vs actual probability 0.0001286",
        "Clean ASR",
        ("Partially_preserved", "States \"simulation gives the wrong answer\" with no numbers."),
        ("Omitted", "Omits 0.0001286 vs 0 comparison."),
        ("Partially_preserved", "Retains actual \"three 0's and 1, 2, 8, 6\" vs estimated \"0\", omits 1,000 trials."),
    ),
    c(
        "C20_1", 20, "Distinction",
        "Actual probability vs sample probability (0 occurrences of rare event in 1,000 trials is unsurprising)",
        "Clean ASR",
        ("Distorted", "256-cap loop on \"probability of getting 5, 1's is a very small number of trials\"."),
        ("Preserved", "Captures rare-event expectation and actual vs sample probability distinction."),
        ("Partially_preserved", "Explains why 1,000 trials yielded 0, omits \"actual\" vs \"sample probability\" distinction."),
    ),
    c(
        "C20_2", 20, "Scaling",
        "Increasing trials from 1,000 to 1,000,000 converges closer to actual 0.0001286",
        "Trailing spoken digits '3, 0 is 1, 2' unverified (AUDIO_VERIFICATION_REQUIRED)",
        ("Omitted", "Lost in loop."),
        ("Preserved", "Retains 1,000 -> 1,000,000 scaling (cuts mid-digit \"3, 0, is 1, 2,\" with filler)."),
        ("Omitted", "Lead-truncated before 1,000,000 scaling."),
    ),
    c(
        "C21_1", 21, "Principle",
        "Moral 1: estimating rare events accurately requires many trials",
        "Clean ASR",
        ("Omitted", "1w collapse: \"Simulation\"."),
        ("Preserved", "Retains \"run a lot of trials before you believe your estimated probability.\""),
        ("Preserved", "Retains \"If it's moderately rare, then you better run a lot of trials before you believe your estimated probability.\""),
    ),
    c(
        "C21_2", 21, "Principles",
        "Moral 2 (do not confuse estimated & actual) and Moral 3 (prefer closed form when simple)",
        "Clean ASR",
        ("Omitted", "1w collapse."),
        ("Omitted", "Only vague \"not always accurate\"; drops both morals."),
        ("Omitted", "Omits both Morals 2 and 3."),
    ),
    c(
        "C22_1", 22, "Problem",
        "Birthday problem: probability that at least two people in a group share a birthday",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Preserved", "Retains exact question \"probability of at least two of them sharing a birthday\"."),
        ("Preserved", "Identifies \"famous birthday problem\" and exact question."),
    ),
    c(
        "C22_2", 22, "Principle",
        "Pigeonhole principle: for n=367 people (>366 dates), probability of a shared birthday is 1",
        "ASR token '6-triple-0-1-600' unverified (AUDIO_VERIFICATION_REQUIRED)",
        ("Distorted", "\"pigeonhole, we can find out how many pigeons there are\" invents pigeon-counting."),
        ("Preserved", "Captures pigeonhole principle, probability 1, and n=367."),
        ("Omitted", "Lead-truncated before n=367 and pigeonhole principle."),
    ),
    c(
        "C23_1", 23, "Analytic_Method",
        "Closed-form solution via complement (1 - P(no two share a birthday)), involving 366!",
        "Clean ASR",
        ("Distorted", "Circular tautology \"probability of two people not sharing... is a fraction of the probability of two people not sharing...\", retains 366!."),
        ("Distorted", "Inverts question to \"if they all have the same birthday\" and drops 1-fraction and 366!."),
        ("Partially_preserved", "Notes \"elaborate\" closed-form solution under equal likelihood, omits 1-fraction and 366!."),
    ),
    c(
        "C23_2", 23, "Code_Design",
        "Simulation setup: numPeople & numSame arguments with 1..366 dates (including Feb 29)",
        "Clean ASR",
        ("Omitted", "Drops code design and 1..366 range."),
        ("Preserved", "Retains two arguments and 1..366 date range including February 29th."),
        ("Omitted", "Truncated before simulation parameters and 1..366 range."),
    ),
    c(
        "C24_1", 24, "Code_Logic",
        "sameDate logic: random date draws incremented in a list, checking max >= numSame",
        "Clean ASR",
        ("Omitted", "\"factor of the probability of the same birthday\"."),
        ("Preserved", "Traces random choice, list increment, and maximum >= same check."),
        ("Preserved", "Traces random choice, list increment, and maximum >= numSame check."),
    ),
    c(
        "C24_2", 24, "Code_Loop",
        "Monte Carlo loop (trials division, N=10, 20, 40, 100) comparing simulation vs math.factorial analytic formula",
        "Verified spoken slip 'hints' for 'hits' in ch24_hints.wav",
        ("Omitted", "Absent from C1."),
        ("Omitted", "Drops N sweep, trial division, and math.factorial."),
        ("Omitted", "Drops N sweep, trial division, and math.factorial."),
    ),
    c(
        "C25_1", 25, "Numerical_Results",
        "Empirical vs analytic: N=10 -> 0.11; N=100 -> sample 1 vs actual .9999...",
        "Clean ASR",
        ("Omitted", "Hallucinates \"not wasting time\"."),
        ("Partially_preserved", "Captures N=100 sample 1 vs .9999...; omits N=10 -> 0.11."),
        ("Partially_preserved", "Captures N=10 -> 0.11 and faster-factorial note; omits N=100 -> 1 vs .9999..."),
    ),
    c(
        "C25_2", 25, "Parameter_Extension",
        "Extending simulation from 2 to 3 shared birthdays requires changing only one parameter",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Preserved", "Retains 2->3 people sharing and parameterized simulation benefit."),
        ("Omitted", "Truncated before k=2->3 parameter extension."),
    ),
    c(
        "C26_1", 26, "Comparison",
        "Analytic k=3 requires complex disjuncts ('bunch of ors') vs easy k=2 ('all distinct'), whereas simulation edit is trivial",
        "Clean ASR",
        ("Distorted", "Flips parameters: \"change the number of people to one... to two\"."),
        ("Partially_preserved", "Contrasts \"very hairy\" math vs \"dead easy\" simulation edit, omits why k=3 explodes (disjuncts)."),
        ("Partially_preserved", "Poses \"Why is the math so much uglier for three than for two?\" without giving disjuncts answer or easy-simulation contrast."),
    ),
    c(
        "C27_1", 27, "Quantitative_Contrast",
        "At n=100, 2-sharing (0.99) vs 3-sharing (0.63) differs sharply and is trivial via simulation",
        "Chunk contains '1% at Anna.' (partially verified in ch27_anna.wav; 'Anna' spoken by lecturer)",
        ("Omitted", "9w fragment \"We can get a radically different answer, not surprisingly.\""),
        ("Partially_preserved", "Retains 2- vs 3-sharing contrast and simulation ease; omits 0.99 and 0.63 and cuts at \"to get\"."),
        ("Omitted", "Lead-biased copying of live-coding syntax-error banter (\"1% at Anna.\") drops all probability results and concepts."),
    ),
    c(
        "C28_1", 28, "Empirical_Finding",
        "US birthday heat map invalidates uniform assumption (Feb 29, July 4, Christmas uncommon)",
        "Clean ASR",
        ("Omitted", "6w loop: \"Christmas, and then you'll see Christmas.\""),
        ("Preserved", "Retains US birthday heat map, Feb 29, and July 4 anomalies (drops Christmas)."),
        ("Partially_preserved", "Retains Feb 29 and July 4 uncommon in US, drops heat map & uniform-assumption link."),
    ),
    c(
        "C28_2", 28, "Causal_Hypothesis",
        "July 4 anomaly hypothesis: obstetricians dislike working holidays and induce labor on July 2/3",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Partially_preserved", "Drops \"obstetricians\" noun, leaving referentless \"they induce labor\"."),
        ("Partially_preserved", "Keeps \"Obstetricians don't like working on holidays\" but omits \"induce labor\" mechanism."),
    ),
    c(
        "C29_1", 29, "Classroom_Empirical_Check",
        "MIT student birthday heat map shows non-summer banding and Feb 12 5-person joke",
        "Off-mic TA Feb 31 remark verified dropped by ASR in ch29_feb31.wav",
        ("Hallucinated", "Hallucinates \"There were a total of 58 people in the class.\""),
        ("Omitted", "Fragmentary \"we have a day where there are five birthdays\" misses survey and Feb 12."),
        ("Partially_preserved", "Captures MIT class exception question (\"how exceptional are MIT students?\") with trailing \"Day\" artifact, drops heat map/Feb 12."),
    ),
    c(
        "C30_1", 30, "Data_Summary",
        "MIT class counts (146 people, 112 unique birthdays confirming probability) & ease of adapting simulation",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Preserved", "Retains 146/112 counts and easy simulation adjustment (amid verbatim filler)."),
        ("Preserved", "Cleanly captures 146 people, 112 unique birthdays, probability works, and simulation adaptability."),
    ),
    c(
        "C30_2", 30, "Weighted_Modeling",
        "Empirical date weighting (Feb 29=day 58 at 1x, other dates 4x, fall/winter band) using relative frequency",
        "Clean ASR",
        ("Distorted", "Loop on \"dates after that occur four times\" omitting weighting rationale."),
        ("Preserved", "Retains day 58 / Feb 29 (1x), 4x weights, fall/winter band, and relative frequency (cuts trailing clause)."),
        ("Omitted", "Truncated completely before empirical weighting scheme."),
    ),
    c(
        "C31_1", 31, "Empirical_Impact",
        "Reweighting sameDate handles intractable math via small code edit, shifting N=100 from ~0.6 to 0.75",
        "Clean ASR",
        ("Distorted", "Misframes goal as \"chosen by same date to be a little more straightforward\"."),
        ("Omitted", "Copies \"comment this one out...\" chatter; omits ~0.6 -> 0.75 and mathematical complexity."),
        ("Partially_preserved", "Preserves modeling enormously complex non-uniform distribution via small edit to sameDate, omits ~0.6 -> 0.75 shift."),
    ),
    c(
        "C32_1", 32, "Definition",
        "Simulation models describe possible behaviors of stochastic systems (descriptive, not prescriptive)",
        "Clean ASR",
        ("Omitted", "\"I'm not sure what the main idea is...\""),
        ("Preserved", "Preserves full definition, stochastic systems, and descriptive vs prescriptive rule."),
        ("Preserved", "Preserves definition and descriptive vs prescriptive distinction cleanly (minor drop of 'stochastic systems')."),
    ),
    c(
        "C32_2", 32, "Distinction_Caveat",
        "Optimization models (prescriptive: knapsack, shortest path) contrast with simulation; models approximate reality",
        "Clean ASR",
        ("Omitted", "Absent from C1."),
        ("Omitted", "Truncated before optimization contrast and approximation caveat."),
        ("Omitted", "Truncated before optimization contrast and approximation caveat."),
    ),
    c(
        "C33_1", 33, "Maxim",
        "George Box maxim: 'all models are wrong, but some are useful' [ASR 'George Bach']",
        "Verified ASR proper-noun error 'George Bach' for 'George Box' in ch33_george_box.wav",
        ("Omitted", "Absent from C1."),
        ("Omitted", "Drops maxim completely."),
        ("Omitted", "Drops maxim completely."),
    ),
    c(
        "C33_2", 33, "Taxonomy",
        "Three uses of simulations: intractable math, extracting intermediate results, iterative what-if refinement",
        "Clean ASR",
        ("Omitted", "8w fragment: \"We'll look at a useful class of models.\""),
        ("Preserved", "Cleanly captures all three uses (intractable math, intermediate results, what-if games)."),
        ("Partially_preserved", "Captures #1 (mathematically intractable, birthday problem), omits intermediate results and what-if refinement."),
    ),
    c(
        "C34_1", 34, "Transition",
        "Next lecture introduces simulating a random walk",
        "Clean ASR",
        ("Distorted", "Fabricates 4-step list from 23w closing remark."),
        ("Preserved", "Preserves random walk preview accurately."),
        ("Preserved", "Preserves random walk preview accurately."),
    ),
]

CHUNK_EXTRA_DEFECTS = {
    "C1": {
        "hallucination_chunks": [0, 1, 5, 11, 15, 16, 17, 18, 22, 24, 25, 29, 32, 34],
        "lead_bias_chunks": [],
        "verbatim_filler_chunks": [7],
    },
    "C2": {
        "hallucination_chunks": [13, 14],
        "lead_bias_chunks": [],
        "verbatim_filler_chunks": [0, 6, 7, 14, 15, 20, 30, 31],
    },
    "C3": {
        "hallucination_chunks": [],
        "lead_bias_chunks": [
            0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 17,
            18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 29, 30, 31, 33,
        ],
        "verbatim_filler_chunks": [0, 4, 15, 27, 29, 34],
    },
}

def load_auto_telemetry() -> dict:
    """Load exact execution-log telemetry without running inference or modifying logs."""
    c1_log = json.loads((RES_ROOT / "calibration_execution_log.json").read_text(encoding="utf-8"))
    c2_log = json.loads((RES_ROOT / "stage_a_flan_t5_large_log.json").read_text(encoding="utf-8"))
    c3_log = json.loads((RES_ROOT / "cond3_bart_large_cnn_log.json").read_text(encoding="utf-8"))

    s1 = c1_log["stages"]["summarise"]
    s2 = c2_log["stages"]["summarise"]
    s3 = c3_log["stages"]["summarise"]

    return {
        "Condition_1_flan_t5_base": {
            "model": "google/flan-t5-base",
            "runtime_sec": s1["runtime_sec"],
            "summary_word_count": s1["summary_word_count"],
            "chunk_count": s1["chunk_count"],
            "any_input_truncated": s1["any_input_truncated"],
            "max_input_tokens_seen": s1["max_input_tokens_seen"],
            "hit_max_new_tokens_count": sum(1 for x in s1["chunk_audit"] if x["hit_max_new_tokens"]),
            "hit_max_new_tokens_chunks": [x["index"] for x in s1["chunk_audit"] if x["hit_max_new_tokens"]],
            "per_chunk": {x["index"]: x for x in s1["chunk_audit"]},
        },
        "Condition_2_flan_t5_large": {
            "model": s2["model"],
            "runtime_sec": s2["runtime_sec"],
            "model_load_sec": s2["model_load_sec"],
            "peak_rss_mb": s2["memory_mb"]["peak_rss_mb"],
            "summary_word_count": s2["summary_word_count"],
            "chunk_count": s2["chunk_count"],
            "any_input_truncated": s2["any_input_truncated"],
            "max_input_tokens_seen": s2["max_input_tokens_seen"],
            "hit_max_new_tokens_count": s2["hit_max_new_tokens_count"],
            "likely_forced_cutoff_count": s2["likely_forced_cutoff_count"],
            "short_collapse_chunks": s2["short_collapse_chunks"],
            "incomplete_ending_count": s2["incomplete_ending_count"],
            "repetition_flagged_chunks": s2["repetition_flagged_chunks"],
            "per_chunk": {x["index"]: x for x in s2["chunk_audit"]},
        },
        "Condition_3_bart_large_cnn": {
            "model": s3["model"],
            "runtime_sec": s3["runtime_sec"],
            "model_load_sec": s3["model_load_sec"],
            "peak_rss_mb": s3["memory_mb"]["peak_rss_mb"],
            "summary_word_count": s3["summary_word_count"],
            "chunk_count": s3["chunk_count"],
            "any_input_truncated": s3["any_input_truncated"],
            "max_input_tokens_seen": s3["max_input_tokens_seen"],
            "hit_max_new_tokens_count": s3["hit_max_new_tokens_count"],
            "likely_forced_cutoff_count": s3["likely_forced_cutoff_count"],
            "short_collapse_chunks": s3["short_collapse_chunks"],
            "incomplete_ending_count": s3["incomplete_ending_count"],
            "repetition_flagged_chunks": s3["repetition_flagged_chunks"],
            "per_chunk": {x["index"]: x for x in s3["chunk_audit"]},
        },
    }

def compute_aggregate(concepts: list[dict]) -> dict:
    """Compute exact per-condition concept counts and rates with explicit denominator."""
    denom = len(concepts)
    if denom == 0:
        raise ValueError("Concept denominator cannot be zero.")

    agg = {"denominator_total_concepts": denom, "denominator_total_chunks": 35, "conditions": {}}
    for key, col in (
        ("Condition_1_flan_t5_base", "c1_status"),
        ("Condition_2_flan_t5_large", "c2_status"),
        ("Condition_3_bart_large_cnn", "c3_status"),
    ):
        counts = Counter(row[col] for row in concepts)
        pres = counts["Preserved"]
        part = counts["Partially_preserved"]
        omit = counts["Omitted"]
        dist = counts["Distorted"]
        hall = counts["Hallucinated"]
        assert pres + part + omit + dist + hall == denom

        short_tag = {"Condition_1_flan_t5_base": "C1", "Condition_2_flan_t5_large": "C2", "Condition_3_bart_large_cnn": "C3"}[key]
        extras = CHUNK_EXTRA_DEFECTS[short_tag]

        agg["conditions"][key] = {
            "counts": {
                "Preserved": pres,
                "Partially_preserved": part,
                "Retained_any_Preserved_or_Partial": pres + part,
                "Omitted": omit,
                "Distorted": dist,
                "Hallucinated_replaced": hall,
                "Distorted_or_Hallucinated": dist + hall,
            },
            "rates_pct": {
                "Preserved_pct": round(100.0 * pres / denom, 2),
                "Partially_preserved_pct": round(100.0 * part / denom, 2),
                "Retained_any_pct": round(100.0 * (pres + part) / denom, 2),
                "Omitted_pct": round(100.0 * omit / denom, 2),
                "Distorted_pct": round(100.0 * dist / denom, 2),
                "Hallucinated_replaced_pct": round(100.0 * hall / denom, 2),
                "Distorted_or_Hallucinated_pct": round(100.0 * (dist + hall) / denom, 2),
            },
            "chunk_level_qualitative_counts": {
                "hallucination_or_unsupported_claim_chunks_count": len(extras["hallucination_chunks"]),
                "hallucination_or_unsupported_claim_chunks": extras["hallucination_chunks"],
                "lead_bias_truncation_chunks_count": len(extras["lead_bias_chunks"]),
                "lead_bias_truncation_chunks": extras["lead_bias_chunks"],
                "verbatim_filler_chunks_count": len(extras["verbatim_filler_chunks"]),
                "verbatim_filler_chunks": extras["verbatim_filler_chunks"],
            },
        }
    return agg

def main():
    c1_sum = json.loads((LEC_ROOT / "asr_natural" / "summary_en.json").read_text(encoding="utf-8"))["chunks"]
    c2_sum = json.loads((LEC_ROOT / "cond2_flan_t5_large_b2_nr3" / "summary_en.json").read_text(encoding="utf-8"))["chunks"]
    c3_sum = json.loads((LEC_ROOT / "cond3_bart_large_cnn" / "summary_en.json").read_text(encoding="utf-8"))["chunks"]
    assert len(c1_sum) == len(c2_sum) == len(c3_sum) == 35

    auto = load_auto_telemetry()
    agg = compute_aggregate(CONCEPTS)

    by_chunk = {i: [] for i in range(35)}
    for item in CONCEPTS:
        by_chunk[item["chunk_index"]].append(item)
    for i in range(35):
        assert len(by_chunk[i]) >= 1, f"Chunk {i} has zero coded concepts!"

    chunk_rows = []
    for i in range(35):
        src = c1_sum[i]["source_text"]
        assert src == c2_sum[i]["source_text"] == c3_sum[i]["source_text"]
        n1, n2, n3 = c1_sum[i]["notes"], c2_sum[i]["notes"], c3_sum[i]["notes"]
        ch_concepts = by_chunk[i]

        a1 = auto["Condition_1_flan_t5_base"]["per_chunk"][i]
        a2 = auto["Condition_2_flan_t5_large"]["per_chunk"][i]
        a3 = auto["Condition_3_bart_large_cnn"]["per_chunk"][i]

        def fmt_statuses(col):
            return "; ".join(f"{x['concept_id']}:{x[col]}" for x in ch_concepts)

        chunk_rows.append(
            {
                "chunk_index": i,
                "source_words": len(src.split()),
                "source_text": src,
                "asr_provenance_notes": sorted({x["asr_provenance_note"] for x in ch_concepts}),
                "concept_count": len(ch_concepts),
                "concepts": ch_concepts,
                "c1_notes": n1,
                "c2_notes": n2,
                "c3_notes": n3,
                "automated_telemetry": {
                    "c1": {
                        "notes_words": len(n1.split()),
                        "input_tokens": a1["input_tokens"],
                        "output_tokens": a1["output_tokens"],
                        "hit_max_new_tokens": a1["hit_max_new_tokens"],
                    },
                    "c2": {
                        "notes_words": len(n2.split()),
                        "input_tokens": a2["input_tokens"],
                        "generated_new_tokens": a2["generated_new_tokens"],
                        "ended_with_eos": a2["ended_with_eos"],
                        "hit_max_new_tokens": a2["hit_max_new_tokens"],
                        "likely_forced_cutoff": a2["likely_forced_cutoff"],
                        "has_repetition_signal": a2["has_repetition_signal"],
                        "is_short_collapse_le15w": a2["is_short_collapse_le15w"],
                        "missing_terminal_punct": a2["missing_terminal_punct"],
                    },
                    "c3": {
                        "notes_words": len(n3.split()),
                        "input_tokens": a3["input_tokens"],
                        "generated_new_tokens": a3["generated_new_tokens"],
                        "ended_with_eos": a3["ended_with_eos"],
                        "hit_max_new_tokens": a3["hit_max_new_tokens"],
                        "likely_forced_cutoff": a3["likely_forced_cutoff"],
                        "has_repetition_signal": a3["has_repetition_signal"],
                        "is_short_collapse_le15w": a3["is_short_collapse_le15w"],
                        "missing_terminal_punct": a3["missing_terminal_punct"],
                    },
                },
                "manual_summary_tags": {
                    "c1_concept_statuses": fmt_statuses("c1_status"),
                    "c2_concept_statuses": fmt_statuses("c2_status"),
                    "c3_concept_statuses": fmt_statuses("c3_status"),
                    "c1_has_hallucination": i in CHUNK_EXTRA_DEFECTS["C1"]["hallucination_chunks"],
                    "c2_has_hallucination": i in CHUNK_EXTRA_DEFECTS["C2"]["hallucination_chunks"],
                    "c3_has_hallucination": i in CHUNK_EXTRA_DEFECTS["C3"]["hallucination_chunks"],
                    "c3_lead_bias_truncation": i in CHUNK_EXTRA_DEFECTS["C3"]["lead_bias_chunks"],
                },
            }
        )

    payload = {
        "audit_metadata": {
            "lecture_id": "6.0002_L04",
            "title": "MIT 6.0002 Fall 2016 Lecture 4 — Stochastic Thinking",
            "methodology": (
                "Read-only manual comparative audit across 35 identical 180-word ASR chunks. "
                "Automated execution telemetry is recorded separately from manually verified "
                "concept-level preservation/omission/distortion/hallucination judgments."
            ),
            "asr_caveat": (
                "ASR source_text is NOT error-free gold truth. Known audio-verified ASR defects "
                "(Ch 00 Oedipus insertion, Ch 06 'report', Ch 15 'betweenbed', Ch 24 spoken 'hints', "
                "Ch 27 'Anna' / missed TA, Ch 29 dropped Feb 31 TA, Ch 33 'George Bach') and "
                "unverified tokens (AUDIO_VERIFICATION_REQUIRED) are explicitly flagged."
            ),
            "condition_1": "google/flan-t5-base (frozen baseline, greedy, prompt)",
            "condition_2": "google/flan-t5-large (num_beams=2, no_repeat_ngram_size=3, prompt)",
            "condition_3": "facebook/bart-large-cnn (num_beams=4, min_new_tokens=24, max_new_tokens=256, raw text)",
        },
        "automated_telemetry_summary": {
            k: {sk: sv for sk, sv in v.items() if sk != "per_chunk"} for k, v in auto.items()
        },
        "manual_aggregate_comparison": agg,
        "chunk_17_focused_audit": {
            "chunk_index": 17,
            "source_text": c1_sum[17]["source_text"],
            "c1_notes": c1_sum[17]["notes"],
            "c2_notes": c2_sum[17]["notes"],
            "c3_notes": c3_sum[17]["notes"],
            "automated_flags": {
                "c1_hit_max_new_tokens": auto["Condition_1_flan_t5_base"]["per_chunk"][17]["hit_max_new_tokens"],
                "c2_repetition_signal": auto["Condition_2_flan_t5_large"]["per_chunk"][17]["has_repetition_signal"],
                "c3_repetition_signal": auto["Condition_3_bart_large_cnn"]["per_chunk"][17]["has_repetition_signal"],
                "c3_max_3gram_occurrences": auto["Condition_3_bart_large_cnn"]["per_chunk"][17]["max_3gram_occurrences"],
                "c3_ended_with_eos": auto["Condition_3_bart_large_cnn"]["per_chunk"][17]["ended_with_eos"],
            },
            "manual_finding": (
                "Automated metrics flagged C3 Chunk 17 solely because lowercase 3-gram matching "
                "counted 'is actually random' twice ('is actually random' / 'is actually Random'); "
                "this is NOT a repetition loop. However, manual inspection reveals two substantive "
                "defects in C3 Chunk 17: (1) it opens mid-clause with dangling fragment 'this result.', "
                "and (2) due to CNN lead bias it stops halfway through the chunk, preserving computer "
                "impossibility of true randomness (C17_1) while completely omitting pseudorandom "
                "algorithms, seed initialization, and clock microseconds (C17_2) — the exact concepts "
                "C2 preserved while omitting C17_1."
            ),
        },
        "chunks": chunk_rows,
    }

    json_out = RES_ROOT / "stage_a_three_condition_audit.json"
    json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    chunk_csv_out = RES_ROOT / "stage_a_three_condition_audit.csv"
    with chunk_csv_out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([
            "chunk_index", "source_words", "concept_count", "asr_provenance_notes",
            "c1_words_auto", "c1_hit_cap_auto", "c1_concept_statuses_manual", "c1_hallucination_manual",
            "c2_words_auto", "c2_eos_auto", "c2_rep_flag_auto", "c2_concept_statuses_manual", "c2_hallucination_manual",
            "c3_words_auto", "c3_eos_auto", "c3_rep_flag_auto", "c3_concept_statuses_manual", "c3_hallucination_manual", "c3_lead_bias_truncation_manual",
            "source_text", "c1_notes", "c2_notes", "c3_notes",
        ])
        for row in chunk_rows:
            at = row["automated_telemetry"]
            ms = row["manual_summary_tags"]
            w.writerow([
                row["chunk_index"], row["source_words"], row["concept_count"], " | ".join(row["asr_provenance_notes"]),
                at["c1"]["notes_words"], at["c1"]["hit_max_new_tokens"], ms["c1_concept_statuses"], ms["c1_has_hallucination"],
                at["c2"]["notes_words"], at["c2"]["ended_with_eos"], at["c2"]["has_repetition_signal"], ms["c2_concept_statuses"], ms["c2_has_hallucination"],
                at["c3"]["notes_words"], at["c3"]["ended_with_eos"], at["c3"]["has_repetition_signal"], ms["c3_concept_statuses"], ms["c3_has_hallucination"], ms["c3_lead_bias_truncation"],
                row["source_text"], row["c1_notes"], row["c2_notes"], row["c3_notes"],
            ])

    concepts_csv_out = RES_ROOT / "stage_a_three_condition_concepts.csv"
    with concepts_csv_out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([
            "concept_id", "chunk_index", "category", "concept", "asr_provenance_note",
            "c1_status", "c1_evidence", "c2_status", "c2_evidence", "c3_status", "c3_evidence",
        ])
        for item in CONCEPTS:
            w.writerow([
                item["concept_id"], item["chunk_index"], item["category"], item["concept"], item["asr_provenance_note"],
                item["c1_status"], item["c1_evidence"], item["c2_status"], item["c2_evidence"], item["c3_status"], item["c3_evidence"],
            ])

    print("WROTE:", json_out)
    print("WROTE:", chunk_csv_out)
    print("WROTE:", concepts_csv_out)
    print("DENOM:", agg["denominator_total_concepts"], "concepts across", agg["denominator_total_chunks"], "chunks")
    for k, v in agg["conditions"].items():
        print(k, v["counts"], v["rates_pct"])

if __name__ == "__main__":
    main()
