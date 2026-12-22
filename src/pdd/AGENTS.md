# PDD implementation

- [cli.py](cli.py) owns command arguments and exit status, [foundation.py](foundation.py) creates and checks project maps, and [audit.py](audit.py) inspects one branch without writes.
- [rule_contract.py](rule_contract.py) identifies, checks and installs the rule stored in [resources](resources/rule.md). Read [the decisions](../../docs/decisions/rule-contract.md) before changing its text or version. [instructions.py](instructions.py) follows active imports and [markdown_code.py](markdown_code.py) excludes code and comments. Consumers must reuse them.
- [safe_write.py](safe_write.py) replaces files without destroying concurrent edits, and keeps former instruction files. Every command that writes must use it.
- [inventory](inventory/AGENTS.md) discovers and classifies source files.
- [generation](generation/AGENTS.md) produces pages and the source map.
- [artifacts](artifacts/AGENTS.md) defines portable receipts.
- [review](review/AGENTS.md) checks grounding. [index](index/AGENTS.md) builds the consumer index.

Keep orchestration at the command boundary. Preserve the artifact contracts documented in [docs](../../docs/AGENTS.md).
