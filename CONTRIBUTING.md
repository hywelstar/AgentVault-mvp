# Contributing

AgentVault treats raw-session integrity as a compatibility contract. Changes to raw
storage must keep old vaults readable and must never overwrite an imported source
chunk.

For development:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Also run the quickstart script for your platform before opening changes:

```bash
sh scripts/quickstart.sh
```

On Windows PowerShell:

```powershell
.\scripts\quickstart.ps1
```

Parser contributions should add sanitized fixtures and should normalize into the common
`Session` / `Message` model without putting agent-specific fields into core storage.
