# Changelog

## [0.12.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.11.0...v0.12.0) (2026-12-16)

### Features

* **loaders:** read the GenAI semconv version of each span export ([6d800c6](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/6d800c6c7cf96981927a407584bf5075ed3d7fd2))

## [0.11.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.10.0...v0.11.0) (2026-12-15)

### Features

* **assertions:** add tokens_under and step_duration_under ([ad55b22](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/ad55b22629ccf6df10e4eb26f7220b84f4f01acc))

## [0.10.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.9.0...v0.10.0) (2026-12-14)

### Features

* **cli:** add trajassert report for a side-by-side view of base and head runs ([ba7b23d](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/ba7b23ddac8580b46858847b16f4889b933817cc))
* **plugin:** keep each run's steps in the score file with --trail-trajectories ([f48453c](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/f48453cb770d33aba44893c280818e56525a2294))

## [0.9.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.8.0...v0.9.0) (2026-12-11)

### Features

* **action:** add base-from-artifact to skip re-running the base branch ([ab93d77](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/ab93d7708aed807c3a9e38bb4698c0fb69c83822))
* **cli:** add base-score to read a score file stored as a workflow artifact ([34098cd](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/34098cd84b80ee6660d4c621f3995995a4a97bc4))

## [0.8.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.7.0...v0.8.0) (2026-12-10)

### Features

* judge repeated runs of a task by pass rate ([8627a7b](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/8627a7b9be77c306a05fe403762111a3d828c05c))
* **plugin:** add agent_run.many with min_pass_rate and a JUnit pass rate ([3311649](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/33116499797030f23e7c1ee7989e3f9f77676d37))

## [0.7.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.6.0...v0.7.0) (2026-12-09)

### Features

* called_in_order asserts an ordered subsequence of tool calls ([3368230](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/336823099a60717d40a373fa66ee28d36095d772))
* **playground:** accept called_in_order and use it in the refund presets ([ee45df4](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/ee45df4e7bde76cb1446f0a790554256011b982c))

## [0.6.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.5.0...v0.6.0) (2026-12-08)

### Features

* one pytest test per recorded run with trajassert.runs ([f766cb8](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/f766cb842f2c1aaa8d09730bf3c714b9458f9405))

## [0.5.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.4.2...v0.5.0) (2026-12-07)

### Features

* mask matches of --trail-redact in messages, score, report and events ([8001890](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/80018909b2df0feb8f5f3c74153b148a76d9d27b))

## [0.4.2](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.4.1...v0.4.2) (2026-12-06)

### Bug Fixes

* take the shared stylesheet with the violet accent ([12437bb](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/12437bb1fca85d79f6ec41fed9b3e648c4a5def7))

## [0.4.1](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.4.0...v0.4.1) (2026-12-04)

### Bug Fixes

* **site:** update the shared stylesheet ([231d269](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/231d269979307bb36c38db2183198810b2f7f2c8))

## [0.4.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.3.0...v0.4.0) (2026-12-03)

### Features

* **playground:** show checks and steps as shared blocks ([3a77a67](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/3a77a672f9942b8b187ec1aae80570fdbc2540ea))
* **site:** show the quickstart and latest run as shared blocks ([fd7b83e](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/fd7b83e4f041e44c2286de8038a81a4cc1362760))

## [0.3.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.2.0...v0.3.0) (2026-12-03)

### Features

* **demo:** black and white walkthrough scenes ([298bd13](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/298bd13817ca4cda6ec13875060a43f4814fbc55))
* **playground:** restyle the playground in black and white ([5a03e62](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/5a03e6262df307ec014a9836cb564d4292207dd8))
* **report:** black and white HTML report ([72e4fab](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/72e4fabfef95c1e85d480eb7b02dd709214b89eb))
* **site:** restyle the home and 404 pages in black and white ([86cd583](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/86cd5830f6b0a0062c4c495713b70074610642b5))

### Bug Fixes

* **demo:** show terminal failures in bold, not underlined ([5df5964](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/5df5964244f4de25898ea92af6b4bc4f5e88eb79))
* **site:** serve the report with the site header and keep it narrow on phones ([4ad3400](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/4ad3400f669f6a289a96cb586a3ff465adf344ec))

## [0.2.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.1.1...v0.2.0) (2026-12-03)

### Features

* **playground:** engine that parses assertion lines and reports every check ([e098f8c](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/e098f8c974e1b18f71ae000a24c3cb9d2d30485a))
* **site:** browser playground at /playground running the wheel in Pyodide ([ee99887](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/ee998879ab1ceedf12abd833efba3e0c54d4ae73))

## [0.1.1](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.1.0...v0.1.1) (2026-12-02)

### Bug Fixes

* **deploy:** follow redirects in the smoke test ([3710d66](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/3710d665b5efe4d987d2114940b72a7c13b64326))

## [0.1.0](https://github.com/issamYahiaoui/agent-trajectory-evals/compare/v0.0.0...v0.1.0) (2026-12-02)

### Features

* add C1 trajectory model and generated JSON Schema ([5792c42](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/5792c4287280d1f9eee15e3e4e3eaeca86a5510c))
* add fluent trajectory assertions with step-level failure messages ([b02579d](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/b02579d73d24f8e8288d3190eecf995c378550cd))
* GitHub Action that posts the pull-request score diff, run on a sample agent ([17809d4](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/17809d45e2264d19e369fd81221257f53a3f827b))
* Grafana dashboard for trajectory scores per commit, commit from TRAIL_COMMIT ([32b99af](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/32b99aff1613a918d241debfb8050b31bcc2505d))
* judge port with a deterministic fake and an OpenAI-compatible adapter ([4385f27](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/4385f27c020e4a388186e07623e1ca6495f7299e))
* load C1 JSON and OpenTelemetry GenAI spans (OTLP JSON) into trajectories ([f63d658](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/f63d658281b6d94c2b47f464fdf78e4cf80cb413))
* merge score file and HTML report across pytest-xdist workers ([67b1009](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/67b1009dd6311b3c03fcaf5bc5f4e28a7d2a3f4c))
* native loaders for Pydantic AI, LangGraph, OpenAI Agents SDK and Claude Agent SDK ([3b2a84d](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/3b2a84d0d5f8cd08d521d084ec77de3123cb33da))
* pytest plugin with agent_run fixture, score file, HTML report and evaluation events ([3589fd2](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/3589fd236f629acd32306c4bead60167f289fe3b))

### Bug Fixes

* report test durations from pytest's own timing, anchor each run in the HTML report ([32e7c73](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/32e7c738c1244dd81930034760c65977424eb6a9))
* stamp the PR head and base commits on their own score files in the Action ([223ac00](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/223ac008891d618a659d00fa057d9825d6d153b1))

### Performance Improvements

* benchmarks and generated stats behind make bench and make stats ([9ef11bc](https://github.com/issamYahiaoui/agent-trajectory-evals/commit/9ef11bc9728af6fd65ce4b02c7bc47731f072089))

Releases are cut by semantic-release when commits land on `main`; each entry below is
generated from the conventional commits since the previous release. Versions stay below
1.0.0 until the public API is stable (a breaking change bumps the minor version).
