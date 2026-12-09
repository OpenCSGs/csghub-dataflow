#!/bin/sh

export DATABASE_HOSTNAME=127.0.0.1
export DATABASE_PORT=5433
export DATABASE_USERNAME=postgres
export DATABASE_PASSWORD=postgres
export DATABASE_DB=data_flow

export DATA_DIR=/tmp/data_flow/data 
# export CSGHUB_ENDPOINT=https://hub.opencsg-stg.com
export CSGHUB_ENDPOINT=http://127.0.0.1:8080

export STUDIO_JUMP_URL=https://opencsg.com

export MAX_WORKERS=99

uvicorn data_server.main:app --reload --host 0.0.0.0 --port 8899

# Activate the virtual environment
# uv venv --python 3.10
# source .venv/bin/activate
