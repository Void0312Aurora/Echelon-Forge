"""RL assembly of the existing leader environment and its execution provider."""

from gym_envs.leader_env import LeaderTrainingEnv as _LeaderTrainingEnv
from python.rl.runtime import simulation_provider


class LeaderTrainingEnv(_LeaderTrainingEnv):
    """Leader environment with the selected, explicitly owned RL provider."""

    _execution_provider = simulation_provider
