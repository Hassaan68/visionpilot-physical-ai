# Contributing to VisionPilot

Thank you for your interest in contributing to **VisionPilot**!

## Engineering Standards

1. **Deterministic Verification**: Never fabricate image quality measurements, hardware capabilities, or benchmark results. Every hardware setting reported as applied must come from an explicit device acknowledgement.
2. **Explicit Simulation Labelling**: Any simulated device, capture, or benchmark result must carry `is_simulated = true` and `execution_mode = "simulation"`.
3. **Visible & Consented Camera Access**: Contributions to `apps/android` must keep camera previews visible and require explicit user consent. Covert background camera access is strictly prohibited.
4. **Protocol Compatibility**: Changes to `packages/device-protocol/schemas/v1/` must remain backwards-compatible or bump the protocol version across Python, TypeScript, and Kotlin clients together.

## Local Workflow

```bash
make doctor
make setup
make verify
make verify-sim
```

## Pull Request Checklist

- [ ] Code passes `make lint` (`ruff`, `mypy`, `tsc`, `eslint`).
- [ ] All automated tests pass (`make test`).
- [ ] Simulated end-to-end verification passes (`make verify-sim`).
- [ ] Documentation and `DEVELOPMENT.md` are updated for architectural or protocol changes.
- [ ] No real API keys, pairing tokens, or sensitive capture images are committed.
