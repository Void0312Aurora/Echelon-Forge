"""Isolated SDK-only client and paired Content-owner process adoption probe.

Only the fixture and receipt verifier are loaded by explicit source path. All
product imports in installed mode must originate in the verified wheels.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


_ROOT = Path(__file__).resolve().parents[3]


def _helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def selected_swatch():
    """Independent fixture expectations, NOT learned from the pipe peer."""
    from echelon_forge_sdk.composition.declarations import ContentPin, DeclarationKey
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceSelection

    return PresentationResourceSelection(
        DeclarationKey("neutral.assets", "swatch", "1"), "neutral.art", "image/x-portable-pixmap", "P3",
        PinnedByteSelection(ContentPin("raw-file-sha256.v1",
                                      "9b1c097991b353878b8d75a88f5ad65f46768d1597eefe27a8d45c2f707703ea"), 437),
        PinnedByteSelection(ContentPin("raw-file-sha256.v1",
                                      "fcd89e2312b87c14cdf5b97b462c5b6dbc2640c6dbacfbaff034dc03248f3e32"), 19),
    )


def _offer(profile):
    from echelon_forge_sdk.contracts.consumer_process import resource_bulk_pipe_offer, resource_pipe_offer
    return resource_bulk_pipe_offer(4096, 8192) if profile == "binary" else resource_pipe_offer(4096)


def serve_swatch(incoming, outgoing, profile="base64"):
    from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
    from python.simulation.consumer_host import EmbeddedReadHost
    from python.simulation.consumer_process import serve_selected_resource_pipe
    from python.simulation.consumer_resources import PresentationResourceConsumerService

    fixtures = _helper("_pipe_neutral_owner_fixture", Path(__file__).with_name("consumer_passive_owner_fixtures.py"))
    selection, descriptor, content = fixtures.selected_presentation_resource()
    assert selection == selected_swatch()
    contract = PRESENTATION_RESOURCE_READ

    def factory():
        return PresentationResourceConsumerService(
            selection, descriptor, content, contract_ref=contract.contract_ref,
            contract_version=contract.contract_version, max_descriptor_bytes=4096, max_content_bytes=4096,
        )
    host = EmbeddedReadHost(contract, factory)
    try:
        session = host.attach(contract)
        reader = session.service(contract.family, contract_ref=contract.contract_ref,
                                 contract_version=contract.contract_version)
        serve_selected_resource_pipe(incoming, outgoing, offer=_offer(profile),
                                     selection=selection, reader=reader)
        assert reader.closed and session.closed and not host.closed
    finally:
        host.close()


def _tls_context(role, *, alternate_trust=False):
    import ssl

    certs = _ROOT / "tests/fixtures/consumer_tls"
    server = role == "server"
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cafile=str(certs / "ca.pem"))
    if alternate_trust:
        ctx.load_verify_locations(cafile=str(certs / "alternate-ca.pem"))
    ctx.load_cert_chain(str(certs / f"{role}.pem"), str(certs / f"{role}-key.pem"))
    return ctx


def _tls_pin(role):
    import ssl
    from hashlib import sha256
    from echelon_forge_sdk.contracts.consumer_tls import PinnedTLSPeer

    cert = _ROOT / "tests/fixtures/consumer_tls" / f"{role}.pem"
    return PinnedTLSPeer(sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest())


def exercise_tls() -> dict:
    """Actual local socketpair; synthetic fixture trust only, no listener."""
    import socket
    from concurrent.futures import ThreadPoolExecutor

    from echelon_forge_sdk.client.process_tls import SelectedResourceTLSClient
    from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
    from python.simulation.consumer_host import EmbeddedReadHost
    from python.simulation.consumer_process_tls import serve_selected_resource_tls
    from python.simulation.consumer_resources import PresentationResourceConsumerService

    fixtures = _helper("_tls_neutral_owner_fixture", Path(__file__).with_name("consumer_passive_owner_fixtures.py"))
    selection, descriptor, content = fixtures.selected_presentation_resource()
    assert selection == selected_swatch()
    contract = PRESENTATION_RESOURCE_READ
    def factory():
        return PresentationResourceConsumerService(
            selection, descriptor, content, contract_ref=contract.contract_ref,
            contract_version=contract.contract_version, max_descriptor_bytes=4096, max_content_bytes=4096,
        )
    host = EmbeddedReadHost(contract, factory)
    readers = []
    def acquire():
        session = host.attach(contract)
        reader = session.service(contract.family, contract_ref=contract.contract_ref, contract_version=contract.contract_version)
        readers.append(reader)
        return reader
    a, b = socket.socketpair()
    server_ctx, client_ctx = _tls_context("server"), _tls_context("client")
    offer = _offer("binary")
    try:
        with a, b, ThreadPoolExecutor(max_workers=1) as executor:
            a.settimeout(10)
            b.settimeout(10)
            future = executor.submit(serve_selected_resource_tls, a, context=server_ctx, peer=_tls_pin("client"),
                                     offer=offer, selection=selection, open_reader=acquire, request_timeout_seconds=10)
            client = SelectedResourceTLSClient(b, context=client_ctx, server_hostname="localhost",
                                               peer=_tls_pin("server"), offer=offer, selection=selection, request_timeout_seconds=10)
            try:
                assert client.read().data == content
            finally:
                client.close()
            future.result(timeout=15)
        assert len(readers) == 1 and readers[0].closed and not host.closed
    finally:
        host.close()
    return {"actual_selected_mutual_tls_route": "passed", "general_remote_host_qualified": False}


def exercise_scoped_tls() -> dict:
    """Real verified principals and exact actual installed Owner scopes."""
    import socket
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import contextmanager
    from uuid import uuid4

    from echelon_forge_sdk.client.process_tls import SelectedResourceTLSClient
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
    from echelon_forge_sdk.contracts.consumer_process import ScopedResourceTLSSelection
    from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
    from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
    from python.simulation.consumer_resources import PresentationResourceConsumerService
    from python.simulation.consumer_scoped_tls import ScopedResourceGrant, ScopedResourceTLSAuthority

    fixture = _helper("_scoped_tls_neutral_owner", Path(__file__).with_name("consumer_passive_owner_fixtures.py"))
    selection, descriptor, content = fixture.selected_presentation_resource()
    assert selection == selected_swatch()
    contract = PRESENTATION_RESOURCE_READ
    acquired = [[], []]

    def factory(index):
        reader = PresentationResourceConsumerService(
            selection, descriptor, content, contract_ref=contract.contract_ref,
            contract_version=contract.contract_version, max_descriptor_bytes=4096, max_content_bytes=4096,
        )
        acquired[index].append(reader)
        return reader

    host = EmbeddedReadHost(bindings=tuple(
        EmbeddedReadBinding(contract, lambda index=index: factory(index), owner_scope_id=uuid4())
        for index in range(2)
    ))
    offer = _offer("binary")
    routes = tuple(ScopedResourceTLSSelection(scope, selection, offer) for scope in host.available_scoped_selections())
    grants = tuple(ScopedResourceGrant(uuid4(), uuid4(), _tls_pin(role), route, 2, 60, max_attachment_attempts=1)
                   for role, route in zip(("client", "alternate-client"), routes))
    authority = ScopedResourceTLSAuthority(host, grants=grants)

    @contextmanager
    def connect(route, role):
        a, b = socket.socketpair()
        with a, b, ThreadPoolExecutor(max_workers=1) as worker:
            a.settimeout(10)
            b.settimeout(10)
            future = worker.submit(
                authority.serve, a, context=_tls_context("server", alternate_trust=True),
                request_timeout_seconds=10,
            )
            client = None
            try:
                client = SelectedResourceTLSClient(
                    b, context=_tls_context(role), server_hostname="localhost", peer=_tls_pin("server"),
                    offer=route.offer, selection=route.resource, scoped_selection=route, request_timeout_seconds=10,
                )
                yield client
            finally:
                if client is not None:
                    client.close()
                future.result(timeout=15)

    def denied(route, role):
        try:
            with connect(route, role):
                raise AssertionError("ungranted actual Owner route accepted")
        except ConsumerRefusal as error:
            assert error.reason is ConsumerRefusalReason.OWNER_REFUSED

    try:
        denied(routes[1], "client")
        denied(routes[0], "alternate-client")
        assert acquired == [[], []]
        with connect(routes[0], "client") as first, connect(routes[1], "alternate-client") as second:
            assert first.read().data == content and second.read().data == content
            authority.revoke(grants[0].grant_id)
            try:
                first.read()
            except ConsumerRefusal as error:
                assert error.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED and first.closed
            else:
                raise AssertionError("revoked grant read accepted")
            assert second.read().data == content
        denied(routes[0], "client")
        denied(routes[1], "alternate-client")  # cumulative budget exhausted
        assert all(len(group) == 1 and group[0].closed for group in acquired)
    finally:
        authority.close()
        assert not host.closed
        host.close()
    return {"actual_scoped_tls_principal_admission": "passed", "actual_scoped_tls_revocation_and_quota": "passed",
            "general_remote_host_qualified": False}


def input_lock_selection(facts):
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    from echelon_forge_sdk.contracts.consumer_evidence import InputLockEvidenceSelectionV2

    def pin(value):
        return PinnedByteSelection(ContentPin("raw-file-sha256.v1", value[0]), value[1])
    return InputLockEvidenceSelectionV2(facts["lock_source"], pin(facts["projection"]), pin(facts["native"]))


def _input_lock_host(selection, directory):
    from echelon_forge_sdk.contracts.consumer_evidence import INPUT_LOCK_EVIDENCE_V2_SERVICE
    from python.experiment.consumer_evidence import InputLockEvidenceConsumerServiceV2
    from python.simulation.consumer_host import EmbeddedReadHost

    contract = INPUT_LOCK_EVIDENCE_V2_SERVICE
    def factory():
        return InputLockEvidenceConsumerServiceV2(
            selection, projection_path=directory / "selected-input-lock-projection.json",
            native_input_lock_path=directory / "selected-input-lock-native.json",
            max_projection_bytes=selection.projection.size_bytes, max_native_bytes=selection.native_input_lock.size_bytes,
            contract=contract,
        )
    host = EmbeddedReadHost(contract, factory)
    readers = []
    def acquire():
        session = host.attach(contract)
        reader = session.service(contract.family, contract_ref=contract.contract_ref,
                                 contract_version=contract.contract_version)
        readers.append(reader)
        return reader
    return host, acquire, readers


def _input_lock_offer(selection, profile):
    from echelon_forge_sdk.contracts.consumer_process import input_lock_bulk_pipe_offer, input_lock_pipe_offer

    if profile == "input-lock-binary":
        return input_lock_bulk_pipe_offer(1024, selection.projection.size_bytes + selection.native_input_lock.size_bytes)
    return input_lock_pipe_offer(4096)


def serve_input_lock(incoming, outgoing, facts, directory, profile="input-lock"):
    from python.simulation.consumer_process import serve_admitted_input_lock_pipe

    selection = input_lock_selection(facts)
    host, acquire, readers = _input_lock_host(selection, directory)
    try:
        serve_admitted_input_lock_pipe(incoming, outgoing, offer=_input_lock_offer(selection, profile),
                                       selection=selection, open_reader=acquire)
        assert len(readers) == 1 and readers[0].closed and not host.closed
    finally:
        host.close()


def _verify_input_lock(first, selection):
    assert first.selection == selection
    assert selection.projection.matches(first.projection) and selection.native_input_lock.matches(first.native_input_lock)
    assert not hasattr(first, "declared_status") and not hasattr(first, "receipt")


def exercise_input_lock_tls(facts, directory, profile="input-lock"):
    import socket
    from concurrent.futures import ThreadPoolExecutor
    from echelon_forge_sdk.client.process_tls import SelectedInputLockTLSClient
    from python.simulation.consumer_process_tls import serve_selected_input_lock_tls

    selection = input_lock_selection(facts)
    offer = _input_lock_offer(selection, profile)
    host, acquire, readers = _input_lock_host(selection, directory)
    a, b = socket.socketpair()
    try:
        with a, b, ThreadPoolExecutor(max_workers=1) as executor:
            a.settimeout(10); b.settimeout(10)
            future = executor.submit(serve_selected_input_lock_tls, a, context=_tls_context("server"),
                                     peer=_tls_pin("client"), offer=offer, selection=selection,
                                     open_reader=acquire, request_timeout_seconds=10)
            client = SelectedInputLockTLSClient(b, context=_tls_context("client"), server_hostname="localhost",
                                               peer=_tls_pin("server"), offer=offer, selection=selection,
                                               request_timeout_seconds=10)
            try:
                _verify_input_lock(client.read(), selection)
            finally:
                client.close()
            future.result(timeout=15)
        assert len(readers) == 1 and readers[0].closed and not host.closed
    finally:
        host.close()
    flag = ("actual_selected_input_lock_binary_tls_route" if profile == "input-lock-binary"
            else "actual_selected_input_lock_tls_route")
    return {flag: "passed", "general_remote_host_qualified": False}


def exercise_client(server_command: list[str], cwd: Path, profile="base64", *, input_lock_facts=None) -> dict:
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient, SelectedResourcePipeClient
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason

    with TemporaryDirectory(prefix="ef-selected-pipe-", dir=cwd) as logs:
        with (Path(logs) / "stderr").open("w+b") as stderr, subprocess.Popen(
            server_command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
        ) as process:
            try:
                assert process.stdin is not None and process.stdout is not None
                if input_lock_facts is not None:
                    selection = input_lock_selection(input_lock_facts)
                    client = SelectedInputLockPipeClient(process.stdout, process.stdin,
                                                        offer=_input_lock_offer(selection, profile), selection=selection)
                    first = client.read()
                    _verify_input_lock(first, selection)
                else:
                    selection = selected_swatch()
                    client = SelectedResourcePipeClient(process.stdout, process.stdin, offer=_offer(profile), selection=selection)
                    first = client.read()
                    assert first.selection == selection and first.data == b"P3\n1 1\n255\n0 128 0\n"
                    assert first.declared_source_ref == "owner-selected-swatch" and first.declared_license == "CC0-1.0"
                assert client.read() == first
                client.close()
                client.close()
                try:
                    client.read()
                except ConsumerRefusal as error:
                    assert error.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
                else:
                    raise AssertionError("closed pipe read was accepted")
                process.stdin.close()
                if process.wait(timeout=15) != 0:
                    stderr.seek(0)
                    raise RuntimeError(stderr.read().decode("utf-8", errors="replace"))
                assert not process.stdout.read(), "unexpected trailing pipe response"
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=15)
    if input_lock_facts is not None:
        return {"actual_input_lock_over_private_pipe": "passed", "independent_expected_input_lock_pins": "passed",
                "remote_authority_or_network_transport_qualified": False,
                "payload_profile": _input_lock_offer(selection, profile).payload_profile}
    return {"actual_content_over_private_pipe": "passed", "independent_expected_resource_pins": "passed",
            "remote_authority_or_network_transport_qualified": False, "payload_profile": _offer(profile).payload_profile}


def _installed(args, *, server):
    verifier = _helper("_pipe_receipt_verifier", _ROOT / "tests/architecture/build_system/source_only_sdist_probe.py")
    root, sdk, owned = verifier.verify_installed_product(args.sdk_wheel, args.sdk_receipt, sdk=True)
    cmo = None
    if server:
        cmo_root, cmo, cmo_owned = verifier.verify_installed_product(args.cmo_wheel, args.cmo_receipt, sdk=False)
        if (root != cmo_root or owned & cmo_owned or cmo["revision"] != sdk["revision"]
                or cmo["source_archive_sha256"] != sdk["source_archive_sha256"]):
            raise AssertionError("pipe owner product pair mismatch")
    else:
        from importlib.metadata import PackageNotFoundError, distribution
        try:
            distribution("cmo")
        except PackageNotFoundError:
            pass
        else:
            raise AssertionError("pipe client has CMO installed")
        assert all(importlib.util.find_spec(name) is None for name in ("python", "gym_envs", "ef_py"))
    return root, sdk, cmo


def _origins(root, sdk, cmo, startup, expected_path):
    assert tuple(sys.path) == expected_path
    result = {}
    for name, module in sys.modules.items():
        top = name.partition(".")[0]
        if top in ("echelon_forge_sdk", "python", "ef_py"):
            location = Path(module.__file__).resolve(strict=True).relative_to(root).as_posix()
            assert top == "echelon_forge_sdk" or cmo is not None
            expected = sdk["exact_sdk_source_members"] if top == "echelon_forge_sdk" else (
                cmo["native_artifacts"] if top == "ef_py" else cmo["exact_installed_source_members"])
            assert location in expected, (name, location)
            result[name] = location
        elif name not in startup:
            assert top in sys.stdlib_module_names, name
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("client", "server"))
    for name in ("sdk-wheel", "sdk-receipt", "cmo-wheel", "cmo-receipt", "server-evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--server-python", type=Path)
    parser.add_argument("--profile", choices=("base64", "binary", "input-lock", "input-lock-binary"), default="base64")
    parser.add_argument("--input-lock-selection", type=Path)
    args = parser.parse_args()
    if (args.profile in ("input-lock", "input-lock-binary")) != (args.input_lock_selection is not None):
        parser.error("an independent InputLock selection is required only for its exact profile")
    facts = json.loads(args.input_lock_selection.read_text(encoding="utf-8")) if args.input_lock_selection else None
    server = args.role == "server"
    root, sdk, cmo = _installed(args, server=server)
    startup, expected_path = frozenset(sys.modules), tuple(sys.path)
    if server:
        if facts is None:
            serve_swatch(sys.stdin.buffer, sys.stdout.buffer, args.profile)
        else:
            serve_input_lock(sys.stdin.buffer, sys.stdout.buffer, facts, args.input_lock_selection.parent, args.profile)
        origins = _origins(root, sdk, cmo, startup, expected_path)
        assert "python.simulation.consumer_process" in origins
        assert ("python.content.presentation_resource" if facts is None else "python.experiment.consumer_evidence") in origins
        args.server_evidence.write_text(json.dumps({
            "revision": cmo["revision"], "sdk_wheel_sha256": sdk["wheel_sha256"],
            "cmo_wheel_sha256": cmo["wheel_sha256"], "server_origins": origins,
        }), encoding="utf-8")
    else:
        if args.server_python is None:
            parser.error("explicit server interpreter required")
        command = [str(args.server_python), "-I", "-B", str(Path(__file__).resolve()), "server"]
        for name in ("sdk-wheel", "sdk-receipt", "cmo-wheel", "cmo-receipt", "server-evidence"):
            command += ["--" + name, str(getattr(args, name.replace("-", "_")).resolve())]
        command += ["--profile", args.profile]
        if facts is not None:
            command += ["--input-lock-selection", str(args.input_lock_selection.resolve())]
        result = exercise_client(command, Path.cwd(), args.profile, input_lock_facts=facts)
        origins = _origins(root, sdk, None, startup, expected_path)
        assert "echelon_forge_sdk.client.process_read" in origins
        peer = json.loads(args.server_evidence.read_text(encoding="utf-8"))
        assert peer["revision"] == sdk["revision"] and peer["sdk_wheel_sha256"] == sdk["wheel_sha256"]
        print(json.dumps({**result, **peer, "sdk_only_client_origins": origins}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
