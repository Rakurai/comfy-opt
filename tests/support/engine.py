"""The execution context the installed engine hands a platform, built the way the engine builds it.

The registered adapter refuses an execution that carries no approval, so a test that calls `run`
directly supplies what Optimus's own standalone path would: the platform's preparation of the
working files, the digests of the inputs it names, and the limits it declared.
"""

from __future__ import annotations

from pathlib import Path

from clo.adapters.base import DomainPlatform
from clo.core import domain
from clo.models.domain import DomainContext
from clo.models.evaluation import ExecutionConfig
from clo.models.manifest import Manifest


def approved(
    adapter: DomainPlatform, project: Path, manifest: Manifest, config: ExecutionConfig
) -> ExecutionConfig:
    """`config` with the approval of `project`'s working files as they are now, nothing wider."""
    prepared = domain.prepare(adapter, project, domain.preparation_context(project, None, manifest))
    inputs, blockers = domain.input_identities(project, prepared.inputs)
    assert not blockers and not prepared.blockers
    context = DomainContext(
        base_commit=None,
        candidate_digest=domain.surface_digest(project, manifest.surface),
        inputs=inputs,
        targets=prepared.targets,
        settings=prepared.settings,
        seed=prepared.seed,
        facts=prepared.facts,
        limits=prepared.expected_work,
    )
    return config.model_copy(update={"domain": context})
