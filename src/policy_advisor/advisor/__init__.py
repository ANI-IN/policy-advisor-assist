"""The advisor endpoint over retrieval (Section 3).

``POST /advisor/ask`` answers an advisor's question from the clauses in force for the policy
or plan on the date asked about, citing clause and version for every statement, and says so
when the retrieved clauses do not answer it. ``POST /advisor/search`` returns the ranked
clauses alone, for the MCP ``search_clauses`` tool.
"""
