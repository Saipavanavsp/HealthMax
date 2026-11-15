"""Graph nodes, one module per concern:

* ``orchestration`` - authorization, intent classification, task planning, routing, aggregation, report node;
* ``monitoring``, ``ml``, ``documents`` - the data agents (Health Monitoring, ML, Document Intelligence, Research);
* ``report`` - the Report Generation agent; ``safety_agent`` - the Safety and Validation agent;
* ``actions`` - storing reports, the human approval gate and finalisation;
* ``common`` - dependencies, the per-agent tool proxy and the agent wrapper.
"""

from app.agents.nodes.common import DISCLAIMER, Deps, data_agent, deps_of
from app.agents.nodes.documents import document_agent, research_agent
from app.agents.nodes.ml import ml_agent
from app.agents.nodes.monitoring import monitoring_agent

DATA_AGENTS = {
    "monitoring": data_agent("monitoring", monitoring_agent),
    "ml": data_agent("ml", ml_agent),
    "document": data_agent("document", document_agent),
    "research": data_agent("research", research_agent),
}

__all__ = ["DATA_AGENTS", "DISCLAIMER", "Deps", "deps_of"]
