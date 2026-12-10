"""Factlight internals.

documents -> a common model for every file format
web       -> download the web pages a report links to
text      -> find a quote in a document
numbers   -> read and compare numbers in many notations
search    -> help the agent find passages
check     -> verify one proposed verdict (lower it, never raise it)
report    -> mark the claims in the report
"""


class InputError(Exception):
    """The input cannot be processed; the message tells the agent what to fix."""
