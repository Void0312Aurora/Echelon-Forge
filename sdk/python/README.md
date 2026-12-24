# Consumer SDK distribution template

The package sources are owned exclusively by the repository's
`echelon_forge_sdk/` tree. This directory holds only the independent pure
Python build metadata; it is not a second source tree or an installable
project by itself.

From a verified production EF source archive, the maintained packaging probe
stages this metadata, repository license, and exact canonical source files,
uses setuptools to build the SDK source distribution and wheel, then checks
their exact ownership and content. See
`tests/architecture/build_system/consumer_sdk_distribution_probe.py`.

The SDK has no runtime dependency on CMO. CMO depends on the exact matching SDK
release. Installed module availability does not qualify a live Host, remote
protocol, or any held Consumer capability.

Current candidate commands (from the repository root; stage directories must
not already exist; paths refer to the exact production source archive and
verified, separately built CMO wheel):

```sh
python -m tests.architecture.build_system.consumer_sdk_distribution_probe build \
  --source-archive /path/to/cmo.tar.gz --stage /tmp/sdk-stage \
  --receipt /tmp/sdk-receipt.json --revision HEAD
python -m tests.architecture.build_system.consumer_sdk_distribution_probe verify-pair \
  --source-archive /path/to/cmo.tar.gz --cmo-wheel /path/to/cmo.whl \
  --sdk-wheel /path/to/sdk.whl --revision HEAD
python -m tests.architecture.build_system.consumer_sdk_distribution_probe qualify-install \
  --cmo-wheel /path/to/cmo.whl --cmo-receipt /path/to/cmo-receipt.json \
  --sdk-wheel /path/to/sdk.whl --sdk-receipt /tmp/sdk-receipt.json \
  --stage /tmp/sdk-install-matrix
```

Use the SDK wheel path recorded by the build receipt and the CMO receipt from
the existing exact production wheel verifier. The source-closure helper is
shared by the pair verifier, not a second CLI or cyclic dependency.
