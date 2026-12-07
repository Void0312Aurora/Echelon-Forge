"""Shared pytest configuration stays independent of native build artifacts.

Native tests initialize repository imports before their first native-dependent
import. Source-only collection must not inspect or select an ``ef_py`` build.
"""
