"""Research connectors package."""

from universal_innovation_tool.connectors.base import ConnectorResult, ResearchConnector
from universal_innovation_tool.connectors.github import GitHubConnector
from universal_innovation_tool.connectors.hackernews import HackerNewsConnector
from universal_innovation_tool.connectors.registry import ConnectorRegistry
from universal_innovation_tool.connectors.rss import RssConnector
from universal_innovation_tool.connectors.web import WebConnector

__all__ = [
    "ConnectorRegistry",
    "ConnectorResult",
    "GitHubConnector",
    "HackerNewsConnector",
    "ResearchConnector",
    "RssConnector",
    "WebConnector",
]
