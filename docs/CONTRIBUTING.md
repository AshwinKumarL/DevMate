# Contributing to DevMate

## Git Workflow

- `main`: Protected integration branch. Never commit directly to `main`.
- `feature/ash-desktop-computer-control`: Owned by Ash.
- `feature/bal-agent-app-workflows`: Owned by Bal.

## Rules

1. Open a Pull Request to merge feature branches into `main`.
2. Integrate daily to avoid drift.
3. Never modify `shared/contracts/` without coordinating with the other developer.
4. Never commit `.env`, API keys, or local `.db` files.
5. Do not edit files outside your ownership boundary without prior agreement.
