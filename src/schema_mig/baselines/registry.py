"""Registry for baseline schema strategies B1-B4."""
from __future__ import annotations

from schema_mig.baselines.all_embedded import AllEmbeddedBaseline
from schema_mig.baselines.all_referenced import AllReferencedBaseline
from schema_mig.baselines.base import BaselineStrategy
from schema_mig.baselines.integral import IntegralBaseline
from schema_mig.baselines.structure_driven import StructureDrivenBaseline


def get_all_baselines() -> dict[str, BaselineStrategy]:
    return {
        "B1": IntegralBaseline(),
        "B2": StructureDrivenBaseline(),
        "B3": AllEmbeddedBaseline(),
        "B4": AllReferencedBaseline(),
    }
