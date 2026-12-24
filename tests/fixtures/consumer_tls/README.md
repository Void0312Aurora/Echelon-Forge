# Public, synthetic test credentials

These certificate/key pairs were generated solely for isolated TLS socketpair
tests. They are intentionally public and MUST NOT be deployed or trusted
outside the test suite. The fixture CA private key is not retained. Certificates
are valid from 2020 to 2040 to keep offline tests independent of build time.

The alternate CA/client fixture is an independent second, test-only principal;
the alternate CA private key was also discarded.
