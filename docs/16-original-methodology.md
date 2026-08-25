# Original Methodology (from the author's video transcript)

Source: `video.txt`, an auto-generated subtitle transcript of a YouTube video by the author of this Factorio solar-panel optimization project. This document summarizes only what the transcript states. Where the transcript is garbled or ambiguous, this is flagged explicitly with "(transcript unclear here)".

## 1. Preamble: the problem and the definition of "best"

The video addresses the well-known "perfect ratio" of accumulators to solar panels, and how it changed with the Space Age update: from "a manageable 21 over 25 or 0.8484" to "a hellish 2,646 over 3,125 or 0.84672". The author's claim is that chasing this ratio alone is not sufficient — "focusing your design too much on just nailing the ratio tends to result in usable floor space being wasted."

To make "optimal design" a well-defined question, the author states three explicit conditions used to define "best" in this video:

1. **A fixed, tileable footprint** — "like a 50x50 square."
2. **Logistic network integration** — "so we can blueprint and scale easily our design" (i.e., a roboport is included).
3. **A quantitative metric** — "some figure we can compute and rank designs with."

The author states this metric follows naturally as **the continuous power the solar array can produce**, i.e., "how big of a continuously running base we could support with our fixed footprint design."

The author states an optimal array was found, but credits a "mixed integer linear programming solver," not manual design: "in all honesty, it wasn't me who found it, but rather a mixed integer linear programming solver."

## 2. Basic building mechanics

- The world is represented as an infinite arrangement of 2D tiles.
- **Solar panel**: 3x3 footprint building. Power output is constant/maximum during the day, zero at night, and increases/decreases linearly during dawn/dusk.
- Peak power depends on the planet and the quality grade of the panel, "which can further scale up the production up to 2.5 times on... [legendary] and working with base qualities" (transcript unclear on exact quality-grade wording here — "no and" appears to be a mis-transcription).
- **Base-quality, Nauvis panel**: "produces a peak power of 60 kW and an average power of 42 kW."
- Most analysis in the video is limited to Nauvis and base quality, but the author states formulas/tools are given to work out ratios for "every other case."
- Rule: "maximum continuous power can never surpass panel average power" (since a factory running continuously cannot draw more than the average generated power over a day).
- **Accumulator**: 2x2 footprint building, "capable of storing up to 5 mega[joules] each" at base quality; quality grade can provide "up to a massive six-fold increase in capacity."

## 3. Empirical verification and derivation of the "perfect ratio"

The author runs an in-game test: one solar panel, one accumulator, and a constant 42 kW load ("I did mod the radar to consume exactly 42 kW"). Result: things cancel out perfectly over a full day/night cycle, but the accumulator is never fully discharged — "even at the lowest point, there are around... [~0.]8 mega[joules] left" (transcript garbled on the exact figure, rendered as "around8 mega").

This "extra charge" that is never used is described as being "wasted." Dividing the capacity actually used by the total accumulator charge gives the **perfect ratio**. The author states explicitly: "we just showed empirically that 84.672% of an accumulator is just enough" (matching the 2,646/3,125 figure given earlier for Space Age).

## 4. General ratio formula (per planet/quality)

To generalize beyond the empirical Nauvis/base case, the author derives a formula for maximum continuous power, built from two upper bounds:

- **Bound A**: average solar panel power (cannot draw more than average production).
- **Bound B**: the rate at which accumulators can discharge overnight, i.e., total stored energy (number of accumulators × capacity) divided by an effective "night duration."

Because day/night transition in Factorio is gradual (not a step function), the author defines an **equivalent system** where accumulators output at full power for an effective night duration, matching total energy delivered. Geometrically, this is done by moving the "triangular section" of the dawn/dusk power curve onto the night rectangle. The resulting effective night width comes out to **exactly 0.24** (as a fraction of the day).

The author backs this with a general integral formula (a sum over ticks, more precisely, since Factorio is a finite-tick simulation) but states the geometric shortcut is fine to use. Crucially: **0.24 is a non-dimensional, universal Factorio constant** — "it's the same for our planets and even across all versions since the [dawn] and dusk fractions have always remained the same."

**Peak efficiency condition**: bound A and bound B must be equal — "so it follows naturally that both quantities need to be equal for peak efficiency." Solving for the accumulator-to-panel ratio gives the general ratio formula.

Worked examples given in the transcript:

| Planet | Panel quality | Accumulator quality | Peak power | Day duration | Resulting ratio |
|---|---|---|---|---|---|
| Nauvis | base | base | 60 kW (peak), 42 kW (avg) | — | 0.84672 (matches empirical test) |
| Gleba (rendered "GIA") | legendary | rare | 30 kW | 10 minutes (600 s) | 0.504 |
| Aquilo (rendered "ao") | common | legendary | 0.66 kW ("misly 0.66 kW") | 1200 s | 4.032 × 10⁻³ — "which means a single accumulator can support around 250 panels" |

The author notes this Aquilo case was chosen deliberately as an extreme: "if just for giggles we want the smallest value possible."

The author states the ratio formula is useful, but "what we truly care about is the maximum continuous power. That's what we're going to use to compare our full array solutions."

## 5. Logistics: roboport requirement and the 50x50 unit cell

- Roboports are included "for expandability reasons," and this is stated as the requirement that defines tileability: "at least we need one [roboport] in there."
- The author states designs commonly fall into "two main sizes, 50x50 unit cell and 100x100 unit cell." This video stays "mostly at the slightly less [self-]sufficient 50x50 cell level," leaving the 100x100 cell "for another time."
- Once the array is fully built, roboports "don't really produce power" and are "no longer useful." The stated efficiency strategy: **replace the roboport with four accumulators** after construction. The design goal is therefore to be "slightly [under-]accumulator[ed]... so that optimal power conditions are reached when the roboport is replaced by four accumulators."

## 6. Electric network: the three fundamental rules

The author calls electrics "the silent killer of efficiency in solar power array design," because "every substation we place is setting us back four valuable tiles" that could otherwise hold power-generating/storing components. The author states most designs "disregard electrics because they don't really hurt the ratio," but argues this is the wrong objective since the true metric is maximum continuous power, and "the more area we use on electrics, the less usable space we get for solar panels and accumulators."

Three fundamental rules an electric network must satisfy:

1. **Coverage** — every solar panel, accumulator, and roboport must be covered by the electric network.
2. **Connectivity** — all electric-network elements must form a single connected graph; "connectivity islands are not valid."
3. **Tileability** — the electric network itself (not just the building layout) must tile: "if we place another blueprint to the side of our original array, their respective electrical grids need to connect."

On top of these three, the network is also required to be **minimal**: "the fewer components, the better."

Of the four electric-network building types (small pole, medium pole, big pole, substation):

- Small poles are stated to be "inferior to medium poles in basically every regard," so they are excluded ("we can forget about them").
- Big poles are excluded too: "their range is massive, but we don't really need it, and the coverage is terrible."
- Medium poles cannot be discarded despite being "worse than substations in terms of coverage per footprint tile," because they are 1x1 tile buildings with "significant geometric advantages." The author states explicitly: "my optimal design... contains medium poles as a fundamental and irreplaceable part of the network."

## 7. Solar array design charts (analytical pre-solver stage)

Before using any numerical solver, the author builds "solar array design charts" from the fact that a 50x50 grid has **2,500 tiles total**. For a chosen number of panels and a chosen number of substations, the ratio formula gives the optimal number of accumulators and the number of leftover ("spare") tiles, which could hold medium poles or remain empty. Each chart cell is colored by resulting maximum continuous power.

**Worked example given in the transcript**: 198 panels reserved with 8 substations → optimal accumulator count is **168**, leaving **14 tiles** remaining ("and by the way, we are making up for the robot[port] with four of those accumulators").

Manual exploration of that example, as narrated:
- Adding one more panel (using 9 of the 14 spare tiles, since "a solar panel costs nine tiles") leaves **5 tiles** spare.
- From there, either add one more substation (8→9 substations, using 4 tiles, 1 tile remaining), or add one more accumulator instead (also 4 tiles, "a bit more power," 1 tile remaining).

The chart shows only the theoretical best-case power for a given panel/substation/accumulator split — it does **not** guarantee the configuration is physically feasible (pieces might not "fit together in the 50x50 square"). The author states:

- Blocks with "10 or more free spaces" are "basically guaranteed to be doable."
- Configurations with fewer than 5 spare tiles may be infeasible "red herrings."
- The top-right corner of the chart (heavily accumulator-limited) tends to have very few spare tiles.

## 8. Four-color parity proof (1-tile-spare infeasibility)

The author presents a proof — demonstrated on a smaller 10x10 grid for animation purposes but stated to apply "to any even-sized grid" — that certain 1-spare-tile chart configurations are mathematically impossible.

Method: color the grid in a repeating 4-color pattern (25 tiles of each color on a 10x10 grid, i.e., 100 tiles / 4 colors). Key findings:

- **Accumulators, substations, and roboports** are "four-way parity neutral" — placing one always removes exactly one tile of each color, regardless of position, because they have even (2x2) footprints.
- **Solar panels** (3x3, odd footprint) are *not* parity neutral — placement disrupts the four color counts unevenly, and there are "four types of solar panels according to their color counts" (depending on which color occupies the panel's corner). The same applies to any 1x1 building (medium poles): "there are four types of one by one buildings depending on whether they sit on a red, blue, green, or yellow tile."
- Because parity-neutral pieces (accumulators, substations, roboports) leave the color balance untouched, and a single 1x1 tile placement shifts one color down by one (creating a slight imbalance), the remaining solar panels must be placed so their combined color-count effects exactly cancel that imbalance.
- Using variables A, B, C, D for counts of the four solar-panel color-types and writing equations from the required color counts, the author shows: "if we take the first equation and subtract it from the fourth and do some algebra, we can show that D minus A equals 1/3." Since D and A must be integers, and no two integers differ by a non-integer rational (1/3), this is a contradiction.

**Conclusion stated**: "with solar panels it's impossible to fix a one-tile color imbalance," so any chart configuration with exactly one single 1x1-tile spare is infeasible on an even-sided square grid such as 50x50.

## 9. Using the chart + proof to narrow the search (pre-solver reasoning)

Applying this proof, the author narrows in on a specific chart region called "8,316" (rendered variously as "A316"/"E316" in the transcript — likely 8,316 kW):

- The author states "the 10 free space[d] A316 is really easy to find even with no initial guess and using an average solver," reasoning that "nine substations are more than enough to ensure all good[network] requirements by themselves," and with 10 spare tiles, "that's a lot."
- Consequence: "everything under 8,316 kW is automatically outclassed."
- To improve past 8,316 kW, the chart shows **two potential routes: 8,333 or 8,358 kW**.
- Looking at 8,358 kW: the only further potential improvement in the chart is to **8,383 kW**, but that configuration "only has six substations and... zero tiles to spare" — meaning no auxiliary medium poles are possible, and all three electric-network constraints (coverage, connectivity, tileability) would have to be met by exactly six substations alone. The author states (without formal proof): "I don't have mathematical proof here, but I'm almost certain that it is impossible to cover a 50x50 square with just six substations, let alone meet the connectivity or tileability requirements." **8,383 kW is therefore ruled out on this basis (unproven).**
- The author notes that, despite the above framing, "8,316 is possible" (confirmed later — see Section 11), so the narrowing argument's premise about it being merely a floor is qualified by the author themselves ("although I did tell you that the A316 is possible, but still, I think the point stands").

The author remarks: "we still have not written a single line of code for a solver, but we have already narrowed it down to just a couple of options."

## 10. Mathematical formulation for the solver (MILP)

**State vector.** The design is encoded as a large binary vector X. For a small 4x4 demo grid (16 tiles, numbered 0–15), one binary variable per tile encodes whether a solar panel has its lower-left corner there. Four more such 16-variable sets encode accumulators, substations, roboports, and medium poles.

**Full-scale vector size**: for the actual 50x50 grid, "the vector gets pretty large at **12,500 elements**" (2,500 tiles × 5 building-type slices).

- Some variables are dummies by construction — e.g., only one roboport is placed, always at the grid center, so in the roboport slice "x sub 1,173 is equal to one and everything else is equal to zero." The author notes the solver "will easily pick up on redundancies and get rid of them," but full variable definitions are kept "for the sake of consistency across all building types."

**Solver type**: "mixed integer linear programming" — mixed integer meaning variables can be integer or binary; "programming" here means optimization. Constraints and the objective must be strictly linear (linear equations/inequalities only — no quadratics, exponentiation, or trigonometry).

**Linearizing the min() in the power formula**: since max continuous power = min(bound A, bound B), and min() is nonlinear, the author introduces a new variable (call it "set/z") with two linear inequality constraints (z ≤ A, z ≤ B) plus an equality defining the objective as z — "the cost of this transformation is the definition of one more variable... a relatively small price to pay."

**Building counts as sums**: number of panels = sum of all variables in the panel slice of X; number of accumulators = sum of all variables in the accumulator slice; etc. This makes the objective a linear function of X.

### Constraint 1: Roboport placement

x₁,₁₇₃ = 1 (roboport slice), and the sum of every other roboport-slice variable = 0. "This is the mathematical way to tell the solver that we only want one robot[port] and we want it at the center."

### Constraint 2: No overlap

Credited: "shout out to this paper by Sasha K, which is where I first read about this whole binary approach to packing problems." Method mirrors the four-color proof but uses **one color per tile** — i.e., "as many colors as tiles that are in our array," so on the 50x50 grid this produces **2,500 equations** (one per tile/color), versus 4 equations in the earlier toy demonstration.

Formally: A·x ≤ b, where A is a matrix whose rows correspond to tiles and columns to potential building placements (1 if that placement uses that tile, else 0), x is the state vector, and b is a vector of per-tile usage caps (each tile usable at most once — entries are 0 or 1).

**Matrix dimensions stated**: A has "2,500 rows, one per tile, and then 12,500 columns, one per potential building we could place."

Demo example on the 4x4 grid: accumulator 0 (x₀) occupies tiles {0,1,4,5}; accumulator 1 (x₁) occupies tiles {1,2,5,6}. Row 5 of A has ones at the columns for accumulators 0, 1, 4, and 5, meaning "those four accumulators are actually incompatible with each other because they all share tile five."

### Constraint 3: Electric coverage

A separate matrix E encodes which tiles are affected by (covered by) each substation or medium-pole placement. E·x is a vector giving how many substations/medium poles cover each tile.

To convert per-tile coverage into per-building coverage, the transpose of A is used: Aᵀ encodes tile usage per building. Define f = E·x (coverage per tile); then d = Aᵀ·f = Aᵀ·E·x gives coverage per building.

**Coverage constraint**: x − d ≤ b′, where b′ = 1 for solar panels, accumulators, and roboports (they need ≥1 unit of coverage if they exist), and b′ = 0 for substations and medium poles (they don't need coverage themselves).

Worked example: for the first equation (solar panel at index 0), b′₀ = 1. If x₀ = 1 (panel exists) and it has ≥1 unit of coverage (d₀ ≥ 1), the inequality x₀ − d₀ ≤ 1 holds. If x₀ = 0 (no panel), the constraint holds trivially. If the panel exists but has zero coverage, the inequality fails, correctly marking the configuration invalid.

### Constraint 4: Connectivity (the hardest constraint)

The author states linear constraints for graph connectivity are inherently hard to find, "let alone one that has two types of connective elements, substations and medium poles, and also an undefined number of them." A workaround was found but "involves some significant compromises."

**Workaround**: fix the position of at least one network element as the **root** — the author chose "a substation in the lower left corner." The grid is then traversed "in a predefined order" starting at the root; each connective element found is checked for connection to the root or a previously-confirmed-connected element.

The author is explicit this is only a **sufficient, not necessary**, condition for connectivity — it can wrongly reject valid networks. Example given: "network A and network B are valid in terms of connectivity. But our equations will fail for network [C/P] because a second substation is encountered before the one that actually connects it to the root."

Stated reasoning for accepting this over-restriction: "my bet here was that the pool of candidate 50x50 arrays is large enough that optimal solutions exist even with this over-constraining method... the gamble did pay off in the end."

Formally reuses the coverage-style structure with a different matrix C: C·x encodes connectivity received by each building, and b″ (rendered "BP prime") indicates how much connectivity each building needs — e.g., solar panels need none, substations do. The author states matrix C's construction "is a bit more complicated than A or E" and does not go into detail in the video, pointing to the GitHub repository instead.

### Constraint 5: Electric-network tileability

Described as "actually even harder than connectivity." Stated solution, chosen because "at this point, I was really tired": **force placement of three substations at three of the grid's corners.** One is already forced by the connectivity root; fixing two more corner substations "solves the headache that is tileability."

Again explicitly a **sufficient but not necessary** condition — "there might be a perfectly tileable network with substations away from the corners" — but the author again states this gamble "paid off."

## 11. Solver runs and results

The author ran **two parallel optimizations**:
- **Left run**: roboport is permanent (never replaced).
- **Right run**: roboport is assumed to be replaced by four accumulators after the build stage ("robot[port] 3" / "robo3" setup in the transcript).

**Solver configuration**: "20 threads of my CPU," run "for a few days."

**Results from that run**:

| Setup | Result |
|---|---|
| Permanent roboport | 8,274 kW |
| Roboport-replaced ("robo3") | 8,333 kW |

The author states these were "already pretty solid results" but not the true best, since chart analysis (Section 9) had already shown:
- The theoretical best for the roboport-replaced setup is **8,358 kW** (base quality electric components).
- For the permanent-roboport setup, "although values are lower overall... 8,274 kW is pretty close, both [8,]233 [rendered "823"] and [8,]316 [rendered "E316"] are within the realm of possibility" — though the 8,316 kW option "requires a five-star[substation]... 10 medium pole grid, which is really pushing the limits."

**Two-stage refinement strategy** (to close the gap to the theoretical bests): "splitting the problem in two — first finding as many good electric networks with [valid] connectivity and tailability as possible, and then going through them one by one to see if they allow good packing of the remaining buildings around them."

- **Roboport-replaced ("robo3") setup**: this strategy "proved successful relatively soon" — the author found a real, achievable instance of **8,358 kW** "after manually scanning around 200 networks the solver came up with." This is stated to be the design shown throughout the video.
- **Permanent-roboport setup**: described as "way more restrictive in terms of the network." The author had "AI write a few scripts to test and improve the networks on a much larger scale." After "a few weeks of implementing changes... and also lifting some of the heavier restrictions," the process eventually produced a result matching the **8,316 kW** target (rendered "316 kilobical" in the transcript).

**Final recommendation stated**: "early to mid-game, you probably want to go for this one" (implied: the permanent-roboport design), "and then for larger bases where optimization is more important, it's probably better to go for this other one and then eventually take out the robot ports to save on UPS and also get a bit more extra power per unit area."

The author states the project took "three or four months of working on this" and considers it "finally completed," with a possible part two.

## 12. Why these entity counts

Everything the transcript states about how substation, medium-pole, and roboport counts were chosen or bounded:

- **Roboport**: exactly one per 50x50 tile, fixed at the grid center (variable index 1,173 in the 12,500-element state vector) — required for tileability/logistics ("at least we need one in there"), and fixed by explicit constraint (`x₁,₁₇₃ = 1`, all other roboport-slice variables = 0) rather than searched.
- **Roboport replacement**: exactly **4 accumulators** replace the roboport post-construction — stated directly ("replace them by four accumulators") and used both in the 198-panel/8-substation chart example ("we are making up for the robot[port] with four of those accumulators") and in the two parallel solver runs.
- **Substations excluded from consideration**: small and big poles are eliminated outright by dominance arguments (small poles "inferior... in basically every regard"; big poles have "terrible" coverage per range). Only medium poles and substations remain as free variables in the network design.
- **Medium poles retained despite worse coverage-per-tile than substations**, because they are 1x1 buildings with "significant geometric advantages" and the author's eventual optimal design "contains medium poles as a fundamental and irreplaceable part of the network" — this is stated as a qualitative, not numerically derived, justification.
- **8-substation / 198-panel chart example**: optimal accumulators = 168, spare tiles = 14 (worked example, not necessarily the final design).
- **9 substations** used in the reasoning around the "8,316 kW" region: stated as "more than enough to ensure all good[network] requirements by themselves," with 10 spare tiles noted as "a lot" — used to argue that 8,316 kW is a reliable floor.
- **6 substations, 0 spare tiles**, associated with a theoretical 8,383 kW chart cell: the author states (unproven) near-certainty that 6 substations cannot cover a 50x50 grid and meet connectivity/tileability at once — this configuration is discarded on that basis.
- **3 corner substations** forced by construction (not searched) to satisfy the tileability constraint — one doubles as the connectivity root (lower-left corner), two more fixed at other corners.
- **Final network entity counts for the two shipped designs** (8,358 kW and matching-8,316 kW target) are **not given as explicit final substation/medium-pole tallies** in the transcript — they are described only as having been found by manually scanning "around 200 networks the solver came up with" (roboport-replaced case) and by AI-assisted script iteration "over a few weeks" (permanent-roboport case). The transcript does not state the exact number of substations or medium poles in either final shipped design (transcript unclear here — no explicit final count given for either design in the narration).
- **8,316 kW candidate network** is separately noted to require "a five-star[substation]... 10 medium pole grid" — the only place in the transcript giving a specific medium-pole count (10) tied to a named power figure, alongside an unspecified substation count described only as "five-star" (likely referring to quality tier, not a count — transcript unclear here).

No explicit lower/upper numeric sweep range (e.g., "we tried N=4 through N=12 substations") is stated anywhere in the transcript. The narrowing process described is chart-based elimination (Sections 7–9) plus a two-stage network-then-packing search (Section 11), not a stated brute-force numeric sweep over substation/pole counts.

## 13. Network tile budget

Everything the transcript states about how many tiles the electric network occupies or is allowed to occupy:

- The total array footprint is fixed at **2,500 tiles** (50×50). This is a fixed target, stated directly: "in our 50 by 50 we have a total of 2,500 tiles available."
- The electric network's tile budget is **not set as a separate fixed target** — it is presented as an *emergent remainder*: once panel count and substation count are chosen, the ratio formula gives the optimal accumulator count, and "the available spare tiles if any... could be potentially used to place medium poles to help substations or just left as empty."
- Each substation is stated to cost exactly **4 tiles** ("every substation we place is setting us back four valuable tiles"), matching the earlier statement that accumulators, substations, and roboports are all 2x2-footprint, "four-way parity neutral" buildings occupying 4 tiles each.
- Medium poles occupy **1 tile** each (described as "one by one tile buildings").
- Worked chart example: 198 panels + 8 substations → 168 accumulators optimal, leaving **14 spare tiles** — these spare tiles are explicitly the leftover network/utility budget, not further specified as substations-only or poles-only.
- Feasibility heuristic tied to this leftover-tile count: ≥10 spare tiles is "basically guaranteed to be doable"; <5 spare tiles risks being an infeasible "red herring"; exactly 1 spare tile is proven infeasible for any configuration requiring an odd-parity fix via solar panels (Section 8), on any even-sided grid.
- The final, shipped 8,358 kW and 8,316-kW-equivalent designs do not have their total electric-network tile usage stated as an explicit number in the transcript — it results from whichever combination of substations/medium poles the two-stage search (chart-guided elimination, then manual/AI-assisted network scanning, Section 11) happened to find, not from a pre-set tile quota. (transcript unclear here — no final network-only tile total is stated for either shipped design.)
- Separately, the author notes the *actual shape* of the standalone tile in the shipped blueprints is **not a perfect square** ("the actual standalone tile is not square... it kind of looks cooler when the tile looks like a weird spaghetti puzzle piece, but still fits perfectly when placed next to itself"), which "also gives a bit more linearity to the solver" — implying the 2,500-tile 50×50 budget describes the design space, not necessarily the literal final blueprint outline.

## 14. Caveats and admissions

Explicit admissions of imperfection, non-proof, approximation, or unfinished work, in the order presented:

1. **Connectivity constraint is only sufficient, not necessary** — the root-based traversal method "is actually discarding valid solutions" (Section 10, Constraint 4). Justified only by a "bet" that the candidate pool was large enough regardless; the author states this gamble "did pay off," but concedes the underlying method is imperfect.
2. **Tileability constraint is also only sufficient, not necessary** — forcing three corner substations rules out potentially valid non-corner tileable networks. Chosen "because at this point, I was really tired." Again framed as a "gamble" that "paid off," not a proof of optimality.
3. **No formal proof that 6 substations cannot cover a 50×50 grid** — "I don't have mathematical proof here, but I'm almost certain that it is impossible... let alone meet the connectivity or tileability requirements" (used to discard the theoretical 8,383 kW chart cell).
4. **Manual, non-exhaustive search for the final networks**: the 8,358 kW roboport-replaced design was found "after manually scanning around 200 networks the solver came up with" — described as a manual scan, not a proof of global optimality among all possible networks.
5. **Heavy reliance on unsupervised AI-generated code** for the permanent-roboport case: "I had AI write a few scripts to test and improve the networks on a much larger scale," over "a few weeks," including "lifting some of the heavier restrictions." The author states directly: "the two-stage process I used to bridge the gap from the original solution to optimality contains a lot of unsupervised AI code which does work but is messy at best."
6. **Optimality is only guaranteed at the 50×50 level.** Tiling four 50×50 tiles into a 100×100 block "would not necessarily be optimal anymore, although it's pretty close," because larger arrays can "hone in on the perfect ratio" more closely and use electrics more efficiently. A true optimal 100×100 solve "would need to solve a much bigger problem with way more variables" — not attempted in this video.
7. **50×50 stated as a deliberate compromise**: "a solid compromise between how close we can get to that ratio and how big the model gets," not claimed to be inherently best.
8. **Solver availability caveat**: the public GitHub code uses "an algorithm called [SCIP? rendered "heist"], which is a freely available solver," whereas the author personally used "a different algorithm with parallel computing capability which makes it much much faster but... is sadly not available for everyone." Users of the public repo are warned to expect slower results or to source their own licensed solver.
9. **Runtime expectations set explicitly**: "this is a tough problem. Do not expect to go in and get results in 5 minutes. Good optimization runs take hours or even days especially on single core."
10. **Code quality disclaimer**: "the code is not super fleshed out. There's a lot of trial and error and barely any commenting."
11. **Radar omission**: "I kind of forgot about the radars" — when scaling to a 4×4 tile block (full expansion), the author recommends manually removing 4 accumulators (in a 2×2 pattern) and substituting one radar; this is stated to still preserve 50×50-level optimality only because the shipped setups are "slightly accumulator[-heavy] anyway" (i.e., there is deliberate slack).
12. **Standalone tile is not a perfect square** in the final blueprints, by deliberate choice (aesthetics + solver linearity), noted as a deviation from the idealized 50×50 square used in the charts/proofs.
