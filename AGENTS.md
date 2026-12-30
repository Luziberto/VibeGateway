All agents, including reviewers and delegated workers: use Graphify automatically
for callers, dependency paths and cross-module impact. Start with one focused
`npm run -s graph -- callers NAME`, `path A B` or `query "symbols"` (≈500 tokens).
Reuse shared file:line findings. Verify in source. Use `rg` directly for simple
lookups, missing tools or stale results. Skip graphs for unrelated tasks.
Never read the full index or rebuild it per turn. Use only this checkout's graph.
