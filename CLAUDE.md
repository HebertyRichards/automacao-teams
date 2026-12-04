@AGENTS.md

## Claude Code

- To find code, run `claude-token search <task words>` before grep or Glob. If `claude-token` is not installed, use `grep -rn`.
- In the task map, mark each fact as KNOWN (read, with `file:line`), INFERRED or UNKNOWN. Do not write code that depends on an UNKNOWN; resolve it or ask.
- Split the work into stories of at most 3 files, each with one accept line that cites the BR.
- For an analysis or plan request, deliver the map, the stories and the risks, without editing files.
