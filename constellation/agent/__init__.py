"""Investigation agent (C9): read-only tools, grounded narratives, translation."""

from constellation.agent.narrative import CaseNarrative, TemplateInvestigator, get_investigator
from constellation.agent.tools import InvestigationTools, ToolResult
from constellation.agent.translate import FakeTranslator, get_translator

__all__ = ["CaseNarrative", "FakeTranslator", "InvestigationTools", "TemplateInvestigator",
           "ToolResult", "get_investigator", "get_translator"]
