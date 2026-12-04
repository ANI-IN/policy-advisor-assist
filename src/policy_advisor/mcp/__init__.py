"""Section 2 tooling around the MCP server and the contract.

- ``contract_diff``: compare ``openapi/v2.yaml`` with ``openapi/v1.yaml`` (oasdiff in Docker,
  or a structural check in Python when Docker is not available).
- ``dryrun``: the live measurements for the Section 2 dry-run gates (rule against hook, tool
  description A/B). They drive Claude Code and need a model; nothing here runs offline.

The MCP server itself is ``policy_advisor.mcp_server``.
"""
