# OrbitReel CS & Technical Content Verification Standards

Every algorithm, computer science, math, and physics video produced by OrbitReel must satisfy all 5 rules below before rendering or staging for review:

1. **Fair Parity & Explicit Variant Naming**
   - Always name the exact algorithm variant on screen, in narration, and in metadata (e.g., `Hoare QuickSort`, `Bottom-Up Ping-Pong MergeSort`, `Base-16 LSD RadixSort`).
   - Never pit a naive textbook variant (e.g., Lomuto QuickSort) against an optimized variant without explicitly stating why.

2. **Uniform Instrumentation & Zero Metric Drift**
   - All live counters (`ACC` = Reads + Writes, `CMP` = Comparisons, `SWAPS`, `STEPS`) must be recorded by a single shared instrumentation layer (`TrackedArray` or equivalent deterministic tracer).
   - Multi-lane races claiming equal speed must advance strictly by cumulative work budget (`bisect_right` over `access_counts`), never by uneven step interpolation.

3. **Mandatory Reproducible Proof Manifest (`<video>.proof.json`)**
   - Every rendered technical video must write a companion `.proof.json` file alongside the `.mp4` containing:
     - `schema_version`, `seed`, `n_elements`, `measurement_unit`
     - `verified_sorted` / mathematical invariant boolean
     - Per-algorithm `variant`, `time_complexity` (`best`, `average`, `worst`), `space_complexity`, exact measured `accesses`, `comparisons`, `finish_time_s`, `rank`, and `reference_code`
     - `video_sha256`

4. **Automated Invariant Tests Before Production**
   - Every technical renderer must have `pytest` tests verifying output correctness (e.g., exact sorted array, zero comparison count for RadixSort, $\Omega(n \log n)$ sanity check for comparison sorts, equal-speed budget synchronization) passing before rendering.

5. **Two-Tier Format Architecture**
   - **Tier A — Showdown Short**: Fast, fair multi-algorithm race with equal-speed instrumentation, accurate Big-O/Omega notation, and `.proof.json` verification.
   - **Tier B — Deep-Dive Explainer (Short or 5–8m Long-Form)**: Must display **live syntax-highlighted executing code**, **annotated step-by-step pointer/state trace** (`lo`, `hi`, `i`, `j`, `pivot`), and **Big-O Time + Space + trade-off breakdown** — not just racing bars.
