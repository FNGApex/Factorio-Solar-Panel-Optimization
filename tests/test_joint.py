"""The joint model must agree with the staged one where both can answer."""

from factorio_solar import config as cfg
from factorio_solar import network
from factorio_solar.backends import cpsat


def test_joint_matches_staged_optimum_on_18x18():
    """18x18 is small enough to solve both ways; the answers must match.

    The staged model is given the lattice pole; the joint model has to find a
    pole position for itself. Both should reach 3150 kW.
    """
    config = cfg.load("config/runs/nauvis_18x18_legendary_none_3150kw.toml")

    substations, poles = network.build(config)
    staged_model, staged_handles = cpsat.build_stage_b(
        config, substations=substations, medium_poles=poles)
    staged = cpsat.solve(config, staged_model, staged_handles,
                         workers=4, seconds=120)

    joint_model, joint_handles = cpsat.build_joint(
        config, medium_poles=1, self_contained=False)
    joint = cpsat.solve(config, joint_model, joint_handles,
                        workers=4, seconds=120)

    assert staged.proven_optimal and joint.proven_optimal
    assert joint.power_kw == staged.power_kw
    assert len(joint.medium_poles) == 1


def test_joint_reports_the_network_it_chose():
    """A joint solution carries its own network, not the config's."""
    config = cfg.load("config/runs/nauvis_18x18_legendary_none_3150kw.toml")
    model, handles = cpsat.build_joint(config, medium_poles=1,
                                       self_contained=False)
    solution = cpsat.solve(config, model, handles, workers=4, seconds=120)

    assert len(solution.medium_poles) == 1
    root = solution.medium_poles[0]
    assert 0 <= root < config.area
    # every panel must touch a tile the chosen pole powers
    powered = set(int(t) for t in handles["torus"].window(
        root, *config.medium_pole.supply_window))
    for panel in solution.panels:
        tiles = {int(t) for t in handles["torus"].footprint(
            panel, config.solar.size)}
        assert tiles & powered


def test_joint_needs_a_distributor():
    config = cfg.load("config/runs/nauvis_18x18_legendary_none_3150kw.toml")
    try:
        cpsat.build_joint(config)
    except ValueError as error:
        assert "at least one distributor" in str(error)
    else:
        raise AssertionError("build_joint accepted an empty network")
