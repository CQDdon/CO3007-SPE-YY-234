#!/usr/bin/env python3
"""
Root entry point to run CO3007 Discrete-Event Simulation experiments.
"""
import sys
import os

# Add hk261_spe_BKsyspeEvsim to path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = os.path.join(CURRENT_DIR, "hk261_spe_BKsyspeEvsim")
if SIM_DIR not in sys.path:
    sys.path.insert(0, SIM_DIR)

from run_experiments import main

if __name__ == '__main__':
    main()
