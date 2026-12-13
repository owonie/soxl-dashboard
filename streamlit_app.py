"""Streamlit Community Cloud 등에서 쓰는 진입 파일. 패키지를 설치하지 않아도 src/ 를 찾아 화면을 실행한다."""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
runpy.run_path(str(ROOT / "src" / "soxl_dash" / "ui" / "app.py"), run_name="__main__")
