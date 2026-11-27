"""Verify the current bounded 27B endpoint using the joint evaluation profile."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'task056_real_eval/joint-20261126'))
from run import rt

rt.OUT = HERE / 'model-ready'
rt.configure_budget()
from refresh_capacity_proof import main

main()
