# Test routes

Use [test_audit.py](test_audit.py) for read-only inspection, [test_init.py](test_init.py) and [test_navigation.py](test_navigation.py) for project adoption, [test_rule_contract.py](test_rule_contract.py) and [test_instructions.py](test_instructions.py) for the project rule and the way it is loaded, and [test_inventory.py](test_inventory.py) for source discovery. [test_generation_contract.py](test_generation_contract.py) and [test_iar_artifact_contract.py](test_iar_artifact_contract.py) cover persisted outputs. [test_decisions.py](test_decisions.py) covers the journal, [test_decisions_integrity.py](test_decisions_integrity.py) covers damaged, conflicting and simultaneous decisions, and [test_decisions_mcp_cli.py](test_decisions_mcp_cli.py) compares the command with the stdio server.

Run `python -m pytest` from the repository root.
