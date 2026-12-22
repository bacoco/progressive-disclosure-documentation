# PDD implementation

- [cli.py](cli.py) owns command arguments and exit status, [foundation.py](foundation.py) creates and checks project maps, and [audit.py](audit.py) inspects one branch without writes.
- [rule_contract.py](rule_contract.py) identifies, checks and installs the rule stored in [resources](resources/rule.md). Read [the decisions](../../docs/decisions/rule-contract.md) before changing its text or version. [instructions.py](instructions.py) follows active imports and [markdown_code.py](markdown_code.py) excludes code and comments. Consumers must reuse them.
- [decisions.py](decisions.py) executes journal operations, [decision_store.py](decision_store.py) owns paths, files and the lock, [decision_format.py](decision_format.py) checks a version before writing and after reading, and [decision_views.py](decision_views.py) computes freshness and search. Their schemas are in [decisions.json](resources/decisions.json). Read [the contract](../../docs/decision-journal.md) first.
- [safe_write.py](safe_write.py) replaces files without destroying concurrent edits. Every command that writes must use it. [recovery.py](recovery.py) keeps former instruction files, pages and receipts, and reports those written to later or kept without a reliable record.
- [inventory](inventory/AGENTS.md) discovers and classifies source files.
- [generation](generation/AGENTS.md) produces pages and the source map.
- [artifacts](artifacts/AGENTS.md) defines portable receipts.
- [review](review/AGENTS.md) checks grounding. [index](index/AGENTS.md) builds the consumer index.

Keep orchestration at the command boundary. Preserve the artifact contracts documented in [docs](../../docs/AGENTS.md).
