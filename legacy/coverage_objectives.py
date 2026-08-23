import numpy as np
import parameters as parameters
from support import utilities as util

MEDIUM_COLOR_PATTERNS_2 = [
    (0, 1, 1, 0),
    (1, 0, 0, 1),
]

MEDIUM_COLOR_PATTERNS_5 = [
    (0, 1, 1, 3),
    (0, 1, 4, 0),
    (0, 4, 1, 0),
    (1, 0, 0, 4),
    (1, 0, 3, 1),
    (1, 3, 0, 1),
    (3, 1, 1, 0),
    (4, 0, 0, 1),
]

MEDIUM_COLOR_PATTERNS_6 = [
    (0, 0, 0, 6),
    (0, 0, 3, 3),
    (0, 0, 6, 0),
    (0, 3, 0, 3),
    (0, 3, 3, 0),
    (0, 6, 0, 0),
    (1, 2, 2, 1),
    (2, 1, 1, 2),
    (3, 0, 0, 3),
    (3, 0, 3, 0),
    (3, 3, 0, 0),
    (6, 0, 0, 0),
]

MEDIUM_COLOR_PATTERNS_9 = [
    (0, 0, 0, 9),
    (0, 0, 3, 6),
    (0, 0, 6, 3),
    (0, 0, 9, 0),
    (0, 3, 0, 6),
    (0, 3, 3, 3),
    (0, 3, 6, 0),
    (0, 6, 0, 3),
    (0, 6, 3, 0),
    (0, 9, 0, 0),
    (1, 2, 2, 4),
    (1, 2, 5, 1),
    (1, 5, 2, 1),
    (2, 1, 1, 5),
    (2, 1, 4, 2),
    (2, 4, 1, 2),
    (3, 0, 0, 6),
    (3, 0, 3, 3),
    (3, 0, 6, 0),
    (3, 3, 0, 3),
    (3, 3, 3, 0),
    (3, 6, 0, 0),
    (4, 2, 2, 1),
    (5, 1, 1, 2),
    (6, 0, 0, 3),
    (6, 0, 3, 0),
    (6, 3, 0, 0),
    (9, 0, 0, 0),
]

MEDIUM_COLOR_PATTERNS_10 = [
    (0, 2, 2, 6),
    (0, 2, 5, 3),
    (0, 2, 8, 0),
    (0, 5, 2, 3),
    (0, 5, 5, 0),
    (0, 8, 2, 0),
    (1, 1, 1, 7),
    (1, 1, 4, 4),
    (1, 1, 7, 1),
    (1, 4, 1, 4),
    (1, 4, 4, 1),
    (1, 7, 1, 1),
    (2, 0, 0, 8),
    (2, 0, 3, 5),
    (2, 0, 6, 2),
    (2, 3, 0, 5),
    (2, 3, 3, 2),
    (2, 6, 0, 2),
    (3, 2, 2, 3),
    (3, 2, 5, 0),
    (3, 5, 2, 0),
    (4, 1, 1, 4),
    (4, 1, 4, 1),
    (4, 4, 1, 1),
    (5, 0, 0, 5),
    (5, 0, 3, 2),
    (5, 3, 0, 2),
    (6, 2, 2, 0),
    (7, 1, 1, 1),
    (8, 0, 0, 2),
]

MEDIUM_COLOR_PATTERNS_14 = [
    (m0, m1, m2, 14 - m0 - m1 - m2)
    for m0 in range(15)
    for m1 in range(15 - m0)
    for m2 in range(15 - m0 - m1)
    if (m0 - (14 - m0 - m1 - m2)) % 3 == 0
    and (m1 - m2) % 3 == 0
]


def construct_network_floor_coverage_system_tileable_fixed_corners_color_obstacle(
    grid,
    max_substations=np.inf,
    max_medium_poles=np.inf,
    medium_weight=1.0,
    balance_medium_colors=True,
    solar_total=199,
    use_medium_pole_obstacle_spacing=True,
    medium_pole_obstacle_radius=4,
    use_central_4x4_restriction=False,
):
    """
    Simpler Stage-A network planner with fixed tileable corner substations and no root-selector/prefix variables.

    Variables:
        0:dd             substations
        dd:2*dd          medium electric poles
        2*dd:2*dd+6      optional color witness variables a,b,c,d,X,q

    Objective:
        minimize Ns + 0.25 * medium_weight * Nm

    Constraints:
        - fixed three-corner substations at (8,8), (8,grid-10), (grid-10,8)
        - every possible 5x5 fictitious building placement must be covered
        - optional central 4x4 full electric coverage
        - central 4x4 must be physically unblocked by substations / medium poles
        - fixed-root lower-rank connectivity using the lower-left fixed corner as root
        - optional substation count limit
        - optional medium pole count limit
        - optional solar-panel + medium-pole color completion with exactly solar_total solar panels
        - optional packing-style obstacle non-overlap:
            substation real 2x2 footprint vs. medium pole virtual centered 9x9 footprint when radius=4

    Tileability:
        The three fixed corner substations provide exact substation-substation bridges across both wrapped axes.
    """

    d = grid
    dd = d ** 2

    sub_offset = (1.0, 1.0)
    med_offset = (0.5, 0.5)

    base_size = 2 * dd
    size = base_size

    if balance_medium_colors:
        color_offset = size
        a_var = color_offset + 0
        b_var = color_offset + 1
        c_var = color_offset + 2
        d_var = color_offset + 3
        X_var = color_offset + 4
        q_var = color_offset + 5
        size += 6

    rows = []
    b_lb = []
    b_ub = []

    ## Fixed three-corner substations

    corner_lo = 8
    corner_hi = grid - 10

    corner_substations = [
        corner_lo * grid + corner_lo,
        corner_lo * grid + corner_hi,
        corner_hi * grid + corner_lo,
    ]

    root_substation = corner_substations[0]

    row = np.zeros(size)
    for idx in corner_substations:
        row[idx] = 1
    rows.append(row)
    b_lb.append(3)
    b_ub.append(3)

    ## Substation count limiter

    if np.isfinite(max_substations):
        row = np.zeros(size)
        row[:dd] = 1
        rows.append(row)
        b_lb.append(-np.inf)
        b_ub.append(max_substations)

    ## Medium pole count limiter

    if np.isfinite(max_medium_poles):
        row = np.zeros(size)
        row[dd:2*dd] = 1
        rows.append(row)
        b_lb.append(-np.inf)
        b_ub.append(max_medium_poles)

    ## Packing-style obstacle spacing
    ## Same construction style as the packing objective: build an occupancy matrix and append its transpose.

    if use_medium_pole_obstacle_spacing:
        R = medium_pole_obstacle_radius
        obstacle_A = np.zeros((size, dd))

        for k in range(dd):
            obstacle_A[k, util.block_indices(k, 0, 1, grid)] = 1
            obstacle_A[dd + k, util.block_indices(k, R, R, grid)] = 1

        rows.extend(obstacle_A.T)
        b_lb.extend(-np.inf * np.ones(dd))
        b_ub.extend(np.ones(dd))

    ## Solar + medium-pole color completion feasibility

    if balance_medium_colors:
        color_indices = [[] for _ in range(4)]

        for k in range(dd):
            i = k // grid
            j = k % grid
            color = 2 * (i % 2) + (j % 2)
            color_indices[color].append(k)

        solar_color_matrix = np.array([
            [4, 2, 2, 1],
            [2, 4, 1, 2],
            [2, 1, 4, 2],
            [1, 2, 2, 4],
        ])

        solar_vars = [a_var, b_var, c_var, d_var]

        # Exactly solar_total solar panels total across the four color configurations.
        row = np.zeros(size)
        row[solar_vars] = 1
        rows.append(row)
        b_lb.append(solar_total)
        b_ub.append(solar_total)

        # Medium total congruence: 9*solar_total + M = 4X.
        # For solar_total=199, this is M = 4q + 1.
        residue = (-9 * solar_total) % 4
        row = np.zeros(size)
        row[dd:2*dd] = 1
        row[q_var] = -4
        rows.append(row)
        b_lb.append(residue)
        b_ub.append(residue)

        for color in range(4):
            row = np.zeros(size)

            for t in range(4):
                row[solar_vars[t]] = solar_color_matrix[color, t]

            row[dd + np.array(color_indices[color], dtype=int)] = 1
            row[X_var] = -1

            rows.append(row)
            b_lb.append(0)
            b_ub.append(0)

    ## Coverage matrices

    E_sub = np.zeros((dd, dd))
    E_med = np.zeros((dd, dd))
    C5 = np.zeros((dd, dd))

    for i in range(dd):
        E_sub[i, util.block_indices(i, 8, 9, grid)] = 1
        E_med[i, util.block_indices(i, 3, 3, grid)] = 1
        C5[i, util.block_indices(i, 0, 4, grid)] = 1

    M_sub = np.clip(C5 @ E_sub.T, 0, 1)
    M_med = np.clip(C5 @ E_med.T, 0, 1)

    ## Floor coverage constraints

    for k in range(dd):
        row = np.zeros(size)
        row[np.flatnonzero(M_sub[k])] = 1
        row[dd + np.flatnonzero(M_med[k])] = 1
        rows.append(row)
        b_lb.append(1)
        b_ub.append(np.inf)

    ## Optional central 4x4 full tile coverage

    center_lo = grid // 2 - 2
    center_hi = grid // 2 + 2
    central_tiles = [i * grid + j for i in range(center_lo, center_hi) for j in range(center_lo, center_hi)]

    if use_central_4x4_restriction:
        for k in central_tiles:
            row = np.zeros(size)
            row[np.flatnonzero(E_sub[:, k])] = 1
            row[dd + np.flatnonzero(E_med[:, k])] = 1
            rows.append(row)
            b_lb.append(1)
            b_ub.append(np.inf)

    ## Central 4x4 must be physically unblocked by substations and medium poles

    row = np.zeros(size)

    for tile in central_tiles:
        for s in range(dd):
            if tile in util.block_indices(s, 0, 1, grid):
                row[s] = 1
        row[dd + tile] = 1

    rows.append(row)
    b_lb.append(-np.inf)
    b_ub.append(0)

    ## Connectivity matrices with mixed offsets

    N_sub_sub = np.zeros((dd, dd))
    N_sub_med = np.zeros((dd, dd))
    N_med_sub = np.zeros((dd, dd))
    N_med_med = np.zeros((dd, dd))

    for i in range(dd):
        N_sub_sub[i, util.circle_indices_mixed_offsets(i, 18, grid, source_offset=sub_offset, target_offset=sub_offset, consider_wrapping=False)] = 1
        N_sub_med[i, util.circle_indices_mixed_offsets(i, 9, grid, source_offset=sub_offset, target_offset=med_offset, consider_wrapping=False)] = 1
        N_med_sub[i, util.circle_indices_mixed_offsets(i, 9, grid, source_offset=med_offset, target_offset=sub_offset, consider_wrapping=False)] = 1
        N_med_med[i, util.circle_indices_mixed_offsets(i, 9, grid, source_offset=med_offset, target_offset=med_offset, consider_wrapping=False)] = 1

    ## Fixed-root lower-rank connectivity

    rank = np.arange(dd)
    rank[root_substation] = -1

    for j in range(dd):
        if j == root_substation:
            continue

        row = np.zeros(size)
        row[j] = 1

        sub_parents = np.flatnonzero(N_sub_sub[:, j])
        sub_parents = sub_parents[rank[sub_parents] < rank[j]]

        med_parents = np.flatnonzero(N_med_sub[:, j])
        med_parents = med_parents[rank[med_parents] < rank[j]]

        row[sub_parents] -= 1
        row[dd + med_parents] -= 1

        rows.append(row)
        b_lb.append(-np.inf)
        b_ub.append(0)

    for j in range(dd):
        row = np.zeros(size)
        row[dd + j] = 1

        sub_parents = np.flatnonzero(N_sub_med[:, j])
        sub_parents = sub_parents[rank[sub_parents] < rank[j]]

        med_parents = np.flatnonzero(N_med_med[:, j])
        med_parents = med_parents[rank[med_parents] < rank[j]]

        row[sub_parents] -= 1
        row[dd + med_parents] -= 1

        rows.append(row)
        b_lb.append(-np.inf)
        b_ub.append(0)

    A_total = np.vstack(rows)
    b_lb = np.array(b_lb)
    b_ub = np.array(b_ub)

    n = size

    c = np.zeros(n)
    c[0:dd] = 1
    c[dd:2*dd] = 0.25 * medium_weight

    lb = np.zeros(n)
    ub = np.ones(n)

    if balance_medium_colors:
        ub[a_var] = solar_total
        ub[b_var] = solar_total
        ub[c_var] = solar_total
        ub[d_var] = solar_total
        ub[X_var] = 9 * solar_total + dd
        ub[q_var] = dd

    integrality = np.ones(n)

    return A_total, b_lb, b_ub, n, c, lb, ub, integrality


