# Suspicious Dependencies Report
- **AI-Invented / Nonexistent Packages**: **0**.
- **Typosquatting**: **0**.
- **Git / Arbitrary URL Dependencies**: **0**.
- **Note**: `shadcn` (`^4.11.0`) is listed under `dependencies` instead of `devDependencies`, which pulls CLI-only packages (`@modelcontextprotocol/sdk`, `execa`, `ts-morph`) into the `pnpm audit` surface.
