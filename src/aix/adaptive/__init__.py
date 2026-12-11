"""L5 Adaptive layer (IBAAM adaptive): prompts, memory, strategies and tool configuration.

The part allowed to change, so where drift starts. Every change will be a versioned commit under a namespace such as
/adapt/agent/<id>/memory; the store is not written yet. The advisor hook lives here, never in the kernel.
"""

from .advisor import Advice, Advisor, NoOpAdvisor

__all__ = ["Advice", "Advisor", "NoOpAdvisor"]
