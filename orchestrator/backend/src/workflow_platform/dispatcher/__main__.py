"""Run installation-selected dispatch polling or a finite Prefect deployment worker."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from uuid import UUID

from prefect.runner import Runner

from workflow_platform.dispatcher.service import (
    PrefectSubmissionPort,
    create_segment_flow,
    load_runtime,
)


def main() -> None:
    """Load an explicit trusted bootstrap and fail visibly if it is unavailable.

    The installation owns --factory and --segment; neither value is accepted
    from operator workflow submissions or agent output. Prefect API settings
    belong to the owning process environment, using the configured OSS server.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factory", required=True, help="Trusted module:function")
    parser.add_argument("--mode", choices=("dispatch", "worker"), default="dispatch")
    parser.add_argument("--segment", action="append", default=[],
                        help="Retained template_id:version_sha256:work|finalize")
    parser.add_argument("--once", action="store_true")
    arguments = parser.parse_args()
    runtime = load_runtime(arguments.factory)
    try:
        if arguments.mode == "worker":
            if not arguments.segment:
                parser.error("Worker requires at least one retained --segment binding")
            runner = Runner(name="workflow-platform", pause_on_shutdown=False)
            registrations = []
            for binding in arguments.segment:
                parts = binding.split(":")
                if len(parts) != 3:
                    parser.error("Segment binding must be template_id:version:kind")
                template_id, version, kind = parts
                runtime.registry.resolve(template_id, version)
                segment = create_segment_flow(
                    runtime_factory=arguments.factory, template_id=template_id,
                    template_version=version, segment_kind=kind)
                deployment_id = runner.add_flow(segment, name=version, version=version)
                if not isinstance(deployment_id, UUID):
                    raise RuntimeError(
                        "Deployment registration did not return an identity")
                registrations.append({"template_id": template_id,
                    "template_version": version, "segment_kind": kind,
                    "deployment_id": str(deployment_id)})
            print(json.dumps({"deployments": registrations}), flush=True)
            asyncio.run(runner.start())
        else:
            while True:
                runtime.dispatcher.dispatch_pending()
                if arguments.once:
                    return
                time.sleep(1)
    finally:
        runtime.dispatcher.engine.dispose()
        if isinstance(runtime.dispatcher.port, PrefectSubmissionPort):
            runtime.dispatcher.port.close()


if __name__ == "__main__":
    main()
