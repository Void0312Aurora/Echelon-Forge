"""World-model training CLI entrypoint."""

from __future__ import annotations

from python.runtime_bootstrap import configure_repo_imports

configure_repo_imports()

from _world_model_train_impl.cli import main  # noqa: E402

__all__ = ("main",)


if __name__ == "__main__":
    main()
