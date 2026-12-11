"""declat: reference implementation of the Decision Latency Framework.

Gopalsamy, L. P. (2026). Decision Latency as a First-Class Performance Metric
in AI-Native Engineering Organizations. Journal of Information Systems
Engineering and Management, 11(2s), 445-453.
https://doi.org/10.52783/jisem.v11i2s.14423
"""

__version__ = "1.0.1"

from .authority import TrackRecord, assess, can_decide  # noqa: E402,F401
from .context import brief, related  # noqa: E402,F401
from .criticality import Classification, classify  # noqa: E402,F401
from .models import ApprovalStep, Decision  # noqa: E402,F401
from .policy import PolicySet  # noqa: E402,F401
from .proxies import bucket, diagnose, summarize  # noqa: E402,F401
from .rights import RightsRegistry  # noqa: E402,F401
from .router import route  # noqa: E402,F401
from .simulation import Run, load_library, update_profile  # noqa: E402,F401

__all__ = [
    "__version__", "ApprovalStep", "Classification", "Decision", "PolicySet", "RightsRegistry", "Run",
    "TrackRecord", "assess", "brief", "bucket", "can_decide", "classify", "diagnose", "load_library",
    "related", "route", "summarize", "update_profile",
]
