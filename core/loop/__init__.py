"""Agent loop: message -> LLM -> allowlisted tool calls -> reply.

PR 2 seeds this from the RFD coordinator: step limit (default 6), approvals
hook, and an activity-log entry for every step.
"""
