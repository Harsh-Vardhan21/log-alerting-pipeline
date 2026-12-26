#!/bin/sh
set -e
pip install -q -r requirements-dev.txt
python -m pytest tests -v
