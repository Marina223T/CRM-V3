# Dependency & Security Audit — Final Remediation Report

**Date:** 2026-12-06  
**Package Manager:** `pnpm` (`pnpm-lock.yaml`, 338 entries; `pnpm-workspace.yaml` overrides)

---

## 1. Before / After Advisory Counts (`pnpm audit --json`)
- **Before:** **13 advisories** (`0 Critical, 8 High, 5 Moderate, 0 Low`)
- **After:** **2 advisories** (`0 Critical, 0 High, 2 Moderate, 0 Low`)

---

## 2. Complete 13-Advisory Register

| # | Advisory ID | Package | Original Version | Final Version | Severity | Remediation Applied | Final Status |
|---|---|---|---|---|---|---|---|
| 1 | `1117015` | `postcss` | `8.5.6` | `>=8.5.23` (`8.5.23`) | Moderate | `pnpm-workspace.yaml` override | **RESOLVED** |
| 2 | `1124252` | `postcss` | `8.5.6` | `>=8.5.23` (`8.5.23`) | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 3 | `1130709` | `postcss` | `8.5.6`, `8.5.19` | `>=8.5.23` (`8.5.23`) | Moderate | `pnpm-workspace.yaml` override | **RESOLVED** |
| 4 | `1139510` | `postcss` | `8.5.6` | `>=8.5.23` (`8.5.23`) | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 5 | `1138811` | `nanoid` | `3.3.11` | `>=3.3.18` | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 6 | `1139427` | `nanoid` | `3.3.11`, `3.3.16` | `>=3.3.18` | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 7 | `1153189` | `nanoid` | `3.3.11` | `>=3.3.18` | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 8 | `1153171` | `browserslist` | `4.28.1` | `>=4.28.7` | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 9 | `1153172` | `browserslist` | `4.28.1` | `>=4.28.7` | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 10 | `1193686` | `baseline-browser-mapping` | `2.9.19` | `>=2.11.0` (`2.11.42`) | Moderate | `pnpm-workspace.yaml` override | **RESOLVED** |
| 11 | `1241209` | `source-map-js` | `1.2.1` | `>=1.2.2` | **High** | `pnpm-workspace.yaml` override | **RESOLVED** |
| 12 | `1119441` | `uuid` | `8.3.2` | `8.3.2` | Moderate | None (major `8→11` in `exceljs`) | **ACCEPTED RESIDUAL RISK** |
| 13 | `1251594` | `glob` | `7.2.3` | `7.2.3` | Moderate | None (major `7→14` in `exceljs`) | **ACCEPTED RESIDUAL RISK** |

---

## 3. ExcelJS, `uuid`, and `glob` Verification
- **Usage:** `src/lib/export/excelInvoiceExport.ts:7` imports `ExcelJS from 'exceljs'` (`exportSingleInvoiceToExcel`, `exportAllConfirmedInvoicesToExcel`) and calls `workbook.xlsx.writeBuffer()` in the browser.
- **Regression Test:** `ExcelJS.Workbook().xlsx.writeBuffer()` produced valid XLSX ZIP (`504b` magic bytes) and parsed back cleanly (`1500.5`).
- **Reachability:** `glob` (`exceljs > archiver > archiver-utils > glob`) is Node.js filesystem-only and **unreachable** in browser `writeBuffer()`; `uuid` (`8.3.2`) does not receive user-controlled `buf` (**unreachable / theoretical**).

---

## 4. Final Risk Classification & Verdict
- **Production Runtime:** **LOW** (0 Critical, 0 High; 2 Moderate in `exceljs` unreachable in browser).
- **Build / Development Pipeline:** **LOW** (0 Critical, 0 High, 0 Moderate).
- **Development-Only Tooling:** **LOW** (`shadcn` removed).
- **Final Verdict:** **REMEDIATED WITH ACCEPTED RESIDUAL RISK**
