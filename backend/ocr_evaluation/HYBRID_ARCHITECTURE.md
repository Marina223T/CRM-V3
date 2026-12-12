# Hybrid Invoice Understanding Architecture

1. **ImagePreprocessor**: EXIF orientation, up to 2x cubic upscaling (capped at 2400px), skip CLAHE/blur on crisp ERP captures.
2. **Local EasyOCR (`OCREngine`)**: Primary offline extraction with `OCRToken` bounding boxes.
3. **Table & Checklist Exclusion**: Semantic header aliases (`سعر الجمهور`, etc.) + `summary_stop_keywords` excluding inspection checklists and signature footers.
4. **Optional Gemini Vision (`GeminiVisionService`)**: Explicit user-confirmed secondary extraction (`confirm_external_ai=true`).
5. **Deterministic Reconciler (`reconciler.py`)**: Preserves both candidates, flags disagreements, never auto-approves.
