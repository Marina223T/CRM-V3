# PaddleOCR Windows CPU Compatibility Matrix (Python 3.12.9)

| Python | PaddlePaddle | PaddleOCR | Executor | Windows CPU Status | Inference API | Tested |
|---|---|---|---|---|---|---|
| 3.12.9 | `3.3.1` | `3.8.0` | PIR + oneDNN | **Failed** (`onednn_instruction.cc:118` / exit 1) | `engine.predict()` | Yes |
| 3.12.9 | `2.6.2` | `2.9.1` | Legacy Paddle Inference | **Operational** (exit 0) | `ocr.ocr(path, cls=True)` | Yes |
