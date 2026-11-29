# Installation Guide

## Prerequisites

- **Python 3.11 or newer** (official distribution recommended).
- `pip` and `venv` module.

## Windows (PowerShell)

```powershell
cd "$env:USERPROFILE\Documents\universal_innovation_tool"
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## macOS / Linux

```bash
cd universal_innovation_tool
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Verify Installation

```bash
python -m universal_innovation_tool --help
pytest
```
