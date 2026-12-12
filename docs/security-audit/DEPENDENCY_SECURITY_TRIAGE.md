# Dependency Security Triage

- **Original `pnpm audit` Counts**: `99` unique advisories (`2` critical, `38` high, `50` moderate, `9` low).
- **Root Cause**: Both **Critical** advisories (`proxy-addr`, `cross-spawn`) and **32/38 High** advisories come from `shadcn` (`shadcn > @modelcontextprotocol/sdk`, `execa`, `ts-morph`, `cosmiconfig`, `undici`), a CLI scaffolding tool never imported in Navigen's Next.js runtime. Remaining High advisories (`postcss`, `nanoid`, `source-map-js`) are build-time CSS tooling.
- **Remediation**: No broad forced upgrades applied; `shadcn` is recommended to be moved to `devDependencies` or removed after scaffolding.
- **Verdicts**:
  - Local Client Demonstration: **READY**
  - Client UAT: **READY WITH LIMITATIONS**
  - Production Deployment: **NOT READY** (pending `shadcn` removal from runtime dependencies and infrastructure hardening).
