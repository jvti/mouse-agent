#!/usr/bin/env bash
# Starts the Ollama in this folder with the models in this folder.
# OLLAMA_NOPRUNE keeps half-finished downloads when the server starts.
here="$(cd "$(dirname "$0")" && pwd)"
export OLLAMA_MODELS="$here/ollama-models"
export OLLAMA_HOST=127.0.0.1:11434
# These three can be changed in the extension's settings, which keeps them in this file.
setting() { sed -n "s/^$1=//p" "${XDG_CONFIG_HOME:-$HOME/.config}/mouse-agent/env" 2>/dev/null | tail -1 | tr -d "\"' "; }
context="$(setting MOUSE_AGENT_CONTEXT)" keep="$(setting MOUSE_AGENT_KEEP_ALIVE)" cache="$(setting MOUSE_AGENT_CACHE_RAM)"
export OLLAMA_CONTEXT_LENGTH="${context:-16384}"
export OLLAMA_NOPRUNE=1
# Flash attention and an 8-bit KV cache roughly halve the cache's VRAM, so more of the
# model fits on a 4 GB GPU. Keep one model loaded so switching doesn't split VRAM.
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_KV_CACHE_TYPE=q8_0
export OLLAMA_MAX_LOADED_MODELS=1
# The model stays loaded until Mouse Agent is turned off (Ctrl+Super+Q); loading takes about 15 s.
# A time such as 10m would free the GPU and RAM after that long without use.
export OLLAMA_KEEP_ALIVE="${keep:--1}"
# llama-server keeps earlier prompts in RAM to reuse them, up to 8 GB by default (MiB here).
export LLAMA_ARG_CACHE_RAM="${cache:-512}"
exec "$here/ollama/bin/ollama" serve
