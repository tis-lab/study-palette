# Study Palette

## Project Overview

Study Palette is the Meta-Analysis Study Builder & Query Tool for the NHLBI BioData Catalyst® (BDC) ecosystem — a unified tool for cross-study data discovery and study building.

The system replaces fragmented interfaces with a semantic, modular, and user-friendly application that increases adoption, reduces user burden, and accelerates research.

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full system architecture. Treat it as authoritative for all component boundaries, design principles, and tech stack decisions.

## Development Practices
- Agile sprints (3-4 weeks)
- All work tracked via GitHub Issues with labels matching project areas
- Issues roll up to funding deliverables by linking to an issue in `tis-lab/BDC-Portal`,
  which holds the deliverable roadmap. See DEVELOPMENT.md for how that works and the labels.
- Branch protection on `main`
- PR reviews required before merge

## Synthetic Data

All generated data must be unmistakably labelled as synthetic. Files carry `SYNTHETIC` in
the filename and a header stating they are not derived from participant data — a stray
`.txt.gz` should be identifiable without opening it or knowing where it came from.

**What decides whether synthetic data can be published is what went into it.** Data built
only from public information is publishable, and is how reference corpora are distributed.
Transformation specs, dbGaP accessions, study names and the summary statistics dbGaP
publishes for each variable are all public, so a corpus built from those and BDCHM may name
the study it stands for and carry its accession.

**Nothing derived from participant data is published.** That covers a profile of real
harmonized data, however aggregated, and any corpus drawn from one. Those stay local
artifacts: gitignored, not committed, not attached to releases, not shared outside the team.

## Commit Conventions
- Short or one-line commit messages that summarize the work
- No co-author lines
- No "Closes #N" in commit messages (link issues in the PR instead)
