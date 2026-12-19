"""Stage B comparative concept-preservation audit (C2 FLAN-T5-large vs C4 Qwen2.5-1.5B-Instruct).

Reuses Stage A audit methodology across the 4 designated Stage B screening
lectures (B1-B4, 112 identical 180-word chunks, 49 pre-locked technical concepts)
without modifying any Stage A, Phase 1, Phase 2 pilot, or main-study data.
"""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import random

STAGE_B_ROOT = Path(r"D:\LexiTrace\StageB")
RES_ROOT = STAGE_B_ROOT / "results"

LECTURES = [
    ("B1", "B1_6.034_L05", "MIT 6.034 F10 L05 — Search: Optimal, Branch and Bound, A*"),
    ("B2", "B2_18.065_L06", "MIT 18.065 S18 L06 — Singular Value Decomposition (SVD)"),
    ("B3", "B3_RES.6-008_L10", "MIT RES.6-008 S11 L10 — Circular Convolution"),
    ("B4", "B4_8.04_L01", "MIT 8.04 S16 L01 Pt 1 — Quantum mechanics framework & linearity"),
]

ALLOWED_STATUSES = [
    "Preserved",
    "Partially_preserved",
    "Omitted",
    "Distorted",
    "Unsupported",
]

STATUS_DISPLAY = {
    "Preserved": "Accurately preserved",
    "Partially_preserved": "Partially preserved",
    "Omitted": "Omitted",
    "Distorted": "Distorted",
    "Unsupported": "Unsupported/hallucinated",
}

def item(
    cid: str,
    lid: str,
    chunk: int,
    cat: str,
    concept: str,
    src_ev: str,
    asr_flag: str,
    c2: tuple[str, bool, str],
    c4: tuple[str, bool, str],
) -> dict:
    """Build and validate a single locked-concept audit record."""
    for cond, (st, num_err, ev) in (("C2", c2), ("C4", c4)):
        if st not in ALLOWED_STATUSES:
            raise ValueError(f"{cid} {cond}: invalid status {st!r}")
        if not isinstance(num_err, bool):
            raise ValueError(f"{cid} {cond}: numerical_error must be bool")
        if not ev.strip():
            raise ValueError(f"{cid} {cond}: empty evidence")
    return {
        "concept_id": cid,
        "lecture_id": lid,
        "chunk_index": chunk,
        "category": cat,
        "concept": concept,
        "source_evidence": src_ev,
        "asr_provenance_flag": asr_flag,
        "c2_status": c2[0],
        "c2_status_display": STATUS_DISPLAY[c2[0]],
        "c2_numerical_error": c2[1],
        "c2_evidence": c2[2],
        "c4_status": c4[0],
        "c4_status_display": STATUS_DISPLAY[c4[0]],
        "c4_numerical_error": c4[1],
        "c4_evidence": c4[2],
    }

CONCEPTS = [
    item(
        "B1_C01", "B1", 2, "Definition",
        "Search is about choice rather than maps (maps are visual aids for algorithm concepts)",
        "Tanya, is search about maps? No, it's about what starts with a c... choice. So we're talking about choice, not about maps.",
        "Clean ASR",
        ("Partially_preserved", False, "States 'we're going to look at search and choice' using Cambridge example, omitting not-maps/visual-aid point."),
        ("Omitted", False, "Mentions classroom examples and AI best-path skill, omitting choice-vs-maps definition completely."),
    ),
    item(
        "B1_C02", "B1", 3, "Definition",
        "Heuristic distance is straight-line ('as the crow flies') distance ignoring roads, and closeness can lead to dead ends (node e)",
        "heuristic distance... distance as the crow would fly between two places, even though there's no road... being at node e... is a dead end.",
        "Clean ASR",
        ("Partially_preserved", False, "Retains 'get yourself into a place that's close, where the crow flies', omitting 'heuristic distance' label and dead-end hazard."),
        ("Preserved", False, "Defines heuristic distance as 'crow would fly... ignoring actual road distances' and warns closeness 'can sometimes lead to dead ends'."),
    ),
    item(
        "B1_C03", "B1", 7, "Distinction",
        "Optimal search tracks accumulated path length traveled so far (opposite of remaining heuristic distance to goal)",
        "accumulated path length that we've traveled so far... not considering how far we've got to go. We're only thinking about how far we've gone so far.",
        "Clean ASR",
        ("Omitted", False, "Echoes 'extend the one that has the shorter length' (with spurious 's, b, a, d'), omitting accumulated-vs-remaining contrast."),
        ("Preserved", False, "Explicitly records 'Accumulated path length: s, a, b = 7' and 'Current focus: path length traveled so far, not distance to goal.'"),
    ),
    item(
        "B1_C04", "B1", 12, "Condition",
        "Non-negative link weights guarantee shortest path (zero-length links allow tied shortest paths)",
        "there might be others if there are zero length links. As long as there are non-negative links, we're safe, we've got a shortest path.",
        "Clean ASR",
        ("Preserved", False, "Retains exact condition: 'there might be others if there are zero length links. As long as there are non-negative links, we're safe.'"),
        ("Distorted", False, "Reverses condition into 'There are no zero distance links, so the algorithm guarantees finding the shortest path' and calls B->C->E shortest."),
    ),
    item(
        "B1_C05", "B1", 14, "Algorithm",
        "Branch and Bound loop: sort queue by path length, stop when first path reaches goal, otherwise extend first path and re-sort",
        "sorted our queue by path length... if the first path is a path to the goal, we're done... extend first path... put all those extensions back on the queue... sort them.",
        "Clean ASR",
        ("Partially_preserved", False, "Captures queue check, termination on winner, and extend/loop back; omits sorting queue by path length."),
        ("Preserved", False, "Accurately captures queue sorting by path length, stopping when first element reaches goal, extending, and repeating."),
    ),
    item(
        "B1_C06", "B1", 16, "Distinction",
        "Optimal search requires an extended list (tracking already-extended nodes); an enqueued list fails",
        "Only extended works this time... enqueued idea doesn't work at all for these optimal paths... extend the first path if not already extended.",
        "Clean ASR (minor ASR stutter 'anything we extend is a short')",
        ("Partially_preserved", False, "Retains 'enqueued idea doesn't work... extend the first path if not already extended', though omits explicit 'extended list' term."),
        ("Distorted", False, "Misinterprets ASR fragment as 'only short-time extensions are considered', losing the enqueued-vs-extended list contrast."),
    ),
    item(
        "B1_C07", "B1", 19, "Numerical_Trace",
        "Adding an extended list prunes redundant paths, cutting Cambridge extensions from 835 down to 38",
        "number of extensions was 835... Instead of 835 extensions, it only did 38.",
        "Clean ASR",
        ("Partially_preserved", False, "Retains 835 baseline and extended-list pruning rationale, omitting the 38-extension reduction outcome."),
        ("Preserved", False, "Cleanly records: 'The number of extensions was 835 initially, but with an extended list, it only took 38 extensions.'"),
    ),
    item(
        "B1_C08", "B1", 21, "Principle",
        "Lower bound on goal path length equals accumulated distance so far plus straight-line (airline) remaining distance",
        "can't have a path that's shorter than the airline distance... using the accumulated distance plus the airline distance. To give us a kind of lower bound",
        "Clean ASR",
        ("Preserved", False, "Retains airline constraint (length 6) and 'accumulated distance plus the airlines distance. To give us the lower bound.'"),
        ("Distorted", False, "Outputs circular 'shortest path from s to b is from s to b... due to the airline distance constraint', omitting accumulated+airline lower bound."),
    ),
    item(
        "B1_C09", "B1", 25, "Definition",
        "Admissible heuristic guarantees estimate <= actual remaining distance; yields 70 extensions alone vs 38 for extended list in Case 1",
        "number of extensions is 70... if the heuristic estimate is guaranteed to be less than the actual distance, that's called an immiscible heuristic.",
        "ASR_VERIFICATION_REQUIRED: Whisper transcribed 'immiscible heuristic' for 'admissible heuristic' (Ch 25-29)",
        ("Omitted", False, "States only 'lecture on heuristics. It's a discussion of a lower bound on the airline distance', dropping definition and 70 vs 38 counts."),
        ("Omitted", False, "States only 'extended list is more useful than using a lower bound heuristic', dropping admissibility definition and 70 count."),
    ),
    item(
        "B1_C10", "B1", 28, "Algorithm",
        "A* combines Branch and Bound + extended list + admissible heuristic (27 extensions in Case 1; 6 in Case 2)",
        "a star is just... Branch and bound, plus an extended list, plus an immiscible heuristic... number of extensions is 27... stick the thing in the center... Boom, six.",
        "ASR_VERIFICATION_REQUIRED: Whisper transcribed 'immiscible heuristic'",
        ("Preserved", False, "Retains A* = Branch and Bound + extended list + heuristic [echoing ASR 'immiscible'], plus Case 1 (27) and Case 2 (6)."),
        ("Distorted", False, "Gives A* formula and 27 extensions, then falsely claims 'extended list did not help' on Case 1's 27 result (conflating Case 2's 6-extension scenario)."),
    ),
    item(
        "B1_C11", "B1", 29, "Algorithmic_Optimization",
        "A* tracks accumulated distance + admissible heuristic using minimum tracking rather than full sort; non-map graphs trigger traps",
        "sort by... Accumulated distance plus admissible heuristic... Sort's expensive... keep track of what's the minimum... immiscibility... leads to certain screw cases",
        "ASR_VERIFICATION_REQUIRED: Whisper 'immiscibility' for admissibility",
        ("Partially_preserved", False, "Retains unnecessary sort and tracking minimum; drops 'accumulated distance +' before admissible heuristic and omits trap caveat."),
        ("Partially_preserved", False, "Retains f = accumulated distance + admissible heuristic, avoiding full sort, and issue warning, omitting explicit minimum-tracking step."),
    ),
    item(
        "B1_C12", "B1", 31, "Numerical_Trace",
        "Non-Euclidean A* trap: S->A has g=1, h=100 (f=101) while S->B has g=1, h=0 (f=1), expanding B first",
        "estimated distance to the goal of 100... actual distance is 1, plus an estimate... 100 plus 100. That's equal to 101. If we go to B instead, actual distance is 1, plus... 0. So that's equal to 1.",
        "ASR_VERIFICATION_REQUIRED: numeric slip '100 plus 100. That's equal to 101' for 1 + 100 = 101",
        ("Omitted", False, "Outputs only '0 is always an underestimate... Is that 100 OK?', omitting both f=101 and f=1 path evaluations."),
        ("Partially_preserved", False, "Notes h=100, actual 101, and h=0 underestimate, omitting S->A (f=101) vs S->B (f=1) comparison."),
    ),
    item(
        "B1_C13", "B1", 35, "Definition_Condition",
        "Consistency condition |h(x) - h(y)| <= actual(x, y): fails for |100 - 0| = 100 > 2; fixed by h = 2",
        "distance between x and the goal minus the distance between some other node in the goal y... <= actual distance between x and y... 100 > 2... estimate... were 2",
        "Clean ASR",
        ("Distorted", False, "Corrupts triangle inequality to 'distance from some other node in the goal to y', and drops |100-0|=100 > 2 check and h=2 fix."),
        ("Partially_preserved", False, "Correctly distinguishes admissible-but-inconsistent from h=2 consistent fix, omitting |h(x)-h(y)| <= actual(x,y) formula and 100 > 2 check."),
    ),

    item(
        "B2_C01", "B2", 0, "Problem_Motivation",
        "Rectangular m x n matrix fails Ax = lambda*x (maps n-D to m-D), motivating SVD beyond eigenvalues",
        "A now is usually rectangular... multiply A times a vector x in n dimensions, out will come something in m dimensions... Ax equal lambda x is not even possible",
        "Clean ASR",
        ("Preserved", False, "Retains rectangular matrix limitation, n-to-m dimension mismatch, and impossibility of Ax = lambda*x."),
        ("Partially_preserved", False, "States eigenvalues/vectors do not apply to rectangular matrices, omitting n->m dimension-mismatch cause."),
    ),
    item(
        "B2_C02", "B2", 2, "Equation_Definition",
        "Any matrix factors as A = U Sigma V^T (diagonal positive/zero singular values Sigma), analyzed via A^T A (n x n)",
        "factored into u times sigma times v transpose... diagonal matrix... positive, or 0... key to the math, is A transpose A... m by n... n by m... n by n.",
        "Clean ASR",
        ("Partially_preserved", False, "Retains A = U Sigma V^T parallel to spectral theorem, omitting positive/zero diagonal Sigma and A^T A (n x n)."),
        ("Partially_preserved", False, "Retains U Sigma V^T and diagonal singular values, omits n x n size of A^T A and labels A^T A 'symmetric' ahead of Ch 03."),
    ),
    item(
        "B2_C03", "B2", 3, "Theorem_Properties",
        "A^T A is square, symmetric, and positive semidefinite (eigenvalues >= 0), giving orthogonal eigenvectors V and real square roots",
        "A transpose A... Symmetric... square... positive definite. Its eigenvalues are greater or equal 0... V lambda V transpose... eigenvectors... orthogonal.",
        "Clean ASR",
        ("Partially_preserved", False, "Retains positive definite, eigenvalues >= 0, and square roots, omitting symmetric property and orthogonal eigenvectors V."),
        ("Distorted", False, "Retains symmetric/square/eigenvalues>=0/orthogonal eigenvectors, then fabricates mathematically invalid 'Eigenvectors are positive definite.'"),
    ),
    item(
        "B2_C04", "B2", 4, "Comparison",
        "A A^T (m x m) differs in dimension from A^T A (n x n) yet shares the same non-zero eigenvalues (zero-padded) and gives U",
        "A A transpose... M by N times N by M... M by M. Different shape... other eigenvectors, U... non-zero eigenvalues are the same.",
        "Clean ASR",
        ("Partially_preserved", False, "Retains same non-zero eigenvalues and zero padding, omitting m x m dimension, explicit A^T A comparison, and eigenvectors U."),
        ("Distorted", True, "Mathematical corruption: states 'shape of A^T is M x M with the same eigenvalues as A' (replaces A A^T with A^T and A^T A with A)."),
    ),
    item(
        "B2_C05", "B2", 5, "Equation",
        "Vector SVD form: A v_i = sigma_i u_i (i = 1..r, rank r) replaces Ax = lambda*x for orthogonal singular vector pairs",
        "AV is sigma, the new singular value, times U. That's the first guy... rth guy. I'll stop at r, the rank... takes the place of AX equal lambda X.",
        "Clean ASR",
        ("Distorted", False, "Reverses roles ('we want A, vectors U, so that when I multiply by V') and drops A v_i = sigma_i u_i completely."),
        ("Omitted", False, "Outputs generic 'A = U Sigma V^T' boilerplate instead of vector equation A v_i = sigma_i u_i and rank r."),
    ),
    item(
        "B2_C06", "B2", 9, "Proof_Derivation",
        "A^T A = V Sigma^T U^T U Sigma V^T simplifies via U^T U = I to V (Sigma^T Sigma) V^T, proving V = eigenvectors of A^T A",
        "U transpose U is the identity... V sigma transpose sigma... V transpose... symmetric and even positive definite. So we know the V's are the eigenvectors of A transpose A.",
        "Clean ASR",
        ("Partially_preserved", False, "Notes A^T A matches symmetric positive-definite form, omitting U^T U = I simplification and ending 'What are the V's of? V.'"),
        ("Distorted", True, "Math error: asserts 'A^T A, which is a diagonal matrix. This diagonal matrix is formed by the eigenvalues of A, and... V are the corresponding eigenvectors.'"),
    ),
    item(
        "B2_C07", "B2", 15, "Proof_Verification",
        "Setting u_i = A v_i / sigma_i guarantees u_1^T u_2 = (v_1^T A^T A v_2)/(sigma_1 sigma_2) = 0 via A^T A v_2 = sigma_2^2 v_2",
        "v1 transpose A transpose, right, times Av2... v2 is an eigenvector of A transpose A... sigma 2 squared times v2... divided by sigma 1 sigma 2... That's 0.",
        "Clean ASR (brief 'sigma 2 transpose' self-correction)",
        ("Omitted", False, "Emits single truncated sentence 'The denominator is v1 transpose A transposer times Av2', losing denominator/numerator distinction and proof."),
        ("Partially_preserved", False, "States orthogonal result is 0 using transpose eigenvalues, omitting u_i = A v_i / sigma_i and A^T A v_2 = sigma_2^2 v_2 algebra."),
    ),
    item(
        "B2_C08", "B2", 17, "Numerical_Engineering_Caveat",
        "Explicitly forming A^T A in numerical SVD computation (e.g., 5,000 x 10,000) is expensive and squares condition number / round-off",
        "matrix A, say, 5,000 by 10,000... multiply these two together? It's very big, very expensive... round off... condition number gets squared.",
        "Clean ASR",
        ("Partially_preserved", False, "Retains 5,000x10,000 example, cost, and round-off hazard, omitting 'condition number gets squared'."),
        ("Preserved", False, "Captures cost, round-off error vulnerability, and condition-number impact (softens 'squared' to 'increases')."),
    ),
    item(
        "B2_C09", "B2", 20, "Geometric_Interpretation",
        "SVD acts geometrically as rotation (V^T) -> stretch (Sigma) -> rotation (U), with U = V iff A is symmetric positive definite",
        "factors into a rotation times a stretch times a different rotation... u's would be the same as the v's when the matrix is symmetric. And... positive definite.",
        "Clean ASR",
        ("Preserved", False, "Preserves rotation-stretch-rotation AND exact symmetric positive-definite condition for U = V."),
        ("Partially_preserved", False, "Preserves rotation-stretch-another-rotation, blurs U = V equality into 'u's and v's are related by symmetric and positive definite'."),
    ),
    item(
        "B2_C10", "B2", 22, "Numerical_Parameter_Count",
        "2 x 2 parameter accounting: 1 angle (theta in V^T) + 2 singular-value stretches (Sigma) + 1 rotation (U) = 4 (matching a, b, c, d)",
        "two guys to tell the stretchings... 1 parameter... theta... one more to tell the rotation from u, adding up to 4... match up with... a, b, c, d.",
        "Clean ASR",
        ("Preserved", False, "Accurately retains theta (1) + 2 stretchings + 1 U rotation = 4 matching a, b, c, d."),
        ("Distorted", True, "Numerical counting error: claims 'two eigenvalues and one parameter (theta) for a 2x2 rotation, totaling four numbers' (2+1 != 4; drops U rotation & confuses singular values/eigenvalues)."),
    ),
    item(
        "B2_C11", "B2", 25, "Numerical_Property",
        "For square A ([3,4; 0,5]), |det(orthogonal)| = 1 implies sigma_1 * sigma_2 = lambda_1 * lambda_2 = det(A) = 15",
        "matrix 3, 4, 0, 5... orthogonal matrix, the determinant is 1... product of the sigmas is also the determinant... product... will be 15.",
        "ASR_VERIFICATION_REQUIRED: Ch 25-26 phrasing 'sigma 1 smaller than lambda 1' / 'outside them'",
        ("Distorted", True, "Garbles determinant text ('determinante... derivant'), omits eigenvalue-product equality, and corrupts 'sigma 1 < lambda 1' to 'lambda 1 is smaller than lambd a 1'."),
        ("Partially_preserved", False, "Retains orthogonal det = 1 and product of singular values = det = 15, omits matrix [3,4; 0,5] and lambda product equality (echoes sigma 1 < lambda 1)."),
    ),
    item(
        "B2_C12", "B2", 27, "Comparison",
        "Economy SVD uses r non-zero singular values (m x r, r x r, r x n) vs full SVD padded with zeros/null-space (m x m, m x n, n x n)",
        "smaller one, m by r... r by r... r by n... only using the r non-0's... fill out to get... m by m... n by n... sigma... m by n... all 0's, accounting for null space.",
        "Clean ASR",
        ("Distorted", True, "Corrupts economy SVD dimensions to 'smaller one, m by m. This would be r by r. And this would also be n by n'."),
        ("Distorted", True, "Confuses both variants: states 'smaller SVD (m by r) has non-zero elements, and the larger SVD (r by r) has all zeros'."),
    ),
    item(
        "B2_C13", "B2", 30, "Factorization",
        "Polar decomposition A = S Q derived via inserting U^T U = I into SVD: S = U Sigma U^T (symmetric), Q = U V^T (orthogonal)",
        "u sigma. u transpose u is the identity... v transpose... That's an s. That's a symmetric matrix. And... q has to be. It's here.",
        "Clean ASR",
        ("Partially_preserved", False, "Retains U^T U = I, U Sigma U^T polar decomposition, and q, omitting explicit A = S Q, Q = U V^T, and symmetric/orthogonal properties."),
        ("Omitted", False, "Outputs generic statement mentioning S and Q without U^T U = I insertion, formulas, or derivation."),
    ),
    item(
        "B2_C14", "B2", 33, "Data_Science_Application",
        "Leading rank-1 principal component u_1 sigma_1 v_1^T is driven by the largest singular value sigma_1",
        "Which is the most important number? Sigma 1... u 1 sigma 1 v 1 transpose... top principal part... biggest rank one part of the matrix",
        "Clean ASR",
        ("Partially_preserved", False, "Keeps u 1 sigma 1 v 1 transpose and 'leading part of A', conflates matrix outer product with 'most important number' and omits principal component."),
        ("Partially_preserved", False, "Identifies Sigma 1 as largest singular value and top principal component, omitting rank-1 matrix outer product u_1 sigma_1 v_1^T."),
    ),

    item(
        "B3_C01", "B3", 1, "Core_Problem",
        "Multiplying DFTs and taking IDFT computes circular (not linear) convolution; DFT filtering must adapt circular to linear convolution",
        "computing discrete Fourier transforms, multiplying those together, and then computing the inverse... doesn't give us a linear convolution. It gives us a circular convolution.",
        "Clean ASR",
        ("Preserved", False, "Retains DFT-product -> circular-not-linear causal problem and filter adaptation goal (minor typo 'discrete FFT')."),
        ("Partially_preserved", False, "States lecture focuses on implementing linear via circular convolution, omitting DFT-multiplication cause."),
    ),
    item(
        "B3_C02", "B3", 2, "Definition_Notation",
        "N-point circular convolution = periodic convolution of period-N periodic extensions (x1((m))_N / x1_tilde(m)), extracting one N-point period",
        "periodic convolution of two periodic sequences... generated from these finite sequences... period of capital N... extracting one endpoint period... double parentheses... modulo capital N.",
        "ASR_VERIFICATION_REQUIRED: Whisper transcribed 'endpoint' for 'N-point' (Ch 02, 11, 13, 14, 17)",
        ("Partially_preserved", False, "Retains N-circle notation and periodic convolution of finite-sequence extensions, omits period extraction and modulo-N notation (echoes 'endpoint')."),
        ("Distorted", False, "Confuses periodic extension identity: writes 'x_1(m) or x_1(n) is generated from x_1(m) by taking the argument modulo N' instead of x1_tilde."),
    ),
    item(
        "B3_C03", "B3", 5, "Geometric_Mechanism",
        "Circular convolution visualized by wrapping x1(n) and x2(-n) around concentric cylinders rotated, multiplied, and summed",
        "sequences as being wrapped around a cylinder, x1 of n wrapped around a cylinder, x2 of minus n... one cylinder put inside the other... cylinders are turned... multiplied... added",
        "Clean ASR",
        ("Omitted", False, "Outputs only n = 1 unity sum remark, omitting concentric-cylinder wrap-around picture completely."),
        ("Preserved", False, "Accurately captures sequences wrapped around a cylinder, successive values multiplied and summed around the cylinder."),
    ),
    item(
        "B3_C04", "B3", 7, "System_Cascade",
        "Cascade realization: convolve x2(n) with N-spaced pulse train p_N(n) -> periodic x2_tilde(n), linearly convolve with x1(n), extract one period",
        "pulse train... spacing of capital N... x2 of n repeated at intervals of capital N, but that's x2 tilde of n... input to a system whose unit sample response is x1 of n... extract one period",
        "Clean ASR",
        ("Omitted", False, "Fragments to 'Using that as the input... output is the periodic', losing pulse train, x2_tilde(n), and period extraction."),
        ("Partially_preserved", False, "Captures pulse train -> x2_tilde(n) -> convolution with x1(n) -> one-period extraction accurately (minor label 'periodic function x_2(n)' slip)."),
    ),
    item(
        "B3_C05", "B3", 9, "Cascade_Reordering",
        "Commuting LSI cascade places pulse train p_N(n) at end: circular convolution = (x1 * x2 linear convolution) convolved with p_N(n), extract 1 period",
        "interchange the order of these systems... pulse train... at the end... first forming the linear convolution of x1 and x2... convolved with a pulse train, one period extracted",
        "Clean ASR",
        ("Partially_preserved", False, "Retains linear convolution convolved with pulse train + one period extracted, omits cascade commutation step."),
        ("Partially_preserved", False, "Retains cascade order interchange and linear convolution followed by pulse train excitation, omits extracting one period."),
    ),
    item(
        "B3_C06", "B3", 10, "Core_Theorem",
        "Circular convolution equals linear convolution plus aliasing (interference among period-N shifted replicas when linear length > N)",
        "circular convolution equals linear convolution plus aliasing... linear convolution... longer than capital N... repeated... spacing of capital N... interference",
        "Clean ASR",
        ("Preserved", False, "Retains aliasing = interference between successive linear-convolution replicas (only softens final phrase)."),
        ("Partially_preserved", False, "Captures exact rule 'linear convolution plus aliasing', omitting why aliasing occurs (overlapping replicas when length > N)."),
    ),
    item(
        "B3_C07", "B3", 13, "Numerical_Example",
        "6-point boxcar self-convolution (N = 6): triangles spaced by 6 overlap and sum to constant 1 across 6 points (1..6)",
        "overlap these triangles by a spacing of 6... always add up to 1... constant from minus infinity to plus infinity... extract... six points of this sequence, 1, 2, 3, 4, 5, 6.",
        "ASR_VERIFICATION_REQUIRED: 'endpoint' for 'N-point'",
        ("Preserved", False, "Retains spacing of 6, triangle overlap summing to 1, constant -inf..+inf, and extracting 6 points."),
        ("Distorted", True, "Numeric distortion: omits triangles summing to constant 1 and turns point labels '1, 2, 3, 4, 5, 6' into extracted output values ('endpoint is extracted as 1, 2, 3, 4, 5, 6')."),
    ),
    item(
        "B3_C08", "B3", 16, "Zero_Overlap_Example",
        "2N-point circular convolution spaces replicas by 2N so there is no interference and circular output matches linear convolution",
        "extract a period from 0 to 2 capital N minus 1... 2n point circular convolution... came out looking like the linear convolution... spacing... large enough so that there was no interference",
        "Clean ASR",
        ("Preserved", False, "Retains 0..2N-1 extraction, 2n-point circular matching linear convolution, and no-interference pulse-train spacing."),
        ("Preserved", False, "Retains 0..2N-1 extraction and 2n-point circular matching linear convolution due to pulse-train spacing (minor omit of explicit 'no interference')."),
    ),
    item(
        "B3_C09", "B3", 17, "Formula_Rule",
        "Lengths N and M yield linear convolution <= N + M - 1 points; zero-padding to >= N + M - 1 lets circular convolution compute linear convolution",
        "sequence of length capital N and... capital M... linear convolution... equal to N plus M minus 1 points... padding with zeros",
        "ASR_VERIFICATION_REQUIRED: ASR has 'shorter than the length capital N or equal to N+M-1' and 'endpoint'",
        ("Omitted", False, "Outputs only generic 'circular convolution will end up corresponding to a linear convolution', dropping N+M-1 bound and zero-padding."),
        ("Partially_preserved", False, "Retains N + M - 1 bound (propagating ASR 'shorter than N') and zero-padding, misinterpreting ASR 'endpoint' as 'endpoints as part of the convolution'."),
    ),
    item(
        "B3_C10", "B3", 25, "Practical_Limitation",
        "Streaming/long signals (e.g., Beethoven at 10-20 kHz) forbid buffering whole input or astronomical DFTs -> solved by sectioning into length-L blocks",
        "Beethoven's symphonies... 10 kilohertz or 20 kilohertz... DFT that's astronomical in length... avoids... having to buffer the entire input... sectioning... length capital L",
        "Clean ASR",
        ("Omitted", False, "Notes sectioning avoids buffering entire input, omitting long-DFT/streaming motivation and length-L blocks."),
        ("Partially_preserved", False, "Captures sectioning into length L to avoid long-DFT cost, omitting input-buffering issue and streaming audio example."),
    ),
    item(
        "B3_C11", "B3", 28, "Algorithm_Overlap_Add",
        "Length-L section * length-M filter produces length L + M - 1 output with M - 1 tail overlap into next section",
        "sections of length l... unit sample response of length m... length of the convolution will be l plus m minus 1... tail... overlaps into the first m minus 1 points",
        "Clean ASR",
        ("Partially_preserved", False, "Retains l + m - 1 convolution length and tail overlapping next section's start, omitting explicit M - 1 overlap size."),
        ("Partially_preserved", False, "Retains l + m - 1 convolution length and tail-to-beginning overlap, omitting M - 1 overlap size and filter length M."),
    ),
    item(
        "B3_C12", "B3", 29, "Comparison",
        "Overlap-Add (sum overlapping linear-convolution tails) vs Overlap-Save (circular-convolve sections directly and discard aliased points)",
        "overlap-add method... overlap the outputs and then add these together... overlap-save method... circular convolution of the sections... discard the points",
        "Clean ASR",
        ("Partially_preserved", False, "Accurately defines overlap-add method, omitting overlap-save method completely."),
        ("Omitted", False, "Outputs generic circular-implements-linear filter summary, omitting both overlap-add and overlap-save completely."),
    ),

    item(
        "B4_C01", "B4", 0, "Historical_Anchor",
        "QM equations formulated ~1925 by Schrodinger & Heisenberg (2025 centenary vs 2016 general relativity centenary); Planck roots",
        "celebrating 2016... centenary of general relativity... centenary of quantum mechanics... 2025. Because in 1925, Schrodinger and Heisenberg... wrote down the equations",
        "Clean ASR",
        ("Omitted", False, "Copies only course introduction remarks, omitting 1925, 2025, 2016, Schrodinger, Heisenberg, and Planck."),
        ("Partially_preserved", False, "Retains 100-year age and 2025 centenary, omitting 1925 creation date, Schrodinger, Heisenberg, 2016 GR comparison, and Planck."),
    ),
    item(
        "B4_C02", "B4", 1, "Definition_Hierarchy",
        "Quantum mechanics is a framework replacing classical physics, instantiated across domains (QED, QCD, quantum optics)",
        "framework to do physics... quantum physics has replaced classical physics... conceptually very different... QED [quantum electrodynamics]... quantum chromodynamics... quantum optics",
        "Clean ASR",
        ("Partially_preserved", False, "Retains framework replacing classical physics, omitting conceptual-difference point and QED/QCD/quantum optics examples."),
        ("Partially_preserved", False, "Retains framework replacing classical physics, conceptual difference, and physical applications, omitting QED/QCD/quantum optics examples."),
    ),
    item(
        "B4_C03", "B4", 2, "Course_Agenda",
        "Five core QM themes covered: linearity, complex numbers, determinism laws, superposition, and entanglement (plus string theory note)",
        "five topics. One, the linearity... Two, the necessity of complex numbers. Three, the laws of determinism. Four, the unusual features of superposition. And finally, what is entanglement?",
        "Clean ASR",
        ("Omitted", False, "Mentions only linearity and dynamical variables, omitting remaining 4 topics."),
        ("Omitted", False, "3w short collapse ('Quantum mechanics is linear') omits all other 4 topics and string theory."),
    ),
    item(
        "B4_C04", "B4", 3, "Definition_Example",
        "Theories define dynamical variables and equations of motion (EOM); Maxwell's electromagnetism is linear (plane waves superpose cleanly)",
        "equations of motion, EOM... dynamical variables... Maxwell's theory of electromagnetism is a linear theory... two plane waves propagating simultaneously... without affecting each other",
        "Clean ASR",
        ("Distorted", False, "Corrupts linearity definition ('Linearity is a theory of electromagnetism'), omits EOM and dynamical variables while keeping plane waves."),
        ("Preserved", False, "Retains dynamical variables, EOM, and Maxwell's linear theory allowing combined solutions without altering them (minor omission of plane-wave wording)."),
    ),
    item(
        "B4_C05", "B4", 4, "Practical_Consequence",
        "EM superposition allows millions of non-interfering concurrent signals/calls; introduces Maxwell fields E, B, rho, J",
        "millions of phone calls go simultaneously without affecting each other... transatlantic cable... superposition... electric field, a magnetic field, a charge density, and a current density",
        "Clean ASR",
        ("Distorted", False, "11w tautology ('Linearity implies that the solution is a solution of Maxwell's equations') omits superposition & field variables."),
        ("Omitted", False, "13w dangling colon fragment ('Linearity implies that the following:') omits superposition applications & field variables completely."),
    ),
    item(
        "B4_C06", "B4", 5, "Mathematical_Definition",
        "Linearity in Maxwell equations means scaling a solution by real alpha (alpha*E, alpha*B, alpha*rho, alpha*J) and summing two solutions stay solutions",
        "multiply this by alpha... alpha being a real number. And this is still a solution... sum e1 plus e2, b1 plus b2, rho1 plus rho2, and j1 plus j2 is also a solution",
        "Clean ASR (minor ASR stutter 'rho1, j1. Rho2, j2')",
        ("Partially_preserved", False, "States adding two solutions and scaling one by a number, omitting explicit E, B, rho, J fields and real alpha constraint."),
        ("Preserved", False, "Preserves scaling E, B, rho, J by constant alpha AND summing two solutions (minor omission of explicit real-number caveat for alpha)."),
    ),
    item(
        "B4_C07", "B4", 6, "Schematic_Notation",
        "Linear equation written schematically as L u = 0 (u unknown, L linear operator), generalizing to L1, L2 and unknowns u, v, w",
        "l u equal 0. Where u is your unknown, and l is what is called the linear operator... l1... l2... l on uvw equals 0",
        "Clean ASR",
        ("Partially_preserved", False, "Retains 'l on uvw equals 0', u unknown, and L linear operator, omitting schematic L u = 0 and L1, L2 generalization."),
        ("Unsupported", False, "Retains l(u) = 0, u, and linear operator l, **but fabricates external algebra rule** ('unknown variable appears to the first power and is not multiplied by any other variable')."),
    ),
    item(
        "B4_C08", "B4", 7, "Operator_Axioms",
        "Linear operator axioms L(a*u) = a*L(u) and L(u1 + u2) = L(u1) + L(u2), implying L(alpha*u1 + beta*u2) = alpha*L(u1) + beta*L(u2)",
        "l on a times u... equal to a lu. And l. On u1 plus u2... equal to lu1 plus lu2... l on alpha u1 plus beta u2... alpha l of u1 plus beta l of u2",
        "Clean ASR",
        ("Distorted", True, "Severe equation corruption: writes L(u1+u2) = 'alpha l1 + beta l2' and 'alpha alpha of u1 + beta beta of U2'."),
        ("Distorted", False, "Inverts variable role ('involves an unknown l that can be any value' — L is the operator, u is unknown!) and omits alpha*u1 + beta*u2 combination, though axioms are correct."),
    ),
    item(
        "B4_C09", "B4", 8, "Worked_Example",
        "Differential equation du/dt + (1/tau)*u = 0 written as L u = 0 by defining linear operator L = d/dt + 1/tau",
        "du dt plus 1 over tau u equals 0... taking l on u to be defined to be du dt plus 1 over tau u... write it as d dt, without anything",
        "ASR_VERIFICATION_REQUIRED: ASR 'lu dt equals 0' for 'L u = 0'",
        ("Omitted", False, "Echoes 'lu dt equals 0' without du/dt + (1/tau)*u = 0 equation or L = d/dt + 1/tau."),
        ("Partially_preserved", False, "Verbatim copy preserves du/dt + (1/tau)u = 0 and alpha*u1+beta*u2=0 check, echoes ASR 'lu dt equals 0' and drops standalone L = d/dt + 1/tau."),
    ),
    item(
        "B4_C10", "B4", 9, "Verification_Check",
        "Checks homogeneity L(a*u) = d/dt(a*u) + (1/tau)*a*u = a*L(u) on L = d/dt + 1/tau; leaves additivity check to students",
        "l on a. You would be d dt of au plus 1 over tau au, which is a times du d tau plus 1 over tau u, which is alu... check... l on u1 plus u2",
        "ASR_VERIFICATION_REQUIRED: Whisper 'du d tau' for 'du/dt' and '. m' artifact",
        ("Distorted", True, "Coefficient corruption: writes 'd times du d tau + 1over tau u' instead of 'a' and drops a*L(u) right-hand side."),
        ("Distorted", True, "Operator arithmetic inversion: claims 'l acts on u by taking the derivative of au and multiplying by 1/tau' instead of adding (1/tau)*u; echoes 'du/dtau'."),
    ),
]

def compute_rate(count: int, denom: int) -> float:
    return round(100.0 * count / denom, 2) if denom else 0.0

def compute_cohens_kappa(labels_1: list[str], labels_2: list[str], categories: list[str] | None = None) -> dict:
    """Compute raw agreement, Cohen's kappa, and confusion matrix for two annotators."""
    if len(labels_1) != len(labels_2):
        raise ValueError("Annotator label lists must have identical length")
    n = len(labels_1)
    if n == 0:
        raise ValueError("Cannot compute agreement on zero items")

    cats = categories or sorted(set(labels_1) | set(labels_2))
    agree = sum(1 for a, b in zip(labels_1, labels_2) if a == b)
    p_o = agree / n
    c1 = Counter(labels_1)
    c2 = Counter(labels_2)
    p_e = sum((c1[k] / n) * (c2[k] / n) for k in cats)

    if abs(1.0 - p_e) < 1e-12:
        kappa = 1.0 if abs(p_o - 1.0) < 1e-12 else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    matrix = {r: {c: 0 for c in cats} for r in cats}
    for a, b in zip(labels_1, labels_2):
        matrix[a][b] += 1

    return {
        "n_items": n,
        "categories": cats,
        "raw_agreement_count": agree,
        "raw_agreement_pct": round(100.0 * p_o, 2),
        "expected_chance_agreement": round(p_e, 6),
        "cohens_kappa": round(kappa, 6),
        "confusion_matrix": matrix,
    }

def summarize_concepts(rows: list[dict], cond_prefix: str) -> dict:
    """Compute counts and rates across one slice of concepts."""
    denom = len(rows)
    st_col = f"{cond_prefix}_status"
    num_col = f"{cond_prefix}_numerical_error"
    cnt = Counter(r[st_col] for r in rows)
    pres = cnt["Preserved"]
    part = cnt["Partially_preserved"]
    ret = pres + part
    omit = cnt["Omitted"]
    dist = cnt["Distorted"]
    unsup = cnt["Unsupported"]
    corrupt = dist + unsup
    num_errs = sum(1 for r in rows if r[num_col])
    if pres + part + omit + dist + unsup != denom:
        raise AssertionError(f"Sum mismatch in {st_col}: {cnt}")
    return {
        "denominator": denom,
        "counts": {
            "Accurately_preserved": pres,
            "Partially_preserved": part,
            "Combined_retained": ret,
            "Omitted": omit,
            "Distorted": dist,
            "Unsupported": unsup,
            "Total_corrupt_distorted_plus_unsupported": corrupt,
            "Numerical_errors": num_errs,
        },
        "rates_pct": {
            "Accurately_preserved_pct": compute_rate(pres, denom),
            "Partially_preserved_pct": compute_rate(part, denom),
            "Combined_retained_pct": compute_rate(ret, denom),
            "Omitted_pct": compute_rate(omit, denom),
            "Distorted_pct": compute_rate(dist, denom),
            "Unsupported_pct": compute_rate(unsup, denom),
            "Total_corrupt_pct": compute_rate(corrupt, denom),
            "Numerical_error_pct": compute_rate(num_errs, denom),
        },
    }

def verify_stage_b_inputs_and_logs() -> dict:
    """Verify exact SHA-256 and 112-chunk parity across ASR, C2, and C4."""
    c2_log = json.loads((STAGE_B_ROOT / "stage_b_flan_t5_large_log.json").read_text(encoding="utf-8"))
    c4_log = json.loads((STAGE_B_ROOT / "stage_b_qwen25_log.json").read_text(encoding="utf-8"))
    asr_log = json.loads((STAGE_B_ROOT / "stage_b_asr_cuda_log.json").read_text(encoding="utf-8"))

    per_lecture = {}
    for lid, slug, title in LECTURES:
        ldir = STAGE_B_ROOT / slug
        chk_data = json.loads((ldir / "working" / "chunks_input.json").read_text(encoding="utf-8"))
        c2_sum = json.loads((ldir / "results" / "cond2_flan_t5_large_b2_nr3" / "summary_en.json").read_text(encoding="utf-8"))
        c4_sum = json.loads((ldir / "results" / "cond4_qwen25_1_5b_instruct" / "summary_en.json").read_text(encoding="utf-8"))
        chunks = chk_data["chunks"]
        sha = hashlib.sha256("\n<<<CHUNK>>>\n".join(chunks).encode("utf-8")).hexdigest()
        if sha != chk_data["inputs_sha256"]:
            raise AssertionError(f"{lid}: chunks_input sha mismatch")
        if len(c2_sum["chunks"]) != len(chunks) or len(c4_sum["chunks"]) != len(chunks):
            raise AssertionError(f"{lid}: chunk count mismatch")
        for i, src in enumerate(chunks):
            if c2_sum["chunks"][i]["index"] != i or c2_sum["chunks"][i]["source_text"] != src:
                raise AssertionError(f"{lid} C2 parity mismatch at chunk {i}")
            if c4_sum["chunks"][i]["index"] != i or c4_sum["chunks"][i]["source_text"] != src:
                raise AssertionError(f"{lid} C4 parity mismatch at chunk {i}")
        per_lecture[lid] = {
            "slug": slug,
            "title": title,
            "chunks": chunks,
            "inputs_sha256": sha,
            "c2_chunks": c2_sum["chunks"],
            "c4_chunks": c4_sum["chunks"],
            "c2_log": c2_log["lectures"][lid],
            "c4_log": c4_log["lectures"][lid],
            "asr_log": asr_log["lectures"][lid],
        }
    return {"c2_meta": c2_log, "c4_meta": c4_log, "asr_meta": asr_log, "lectures": per_lecture}

def build_all() -> dict:
    verified = verify_stage_b_inputs_and_logs()
    RES_ROOT.mkdir(parents=True, exist_ok=True)

    by_lec_concepts = {lid: [] for lid, _, _ in LECTURES}
    by_lec_chunk_concepts = {}
    for c in CONCEPTS:
        lid = c["lecture_id"]
        by_lec_concepts[lid].append(c)
        by_lec_chunk_concepts.setdefault((lid, c["chunk_index"]), []).append(c)

    for lid, rows in by_lec_concepts.items():
        if not (8 <= len(rows) <= 15):
            raise AssertionError(f"{lid}: concept count {len(rows)} outside 8-15 range")

    chunk_rows = []
    for lid, slug, _ in LECTURES:
        lec = verified["lectures"][lid]
        c2_audit_map = {x["index"]: x for x in lec["c2_log"]["chunk_audit"]}
        c4_audit_map = {x["index"]: x for x in lec["c4_log"]["chunk_audit"]}
        for idx, src in enumerate(lec["chunks"]):
            c2_ca = c2_audit_map[idx]
            c4_ca = c4_audit_map[idx]
            t_concepts = by_lec_chunk_concepts.get((lid, idx), [])
            asr_flags = [tc["asr_provenance_flag"] for tc in t_concepts if "AUDIO_VERIFICATION_REQUIRED" in tc["asr_provenance_flag"]]
            chunk_rows.append(
                {
                    "lecture_id": lid,
                    "chunk_index": idx,
                    "source_words": len(src.split()),
                    "target_concept_count": len(t_concepts),
                    "target_concept_ids": "; ".join(tc["concept_id"] for tc in t_concepts),
                    "asr_audio_verification_flag": " | ".join(asr_flags) if asr_flags else "Clean_or_minor",
                    "c2_words_auto": c2_ca["notes_words"],
                    "c2_input_tokens_auto": c2_ca["input_tokens"],
                    "c2_generated_tokens_auto": c2_ca["generated_tokens"],
                    "c2_eos_auto": c2_ca["ended_with_eos"],
                    "c2_hit_cap_auto": c2_ca["hit_max_new_tokens"],
                    "c2_rep_flag_auto": c2_ca["has_repetition_signal"],
                    "c2_short_flag_auto": c2_ca["is_short_collapse_le15w"],
                    "c2_missing_punct_auto": c2_ca["missing_terminal_punct"],
                    "c2_runtime_sec_auto": c2_ca["runtime_sec"],
                    "c4_words_auto": c4_ca["notes_words"],
                    "c4_input_tokens_auto": c4_ca["input_tokens"],
                    "c4_generated_tokens_auto": c4_ca["generated_new_tokens"],
                    "c4_eos_auto": c4_ca["ended_with_eos"],
                    "c4_hit_cap_auto": c4_ca["hit_max_new_tokens"],
                    "c4_rep_flag_auto": c4_ca["has_repetition_signal"],
                    "c4_short_flag_auto": c4_ca["is_short_collapse_le15w"],
                    "c4_missing_punct_auto": c4_ca["missing_terminal_punct"],
                    "c4_runtime_sec_auto": c4_ca["runtime_sec"],
                    "c2_target_statuses_manual": "; ".join(f"{tc['concept_id']}:{tc['c2_status']}" for tc in t_concepts),
                    "c4_target_statuses_manual": "; ".join(f"{tc['concept_id']}:{tc['c4_status']}" for tc in t_concepts),
                    "c2_numerical_error_manual": any(tc["c2_numerical_error"] for tc in t_concepts),
                    "c4_numerical_error_manual": any(tc["c4_numerical_error"] for tc in t_concepts),
                    "source_text": src,
                    "c2_notes": lec["c2_chunks"][idx]["notes"],
                    "c4_notes": lec["c4_chunks"][idx]["notes"],
                }
            )

    summary_rows = []
    aggregates = {"per_lecture": {}, "overall": {}}
    c2_load = verified["c2_meta"]["model_load_sec"]
    c4_load = verified["c4_meta"]["model_load_sec"]

    for lid, slug, title in LECTURES:
        lec = verified["lectures"][lid]
        rows = by_lec_concepts[lid]
        c2_st = summarize_concepts(rows, "c2")
        c4_st = summarize_concepts(rows, "c4")
        aggregates["per_lecture"][lid] = {"C2": c2_st, "C4": c4_st}

        c2_lg = lec["c2_log"]
        c4_lg = lec["c4_log"]
        summary_rows.append(
            {
                "scope": lid,
                "lecture_title": title,
                "condition": "C2",
                "model": "google/flan-t5-large",
                "hardware": "Local CPU (Ryzen 5 4500U, float32)",
                "chunks": c2_lg["chunk_count"],
                "inference_runtime_sec": c2_lg["runtime_sec"],
                "shared_model_load_sec": c2_load,
                "memory_measured": f"CPU RSS peak={c2_lg['peak_rss_mb']} MiB",
                "output_words_auto": c2_lg["summary_word_count"],
                "hit_cap_auto": c2_lg["hit_max_new_tokens_count"],
                "rep_flag_auto": c2_lg["repetition_flagged_count"],
                "short_le15w_auto": c2_lg["short_collapse_count"],
                "incomplete_punct_auto": c2_lg["incomplete_ending_count"],
                "concepts_total": c2_st["denominator"],
                **c2_st["counts"],
                **c2_st["rates_pct"],
            }
        )
        summary_rows.append(
            {
                "scope": lid,
                "lecture_title": title,
                "condition": "C4",
                "model": "Qwen/Qwen2.5-1.5B-Instruct",
                "hardware": "Colab Tesla T4 (CUDA float16)",
                "chunks": c4_lg["chunk_count"],
                "inference_runtime_sec": c4_lg["runtime_sec"],
                "shared_model_load_sec": c4_load,
                "memory_measured": f"GPU alloc peak={c4_lg['gpu_memory_mb']['peak_allocated_mb']} MiB (res={c4_lg['gpu_memory_mb']['peak_reserved_mb']} MiB)",
                "output_words_auto": c4_lg["summary_word_count"],
                "hit_cap_auto": c4_lg["hit_max_new_tokens_count"],
                "rep_flag_auto": c4_lg["repetition_flagged_count"],
                "short_le15w_auto": c4_lg["short_collapse_count"],
                "incomplete_punct_auto": c4_lg["incomplete_ending_count"],
                "concepts_total": c4_st["denominator"],
                **c4_st["counts"],
                **c4_st["rates_pct"],
            }
        )

    c2_all = summarize_concepts(CONCEPTS, "c2")
    c4_all = summarize_concepts(CONCEPTS, "c4")
    aggregates["overall"] = {"C2": c2_all, "C4": c4_all}

    summary_rows.append(
        {
            "scope": "ALL_B1_B4",
            "lecture_title": "All 4 Stage B Lectures (B1-B4)",
            "condition": "C2",
            "model": "google/flan-t5-large",
            "hardware": "Local CPU (Ryzen 5 4500U, float32)",
            "chunks": sum(verified["lectures"][lid]["c2_log"]["chunk_count"] for lid, _, _ in LECTURES),
            "inference_runtime_sec": round(sum(verified["lectures"][lid]["c2_log"]["runtime_sec"] for lid, _, _ in LECTURES), 2),
            "shared_model_load_sec": c2_load,
            "memory_measured": f"Max CPU RSS peak={max(verified['lectures'][lid]['c2_log']['peak_rss_mb'] for lid, _, _ in LECTURES)} MiB",
            "output_words_auto": sum(verified["lectures"][lid]["c2_log"]["summary_word_count"] for lid, _, _ in LECTURES),
            "hit_cap_auto": sum(verified["lectures"][lid]["c2_log"]["hit_max_new_tokens_count"] for lid, _, _ in LECTURES),
            "rep_flag_auto": sum(verified["lectures"][lid]["c2_log"]["repetition_flagged_count"] for lid, _, _ in LECTURES),
            "short_le15w_auto": sum(verified["lectures"][lid]["c2_log"]["short_collapse_count"] for lid, _, _ in LECTURES),
            "incomplete_punct_auto": sum(verified["lectures"][lid]["c2_log"]["incomplete_ending_count"] for lid, _, _ in LECTURES),
            "concepts_total": c2_all["denominator"],
            **c2_all["counts"],
            **c2_all["rates_pct"],
        }
    )
    summary_rows.append(
        {
            "scope": "ALL_B1_B4",
            "lecture_title": "All 4 Stage B Lectures (B1-B4)",
            "condition": "C4",
            "model": "Qwen/Qwen2.5-1.5B-Instruct",
            "hardware": "Colab Tesla T4 (CUDA float16)",
            "chunks": sum(verified["lectures"][lid]["c4_log"]["chunk_count"] for lid, _, _ in LECTURES),
            "inference_runtime_sec": round(sum(verified["lectures"][lid]["c4_log"]["runtime_sec"] for lid, _, _ in LECTURES), 2),
            "shared_model_load_sec": c4_load,
            "memory_measured": f"Max GPU alloc peak={max(verified['lectures'][lid]['c4_log']['gpu_memory_mb']['peak_allocated_mb'] for lid, _, _ in LECTURES)} MiB",
            "output_words_auto": sum(verified["lectures"][lid]["c4_log"]["summary_word_count"] for lid, _, _ in LECTURES),
            "hit_cap_auto": sum(verified["lectures"][lid]["c4_log"]["hit_max_new_tokens_count"] for lid, _, _ in LECTURES),
            "rep_flag_auto": sum(verified["lectures"][lid]["c4_log"]["repetition_flagged_count"] for lid, _, _ in LECTURES),
            "short_le15w_auto": sum(verified["lectures"][lid]["c4_log"]["short_collapse_count"] for lid, _, _ in LECTURES),
            "incomplete_punct_auto": sum(verified["lectures"][lid]["c4_log"]["incomplete_ending_count"] for lid, _, _ in LECTURES),
            "concepts_total": c4_all["denominator"],
            **c4_all["counts"],
            **c4_all["rates_pct"],
        }
    )

    rng = random.Random(42)
    blind_rows = []
    blind_key = []
    for c in CONCEPTS:
        lid = c["lecture_id"]
        idx = c["chunk_index"]
        pair = [
            ("C2", c["c2_status"], c["c2_numerical_error"], verified["lectures"][lid]["c2_chunks"][idx]["notes"]),
            ("C4", c["c4_status"], c["c4_numerical_error"], verified["lectures"][lid]["c4_chunks"][idx]["notes"]),
        ]
        rng.shuffle(pair)
        for slot_i, (true_cond, r1_lbl, r1_num, summary_txt) in enumerate(pair):
            anon = "Model_Alpha" if slot_i == 0 else "Model_Beta"
            item_id = f"{c['concept_id']}_{anon}"
            blind_rows.append(
                {
                    "rating_item_id": item_id,
                    "lecture_id": lid,
                    "chunk_index": idx,
                    "concept_id": c["concept_id"],
                    "category": c["category"],
                    "target_concept": c["concept"],
                    "asr_provenance_flag": c["asr_provenance_flag"],
                    "source_text": verified["lectures"][lid]["chunks"][idx],
                    "anonymized_model": anon,
                    "summary_text": summary_txt,
                    "rater1_status": r1_lbl,
                    "rater1_numerical_error": r1_num,
                    "rater2_status": "",
                    "rater2_numerical_error": "",
                    "rater2_notes": "",
                    "adjudicated_status": "",
                    "adjudication_notes": "",
                }
            )
            blind_key.append({"rating_item_id": item_id, "concept_id": c["concept_id"], "anonymized_model": anon, "true_condition": true_cond})

    def write_csv(path: Path, rows: list[dict]) -> None:
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    p_inv = RES_ROOT / "stage_b_concept_inventory.csv"
    p_concepts = RES_ROOT / "stage_b_concept_audit.csv"
    p_chunks = RES_ROOT / "stage_b_chunk_audit.csv"
    p_summary = RES_ROOT / "stage_b_comparison_summary.csv"
    p_dual = RES_ROOT / "stage_b_dual_rater_annotation_sheet.csv"
    p_json = RES_ROOT / "stage_b_comparison_audit.json"

    inv_rows = [
        {
            "concept_id": c["concept_id"],
            "lecture_id": c["lecture_id"],
            "chunk_index": c["chunk_index"],
            "category": c["category"],
            "concept": c["concept"],
            "source_evidence": c["source_evidence"],
            "asr_provenance_flag": c["asr_provenance_flag"],
        }
        for c in CONCEPTS
    ]
    write_csv(p_inv, inv_rows)
    write_csv(p_concepts, CONCEPTS)
    write_csv(p_chunks, chunk_rows)
    write_csv(p_summary, summary_rows)
    write_csv(p_dual, blind_rows)

    payload = {
        "audit_metadata": {
            "scope": "Stage B Model-Selection / Development Set (B1-B4) — qualitative screening only, NOT held-out main-study evaluation",
            "lectures": [{"id": lid, "slug": slug, "title": title, "inputs_sha256": verified["lectures"][lid]["inputs_sha256"], "chunks": len(verified["lectures"][lid]["chunks"])} for lid, slug, title in LECTURES],
            "total_chunks": len(chunk_rows),
            "total_concepts": len(CONCEPTS),
            "asr_caveat": "ASR (Faster-Whisper large-v3, T4 float16) and OCW VTT captions are non-gold. Uncertain tokens/slips (e.g., B1 'immiscible' for admissible, '100+100=101'; B2 'sigma_1 < lambda_1'; B3 'endpoint' for N-point; B4 'lu dt' & 'du d tau') are flagged AUDIO_VERIFICATION_REQUIRED.",
            "hardware_caveat": "C2 (FLAN-T5-large) executed on local CPU (Ryzen 5 4500U, float32); C4 (Qwen2.5-1.5B-Instruct) executed on Google Colab Tesla T4 (CUDA float16) because local Qwen execution exceeded Windows commit limits.",
            "dual_rater_status": {
                "rater1_completed": True,
                "rater2_completed": False,
                "cohens_kappa": None,
                "raw_agreement_pct": None,
                "note": "Blinded randomized sheet (98 items, seed=42) and compute_cohens_kappa() implemented; Rater 2 human annotation pending execution before final Stage B freeze.",
            },
        },
        "aggregates": aggregates,
        "summary_table": summary_rows,
        "concepts": CONCEPTS,
        "chunks": chunk_rows,
        "blinding_key": blind_key,
    }
    p_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "files": [str(p) for p in (p_inv, p_concepts, p_chunks, p_summary, p_dual, p_json)],
        "aggregates": aggregates,
    }

if __name__ == "__main__":
    out = build_all()
    for p in out["files"]:
        print("WROTE:", p)
    print("OVERALL C2:", out["aggregates"]["overall"]["C2"])
    print("OVERALL C4:", out["aggregates"]["overall"]["C4"])
    for lid in ("B1", "B2", "B3", "B4"):
        print(lid, "C2:", out["aggregates"]["per_lecture"][lid]["C2"]["counts"], "| C4:", out["aggregates"]["per_lecture"][lid]["C4"]["counts"])
