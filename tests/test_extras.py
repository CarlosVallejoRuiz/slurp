"""slurp._extras: the one place every install hint takes its commands from (v1.5.1)."""

import tomllib
from pathlib import Path

from slurp import _extras
from slurp.cli import _LANGUAGE_EXTRAS

_NOTE = "uv tool install replaces the extras installed before: name every extra you use in one command"


def test_one_extra_gives_pip_uv_tool_and_the_note():
    assert _extras.install_lines(["ts"]) == [
        'pip install "slurp-graph[ts]"',
        'uv tool install "slurp-graph[ts]"',
        f'{_NOTE}, as in "slurp-graph[ts,java]".',
    ]


def test_the_note_shows_the_extra_beside_another():
    assert _extras.install_lines(["llm-anthropic"])[2] == \
        f'{_NOTE}, as in "slurp-graph[ts,llm-anthropic]".'
    assert _extras.install_lines(["java"])[2] == f'{_NOTE}, as in "slurp-graph[ts,java]".'


def test_several_extras_go_in_one_command():
    assert _extras.install_lines(["ts", "java"]) == [
        'pip install "slurp-graph[ts,java]"',
        'uv tool install "slurp-graph[ts,java]"',
        f'{_NOTE}, as in "slurp-graph[ts,java]".',
    ]


def test_install_text_for_a_message():
    assert _extras.install_text(["llm-openai"]) == (
        "Install it with:\n"
        '  pip install "slurp-graph[llm-openai]"\n'
        '  uv tool install "slurp-graph[llm-openai]"\n'
        f'{_NOTE}, as in "slurp-graph[ts,llm-openai]".'
    )


def test_every_extra_a_hint_can_name_exists_in_pyproject():
    root = Path(_extras.__file__).resolve().parents[1]
    declared = set(tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
                   ["project"]["optional-dependencies"])
    assert set(_LANGUAGE_EXTRAS.values()) | {"llm-anthropic", "llm-openai"} <= declared
