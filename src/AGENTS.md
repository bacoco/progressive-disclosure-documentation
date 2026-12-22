# Source packages

[pdd](pdd/AGENTS.md) is the Python package. Check its command boundary and the module notes before changing source layout. [pyproject.toml](../pyproject.toml) defines package discovery and the installed command. [pdd_mcp](pdd_mcp/server.py) is the optional stdio adapter. It calls `pdd` and `pdd` never imports it.
