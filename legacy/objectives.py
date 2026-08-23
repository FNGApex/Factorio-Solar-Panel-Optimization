import numpy as np
import parameters as parameters
from support import utilities as util


def construct_restrictive_solver(
    grid,
    roboport_substitution_factor=4,
    *,
    min_substations=None,
    max_substations=None,
    min_medium_poles=None,
    max_medium_poles=None,
):
    """
    Chooses the packing and the electric network simultaneously:
        0:dd                solar panels
        dd:2*dd             accumulators
        2*dd:3*dd           substations
        3*dd:4*dd           roboports
        4*dd:5*dd           medium poles / 1x1 blockers
        5*dd                power variable z

    Objective:
        maximize z, represented as minimize -z.

    Connectivity:
        Fixed-root lower-rank connectivity with the root fixed at the
        lower-left corner substation. Connectivity uses Factorio wire-center
        offsets:
            sub -> sub: range 18, (1.0, 1.0) to (1.0, 1.0)
            sub -> med: range  9, (1.0, 1.0) to (0.5, 0.5)
            med -> sub: range  9, (0.5, 0.5) to (1.0, 1.0)
            med -> med: range  9, (0.5, 0.5) to (0.5, 0.5)

    Tileability:
        Three corner substations are fixed so tileability is ensured automatically

    Roboports:
        Fixed to the original central placement(s), with at least one tile of
        every 4x4 roboport covered by a substation or medium pole. The full
        4x4 area is not required to be covered.

    Optional network-size limits:
        min_substations <= total substations <= max_substations
        min_medium_poles <= total medium poles <= max_medium_poles

        A limit left as None is not imposed. The three fixed corner substations
        mean that every feasible solution contains at least three substations
        even when min_substations is None or less than three.
    """

    roboport_count = 2
    if grid == 50:
        roboport_count -= 1

    d = grid
    dd = d**2
    size = 5*dd + 1

    count_limits = (
        ("substations", min_substations, max_substations, 3),
        ("medium poles", min_medium_poles, max_medium_poles, 0),
    )
    for name, minimum, maximum, required_minimum in count_limits:
        for label, value in (("minimum", minimum), ("maximum", maximum)):
            if value is None:
                continue
            if isinstance(value, bool) or int(value) != value:
                raise ValueError(f"The {label} number of {name} must be an integer.")
            if not 0 <= value <= dd:
                raise ValueError(
                    f"The {label} number of {name} must be between 0 and {dd}."
                )
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError(
                f"The minimum number of {name} cannot exceed the maximum."
            )
        if maximum is not None and maximum < required_minimum:
            raise ValueError(
                f"At least {required_minimum} {name} are fixed or required."
            )

    sub_offset = (1.0, 1.0)
    med_offset = (0.5, 0.5)

    ## Basic placement matrix and bounds

    A = np.zeros((size, dd))

    # Solar panels, 3x3.
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 2, grid)
        A[i, block_indices] = 1

    # Accumulators, 2x2.
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 1, grid)
        A[dd + i, block_indices] = 1

    # Substations, 2x2.
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 1, grid)
        A[2*dd + i, block_indices] = 1

    # Roboports, 4x4.
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 3, grid)
        A[3*dd + i, block_indices] = 1

    # Medium electric poles, 1x1.
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 0, grid)
        A[4*dd + i, block_indices] = 1

    # Each tile can be occupied by at most one building; empty tiles allowed.
    b_ub = np.ones(dd)
    b_lb = np.zeros(dd)

    ## Roboport count

    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[3*dd:4*dd, 0] = 1
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [roboport_count]))
    b_lb = np.concatenate((b_lb, [roboport_count]))

    ## Fixed roboport placement

    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[3*dd:4*dd, 0] = 1
    if roboport_count == 1:
        roboport_roots = (1173,)
    else:
        roboport_roots = (2323, 7373)
    for root in roboport_roots:
        single_column_constraint[3*dd + root, 0] = 0
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [0]))
    b_lb = np.concatenate((b_lb, [0]))

    ## Fixed corner substations for tileability

    corner_lo = 8
    corner_hi = grid - 10

    corner_substations = [
        corner_lo * grid + corner_lo,
        corner_lo * grid + corner_hi,
        corner_hi * grid + corner_lo,
    ]

    root_substation = corner_substations[0]

    single_column_constraint = np.zeros((size, 1))
    for idx in corner_substations:
        single_column_constraint[2*dd + idx, 0] = 1
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [3]))
    b_lb = np.concatenate((b_lb, [3]))

    ## Optional substation and medium-pole count limits

    for start, stop, minimum, maximum in (
        (2*dd, 3*dd, min_substations, max_substations),
        (4*dd, 5*dd, min_medium_poles, max_medium_poles),
    ):
        if minimum is None and maximum is None:
            continue
        single_column_constraint = np.zeros((size, 1))
        single_column_constraint[start:stop, 0] = 1
        A = np.hstack((A, single_column_constraint))
        b_lb = np.concatenate((
            b_lb,
            [-np.inf if minimum is None else minimum],
        ))
        b_ub = np.concatenate((
            b_ub,
            [np.inf if maximum is None else maximum],
        ))

    ## Power constraints

    # z <= solar-supported power.
    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[0:dd, 0] = -parameters.SOLAR_PANEL_POWER * parameters.ETA_S
    single_column_constraint[-1, 0] = 1
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [0]))
    b_lb = np.concatenate((b_lb, [-np.inf]))

    # z <= accumulator-supported power.
    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[dd:2*dd, 0] = -parameters.ACCUMULATOR_CHARGE / parameters.DAY_DURATION / parameters.C_ON
    single_column_constraint[3*dd:4*dd, 0] = -parameters.ACCUMULATOR_CHARGE / parameters.DAY_DURATION / parameters.C_ON * roboport_substitution_factor
    single_column_constraint[-1, 0] = 1
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [0]))
    b_lb = np.concatenate((b_lb, [-np.inf]))

    ## Electric coverage matrices

    E_sub = np.zeros((dd, dd))
    E_med = np.zeros((dd, dd))
    Cs = np.zeros((dd, dd))
    Cc = np.zeros((dd, dd))

    for i in range(dd):
        # Substation electric coverage: 18x18, continued across cell borders.
        block_indices = util.block_indices(i, 8, 9, grid)
        E_sub[i, block_indices] = 1

        # Medium pole electric coverage: 7x7, continued across cell borders.
        block_indices = util.block_indices(i, 3, 3, grid)
        E_med[i, block_indices] = 1

        # Solar panels: 3x3.
        block_indices = util.block_indices(i, 0, 2, grid)
        Cs[i, block_indices] = 1

        # Accumulators: 2x2.
        block_indices = util.block_indices(i, 0, 1, grid)
        Cc[i, block_indices] = 1

    ## At least one tile of each fixed 4x4 roboport must have electricity.

    for root in roboport_roots:
        root_row, root_column = divmod(root, grid)
        roboport_tiles = [
            row * grid + column
            for row in range(root_row, root_row + 4)
            for column in range(root_column, root_column + 4)
        ]
        substation_providers = np.flatnonzero(
            np.any(E_sub[:, roboport_tiles] > 0.5, axis=1)
        )
        medium_providers = np.flatnonzero(
            np.any(E_med[:, roboport_tiles] > 0.5, axis=1)
        )

        single_column_constraint = np.zeros((size, 1))
        single_column_constraint[
            2*dd + substation_providers,
            0,
        ] = 1
        single_column_constraint[
            4*dd + medium_providers,
            0,
        ] = 1
        A = np.hstack((A, single_column_constraint))
        b_lb = np.concatenate((b_lb, [1]))
        b_ub = np.concatenate((b_ub, [np.inf]))

    M1 = np.clip(Cs @ E_sub.T, 0, 1)
    M3 = np.clip(Cs @ E_med.T, 0, 1)
    M2 = np.clip(Cc @ E_sub.T, 0, 1)
    M4 = np.clip(Cc @ E_med.T, 0, 1)

    ## Connectivity matrices with physical mixed offsets.  Rows are source
    ## roots and columns are target roots, so N_*[:, j] gives possible parents
    ## for target j directly; transposing reverses the half-tile mixed offset.

    N_sub_sub = np.zeros((dd, dd))
    N_sub_med = np.zeros((dd, dd))
    N_med_sub = np.zeros((dd, dd))
    N_med_med = np.zeros((dd, dd))

    for i in range(dd):
        N_sub_sub[i, util.circle_indices_mixed_offsets(i, 18, grid, source_offset=sub_offset, target_offset=sub_offset, consider_wrapping=False)] = 1
        N_sub_med[i, util.circle_indices_mixed_offsets(i, 9, grid, source_offset=sub_offset, target_offset=med_offset, consider_wrapping=False)] = 1
        N_med_sub[i, util.circle_indices_mixed_offsets(i, 9, grid, source_offset=med_offset, target_offset=sub_offset, consider_wrapping=False)] = 1
        N_med_med[i, util.circle_indices_mixed_offsets(i, 9, grid, source_offset=med_offset, target_offset=med_offset, consider_wrapping=False)] = 1

    ## Fixed-root lower-rank connectivity constraints

    conn_rows = []
    conn_lb = []
    conn_ub = []

    # The fixed root is first; everything else follows natural index order.
    rank = np.arange(dd)
    rank[root_substation] = -1

    # sub_j <= lower-rank connected parents, except fixed root.
    for j in range(dd):
        if j == root_substation:
            continue

        row = np.zeros(size)
        row[2*dd + j] = 1

        sub_parents = np.flatnonzero(N_sub_sub[:, j])
        sub_parents = sub_parents[rank[sub_parents] < rank[j]]

        med_parents = np.flatnonzero(N_med_sub[:, j])
        med_parents = med_parents[rank[med_parents] < rank[j]]

        row[2*dd + sub_parents] -= 1
        row[4*dd + med_parents] -= 1

        conn_rows.append(row)
        conn_lb.append(-np.inf)
        conn_ub.append(0)

    # med_j <= lower-rank connected parents.
    for j in range(dd):
        row = np.zeros(size)
        row[4*dd + j] = 1

        sub_parents = np.flatnonzero(N_sub_med[:, j])
        sub_parents = sub_parents[rank[sub_parents] < rank[j]]

        med_parents = np.flatnonzero(N_med_med[:, j])
        med_parents = med_parents[rank[med_parents] < rank[j]]

        row[2*dd + sub_parents] -= 1
        row[4*dd + med_parents] -= 1

        conn_rows.append(row)
        conn_lb.append(-np.inf)
        conn_ub.append(0)

    C_conn = np.vstack(conn_rows)
    c_conn_lb = np.array(conn_lb)
    c_conn_ub = np.array(conn_ub)

    ## Coverage constraints for powered buildings

    I = np.eye(dd)
    Z = np.zeros((dd, dd))

    M = np.block([
        [I, Z, -M1, Z, -M3],
        [Z, I, -M2, Z, -M4],
    ])

    zero_col = np.zeros((2*dd, 1))
    M = np.hstack([M, zero_col])

    m_ub = np.zeros(2*dd)
    m_lb = -np.inf * np.ones(2*dd)

    A_total = np.vstack([A.T, M, C_conn])

    b_lb = np.hstack([b_lb, m_lb, c_conn_lb])
    b_ub = np.hstack([b_ub, m_ub, c_conn_ub])

    ## Return model arrays

    n = size

    c = np.zeros(n)
    c[-1] = -1

    lb = np.zeros(n)
    ub = np.ones(n)
    ub[-1] = np.inf

    integrality = np.ones(n)
    integrality[-1] = 0

    return A_total, b_lb, b_ub, n, c, lb, ub, integrality


def construct_matrix_coverage_fixed_network(
    grid,
    substation_slice,
    medium_pole_slice,
    min_power=np.inf,
    roboport_substitution_factor=4,
    periodic_electric_coverage=True,
):

    """
    Chooses the packing and the electric network simultaneously:
        0:dd                solar panels
        dd:2*dd             accumulators
        2*dd:3*dd           substations
        3*dd:4*dd           roboports
        4*dd:5*dd           medium poles / 1x1 blockers
        5*dd                power variable z

    Objective:
        maximize z, represented as minimize -z.

    Constraints:
        - Substations and medium poles are completely fixed to the values in substation_slice and medium_pole_slice
        - Roboport placement and count
        - At fixed network, the maximum power is trivial, the packing is the problem to solve, so min_power is introduced so that 
        if the bound falls instantly below that, the configuration can be discarded right away.
    """


    roboport_count = 2

    if grid == 50:
        roboport_count -= 1

    d = grid
    dd = d**2
    size = 5*dd + 1

    substation_slice = np.asarray(substation_slice).reshape(dd)
    medium_pole_slice = np.asarray(medium_pole_slice).reshape(dd)

    ## Basic Placement matrix and Bounds

    A = np.zeros((size, dd))

    # Solar panels
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 2, grid)
        A[i, block_indices] = 1

    # Accumulators
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 1, grid)
        A[dd+i, block_indices] = 1

    # Substations
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 1, grid)
        A[2*dd+i, block_indices] = 1

    # Roboports
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 3, grid)
        A[3*dd+i, block_indices] = 1

    # Medium Electric Poles
    for i in range(dd):
        block_indices = util.block_indices(i, 0, 0, grid)
        A[4*dd+i, block_indices] = 1

    # Empty spaces allowed.
    b_ub = np.ones(dd)
    b_lb = np.zeros(dd)

    ## Roboport Count

    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[3*dd:4*dd, 0] = 1
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [roboport_count]))
    b_lb = np.concatenate((b_lb, [roboport_count]))

    ## Roboport Placement

    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[3*dd:4*dd, 0] = 1

    if roboport_count == 1:
        single_column_constraint[3*dd+1173, 0] = 0
    else:
        single_column_constraint[3*dd+2323, 0] = 0
        single_column_constraint[3*dd+7373, 0] = 0

    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [0]))
    b_lb = np.concatenate((b_lb, [0]))

    ## Power Constraints

    # z <= solar power
    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[0:dd, 0] = -parameters.SOLAR_PANEL_POWER * parameters.ETA_S
    single_column_constraint[-1, 0] = 1
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [0]))
    b_lb = np.concatenate((b_lb, [-np.inf]))

    # z <= accumulator-supported power
    single_column_constraint = np.zeros((size, 1))
    single_column_constraint[dd:2*dd, 0] = -parameters.ACCUMULATOR_CHARGE / parameters.DAY_DURATION / parameters.C_ON
    single_column_constraint[3*dd:4*dd, 0] = -parameters.ACCUMULATOR_CHARGE / parameters.DAY_DURATION / parameters.C_ON * roboport_substitution_factor
    single_column_constraint[-1, 0] = 1
    A = np.hstack((A, single_column_constraint))
    b_ub = np.concatenate((b_ub, [0]))
    b_lb = np.concatenate((b_lb, [-np.inf]))

    ## Coverage Constraint Block

    E_sub = np.zeros((dd, dd))
    E_med = np.zeros((dd, dd))
    Cs = np.zeros((dd, dd))
    Cc = np.zeros((dd, dd))

    for i in range(dd):

        # Substations
        block_indices = util.block_indices(
            i,
            8,
            9,
            grid,
            consider_wrapping=periodic_electric_coverage,
        )
        E_sub[i, block_indices] = 1

        # Medium Poles
        block_indices = util.block_indices(
            i,
            3,
            3,
            grid,
            consider_wrapping=periodic_electric_coverage,
        )
        E_med[i, block_indices] = 1

        # Solar Panels
        block_indices = util.block_indices(i, 0, 2, grid)
        Cs[i, block_indices] = 1

        # Accumulators
        block_indices = util.block_indices(i, 0, 1, grid)
        Cc[i, block_indices] = 1

    M1 = Cs @ E_sub.T
    M1 = np.clip(M1, 0, 1)

    M3 = Cs @ E_med.T
    M3 = np.clip(M3, 0, 1)

    M2 = Cc @ E_sub.T
    M2 = np.clip(M2, 0, 1)

    M4 = Cc @ E_med.T
    M4 = np.clip(M4, 0, 1)

    ## Final matrix building

    I = np.eye(dd)
    Z = np.zeros((dd, dd))

    M = np.block([
        [I, Z, -M1, Z, -M3],
        [Z, I, -M2, Z, -M4],
    ])

    zero_col = np.zeros((2*dd, 1))
    M = np.hstack([M, zero_col])

    m_ub = np.zeros(2*dd)
    m_lb = -np.inf*np.ones(2*dd)

    A_total = np.vstack([A.T, M])

    b_lb = np.hstack([b_lb, m_lb])
    b_ub = np.hstack([b_ub, m_ub])

    ## RHS

    n = 5*dd + 1

    c = np.zeros(n)
    c[-1] = -1

    lb = np.zeros(n)
    ub = np.ones(n)

    # Fix substations and medium poles to the supplied network.
    lb[2*dd:3*dd] = substation_slice
    ub[2*dd:3*dd] = substation_slice

    lb[4*dd:5*dd] = medium_pole_slice
    ub[4*dd:5*dd] = medium_pole_slice

    ub[-1] = np.inf
    lb[-1] = min_power
    
    integrality = np.ones(n)
    integrality[-1] = 0

    return A_total, b_lb, b_ub, n, c, lb, ub, integrality
