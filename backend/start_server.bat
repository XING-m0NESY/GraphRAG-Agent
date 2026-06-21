@echo off
cd /d C:\GraphRAG-Agent\backend
C:\GraphRAG-Agent\kg_pipeline\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 5000 --reload
