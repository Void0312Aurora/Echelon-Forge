# Native foundations

[Kernel](kernel/README.md) is the independent C++20 engineering foundation for
declarations, explicit binding, stable dependency ordering, provider lifecycle,
raw byte hashing and optional structural JSON reading. Configure it directly
with `cmake -S native/kernel`; its public include root is narrow and does not
export `src/` or a domain execution API.

Simulation contracts, admission, step semantics and canonical wire profiles stay
under their existing owners. The [final #558 K1 approval](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608)
authorizes K2 foundation work; K3–K7 adoption and retirement gates remain distinct.
