"""Stable CLI diagnostics. Never include the entire event or a credential payload."""
import argparse
import json


class WorkflowError(ValueError):
    def __init__(self, message, code, *, field=None, expected=None, received=None, recoverable=True):
        super().__init__(message)
        self.detail = dict(code=code, message=message, field=field, expected=expected,
                           received=received, recoverable=recoverable)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise WorkflowError(message, "E_CLI_ARGUMENT")


ERRORS = (ValueError, TypeError, OSError, KeyError, IndexError, RecursionError, AttributeError)


def category(op):
    if op in ("review", "revise", "failure_review", "source_review"):
        return "REVIEW"
    if op.startswith(("venue", "template", "policy", "advise-venue", "rank-venues")):
        return "VENUE"
    if op.startswith(("library", "references")):
        return "LIBRARY"
    if op in ("finish", "package", "verify-bundle"):
        return "ARCHIVE"
    if op.startswith(("preflight", "manuscript", "outline", "audit-manuscript", "generate-tables", "write")):
        return "MANUSCRIPT"
    if op in ("register", "rerun", "withdraw", "reproduce", "audit-claims", "audit-experiments"):
        return "EVIDENCE"
    return "STATE"


def diagnostic(exc, op=""):
    if isinstance(exc, WorkflowError):
        return exc
    if isinstance(exc, json.JSONDecodeError):
        return WorkflowError(str(exc), "E_INPUT_JSON", field=f"line[{exc.lineno}]")
    if isinstance(exc, KeyError):
        return WorkflowError(f"缺字段或未知编号 {exc}", "E_INPUT_MISSING", field=str(exc.args[0]))
    if isinstance(exc, OSError):
        return WorkflowError(str(exc), "E_IO_FAILURE")
    return WorkflowError(str(exc), f"E_{category(str(op))}_INVALID")


def failure(exc, command=""):
    problem = diagnostic(exc, command)
    result = dict(ok=False, error=problem.detail)
    if hasattr(problem, "event"):
        result.update(failed_event=problem.event, op=problem.op)
    if getattr(problem, "preview", False):
        result.update(dry_run=True, persisted=False)
    return result
