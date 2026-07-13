# Rules for AI agents

Non-negotiable rules for any AI agent (Claude Code, Copilot, Cursor, ...) working in this repository:

1. **Only permissively licensed dependencies.** Never introduce a library whose license does not allow use in a commercial closed-source product. Allowed: MIT, BSD, Apache-2.0, ISC, MIT-CMU, and similar permissive licenses. Not allowed: GPL, LGPL, AGPL, SSPL, or any copyleft/source-available license — even as a transitive dependency. Check the license before adding anything; when in doubt, ask.

2. **No advertisements in commit or PR messages.** Never mention which tool was used to produce the change — no "Generated with ...", no `Co-Authored-By` AI trailers, no tool badges or links. Commit and PR messages describe the change, nothing else.
