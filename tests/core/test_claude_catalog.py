import json

from odoo_ai.core.claude.catalog import parse


def test_keeps_the_main_models_in_the_clis_order():
    out = "\n".join(
        json.dumps(line)
        for line in [
            {"type": "system", "subtype": "init"},
            {
                "type": "control_response",
                "response": {
                    "subtype": "success",
                    "request_id": "models",
                    "response": {
                        "models": [
                            {"value": "default", "displayName": "Default (recommended)"},
                            {"value": "opus", "displayName": "Opus 5.5"},
                            {"value": "sonnet", "displayName": "Sonnet 5.5"},
                            {"value": "fable", "displayName": "Fable 5.2"},
                            {
                                "value": "claude-opus-5",
                                "displayName": "Claude Opus 5",
                                "overflow": True,
                            },
                            {
                                "value": "claude-opus-5-6",
                                "displayName": "Opus 5.6",
                                "disabled": True,
                            },
                        ]
                    },
                },
            },
        ]
    )
    models = parse(out)
    assert [(m.id, m.label) for m in models] == [
        ("claude-opus-5-6", "Opus 5.6"),
        ("opus", "Opus 5.5"),
        ("sonnet", "Sonnet 5.5"),
        ("fable", "Fable 5.2"),
    ]
    assert models[0].needs_update and not models[1].needs_update


def test_an_old_cli_that_refuses_gives_nothing():
    out = json.dumps(
        {"type": "control_response", "response": {"subtype": "error", "error": "unknown subtype"}}
    )
    assert parse(out) is None
