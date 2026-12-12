# PaddleOCR & PaddlePaddle Compatibility Report

- **Machine Python**: Only **Python 3.13** (`C:\Program Files\Python313\python.exe`) is installed (`py -0p`).
- **PaddlePaddle / PaddleOCR Windows Compatibility**: Official PaddlePaddle CPU wheels on Windows support **Python 3.8–3.12** (Python 3.13 is not supported).
- **Disk & Memory Requirements**: ~1.5–2.5 GB disk for Python 3.11/3.12 + `paddlepaddle` + `paddleocr` + `arabic_PP-OCRv5_mobile_rec` / `PP-StructureV3` weights; ~2–4 GB RAM for CPU inference.
- **Official Installation Commands (Awaiting Approval)**:
  ```powershell
  winget install Python.Python.3.12
  py -3.12 -m venv D:\CRM-V3\ocr-lab\.venv
  D:\CRM-V3\ocr-lab\.venv\Scripts\pip install paddlepaddle paddleocr
  ```
