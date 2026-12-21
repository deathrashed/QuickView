# QuickView Pull Requests

Open pull requests only in `deathrashed/QuickView`. Use `main` as the default base branch. Never target the upstream repository.

- Verify the destination owner and repository before creating a PR. If the tool cannot explicitly target this fork, stop before submitting.
- For GitHub CLI, run `gh repo set-default deathrashed/QuickView` in the local clone and always specify `gh pr create --repo deathrashed/QuickView --base main --head <branch>`.
- For GitHub integrations, set the base repository explicitly to `deathrashed/QuickView`. Verify the returned PR URL starts with `https://github.com/deathrashed/QuickView/pull/`.
