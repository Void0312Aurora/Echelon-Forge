"""Non-executing declaration qualification for an ordinary temperature display.

The standalone room fixture exercises readouts of published temperatures.
These tests exercise the existing typed declaration checker, not native
admission, state-owner replacement, or scheduling.
"""

from dataclasses import replace
from pathlib import Path

from python.mechanisms.ports import GraphEdge, MechanismSpec, compile_mechanism_graph
from python.mechanisms.reference_physics import room_temperature_graph
from tests.support.standalone_cpp_fixture import run_standalone_cpp_fixture


def _with_readout(*, clock="per_second"):
    room = room_temperature_graph()
    nodes = dict(room.nodes)
    published = nodes["publish"].outputs[0]
    nodes["readout"] = MechanismSpec(
        "qualification.room_readout",
        "1",
        inputs=(published,),
        clock=clock,
        # As required by the existing per_second declaration contract. No
        # persistent shard or writer is declared by this read-only stub.
        stateful=clock == "per_second",
    )
    result = compile_mechanism_graph(
        "qualification.room_readout",
        nodes,
        (*room.edges, GraphEdge("publish", published.name, "readout", published.name)),
        external_inputs=room.external_inputs,
    )
    return room, result


def test_room_display_can_declare_an_explicit_published_temperature_read():
    room, result = _with_readout()
    assert room.valid and result.valid
    assert result.identity_digest != room.identity_digest
    assert "readout" not in dict(room.nodes)
    assert dict(result.nodes)["readout"].inputs == dict(room.nodes)["publish"].outputs
    assert dict(result.nodes)["readout"].outputs == ()


def test_room_mean_cannot_be_used_as_an_individual_temperature_representation():
    room = room_temperature_graph()
    individual = dict(room.nodes)["publish"].outputs[0]
    mean = replace(individual, schema="qualification.RoomMeanTemperature.v1")
    graph = compile_mechanism_graph(
        "qualification.room_mean_as_temperature",
        {
            "mean_readout": MechanismSpec("qualification.room_mean", "1", outputs=(mean,)),
            "individual_read": MechanismSpec(
                "qualification.individual_room", "1", inputs=(individual,)
            ),
        },
        (GraphEdge("mean_readout", mean.name, "individual_read", individual.name),),
    )
    assert not graph.valid
    assert {diagnostic.code for diagnostic in graph.diagnostics} == {
        "mechanism.schema_incompatible"
    }


def test_room_publication_refuses_second_declared_candidate_producer():
    room = room_temperature_graph()
    nodes = dict(room.nodes)
    temperature = nodes["thermal_integrate"].outputs[0]
    nodes["alternate_candidate"] = MechanismSpec(
        "qualification.alternate_room_temperature",
        "1",
        outputs=(temperature,),
        stateful=True,
        clock=nodes["thermal_integrate"].clock,
    )
    rejected = compile_mechanism_graph(
        "qualification.ambiguous_room_publication",
        nodes,
        (
            *room.edges,
            GraphEdge("alternate_candidate", temperature.name, "publish", "temperature"),
        ),
        external_inputs=room.external_inputs,
    )
    assert not rejected.valid
    assert {diagnostic.code for diagnostic in rejected.diagnostics} == {
        "mechanism.input_multiple_producers"
    }
    assert room.valid and "alternate_candidate" not in dict(room.nodes)


def test_room_readout_different_clock_is_declaration_not_scheduled_execution():
    room, requested = _with_readout(clock="window")
    assert room.valid and not requested.valid
    assert dict(room.nodes)["publish"].clock == "per_second"
    assert dict(requested.nodes)["readout"].clock == "window"
    assert {diagnostic.code for diagnostic in requested.diagnostics} == {
        "mechanism.clock_incompatible"
    }


def test_standalone_neutral_readout_fixture_in_authoring_lane(tmp_path):
    source = Path(__file__).resolve().parents[3] / "tests/fixtures/mechanisms/room_temperature_publication.cpp"
    output = run_standalone_cpp_fixture(
        source, tmp_path, standard=17, arguments=("--readout-contracts",)
    )
    assert "2 readout contract cases passed" in output
