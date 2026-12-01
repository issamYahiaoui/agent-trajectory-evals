# The README demo: run the sample agent's trajectory tests, introduce a regression, read the
# failure, then diff the scores the way the GitHub Action does. CI renders this with VHS on
# every release (see .github/workflows/release.yml); locally: make demo.
Output assets/demo.gif

Require uv

Set Shell "bash"
Set FontSize 15
Set Width 1200
Set Height 720
Set Padding 20
Set Theme "GitHub Dark"
Set TypingSpeed 35ms

Hide
Type "export PS1='$ ' && clear" Enter
Show

Type "uv run pytest examples/sample_agent -q --trail-score=base.json" Enter
Sleep 3s
Type "clear" Enter
Type "SAMPLE_AGENT_REGRESSION=skip-policy uv run pytest examples/sample_agent -q -k outside_the_window --trail-score=head.json" Enter
Sleep 7s
Type "clear" Enter
Type "uv run trajassert diff base.json head.json --threshold 0.02 | head -8" Enter
Sleep 6s
