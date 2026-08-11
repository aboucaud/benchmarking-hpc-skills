#!/bin/bash
set -euo pipefail

python3 /oracle/solve.py
uvx astra-tools@0.2.13 validate /root/snae/astra.yaml
