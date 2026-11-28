"""How to install slurp's optional extras into an installed slurp.

# DECISION (v1.5.1): every install hint takes its commands from here — slurp index's
# for a grammar that is missing, explain's for an LLM provider's package, the openai
# embeddings backend's — so they cannot drift apart again. Until v1.5.0 slurp index
# gave uv's command for syncing a clone's extras (it only works inside the
# repository) and the others gave pip alone, which does not reach a slurp installed
# with uv tool. pip adds an extra to what is installed; `uv tool install` replaces
# the extras of the earlier install, so every extra in use goes in one command.
"""

from __future__ import annotations


def _spec(extras: list[str]) -> str:
    return f'"slurp-graph[{",".join(extras)}]"'


def _note(extras: list[str]) -> str:
    # The example names the extras asked for beside another, so it shows "together".
    if len(extras) > 1:
        example = extras
    elif extras[0] == "ts":
        example = ["ts", "java"]
    else:
        example = ["ts", extras[0]]
    return ("uv tool install replaces the extras installed before: name every extra you "
            f"use in one command, as in {_spec(example)}.")


def install_lines(extras: list[str]) -> list[str]:
    """The pip command, the uv tool command and the note on uv tool, for *extras*.

    Args:
        extras: Extra names as pyproject.toml declares them, in the order to print.

    Returns:
        Three lines, unindented: ``pip install "slurp-graph[...]"``,
        ``uv tool install "slurp-graph[...]"``, and the warning that uv tool install
        replaces the extras installed before.
    """
    spec = _spec(extras)
    return [f"pip install {spec}", f"uv tool install {spec}", _note(extras)]


def install_text(extras: list[str]) -> str:
    """The install hint as a message's closing block: "Install it with:" and the lines."""
    pip, uv_tool, note = install_lines(extras)
    return f"Install it with:\n  {pip}\n  {uv_tool}\n{note}"
