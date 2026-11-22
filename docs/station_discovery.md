# Optional station discovery

This is the original metadata-discovery capability. It is separate from the
five-station winter analysis and is not needed for offline snapshot replay.

From the repository root in PowerShell, configure a local `.env` from
`.env.example` with your own `OPENAQ_API_KEY`. Keep it out of Git. Start Docker
Desktop, then run:

```powershell
docker build -t chicago-air-quality .
docker run --rm --env-file .env -v "${PWD}/data:/app/data" -v "${PWD}/logs:/app/logs" chicago-air-quality
```

Outputs: `data/candidate_stations.csv`, saved API responses under `data/raw/`,
and `logs/stations.log`. The CSV contains sensor metadata, not daily concentration
observations. Each discovery run overwrites that candidate CSV; preserve a copy
first if another team member's selection depends on it. Sensor date bounds do
not demonstrate continuous measurement availability.

The default Chicago-area bounding box is `-87.95,41.64,-87.50,42.03`
(west, south, east, north). To choose a different area:

```powershell
docker run --rm --env-file .env -v "${PWD}/data:/app/data" -v "${PWD}/logs:/app/logs" chicago-air-quality python scripts/discover_stations.py --bbox="-87.95,41.64,-87.50,42.03"
```

If Docker cannot connect, start Docker Desktop. If `.env` or `Dockerfile` is
missing, check the working directory. If API authentication or a response fails,
inspect the local error and confirm the key without printing or sharing it.
PR #5's proposed discovery safety changes are separate from this local analysis
work; they are not silently merged by following these instructions.

For the current reproducible analysis, return to the [main workflow](../README.md).
