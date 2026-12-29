#!/bin/sh
cd "$(dirname "$0")" && exec .venv/bin/python -m job_desk "$@"
