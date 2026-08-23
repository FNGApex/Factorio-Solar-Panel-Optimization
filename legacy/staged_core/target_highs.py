"""Target-directed free-coordinate search for an exact 8316 packing.

The ordinary Stage-B power LP is a useful bound, but it smooths together the
two packing requirements.  At the 8316 target the geometry is much sharper:
198 3x3 solar panels and 168 2x2 accumulators must exactly cover every tile
not occupied by the 5+10 electrical network and the fixed 4x4 roboport.

This search scores networks by the minimum fractional exact-cover defect for
that target.  It explores coordinated chain, branch, shear, and basin-splice
moves that can cross a valley in the ordinary power bound.
"""

from __future__ import annotations

from itertools import combinations
import random
from types import SimpleNamespace

import numpy as np
import scipy.sparse as sp

from staged_core.network_highs import (
    DD,
    GRID,
    CoordinateDestroyRepair,
    FreeCoordinateLayout,
    FreePeriodicOracle,
    index_coordinate,
)


TARGET_SOLAR = 198
TARGET_ACCUMULATORS = 168
TARGET_POWER = 8316.0
ROBOT_ROOT = (23, 23)
ROBOT_SIZE = 4


def destroy_repair_args():
    """Arguments used by the established coordinate repair constructor."""
    return SimpleNamespace(
        translation_radius=8,
        coordinate_pool=700,
        seam_pool=240,
        local_radius=5,
        shallow_edge_bonus=14.0,
        axial_edge_penalty=6.0,
        target_axial_edges=4,
        target_shallow_edges=4,
        shallow_excess_penalty=10.0,
        moderate_edge_penalty=6.0,
        deep_edge_penalty=16.0,
        degree_two_bonus=8.0,
        leaf_penalty=6.0,
        construction_noise=35.0,
        construction_elite=18,
        dual_guidance_weight=0.0,
        exact_repair_pool=18,
        repair_steps=28,
        repair_temperature=250.0,
        local_destroy=3,
        discovery_min_changes=4,
        discovery_max_changes=9,
        walk_step_factor=3,
        snake_min_poles=3,
        snake_max_poles=6,
        snake_attempts=3,
        improvement_move_limit=6,
        construction_attempts=10,
        basin_snake_probability=0.75,
        improvement_snake_probability=0.65,
        discovery_snake_probability=0.75,
        translation_probability=0.0,
        walk_probability=0.75,
        scaffold_probability=0.65,
    )


def placement_matrix(size: int) -> sp.csr_matrix:
    rows = []
    columns = []
    for root in range(DD):
        row, column = divmod(root, GRID)
        for row_offset in range(size):
            for column_offset in range(size):
                tile = (
                    ((row + row_offset) % GRID) * GRID
                    + (column + column_offset) % GRID
                )
                rows.append(tile)
                columns.append(root)
    return sp.csr_matrix(
        (
            np.ones(len(rows)),
            (rows, columns),
        ),
        shape=(DD, DD),
    )


SOLAR_PLACEMENT = placement_matrix(3)
ACCUMULATOR_PLACEMENT = placement_matrix(2)
ROBOT_INDICES = tuple(
    (ROBOT_ROOT[0] + row_offset) * GRID
    + ROBOT_ROOT[1]
    + column_offset
    for row_offset in range(ROBOT_SIZE)
    for column_offset in range(ROBOT_SIZE)
)


def mask_indices(mask: int):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def packing_parameters(
    layout: FreeCoordinateLayout,
    oracle: FreePeriodicOracle,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    occupied = 0
    for index in layout.substation_indices:
        occupied |= oracle.substation_footprints[index]
    for index in layout.medium_indices:
        occupied |= oracle.medium_footprints[index]
    for index in ROBOT_INDICES:
        occupied |= 1 << index

    free = np.ones(DD)
    free[np.fromiter(mask_indices(occupied), dtype=int)] = 0
    if int(np.sum(1 - free)) != 46:
        raise ValueError("The target network must occupy exactly 46 tiles.")

    electric = oracle.electric_union(layout)
    electric_vector = np.zeros(DD)
    electric_vector[
        np.fromiter(mask_indices(electric), dtype=int)
    ] = 1
    solar_eligible = (
        np.asarray(SOLAR_PLACEMENT.T @ electric_vector).ravel() > 0
    )
    accumulator_eligible = (
        np.asarray(
            ACCUMULATOR_PLACEMENT.T @ electric_vector
        ).ravel()
        > 0
    )
    return free, solar_eligible, accumulator_eligible


def shifted_index(index: int, row_shift: int, column_shift: int) -> int:
    row, column = divmod(index, GRID)
    return (
        ((row + row_shift) % GRID) * GRID
        + (column + column_shift) % GRID
    )


def replace_group(
    layout: FreeCoordinateLayout,
    kind: str,
    selected,
    replacements,
) -> FreeCoordinateLayout:
    if kind == "med":
        retained = set(layout.medium_indices) - set(selected)
        return FreeCoordinateLayout.create(
            layout.substation_indices,
            (*retained, *replacements),
        )
    retained = set(layout.substation_indices) - set(selected)
    return FreeCoordinateLayout.create(
        (*retained, *replacements),
        layout.medium_indices,
    )


def connected_subsets(layout, oracle, minimum=2, maximum=6):
    mediums = layout.medium_indices
    adjacency = {
        index: {
            other
            for other in mediums
            if other != index
            and oracle.pair_edge("med", index, "med", other) is not None
        }
        for index in mediums
    }
    for size in range(minimum, min(maximum, len(mediums)) + 1):
        for subset in combinations(mediums, size):
            selected = set(subset)
            reached = {subset[0]}
            frontier = [subset[0]]
            while frontier:
                current = frontier.pop()
                for neighbor in adjacency[current] & selected - reached:
                    reached.add(neighbor)
                    frontier.append(neighbor)
            if len(reached) == size:
                yield subset


def simple_paths(layout, oracle, maximum=7, limit=320):
    mediums = layout.medium_indices
    adjacency = {
        index: tuple(
            other
            for other in mediums
            if other != index
            and oracle.pair_edge("med", index, "med", other) is not None
        )
        for index in mediums
    }
    paths = set()

    def visit(path):
        if len(paths) >= limit:
            return
        if len(path) >= 3:
            forward = tuple(path)
            reverse = tuple(reversed(path))
            paths.add(min(forward, reverse))
        if len(path) >= maximum:
            return
        for neighbor in adjacency[path[-1]]:
            if neighbor not in path:
                visit([*path, neighbor])

    for start in mediums:
        visit([start])
        if len(paths) >= limit:
            break
    return tuple(paths)


def add_feasible(
    proposals,
    candidate,
    oracle,
    seen,
    cap,
):
    if (
        len(proposals) >= cap
        or candidate.key in seen
        or candidate.key in proposals
    ):
        return
    if oracle.diagnose(candidate).feasible:
        proposals[candidate.key] = candidate


def structured_candidates(
    parent,
    donors,
    oracle,
    rng,
    cap,
    radius,
    seen,
):
    proposals = {}
    offsets = [
        (row_shift, column_shift)
        for row_shift in range(-radius, radius + 1)
        for column_shift in range(-radius, radius + 1)
        if (
            (row_shift or column_shift)
            and max(abs(row_shift), abs(column_shift)) <= radius
        )
    ]
    rng.shuffle(offsets)

    # Translate connected medium-pole segments.  Moving a whole segment keeps
    # its internal skewed geometry and crosses distance 4+ in a useful way.
    subsets = list(connected_subsets(parent, oracle))
    rng.shuffle(subsets)
    for subset in subsets:
        for row_shift, column_shift in offsets:
            replacements = [
                shifted_index(index, row_shift, column_shift)
                for index in subset
            ]
            candidate = replace_group(
                parent,
                "med",
                subset,
                replacements,
            )
            add_feasible(
                proposals,
                candidate,
                oracle,
                seen,
                cap,
            )
            if len(proposals) >= cap:
                return tuple(proposals.values())

    # Shear a connected path perpendicular to its overall direction.  This
    # deliberately turns aligned runs into doglegs and snaking chains.
    paths = list(simple_paths(parent, oracle))
    rng.shuffle(paths)
    for path in paths:
        start_row, start_column = index_coordinate(path[0])
        end_row, end_column = index_coordinate(path[-1])
        row_span = end_row - start_row
        column_span = end_column - start_column
        perpendiculars = (
            ((0, 1), (0, -1))
            if abs(row_span) >= abs(column_span)
            else ((1, 0), (-1, 0))
        )
        for perpendicular in perpendiculars:
            levels = np.rint(
                np.linspace(-2, 2, len(path))
            ).astype(int)
            replacements = [
                shifted_index(
                    index,
                    int(level * perpendicular[0]),
                    int(level * perpendicular[1]),
                )
                for index, level in zip(path, levels)
            ]
            candidate = replace_group(
                parent,
                "med",
                path,
                replacements,
            )
            add_feasible(
                proposals,
                candidate,
                oracle,
                seen,
                cap,
            )
            if len(proposals) >= cap:
                return tuple(proposals.values())

    # Translate one substation with a small attached medium-pole branch.
    for substation in parent.substation_indices:
        attached = [
            medium
            for medium in parent.medium_indices
            if oracle.pair_edge(
                "sub",
                substation,
                "med",
                medium,
            )
            is not None
        ]
        for branch_size in range(2, min(4, len(attached)) + 1):
            branches = list(combinations(attached, branch_size))
            rng.shuffle(branches)
            for branch in branches:
                selected = (substation, *branch)
                for row_shift, column_shift in offsets[:24]:
                    new_substation = shifted_index(
                        substation,
                        row_shift,
                        column_shift,
                    )
                    new_mediums = [
                        shifted_index(
                            index,
                            row_shift,
                            column_shift,
                        )
                        for index in branch
                    ]
                    retained_substations = (
                        set(parent.substation_indices) - {substation}
                    )
                    retained_mediums = (
                        set(parent.medium_indices) - set(branch)
                    )
                    candidate = FreeCoordinateLayout.create(
                        (*retained_substations, new_substation),
                        (*retained_mediums, *new_mediums),
                    )
                    add_feasible(
                        proposals,
                        candidate,
                        oracle,
                        seen,
                        cap,
                    )
                    if len(proposals) >= cap:
                        return tuple(proposals.values())

    # Splice coordinate groups from structurally distinct good basins.
    if donors:
        for _ in range(1200):
            donor = rng.choice(donors)
            medium_count = rng.randint(3, 7)
            removed_mediums = rng.sample(
                list(parent.medium_indices),
                medium_count,
            )
            retained_mediums = (
                set(parent.medium_indices) - set(removed_mediums)
            )
            donor_mediums = [
                index
                for index in donor.medium_indices
                if index not in retained_mediums
            ]
            if len(donor_mediums) < medium_count:
                continue
            inserted_mediums = rng.sample(
                donor_mediums,
                medium_count,
            )

            substations = parent.substation_indices
            if rng.random() < 0.45:
                substation_count = rng.randint(1, 3)
                removed_substations = rng.sample(
                    list(parent.substation_indices),
                    substation_count,
                )
                retained_substations = (
                    set(parent.substation_indices)
                    - set(removed_substations)
                )
                donor_substations = [
                    index
                    for index in donor.substation_indices
                    if index not in retained_substations
                ]
                if len(donor_substations) < substation_count:
                    continue
                inserted_substations = rng.sample(
                    donor_substations,
                    substation_count,
                )
                substations = (
                    *retained_substations,
                    *inserted_substations,
                )
            candidate = FreeCoordinateLayout.create(
                substations,
                (*retained_mediums, *inserted_mediums),
            )
            add_feasible(
                proposals,
                candidate,
                oracle,
                seen,
                cap,
            )
            if len(proposals) >= cap:
                break
    return tuple(proposals.values())


def expanded_parent_candidates(
    parent,
    donors,
    oracle,
    random_seed,
    cap,
    radius,
    seen,
    guidance_dual=None,
    discovery_probability=0.35,
):
    """Generate one parent's macros with an independent repair engine."""
    rng = random.Random(random_seed)
    proposals = {
        candidate.key: candidate
        for candidate in structured_candidates(
            parent,
            donors,
            oracle,
            rng,
            max(1, cap // 2),
            radius,
            seen,
        )
    }
    destroy_repair = CoordinateDestroyRepair(
        oracle,
        destroy_repair_args(),
        rng,
    )
    attempts = 0
    while attempts < cap * 3 and len(proposals) < cap:
        attempts += 1
        donor = rng.choice(donors) if donors else None
        discovery = rng.random() < discovery_probability
        candidate = destroy_repair.generate(
            parent,
            donor,
            discovery=discovery,
            guidance_dual=guidance_dual,
            basin=not discovery,
            move_limit=6,
        )
        if (
            candidate is None
            or candidate.key in seen
            or candidate.key in proposals
        ):
            continue
        if oracle.diagnose(candidate).feasible:
            proposals[candidate.key] = candidate
    return tuple(proposals.values())


_PROCESS_ORACLE = None


def expanded_parent_candidates_process(task):
    """Process-pool entry point; each worker constructs its oracle once."""
    global _PROCESS_ORACLE
    if _PROCESS_ORACLE is None:
        _PROCESS_ORACLE = FreePeriodicOracle()
    if len(task) == 8:
        (
            parent,
            donors,
            random_seed,
            cap,
            radius,
            seen,
            guidance_dual,
            discovery_probability,
        ) = task
    elif len(task) == 7:
        (
            parent,
            donors,
            random_seed,
            cap,
            radius,
            seen,
            guidance_dual,
        ) = task
        discovery_probability = 0.35
    else:
        (
            parent,
            donors,
            random_seed,
            cap,
            radius,
            seen,
        ) = task
        guidance_dual = None
        discovery_probability = 0.35
    return expanded_parent_candidates(
        parent,
        donors,
        _PROCESS_ORACLE,
        random_seed,
        cap,
        radius,
        seen,
        guidance_dual,
        discovery_probability,
    )


def write_target_packing(path, layout, solar, accumulators):
    network = layout.network_vector()
    with path.open("w") as handle:
        handle.write("# Exact target 8316 Stage-B packing\n")
        handle.write(
            "# Model semantics = v2 wire_centers=physical "
            "electric_coverage=periodic standalone_connectivity=True\n"
        )
        for index in range(DD):
            handle.write(f"x[{index}] {int(solar[index])}\n")
        for index in range(DD):
            handle.write(
                f"x[{DD + index}] {int(accumulators[index])}\n"
            )
        for index in range(DD):
            handle.write(
                f"x[{2 * DD + index}] {int(network[index])}\n"
            )
        robot = np.zeros(DD, dtype=int)
        robot[ROBOT_ROOT[0] * GRID + ROBOT_ROOT[1]] = 1
        for index in range(DD):
            handle.write(f"x[{3 * DD + index}] {int(robot[index])}\n")
        for index in range(DD):
            handle.write(
                f"x[{4 * DD + index}] "
                f"{int(network[DD + index])}\n"
            )
        handle.write(f"x[{5 * DD}] {TARGET_POWER}\n")


