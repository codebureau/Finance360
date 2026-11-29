"""Thin MCP layer (ADR-0027 section 2). Calls only the service layer.

``guard`` is the bearer check, ``tools`` shapes and registers the tools, ``server`` mounts the
Python MCP SDK's streamable HTTP app (stateless) behind the guard. Nothing here holds a rule: a
tool reads through a Capability's service and shapes the answer.
"""
