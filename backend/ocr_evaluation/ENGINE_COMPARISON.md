# OCR Engine Comparison

| Engine | Languages | Table Understanding | Local / Offline | Python 3.13 Windows | Status in `D:\CRM-V3` |
|---|---|---|---|---|---|
| **EasyOCR 1.7.2** | Arabic + English | Weak on dense multi-row tables | Yes (CPU) | Yes | Installed & operational |
| **PaddleOCR / PP-OCRv5 / PP-StructureV3** | Arabic + English | Strong (PP-StructureV3) | Yes | Blocked (requires Python 3.8–3.12) | Not installed |
| **Tesseract** | Arabic + English | Weak without layout pre-pass | Yes | Requires binary | Not installed |
| **Gemini 2.5 Flash** | Arabic + English | Strong multimodal JSON | No (external API) | Yes (`httpx`) | Implemented, disabled by default |
