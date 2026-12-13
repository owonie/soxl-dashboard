import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# reference/ 는 src/ 에서 가져오지 않는다. 테스트만 가져와 대조한다.
sys.path.insert(0, str(ROOT / "reference"))
