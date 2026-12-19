"""Reproducible read-only 4-condition calibration audit (C1 vs C2 vs C3 vs C4).

Verifies Condition 4 (Qwen/Qwen2.5-1.5B-Instruct FULL_RUN, Colab T4 FP16) outputs,
audits all 65 tracked technical concepts and 35 chunks using the exact frozen
reference definitions from stage_a_three_condition_concepts.csv (without modifying
any C1-C3 labels), and emits consolidated CSV and JSON deliverables.
"""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

CAL_ROOT = Path(r"D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking")
RES_ROOT = CAL_ROOT / "results"
LEC_ROOT = RES_ROOT / "6.0002_L04"

EXPECTED_INPUTS_SHA256 = "7e625b32fe34e67b5b5cd93682510d1c91f39a2537bd5cb6adfd924a44198044"

ALLOWED_STATUSES = {
    "Preserved",
    "Partially_preserved",
    "Omitted",
    "Distorted",
    "Hallucinated",
}

STATUS_PROMPT_LABEL = {
    "Preserved": "Accurate",
    "Partially_preserved": "Partial",
    "Omitted": "Omitted",
    "Distorted": "Distorted",
    "Hallucinated": "Hallucinated/Replaced",
}

C4_CONCEPT_JUDGMENTS = {
    "C00_1": ("Preserved", "Accurately captures Grimson's family-tree question on representing all ancestral relationships as a tree."),
    "C00_2": ("Partially_preserved", "Names Oedipus Rex as an example and avoids C2's ASR phantom clause ('created by a man named Oedipus'), but omits its non-tree counterexample role and shifts lecturer's offer to 'is given at the end'."),
    "C01_1": ("Preserved", "Accurately states: 'The main topic is uncertainty and the difficulty of understanding the world.'"),
    "C01_2": ("Partially_preserved", "Captures non-sequential book coverage and problem-set preparation rationale; omits 'Chapter 14' and later-sections reading details."),
    "C02_1": ("Omitted", "Completely omits 6.0002 divergence from functional introductory CS."),
    "C02_2": ("Partially_preserved", "Retains Newtonian mechanics, long historical belief, and causal determinism ('every effect has a cause'); omits early-20th-century boundary and analogy role."),
    "C03_1": ("Preserved", "Retains Copenhagen Doctrine, Bohr, Heisenberg, and causal non-determinism (minor scope shift framing it directly as quantum mechanics)."),
    "C03_2": ("Partially_preserved", "Captures non-certain outcomes despite probabilities and physicist/societal turn-of-century debate; omits explicit probability<1 ('nothing has probability of 1') and Einstein/Schrodinger opposition."),
    "C04_1": ("Distorted", "Fabricates external contrast ('difference between subjective and objective probabilities'), misframes hidden already-shaken coins as 'will land heads or tails', attributes a 'subjective decision' to the ASR 'Indians fan', and omits HH/TT/HT and probabilistic majority choice."),
    "C05_1": ("Preserved", "Accurately defines predictive non-determinism via lack of complete knowledge and treating the world as unpredictable."),
    "C05_2": ("Omitted", "Omits stochastic process definition completely."),
    "C05_3": ("Partially_preserved", "Retains 'no non-determinism here. The answer is quite clear, but you don't know it' without explicit coin referent or causal non-determinism wording."),
    "C06_1": ("Partially_preserved", "Names 'undetermined' (typo for underdetermined) vs stochastic die implementation contrast without defining either specification."),
    "C06_2": ("Preserved", "Accurately states 'We import the `random` library in Python to implement a random process', cleanly ignoring ASR 'report' error."),
    "C07_1": ("Preserved", "Accurately states '`random.choice` function in Python selects a random element from a given list'."),
    "C07_2": ("Partially_preserved", "Uses adverb 'uniformly' only; 14w short output drops the 'equally probable' definition and contrast with weighted distributions."),
    "C07_3": ("Omitted", "Drops testRoll(n=5) and the probability-of-five-1s query completely."),
    "C08_1": ("Preserved", "Accurately states discrete probability as 'counting events with interest over all possible events, dividing one by the other'."),
    "C08_2": ("Preserved", "Accurately captures enumerating all outcomes for rolling a die five times, including all 6s."),
    "C09_1": ("Preserved", "Accurately gives 'probability of rolling five 1s in a row is 1 in 6^5, which is highly unlikely' (omits explicit base-2 vs base-6 wording)."),
    "C09_2": ("Omitted", "Omits equal probability across all specific 5-roll outcome combinations (e.g., 5,3,4,2,1 vs 1,1,1,1,1)."),
    "C10_1": ("Partially_preserved", "States probability is 'always between 0 and 1', omitting the numerator-subset-of-denominator proof."),
    "C10_2": ("Preserved", "Accurately states 'probability of an event not occurring is 1 minus the probability of the event occurring' (omits computational-convenience remark)."),
    "C11_1": ("Partially_preserved", "States product of individual probabilities for independent events, omitting 'multiplicative law' name, independence definition, and strict 'only if independent' caveat in 13w summary."),
    "C11_2": ("Omitted", "Omits P(A)=0.5, P(B)=0.4 -> P(A and B)=0.2 numerical example completely."),
    "C12_1": ("Preserved", "Preserves coin-flip independence contrast and the danger of assuming independence when false."),
    "C12_2": ("Distorted", "Changes 'both winning' to 'probability of one team winning a game' and drops the (7/8)*(6/8) multiplication."),
    "C13_1": ("Partially_preserved", "Captures 1 minus probability of both winning and 22/64 benchmark, omitting 'one minus rule' name, 42/64, and ~1/3."),
    "C13_2": ("Partially_preserved", "Retains causal dependence ('one team losing is influenced by the other winning, making it closer to 1'), omitting the Dec 18 Patriots-vs-Broncos head-to-head match-up."),
    "C14_1": ("Partially_preserved", "Retains 'totally bogus answer' and Broncos losing ~1, omitting the 1/3 vs 1 numeric contrast and softening the causal condition."),
    "C14_2": ("Distorted", "Falsely states the die code 'simulates rolling a die multiple times to check for independent events' and omits goal=five 1s, trial length 5, 1,000 trials, and football comparison."),
    "C15_1": ("Preserved", "Concisely captures variable init, roll die, check result, increment count, repeat trials, and divide successful trials by total trials (avoiding ASR 'betweenbed')."),
    "C16_1": ("Omitted", "14w short output drops outer/inner Monte Carlo loop architecture and total/numTrials division."),
    "C16_2": ("Preserved", "Accurately states 'estimated probability is close to the actual probability but not exactly the same'."),
    "C17_1": ("Partially_preserved", "States 'Random.choice is not truly random', omitting the impossibility theorem for true computer randomness."),
    "C17_2": ("Preserved", "Accurately states pseudorandom numbers are generated via an algorithm started with a seed, typically the computer's clock (minor omission of 'microseconds')."),
    "C18_1": ("Partially_preserved", "Retains Unix unpredictable start and debugging difficulty, imprecisely writes Unix 'used to use a random seed', and omits microseconds and 'predictably non-deterministic'."),
    "C18_2": ("Partially_preserved", "Captures setting seed to 0 for predictable debugging; omits explicit random.seed(0) function identifier."),
    "C19_1": ("Omitted", "Omits random.seed debugging workflow and the requirement to test multiple seeds."),
    "C19_2": ("Distorted", "Major numerical distortion: falsifies actual probability 0.0001286 ('three 0's and 1, 2, 8, 6') as 'a true probability of 3/10' (0.3, off by ~2,333x)."),
    "C20_1": ("Distorted", "Conflates 1,000-trial sample zero with ground truth ('probability of getting 5, 1's in a sequence is 0') and omits actual-vs-sample probability distinction and 1,000 trials."),
    "C20_2": ("Partially_preserved", "Recommends 1,000,000 trials for a more accurate estimate, omitting the 1,000-trial baseline and 0.0001286 value."),
    "C21_1": ("Preserved", "Accurately states Moral 1: 'Rare events require many trials to get a good estimate.'"),
    "C21_2": ("Preserved", "Preserves both Moral 2 (distinguish estimated vs actual probability) and Moral 3 (avoid simulations for simple closed-form answers)."),
    "C22_1": ("Preserved", "Accurately states the problem of at least two people sharing a birthday in a group."),
    "C22_2": ("Distorted", "Weakens exact certainty (probability 1 at n=367 by Pigeonhole Principle) to 'is very high' and omits the pigeonhole principle."),
    "C23_1": ("Partially_preserved", "Captures closed-form complement (1 - P(no two share a birthday)) and simulation approximation, omits 366! (separate chunk flag records false claim that the proof is provided)."),
    "C23_2": ("Partially_preserved", "Captures tracking births across 1..366 including Feb 29, omitting numPeople and numSame parameters."),
    "C24_1": ("Preserved", "Traces initialization to none, random date choice, list increment, and max comparison to same dates."),
    "C24_2": ("Partially_preserved", "Captures N=10, 20, 40, 100 sweep, printing estimated vs actual probabilities, and importing math for factorial; omits trial-loop division (numHits / numTrials)."),
    "C25_1": ("Distorted", "Retains N=10 -> 0.11, but fabricates '0.97' for 100 people instead of sample estimate 1 vs actual .9999..."),
    "C25_2": ("Omitted", "Omits parameter extension from k=2 to k=3 shared birthdays completely."),
    "C26_1": ("Partially_preserved", "Contrasts complex/hairy k=3 math with straightforward simulation change, omitting the disjuncts ('bunch of ors') explanation."),
    "C27_1": ("Partially_preserved", "Preserves 0.99 (2-sharing) vs 0.63 (3-sharing) and ease of simulation comparison, omitting n=100 context (separate chunk flag notes causal syntax-error slip)."),
    "C28_1": ("Partially_preserved", "Notes Feb 29 and July 4 are less common birthdays, omitting US heat map, uniform assumption refutation, and Christmas."),
    "C28_2": ("Omitted", "Replaces obstetrician holiday labor-induction hypothesis with vague 'due to specific reasons'."),
    "C29_1": ("Partially_preserved", "Captures MIT student birthday distribution, lying about birth dates, and Feb 12 multiple birthdays; omits heat map, non-summer banding, and 5-person joke."),
    "C30_1": ("Partially_preserved", "Retains 146 people, 112 unique birthdays, and easy simulation adjustment, omitting confirmation that probability holds."),
    "C30_2": ("Partially_preserved", "Mentions 'Duplicated some dates to account for unusual distribution', omitting Feb 29 (day 58, 1x), 4x weights, fall/winter band, and relative frequency."),
    "C31_1": ("Partially_preserved", "Captures adjusting date probabilities and exact outcome shift 0.6 -> 0.75; omits sameDate identifier, N=100 referent, and intractable-math framing."),
    "C32_1": ("Preserved", "Accurately states simulation models describe possible behaviors of a system and are not prescriptive actions."),
    "C32_2": ("Partially_preserved", "Retains 'are approximations to reality', omitting optimization models (prescriptive, knapsack, shortest path)."),
    "C33_1": ("Omitted", "Omits George Box maxim ('all models are wrong, but some are useful') completely."),
    "C33_2": ("Partially_preserved", "Captures 2 of 3 simulation uses (intractable systems, intermediate results), omitting iterative what-if refinement."),
    "C34_1": ("Preserved", "Accurately states: 'In the next lecture, we will simulate a random walk.'"),
}

C4_CHUNK_DEFECTS = {
    0: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": True,
        "error_notes": "Avoids ASR phantom 'created by a man named Oedipus' clause, but omits non-tree counterexample point and shifts offer ('happy to give you a plot summary') to assertion ('is given at the end').",
    },
    1: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Omits Chapter 14 reading reference; slightly frames Tom Lehrer song as 'relevance' rather than comedic retelling.",
    },
    2: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Drops entire first half comparing 6.0002 uncertainty against functional CS determinism; omits early-20th-century boundary.",
    },
    3: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Minor scope shift describing Copenhagen Doctrine directly as quantum mechanics; omits probability<1 rule and Einstein/Schrodinger debate.",
    },
    4: {
        "numerical_error": False,
        "unsupported_claim": True,
        "conceptual_distortion": True,
        "error_notes": "Hallucinates external 'subjective and objective probabilities' distinction; misframes hidden shaken coins as 'will land heads or tails'; projects 'subjective decision' onto ASR 'Indians fan'; omits HH/TT/HT.",
    },
    5: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Preserves predictive non-determinism without C2 inversion, but omits stochastic process definition completely.",
    },
    6: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Cleanly fixes ASR 'report' -> 'import random'; typo 'undetermined' for underdetermined; omits definitions of underdetermined vs stochastic specs.",
    },
    7: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Short collapse (14w) drops equal-probability definition of uniform, weighted-distribution contrast, and entire testRoll(n=5) five-1s query.",
    },
    8: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Clean summary of discrete probability ratio and 5-roll enumeration; omits optimization binary-vector cross-reference.",
    },
    9: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Retains 1 in 6^5 accurately, but omits base-2 vs base-6 framing and equal probability of arbitrary combinations (e.g., 5,3,4,2,1).",
    },
    10: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Retains [0,1] bounds and 1-p rule accurately; omits numerator/denominator subset proof and computational-ease utility. Automated rep flag is false positive.",
    },
    11: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Short collapse (13w) omits 'only if independent' warning, independence definition, and worked P(A)=0.5, P(B)=0.4 -> 0.2 example.",
    },
    12: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": True,
        "error_notes": "Changes 'both winning' to 'probability of one team winning a game' and omits (7/8)*(6/8) multiplication. Automated rep flag is benign phrase overlap.",
    },
    13: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Omits 42/64, ~1/3, 'one minus rule' label, and Dec 18 Patriots-vs-Broncos match-up. Automated rep flag is benign phrase overlap.",
    },
    14: {
        "numerical_error": False,
        "unsupported_claim": True,
        "conceptual_distortion": True,
        "error_notes": "Falsely asserts die simulation exists 'to check for independent events' (actually chosen as simpler than football); omits goal=five 1s, length 5, 1,000 trials, and 1/3 vs 1 contrast.",
    },
    15: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Concise, accurate 16w procedural summary retaining division step and cleanly skipping ASR 'betweenbed'.",
    },
    16: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Short collapse (14w) keeps estimated-vs-actual contrast cleanly, but omits outer/inner Monte Carlo loop pattern and division.",
    },
    17: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Covers both pseudorandom mechanism and non-randomness of random.choice, omitting computer impossibility theorem and clock microseconds.",
    },
    18: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Imprecisely writes Unix 'used to use a random seed'; omits clock microseconds, 'predictably non-deterministic', and explicit random.seed(0) call.",
    },
    19: {
        "numerical_error": True,
        "unsupported_claim": True,
        "conceptual_distortion": True,
        "error_notes": "NUMERICAL ERROR: corrupts actual probability 0.0001286 ('three 0's and 1, 2, 8, 6') into '3/10' (0.3); also omits random.seed multi-seed debugging advice.",
    },
    20: {
        "numerical_error": True,
        "unsupported_claim": False,
        "conceptual_distortion": True,
        "error_notes": "NUMERICAL/CONCEPTUAL CONFLATION: asserts 'probability of getting 5, 1's in a sequence is 0' instead of 1,000-trial sample estimate 0 vs actual 0.0001286; drops actual-vs-sample probability distinction.",
    },
    21: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Strongest concise chunk: preserves all three lecture morals accurately in 31 words.",
    },
    22: {
        "numerical_error": True,
        "unsupported_claim": False,
        "conceptual_distortion": True,
        "error_notes": "NUMERICAL DOWNGRADE: replaces exact certainty (probability 1 at n=367 by Pigeonhole Principle) with 'is very high' and omits pigeonhole principle.",
    },
    23: {
        "numerical_error": False,
        "unsupported_claim": True,
        "conceptual_distortion": True,
        "error_notes": "UNSUPPORTED CONTRADICTION: falsely states 'The proof of the formula's accuracy is provided' when lecturer explicitly skips proof ('you can trust me'); omits 366! and numPeople/numSame params. Rep flag benign.",
    },
    24: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Retains sameDate list-max logic, N=10/20/40/100 sweep, and math import for factorials; omits explicit trial-loop division.",
    },
    25: {
        "numerical_error": True,
        "unsupported_claim": True,
        "conceptual_distortion": True,
        "error_notes": "NUMERICAL HALLUCINATION: fabricates '0.97' for N=100 shared birthday (source gives sample 1 vs actual .9999...); omits k=2->3 parameter extension.",
    },
    26: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Retains k=3 complexity vs simulation ease; omits disjuncts ('bunch of ors') vs 'all distinct' explanation.",
    },
    27: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": True,
        "error_notes": "Causal slip attributing invalid syntax to changing 2->3 (actually real-time typing typo) and omits n=100 context for 0.99 vs 0.63.",
    },
    28: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Drops US heat map, uniform-assumption refutation, Christmas, and obstetrician holiday labor-induction hypothesis ('due to specific reasons').",
    },
    29: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Captures MIT birthday distribution, date lying, and Feb 12; omits heat map, non-summer banding, and 5-person joke.",
    },
    30: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Captures 146/112 counts, easy adjustment, and duplicated dates; omits confirmation that probability holds, Feb 29 (day 58, 1x), 4x weights, and relative frequency.",
    },
    31: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Only condition retaining numeric shift 0.6 -> 0.75; omits sameDate identifier, N=100 referent, and intractable-math framing.",
    },
    32: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Captures descriptive vs prescriptive definition and reality-approximation caveat; omits optimization-model contrast (knapsack, shortest path).",
    },
    33: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Omits George Box maxim (ASR 'George Bach') and third simulation use (iterative what-if refinement).",
    },
    34: {
        "numerical_error": False,
        "unsupported_claim": False,
        "conceptual_distortion": False,
        "error_notes": "Cleanly preserves next-lecture random walk transition.",
    },
}

def compute_rate(count: int, denom: int) -> float:
    """Return percentage rounded to 2 decimal places."""
    return round(100.0 * count / denom, 2)

def verify_inputs_and_logs() -> dict:
    """Load and verify source chunks, SHA-256, and all 4 condition outputs/logs."""
    asr_data = json.loads((LEC_ROOT / "asr_natural" / "asr.json").read_text(encoding="utf-8"))
    words = asr_data["text"].split()
    src_chunks = [" ".join(words[i : i + 180]) for i in range(0, len(words), 180)]
    if len(src_chunks) != 35:
        raise AssertionError(f"Expected 35 reconstructed chunks, got {len(src_chunks)}")

    sha = hashlib.sha256("\n<<<CHUNK>>>\n".join(src_chunks).encode("utf-8")).hexdigest()
    if sha != EXPECTED_INPUTS_SHA256:
        raise AssertionError(f"SHA-256 mismatch: {sha} != {EXPECTED_INPUTS_SHA256}")

    paths = {
        "C1": LEC_ROOT / "asr_natural" / "summary_en.json",
        "C2": LEC_ROOT / "cond2_flan_t5_large_b2_nr3" / "summary_en.json",
        "C3": LEC_ROOT / "cond3_bart_large_cnn" / "summary_en.json",
        "C4": LEC_ROOT / "cond4_qwen25_1_5b_instruct" / "summary_en.json",
    }
    summaries = {k: json.loads(p.read_text(encoding="utf-8")) for k, p in paths.items()}

    for cond, data in summaries.items():
        chunks = data.get("chunks", [])
        if len(chunks) != 35:
            raise AssertionError(f"{cond}: expected 35 chunks, got {len(chunks)}")
        for idx, ch in enumerate(chunks):
            if ch["index"] != idx:
                raise AssertionError(f"{cond} chunk index mismatch at {idx}: {ch['index']}")
            if ch["source_text"] != src_chunks[idx]:
                raise AssertionError(f"{cond} source_text parity failure at chunk {idx}")
            if not isinstance(ch.get("notes"), str) or not ch["notes"].strip():
                raise AssertionError(f"{cond} empty notes at chunk {idx}")

    c4_meta = summaries["C4"].get("meta", {})
    if c4_meta.get("execution_mode") != "FULL_RUN":
        raise AssertionError(f"Expected C4 execution_mode FULL_RUN, got {c4_meta.get('execution_mode')!r}")
    if c4_meta.get("inputs_sha256") != EXPECTED_INPUTS_SHA256:
        raise AssertionError("C4 meta inputs_sha256 mismatch")

    logs = {
        "C1": json.loads((RES_ROOT / "calibration_execution_log.json").read_text(encoding="utf-8")),
        "C2": json.loads((RES_ROOT / "stage_a_flan_t5_large_log.json").read_text(encoding="utf-8")),
        "C3": json.loads((RES_ROOT / "cond3_bart_large_cnn_log.json").read_text(encoding="utf-8")),
        "C4": json.loads((RES_ROOT / "cond4_qwen25_1_5b_instruct_log.json").read_text(encoding="utf-8")),
    }
    if logs["C4"].get("execution_mode") != "FULL_RUN" or logs["C4"].get("status") != "COMPLETED_SUMMARISE_ONLY":
        raise AssertionError("Unexpected C4 log execution_mode or status")

    return {
        "src_chunks": src_chunks,
        "inputs_sha256": sha,
        "summaries": summaries,
        "logs": logs,
    }

def load_existing_three_condition_refs() -> tuple[list[dict], list[dict], dict]:
    """Load unmodified C1-C3 concept CSV, chunk CSV, and JSON reference."""
    with (RES_ROOT / "stage_a_three_condition_concepts.csv").open(encoding="utf-8-sig", newline="") as f:
        ref_concepts = list(csv.DictReader(f))
    if len(ref_concepts) != 65:
        raise AssertionError(f"Expected 65 reference concepts, got {len(ref_concepts)}")

    with (RES_ROOT / "stage_a_three_condition_audit.csv").open(encoding="utf-8-sig", newline="") as f:
        ref_chunks = list(csv.DictReader(f))
    if len(ref_chunks) != 35:
        raise AssertionError(f"Expected 35 reference chunks, got {len(ref_chunks)}")

    ref_json = json.loads((RES_ROOT / "stage_a_three_condition_audit.json").read_text(encoding="utf-8"))
    return ref_concepts, ref_chunks, ref_json

def summarize_condition_concepts(rows: list[dict], col: str, denom: int = 65) -> dict:
    """Compute counts and rates from concept rows for one condition column."""
    cnt = Counter(r[col] for r in rows)
    preserved = cnt["Preserved"]
    partial = cnt["Partially_preserved"]
    retained_any = preserved + partial
    omitted = cnt["Omitted"]
    distorted = cnt["Distorted"]
    hallucinated = cnt["Hallucinated"]
    corrupt_total = distorted + hallucinated
    if preserved + partial + omitted + distorted + hallucinated != denom:
        raise AssertionError(f"Status sum mismatch for {col}: {cnt}")
    return {
        "counts": {
            "Preserved": preserved,
            "Partially_preserved": partial,
            "Retained_any_Preserved_or_Partial": retained_any,
            "Omitted": omitted,
            "Distorted": distorted,
            "Hallucinated_replaced": hallucinated,
            "Distorted_or_Hallucinated": corrupt_total,
        },
        "rates_pct": {
            "Preserved_pct": compute_rate(preserved, denom),
            "Partially_preserved_pct": compute_rate(partial, denom),
            "Retained_any_pct": compute_rate(retained_any, denom),
            "Omitted_pct": compute_rate(omitted, denom),
            "Distorted_pct": compute_rate(distorted, denom),
            "Hallucinated_replaced_pct": compute_rate(hallucinated, denom),
            "Distorted_or_Hallucinated_pct": compute_rate(corrupt_total, denom),
        },
    }

def build_deliverables() -> dict:
    """Validate inputs, combine C1-C4 audits, and write all CSV/JSON deliverables."""
    verified = verify_inputs_and_logs()
    ref_concepts, ref_chunks, ref_json = load_existing_three_condition_refs()

    if set(C4_CONCEPT_JUDGMENTS.keys()) != {r["concept_id"] for r in ref_concepts}:
        raise AssertionError("C4_CONCEPT_JUDGMENTS keys do not match exact 65 concept IDs")
    if set(C4_CHUNK_DEFECTS.keys()) != set(range(35)):
        raise AssertionError("C4_CHUNK_DEFECTS must cover chunks 0..34")

    combined_concepts = []
    c4_only_concepts = []
    for r in ref_concepts:
        cid = r["concept_id"]
        c4_st, c4_ev = C4_CONCEPT_JUDGMENTS[cid]
        if c4_st not in ALLOWED_STATUSES:
            raise ValueError(f"{cid}: invalid C4 status {c4_st!r}")
        if not c4_ev.strip():
            raise ValueError(f"{cid}: empty C4 evidence")
        c4_only_concepts.append(
            {
                "concept_id": cid,
                "chunk_index": int(r["chunk_index"]),
                "category": r["category"],
                "concept": r["concept"],
                "asr_provenance_note": r["asr_provenance_note"],
                "c4_status": c4_st,
                "c4_prompt_label": STATUS_PROMPT_LABEL[c4_st],
                "c4_evidence": c4_ev,
            }
        )
        combined_concepts.append(
            {
                "concept_id": cid,
                "chunk_index": int(r["chunk_index"]),
                "category": r["category"],
                "concept": r["concept"],
                "asr_provenance_note": r["asr_provenance_note"],
                "c1_status": r["c1_status"],
                "c1_evidence": r["c1_evidence"],
                "c2_status": r["c2_status"],
                "c2_evidence": r["c2_evidence"],
                "c3_status": r["c3_status"],
                "c3_evidence": r["c3_evidence"],
                "c4_status": c4_st,
                "c4_evidence": c4_ev,
            }
        )

    ref_agg = ref_json["manual_aggregate_comparison"]["conditions"]
    c1_stats = summarize_condition_concepts(combined_concepts, "c1_status")
    c2_stats = summarize_condition_concepts(combined_concepts, "c2_status")
    c3_stats = summarize_condition_concepts(combined_concepts, "c3_status")
    c4_stats = summarize_condition_concepts(combined_concepts, "c4_status")
    if c1_stats["counts"] != ref_agg["Condition_1_flan_t5_base"]["counts"]:
        raise AssertionError("C1 concept counts drifted from reference")
    if c2_stats["counts"] != ref_agg["Condition_2_flan_t5_large"]["counts"]:
        raise AssertionError("C2 concept counts drifted from reference")
    if c3_stats["counts"] != ref_agg["Condition_3_bart_large_cnn"]["counts"]:
        raise AssertionError("C3 concept counts drifted from reference")

    by_chunk_concepts = {}
    for row in combined_concepts:
        by_chunk_concepts.setdefault(row["chunk_index"], []).append(row)

    c4_sum_chunks = verified["summaries"]["C4"]["chunks"]
    c4_audit_by_idx = {x["index"]: x for x in verified["logs"]["C4"]["stages"]["summarise"]["chunk_audit"]}

    c4_only_chunks = []
    combined_chunks = []
    for idx in range(35):
        ref_ch = ref_chunks[idx]
        if int(ref_ch["chunk_index"]) != idx:
            raise AssertionError(f"Ref chunk index mismatch at {idx}")
        c4_ca = c4_audit_by_idx[idx]
        c4_df = C4_CHUNK_DEFECTS[idx]
        chunk_concepts = by_chunk_concepts.get(idx, [])
        c4_statuses = [c["c4_status"] for c in chunk_concepts]
        c4_st_str = "; ".join(f"{c['concept_id']}:{c['c4_status']}" for c in chunk_concepts)
        missing_expl = any(s in ("Omitted", "Partially_preserved", "Distorted", "Hallucinated") for s in c4_statuses)

        c4_chunk_row = {
            "chunk_index": idx,
            "source_words": int(ref_ch["source_words"]),
            "concept_count": len(chunk_concepts),
            "asr_provenance_notes": ref_ch["asr_provenance_notes"],
            "c4_input_tokens_auto": c4_ca["input_tokens"],
            "c4_generated_tokens_auto": c4_ca["generated_new_tokens"],
            "c4_words_auto": c4_ca["notes_words"],
            "c4_eos_auto": c4_ca["ended_with_eos"],
            "c4_hit_cap_auto": c4_ca["hit_max_new_tokens"],
            "c4_forced_cutoff_auto": c4_ca["likely_forced_cutoff"],
            "c4_rep_flag_auto": c4_ca["has_repetition_signal"],
            "c4_short_flag_auto": c4_ca["is_short_collapse_le15w"],
            "c4_missing_punct_auto": c4_ca["missing_terminal_punct"],
            "c4_runtime_sec_auto": c4_ca["runtime_sec"],
            "c4_accurate_count_manual": sum(1 for s in c4_statuses if s == "Preserved"),
            "c4_partial_count_manual": sum(1 for s in c4_statuses if s == "Partially_preserved"),
            "c4_omitted_count_manual": sum(1 for s in c4_statuses if s == "Omitted"),
            "c4_distorted_count_manual": sum(1 for s in c4_statuses if s == "Distorted"),
            "c4_hallucinated_count_manual": sum(1 for s in c4_statuses if s == "Hallucinated"),
            "c4_concept_statuses_manual": c4_st_str,
            "c4_numerical_error_manual": c4_df["numerical_error"],
            "c4_unsupported_claim_manual": c4_df["unsupported_claim"],
            "c4_conceptual_distortion_manual": c4_df["conceptual_distortion"],
            "c4_missing_explanation_manual": missing_expl,
            "c4_lead_bias_truncation_manual": False,
            "c4_error_notes_manual": c4_df["error_notes"],
            "source_text": ref_ch["source_text"],
            "c4_notes": c4_sum_chunks[idx]["notes"],
        }
        c4_only_chunks.append(c4_chunk_row)

        combined_chunks.append(
            {
                "chunk_index": idx,
                "source_words": int(ref_ch["source_words"]),
                "concept_count": int(ref_ch["concept_count"]),
                "asr_provenance_notes": ref_ch["asr_provenance_notes"],
                "c1_words_auto": int(ref_ch["c1_words_auto"]),
                "c1_hit_cap_auto": ref_ch["c1_hit_cap_auto"],
                "c1_concept_statuses_manual": ref_ch["c1_concept_statuses_manual"],
                "c1_hallucination_manual": ref_ch["c1_hallucination_manual"],
                "c2_words_auto": int(ref_ch["c2_words_auto"]),
                "c2_eos_auto": ref_ch["c2_eos_auto"],
                "c2_rep_flag_auto": ref_ch["c2_rep_flag_auto"],
                "c2_concept_statuses_manual": ref_ch["c2_concept_statuses_manual"],
                "c2_hallucination_manual": ref_ch["c2_hallucination_manual"],
                "c3_words_auto": int(ref_ch["c3_words_auto"]),
                "c3_eos_auto": ref_ch["c3_eos_auto"],
                "c3_rep_flag_auto": ref_ch["c3_rep_flag_auto"],
                "c3_concept_statuses_manual": ref_ch["c3_concept_statuses_manual"],
                "c3_hallucination_manual": ref_ch["c3_hallucination_manual"],
                "c3_lead_bias_truncation_manual": ref_ch["c3_lead_bias_truncation_manual"],
                "c4_words_auto": c4_chunk_row["c4_words_auto"],
                "c4_input_tokens_auto": c4_chunk_row["c4_input_tokens_auto"],
                "c4_generated_tokens_auto": c4_chunk_row["c4_generated_tokens_auto"],
                "c4_eos_auto": c4_chunk_row["c4_eos_auto"],
                "c4_hit_cap_auto": c4_chunk_row["c4_hit_cap_auto"],
                "c4_rep_flag_auto": c4_chunk_row["c4_rep_flag_auto"],
                "c4_short_flag_auto": c4_chunk_row["c4_short_flag_auto"],
                "c4_concept_statuses_manual": c4_st_str,
                "c4_numerical_error_manual": c4_df["numerical_error"],
                "c4_unsupported_claim_manual": c4_df["unsupported_claim"],
                "c4_conceptual_distortion_manual": c4_df["conceptual_distortion"],
                "c4_missing_explanation_manual": missing_expl,
                "c4_lead_bias_truncation_manual": False,
                "c4_error_notes_manual": c4_df["error_notes"],
                "source_text": ref_ch["source_text"],
                "c1_notes": ref_ch["c1_notes"],
                "c2_notes": ref_ch["c2_notes"],
                "c3_notes": ref_ch["c3_notes"],
                "c4_notes": c4_sum_chunks[idx]["notes"],
            }
        )

    c1_st = verified["logs"]["C1"]["stages"]["summarise"]
    c2_st = verified["logs"]["C2"]["stages"]["summarise"]
    c3_st = verified["logs"]["C3"]["stages"]["summarise"]
    c4_st = verified["logs"]["C4"]["stages"]["summarise"]
    c1_auto_ref = ref_json["automated_telemetry_summary"]["Condition_1_flan_t5_base"]

    summary_rows = [
        {
            "condition_id": "C1",
            "model_name": "google/flan-t5-base",
            "hardware": "Local CPU (AMD Ryzen 5 4500U, 16 GB RAM)",
            "precision": "float32 (CPU)",
            "decoding": "do_sample=False, num_beams=1, greedy",
            "model_load_sec": "not_logged_separately",
            "inference_runtime_sec": c1_st["runtime_sec"],
            "total_load_plus_inference_sec": c1_st["runtime_sec"],
            "mean_inference_sec_per_chunk": round(c1_st["runtime_sec"] / 35, 3),
            "memory_measured": "not_logged",
            "total_output_words": c1_st["summary_word_count"],
            "input_truncations": 0,
            "max_input_tokens_seen": c1_st["max_input_tokens_seen"],
            "max_input_limit": 512,
            "hit_max_new_tokens_count": c1_auto_ref["hit_max_new_tokens_count"],
            "likely_forced_cutoff_count": 6,
            "natural_eos_count": "not_logged_separately (29 non-cap)",
            "short_collapse_le15w_count": 19,
            "repetition_flagged_count": 9,
            "incomplete_ending_count": "not_logged_separately",
            "concepts_total": 65,
            "preserved_accurate_count": c1_stats["counts"]["Preserved"],
            "preserved_accurate_pct": c1_stats["rates_pct"]["Preserved_pct"],
            "partial_count": c1_stats["counts"]["Partially_preserved"],
            "partial_pct": c1_stats["rates_pct"]["Partially_preserved_pct"],
            "retained_any_count": c1_stats["counts"]["Retained_any_Preserved_or_Partial"],
            "retained_any_pct": c1_stats["rates_pct"]["Retained_any_pct"],
            "omitted_count": c1_stats["counts"]["Omitted"],
            "omitted_pct": c1_stats["rates_pct"]["Omitted_pct"],
            "distorted_count": c1_stats["counts"]["Distorted"],
            "distorted_pct": c1_stats["rates_pct"]["Distorted_pct"],
            "hallucinated_replaced_count": c1_stats["counts"]["Hallucinated_replaced"],
            "hallucinated_replaced_pct": c1_stats["rates_pct"]["Hallucinated_replaced_pct"],
            "total_corrupt_count": c1_stats["counts"]["Distorted_or_Hallucinated"],
            "total_corrupt_pct": c1_stats["rates_pct"]["Distorted_or_Hallucinated_pct"],
            "chunks_with_unsupported_claims": ref_agg["Condition_1_flan_t5_base"]["chunk_level_qualitative_counts"]["hallucination_or_unsupported_claim_chunks_count"],
            "chunks_with_lead_bias_truncation": ref_agg["Condition_1_flan_t5_base"]["chunk_level_qualitative_counts"]["lead_bias_truncation_chunks_count"],
        },
        {
            "condition_id": "C2",
            "model_name": "google/flan-t5-large",
            "hardware": "Local CPU (AMD Ryzen 5 4500U, 16 GB RAM)",
            "precision": "float32 (CPU)",
            "decoding": "do_sample=False, num_beams=2, no_repeat_ngram_size=3",
            "model_load_sec": c2_st["model_load_sec"],
            "inference_runtime_sec": c2_st["runtime_sec"],
            "total_load_plus_inference_sec": round(c2_st["model_load_sec"] + c2_st["runtime_sec"], 2),
            "mean_inference_sec_per_chunk": round(c2_st["runtime_sec"] / 35, 3),
            "memory_measured": f"CPU RSS peak={c2_st['memory_mb']['peak_rss_mb']} MiB (commit peak={c2_st['memory_mb']['peak_commit_mb']} MiB)",
            "total_output_words": c2_st["summary_word_count"],
            "input_truncations": 0,
            "max_input_tokens_seen": c2_st["max_input_tokens_seen"],
            "max_input_limit": 512,
            "hit_max_new_tokens_count": c2_st["hit_max_new_tokens_count"],
            "likely_forced_cutoff_count": c2_st["likely_forced_cutoff_count"],
            "natural_eos_count": sum(1 for x in c2_st["chunk_audit"] if x["ended_with_eos"]),
            "short_collapse_le15w_count": c2_st["short_collapse_count"],
            "repetition_flagged_count": c2_st["repetition_flagged_count"],
            "incomplete_ending_count": c2_st["incomplete_ending_count"],
            "concepts_total": 65,
            "preserved_accurate_count": c2_stats["counts"]["Preserved"],
            "preserved_accurate_pct": c2_stats["rates_pct"]["Preserved_pct"],
            "partial_count": c2_stats["counts"]["Partially_preserved"],
            "partial_pct": c2_stats["rates_pct"]["Partially_preserved_pct"],
            "retained_any_count": c2_stats["counts"]["Retained_any_Preserved_or_Partial"],
            "retained_any_pct": c2_stats["rates_pct"]["Retained_any_pct"],
            "omitted_count": c2_stats["counts"]["Omitted"],
            "omitted_pct": c2_stats["rates_pct"]["Omitted_pct"],
            "distorted_count": c2_stats["counts"]["Distorted"],
            "distorted_pct": c2_stats["rates_pct"]["Distorted_pct"],
            "hallucinated_replaced_count": c2_stats["counts"]["Hallucinated_replaced"],
            "hallucinated_replaced_pct": c2_stats["rates_pct"]["Hallucinated_replaced_pct"],
            "total_corrupt_count": c2_stats["counts"]["Distorted_or_Hallucinated"],
            "total_corrupt_pct": c2_stats["rates_pct"]["Distorted_or_Hallucinated_pct"],
            "chunks_with_unsupported_claims": ref_agg["Condition_2_flan_t5_large"]["chunk_level_qualitative_counts"]["hallucination_or_unsupported_claim_chunks_count"],
            "chunks_with_lead_bias_truncation": ref_agg["Condition_2_flan_t5_large"]["chunk_level_qualitative_counts"]["lead_bias_truncation_chunks_count"],
        },
        {
            "condition_id": "C3",
            "model_name": "facebook/bart-large-cnn",
            "hardware": "Local CPU (AMD Ryzen 5 4500U, 16 GB RAM)",
            "precision": "float32 (CPU)",
            "decoding": "do_sample=False, num_beams=4, min_new_tokens=24, no_repeat_ngram_size=3",
            "model_load_sec": c3_st["model_load_sec"],
            "inference_runtime_sec": c3_st["runtime_sec"],
            "total_load_plus_inference_sec": round(c3_st["model_load_sec"] + c3_st["runtime_sec"], 2),
            "mean_inference_sec_per_chunk": round(c3_st["runtime_sec"] / 35, 3),
            "memory_measured": f"CPU RSS peak={c3_st['memory_mb']['peak_rss_mb']} MiB (commit peak={c3_st['memory_mb']['peak_commit_mb']} MiB)",
            "total_output_words": c3_st["summary_word_count"],
            "input_truncations": 0,
            "max_input_tokens_seen": c3_st["max_input_tokens_seen"],
            "max_input_limit": 1024,
            "hit_max_new_tokens_count": c3_st["hit_max_new_tokens_count"],
            "likely_forced_cutoff_count": c3_st["likely_forced_cutoff_count"],
            "natural_eos_count": sum(1 for x in c3_st["chunk_audit"] if x["ended_with_eos"]),
            "short_collapse_le15w_count": c3_st["short_collapse_count"],
            "repetition_flagged_count": c3_st["repetition_flagged_count"],
            "incomplete_ending_count": c3_st["incomplete_ending_count"],
            "concepts_total": 65,
            "preserved_accurate_count": c3_stats["counts"]["Preserved"],
            "preserved_accurate_pct": c3_stats["rates_pct"]["Preserved_pct"],
            "partial_count": c3_stats["counts"]["Partially_preserved"],
            "partial_pct": c3_stats["rates_pct"]["Partially_preserved_pct"],
            "retained_any_count": c3_stats["counts"]["Retained_any_Preserved_or_Partial"],
            "retained_any_pct": c3_stats["rates_pct"]["Retained_any_pct"],
            "omitted_count": c3_stats["counts"]["Omitted"],
            "omitted_pct": c3_stats["rates_pct"]["Omitted_pct"],
            "distorted_count": c3_stats["counts"]["Distorted"],
            "distorted_pct": c3_stats["rates_pct"]["Distorted_pct"],
            "hallucinated_replaced_count": c3_stats["counts"]["Hallucinated_replaced"],
            "hallucinated_replaced_pct": c3_stats["rates_pct"]["Hallucinated_replaced_pct"],
            "total_corrupt_count": c3_stats["counts"]["Distorted_or_Hallucinated"],
            "total_corrupt_pct": c3_stats["rates_pct"]["Distorted_or_Hallucinated_pct"],
            "chunks_with_unsupported_claims": ref_agg["Condition_3_bart_large_cnn"]["chunk_level_qualitative_counts"]["hallucination_or_unsupported_claim_chunks_count"],
            "chunks_with_lead_bias_truncation": ref_agg["Condition_3_bart_large_cnn"]["chunk_level_qualitative_counts"]["lead_bias_truncation_chunks_count"],
        },
        {
            "condition_id": "C4",
            "model_name": "Qwen/Qwen2.5-1.5B-Instruct",
            "hardware": "Google Colab CUDA (Tesla T4 14.56 GiB VRAM)",
            "precision": "float16 (CUDA)",
            "decoding": "do_sample=False, greedy, max_new_tokens=256, repetition_penalty=1.0",
            "model_load_sec": c4_st["model_load_sec"],
            "inference_runtime_sec": c4_st["runtime_sec"],
            "total_load_plus_inference_sec": round(c4_st["model_load_sec"] + c4_st["runtime_sec"], 2),
            "mean_inference_sec_per_chunk": round(c4_st["runtime_sec"] / 35, 3),
            "memory_measured": f"GPU alloc peak={c4_st['gpu_memory_mb']['peak_allocated_mb']} MiB (reserved peak={c4_st['gpu_memory_mb']['peak_reserved_mb']} MiB; CPU host RAM not logged)",
            "total_output_words": c4_st["summary_word_count"],
            "input_truncations": 0,
            "max_input_tokens_seen": c4_st["max_input_tokens_seen"],
            "max_input_limit": 2048,
            "hit_max_new_tokens_count": c4_st["hit_max_new_tokens_count"],
            "likely_forced_cutoff_count": c4_st["likely_forced_cutoff_count"],
            "natural_eos_count": c4_st["natural_eos_count"],
            "short_collapse_le15w_count": c4_st["short_collapse_count"],
            "repetition_flagged_count": c4_st["repetition_flagged_count"],
            "incomplete_ending_count": c4_st["incomplete_ending_count"],
            "concepts_total": 65,
            "preserved_accurate_count": c4_stats["counts"]["Preserved"],
            "preserved_accurate_pct": c4_stats["rates_pct"]["Preserved_pct"],
            "partial_count": c4_stats["counts"]["Partially_preserved"],
            "partial_pct": c4_stats["rates_pct"]["Partially_preserved_pct"],
            "retained_any_count": c4_stats["counts"]["Retained_any_Preserved_or_Partial"],
            "retained_any_pct": c4_stats["rates_pct"]["Retained_any_pct"],
            "omitted_count": c4_stats["counts"]["Omitted"],
            "omitted_pct": c4_stats["rates_pct"]["Omitted_pct"],
            "distorted_count": c4_stats["counts"]["Distorted"],
            "distorted_pct": c4_stats["rates_pct"]["Distorted_pct"],
            "hallucinated_replaced_count": c4_stats["counts"]["Hallucinated_replaced"],
            "hallucinated_replaced_pct": c4_stats["rates_pct"]["Hallucinated_replaced_pct"],
            "total_corrupt_count": c4_stats["counts"]["Distorted_or_Hallucinated"],
            "total_corrupt_pct": c4_stats["rates_pct"]["Distorted_or_Hallucinated_pct"],
            "chunks_with_unsupported_claims": sum(1 for x in c4_only_chunks if x["c4_unsupported_claim_manual"]),
            "chunks_with_lead_bias_truncation": sum(1 for x in c4_only_chunks if x["c4_lead_bias_truncation_manual"]),
        },
    ]

    def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)

    p_c4_concepts = RES_ROOT / "stage_a_condition4_qwen_concepts.csv"
    p_c4_chunks = RES_ROOT / "stage_a_condition4_qwen_chunks.csv"
    p_4_summary = RES_ROOT / "stage_a_four_condition_summary.csv"
    p_4_concepts = RES_ROOT / "stage_a_four_condition_concepts.csv"
    p_4_chunks = RES_ROOT / "stage_a_four_condition_chunks.csv"
    p_4_json = RES_ROOT / "stage_a_four_condition_audit.json"

    write_csv(p_c4_concepts, c4_only_concepts, list(c4_only_concepts[0].keys()))
    write_csv(p_c4_chunks, c4_only_chunks, list(c4_only_chunks[0].keys()))
    write_csv(p_4_summary, summary_rows, list(summary_rows[0].keys()))
    write_csv(p_4_concepts, combined_concepts, list(combined_concepts[0].keys()))
    write_csv(p_4_chunks, combined_chunks, list(combined_chunks[0].keys()))

    payload = {
        "audit_metadata": {
            "scope_qualification": "Single-lecture Stage A calibration results ONLY (MIT 6.0002 Fall 2016 Lecture 4 — Stochastic Thinking); NOT validated main-study findings.",
            "lecture_id": "6.0002_L04",
            "title": "MIT 6.0002 Fall 2016 Lecture 4 — Stochastic Thinking",
            "source_chunks": 35,
            "tracked_concepts_denominator": 65,
            "inputs_sha256": verified["inputs_sha256"],
            "c1_c3_labels_modified": False,
            "scoring_categories": {
                "Preserved": "Accurate — preserves core technical concept/formula/distinction faithfully.",
                "Partially_preserved": "Partial — preserves core topic/fragment while omitting key parameters, proof, contrast, or caveat.",
                "Omitted": "Omitted — concept absent or replaced by unrelated filler/collapse.",
                "Distorted": "Distorted — alters truth value, numeric value, polarity, or causal relation.",
                "Hallucinated": "Hallucinated/Replaced — replaces concept with fabricated content.",
            },
            "hardware_comparability_limitation": (
                "C1, C2, and C3 executed locally on AMD Ryzen 5 4500U CPU (float32, 16 GB RAM), whereas C4 executed on Google Colab Tesla T4 GPU (CUDA float16) after local CPU execution was halted due to Windows commit limits. Direct wall-clock timing differences confound model efficiency with CPU vs GPU execution."
            ),
        },
        "condition_summary_table": summary_rows,
        "manual_aggregate_comparison": {
            "denominator_total_concepts": 65,
            "denominator_total_chunks": 35,
            "conditions": {
                "Condition_1_flan_t5_base": c1_stats,
                "Condition_2_flan_t5_large": c2_stats,
                "Condition_3_bart_large_cnn": c3_stats,
                "Condition_4_qwen25_1_5b_instruct": {
                    **c4_stats,
                    "chunk_level_qualitative_counts": {
                        "numerical_error_chunks_count": sum(1 for x in c4_only_chunks if x["c4_numerical_error_manual"]),
                        "numerical_error_chunks": [x["chunk_index"] for x in c4_only_chunks if x["c4_numerical_error_manual"]],
                        "unsupported_claim_chunks_count": sum(1 for x in c4_only_chunks if x["c4_unsupported_claim_manual"]),
                        "unsupported_claim_chunks": [x["chunk_index"] for x in c4_only_chunks if x["c4_unsupported_claim_manual"]],
                        "conceptual_distortion_chunks_count": sum(1 for x in c4_only_chunks if x["c4_conceptual_distortion_manual"]),
                        "conceptual_distortion_chunks": [x["chunk_index"] for x in c4_only_chunks if x["c4_conceptual_distortion_manual"]],
                        "missing_explanation_chunks_count": sum(1 for x in c4_only_chunks if x["c4_missing_explanation_manual"]),
                        "lead_bias_truncation_chunks_count": 0,
                    },
                },
            },
        },
        "chunk_17_four_condition_comparison": {
            "chunk_index": 17,
            "source_text": combined_chunks[17]["source_text"],
            "c1_notes": combined_chunks[17]["c1_notes"],
            "c2_notes": combined_chunks[17]["c2_notes"],
            "c3_notes": combined_chunks[17]["c3_notes"],
            "c4_notes": combined_chunks[17]["c4_notes"],
            "concept_statuses": {
                "C17_1": {
                    "C1": next(x["c1_status"] for x in combined_concepts if x["concept_id"] == "C17_1"),
                    "C2": next(x["c2_status"] for x in combined_concepts if x["concept_id"] == "C17_1"),
                    "C3": next(x["c3_status"] for x in combined_concepts if x["concept_id"] == "C17_1"),
                    "C4": next(x["c4_status"] for x in combined_concepts if x["concept_id"] == "C17_1"),
                },
                "C17_2": {
                    "C1": next(x["c1_status"] for x in combined_concepts if x["concept_id"] == "C17_2"),
                    "C2": next(x["c2_status"] for x in combined_concepts if x["concept_id"] == "C17_2"),
                    "C3": next(x["c3_status"] for x in combined_concepts if x["concept_id"] == "C17_2"),
                    "C4": next(x["c4_status"] for x in combined_concepts if x["concept_id"] == "C17_2"),
                },
            },
        },
        "chunks": combined_chunks,
        "concepts": combined_concepts,
    }
    p_4_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "files": [str(p_c4_concepts), str(p_c4_chunks), str(p_4_summary), str(p_4_concepts), str(p_4_chunks), str(p_4_json)],
        "c1_stats": c1_stats,
        "c2_stats": c2_stats,
        "c3_stats": c3_stats,
        "c4_stats": c4_stats,
        "summary_rows": summary_rows,
    }

if __name__ == "__main__":
    out = build_deliverables()
    for p in out["files"]:
        print("WROTE:", p)
    for k in ("c1_stats", "c2_stats", "c3_stats", "c4_stats"):
        print(k, out[k]["counts"], out[k]["rates_pct"])
