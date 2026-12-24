import os
import sys
from pathlib import Path

# The tests must not depend on the business chosen in the terminal or in .env.
os.environ["BUSINESS"] = "clinic"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
