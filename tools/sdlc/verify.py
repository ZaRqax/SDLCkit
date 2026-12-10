"""Harness-neutral command line interface for local verification."""

import argparse
import json
from pathlib import Path
import sys

from engine_contract import Invalid, digest, load_contract, packet_digests, read_file, read_json
from engine_gate import evaluate_gate, replay

DEFAULT_REGISTRY = Path(__file__).resolve().parents[2] / "config" / "verification" / "registry.json"
EXIT_STATUS = {"PASS": 0, "FAIL": 1, "BLOCKED": 2, "REVIEW": 3}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--feature-dir", type=Path, required=True)
    common.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", parents=[common], help="validate the contract and print its trace")
    flow = commands.add_parser("flow", parents=[common], help="replay a local event history")
    flow.add_argument("--context", type=Path, required=True)
    gate = commands.add_parser("gate", parents=[common], help="compare local evidence and expected provenance")
    gate.add_argument("--context", type=Path, required=True)
    gate.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "validate":
            contract = load_contract(args.feature_dir, args.registry)
            report = {
                "decision": "PASS", "authority": "local", "feature": contract.feature, "profile": contract.profile,
                "risk": contract.risk, "inputs": dict(contract.inputs), "registry": contract.registry_digest,
                "required": sorted(contract.required), "trace": contract.trace,
            }
        else:
            context = read_json(args.context)
            if args.command == "gate":
                contract = load_contract(args.feature_dir, args.registry)
                report = evaluate_gate(contract, context, read_json(args.evidence))
            else:
                phase = replay(context, partial_inputs=True)
                identity = context["identity"]
                packet = packet_digests(args.feature_dir)
                if "contract" in packet:
                    contract = load_contract(args.feature_dir, args.registry)
                    if identity["feature"] != contract.feature or context["profile"] != contract.profile:
                        raise Invalid("candidate feature or profile differs from the phase history")
                if (
                    identity["inputs"] != packet or identity["registry"] != digest(read_file(args.registry))
                    or phase.inputs != identity["inputs"] or phase.revision != identity["head"]
                ):
                    raise Invalid("phase history does not cover the current candidate and protected profile")
                report = {
                    "decision": "PASS", "authority": "local", "phase": phase.phase,
                    "spec_approval": phase.spec_approval["id"] if phase.spec_approval else None,
                    "implementation_approval": (
                        phase.implementation_approval["id"] if phase.implementation_approval else None
                    ),
                }
    except (Invalid, OSError, UnicodeError) as error:
        report = {"decision": "BLOCKED", "reason": str(error), "authority": "local"}
    print(json.dumps(report, indent=2, sort_keys=True))
    return EXIT_STATUS[report["decision"]]


if __name__ == "__main__":
    sys.exit(main())
