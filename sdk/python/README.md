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
