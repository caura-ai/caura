# Changelog

Only the most recent releases are listed below. Every release, including those
no longer shown here, is published with its full notes at
[github.com/caura-ai/caura/releases](https://github.com/caura-ai/caura/releases).

## [2.29.3](https://github.com/caura-ai/caura/compare/plugin-v2.29.2...plugin-v2.29.3) (2026-12-26)


### Dependencies

* Bump the "weekly" group with 9 updates across multiple ecosystems ([#2606](https://github.com/caura-ai/caura/issues/2606)) ([b2e3b6c](https://github.com/caura-ai/caura/commit/b2e3b6c2a749763531a730c26573a4a4389957d3))

## [2.29.2](https://github.com/caura-ai/caura/compare/plugin-v2.29.1...plugin-v2.29.2) (2026-12-02)


### Dependencies

* **plugin:** bump @types/node from 26.6.6 to 26.6.11 in /plugin in the npm-minor-patch group ([#2529](https://github.com/caura-ai/caura/issues/2529)) ([118f161](https://github.com/caura-ai/caura/commit/118f161766474bf74e92c92d96c820f6632421e8))

## [2.29.1](https://github.com/caura-ai/caura/compare/plugin-v2.29.0...plugin-v2.29.1) (2026-11-26)


### Bug Fixes

* **plugin:** ground personalized advice in recalled memories ([#2521](https://github.com/caura-ai/caura/issues/2521)) ([7c8bbb1](https://github.com/caura-ai/caura/commit/7c8bbb14a1c60bcf6e26f6df44c1be4d4cccb795))

## [2.29.0](https://github.com/caura-ai/caura/compare/plugin-v2.28.2...plugin-v2.29.0) (2026-11-15)


### Features

* **core-api:** MCP tool annotations and a directory tool surface ([#2441](https://github.com/caura-ai/caura/issues/2441)) ([a3952a8](https://github.com/caura-ai/caura/commit/a3952a880af0793e18d9ff345d43ae33259c208f))

## [2.28.2](https://github.com/caura-ai/caura/compare/plugin-v2.28.1...plugin-v2.28.2) (2026-11-08)


### Bug Fixes

* **core-api:** one admission policy for REST and MCP calls ([#2363](https://github.com/caura-ai/caura/issues/2363)) ([6ab3c29](https://github.com/caura-ai/caura/commit/6ab3c29adf8a759ee1c2f5e12c428f958edc364f))

## [2.28.1](https://github.com/caura-ai/caura/compare/plugin-v2.28.0...plugin-v2.28.1) (2026-11-06)


### Bug Fixes

* **agents:** tombstone deleted agents; tools act as their own agent ([#2354](https://github.com/caura-ai/caura/issues/2354)) ([13ba4d9](https://github.com/caura-ai/caura/commit/13ba4d9e5872663d6115119fae2ebf27127f2941))

## [2.28.0](https://github.com/caura-ai/caura/compare/plugin-v2.27.0...plugin-v2.28.0) (2026-11-05)


### Features

* **memory:** tell a baton receiver on its next recall, and let it accept (HB-09) ([#2345](https://github.com/caura-ai/caura/issues/2345)) ([2235fe1](https://github.com/caura-ai/caura/commit/2235fe148ccabd63a23d101db3861bede96e726d))

## [2.27.0](https://github.com/caura-ai/caura/compare/plugin-v2.26.0...plugin-v2.27.0) (2026-11-05)


### Features

* **clients:** show memory correction notices to agents and let them confirm ([#2336](https://github.com/caura-ai/caura/issues/2336)) ([ec82502](https://github.com/caura-ai/caura/commit/ec82502f2c4ebe0bf906a0e4c419bcd599067462))
* **memory:** baton_id read filter on list, search and recall ([#2339](https://github.com/caura-ai/caura/issues/2339)) ([cf0bf30](https://github.com/caura-ai/caura/commit/cf0bf30933d0328e4e1f01b318d6f3476a8c3d31))
* **memory:** send a correction's notices and show who confirmed ([#2338](https://github.com/caura-ai/caura/issues/2338)) ([614a9c7](https://github.com/caura-ai/caura/commit/614a9c7c058d55ac6c952a335b410a821dcfa9aa))

## [2.26.0](https://github.com/caura-ai/caura/compare/plugin-v2.25.9...plugin-v2.26.0) (2026-11-04)


### Features

* **evidence:** clients send real evidence on writes (EC-15) ([#2311](https://github.com/caura-ai/caura/issues/2311)) ([3786c21](https://github.com/caura-ai/caura/commit/3786c21bea5ebc51373be0aa35d6cc29d0375b29))
* **memory:** automatic verification states and the verify operation ([#2312](https://github.com/caura-ai/caura/issues/2312)) ([1aff27d](https://github.com/caura-ai/caura/commit/1aff27d3f2bb95d4de116702ada643e7f9c19fc1))
* **memory:** evidence fields and server-stamped trace_id ([#2307](https://github.com/caura-ai/caura/issues/2307)) ([cc263af](https://github.com/caura-ai/caura/commit/cc263affb2993c30df3abe1ea61f1c3d3818db27))
* **recall:** evidence object, verified_only filter and why phrase on every hit ([#2310](https://github.com/caura-ai/caura/issues/2310)) ([c272e36](https://github.com/caura-ai/caura/commit/c272e368478362d9e06a580a3903e09f5883332d))

## [2.25.9](https://github.com/caura-ai/caura/compare/plugin-v2.25.8...plugin-v2.25.9) (2026-11-03)


### Bug Fixes

* **recall:** show readers each memory's author trust level ([#2294](https://github.com/caura-ai/caura/issues/2294)) ([6ff5089](https://github.com/caura-ai/caura/commit/6ff50894a6f135a0340f2744a5c3febeadf38086))

## [2.25.8](https://github.com/caura-ai/caura/compare/plugin-v2.25.7...plugin-v2.25.8) (2026-11-02)


### Bug Fixes

* **governance:** run the business/personal pre-gate on every write ([#2283](https://github.com/caura-ai/caura/issues/2283)) ([9c00308](https://github.com/caura-ai/caura/commit/9c00308c921bd9e36cbc4b082309b110db9a5691))

## [2.25.7](https://github.com/caura-ai/caura/compare/plugin-v2.25.6...plugin-v2.25.7) (2026-11-02)


### Dependencies

* **plugin:** bump @types/node from 26.6.5 to 26.6.6 in /plugin in the npm-minor-patch group across 1 directory ([#2269](https://github.com/caura-ai/caura/issues/2269)) ([ca0898d](https://github.com/caura-ai/caura/commit/ca0898de496dcaf321f3bd5e99b16365b03ddf32))

## [2.25.6](https://github.com/caura-ai/caura/compare/plugin-v2.25.5...plugin-v2.25.6) (2026-10-27)


### Bug Fixes

* **core-api:** recommend only outdated in caura_manage's transition advice ([#2247](https://github.com/caura-ai/caura/issues/2247)) ([49b12da](https://github.com/caura-ai/caura/commit/49b12da6df8a0361ce2471159c214334c1c62bbb))

## [2.25.5](https://github.com/caura-ai/caura/compare/plugin-v2.25.4...plugin-v2.25.5) (2026-10-26)


### Bug Fixes

* **api:** bound request work and payload sizes ([#2222](https://github.com/caura-ai/caura/issues/2222)) ([27f5bd5](https://github.com/caura-ai/caura/commit/27f5bd541c09e50c12edfad4ee3d31f05787094a))

## [2.25.4](https://github.com/caura-ai/caura/compare/plugin-v2.25.3...plugin-v2.25.4) (2026-10-25)


### Documentation

* **skill:** name the read-scope default per tool and transport ([#2185](https://github.com/caura-ai/caura/issues/2185)) ([87643c7](https://github.com/caura-ai/caura/commit/87643c72f7e4820c1378093aecb83102983ff6e6))

## [2.25.3](https://github.com/caura-ai/caura/compare/plugin-v2.25.2...plugin-v2.25.3) (2026-10-21)


### Dependencies

* **plugin:** bump @types/node from 26.6.4 to 26.6.5 in /plugin in the npm-minor-patch group across 1 directory ([#2097](https://github.com/caura-ai/caura/issues/2097)) ([624334a](https://github.com/caura-ai/caura/commit/624334aa6879d73a6c6fbe0db87dee79538d3a0c))

## [2.25.2](https://github.com/caura-ai/caura/compare/plugin-v2.25.1...plugin-v2.25.2) (2026-10-17)


### Documentation

* point README, client and skill text at current app places ([#2093](https://github.com/caura-ai/caura/issues/2093)) ([8f4e2fa](https://github.com/caura-ai/caura/commit/8f4e2fa4fe4517c6ba64d7e75e0b809885f4d08f))

## [2.25.1](https://github.com/caura-ai/caura/compare/plugin-v2.25.0...plugin-v2.25.1) (2026-10-13)


### Bug Fixes

* **mcp:** enforce verified license and organization entitlement reasons ([#2073](https://github.com/caura-ai/caura/issues/2073)) ([27c116c](https://github.com/caura-ai/caura/commit/27c116c9ffe1aaeffb10b713842db826c676f32e))
* **plugin:** a revoked agent stops instead of falling back to the tenant key (L-79) ([#2074](https://github.com/caura-ai/caura/issues/2074)) ([db7feca](https://github.com/caura-ai/caura/commit/db7feca4179d07beac0e49bfe47b4daf8f9ce71f))

## [2.25.0](https://github.com/caura-ai/caura/compare/plugin-v2.24.7...plugin-v2.25.0) (2026-10-13)


### Features

* memory map, usage metering and value metering — GET /memories/field, /spend and /value ([#2071](https://github.com/caura-ai/caura/issues/2071)) ([da9fc57](https://github.com/caura-ai/caura/commit/da9fc57796a4588ffc428670f9159653d109f481))


### Documentation

* **skill:** three lessons from real agents — a miss isn't proof, don't save found-nothing, leave memory_type to the server ([#2068](https://github.com/caura-ai/caura/issues/2068)) ([f6e7578](https://github.com/caura-ai/caura/commit/f6e75788b458dfa9bbca7e5e3d23528e12861cec))

## [2.24.7](https://github.com/caura-ai/caura/compare/plugin-v2.24.6...plugin-v2.24.7) (2026-10-12)


### Bug Fixes

* shipped code with no caller is gone (B38) ([#2042](https://github.com/caura-ai/caura/issues/2042)) ([ae79c13](https://github.com/caura-ai/caura/commit/ae79c137e03b4d94694dbb1b38ad9587ed3ee8d0))

## [2.24.6](https://github.com/caura-ai/caura/compare/plugin-v2.24.5...plugin-v2.24.6) (2026-10-11)


### Bug Fixes

* idempotency keys replay what they promise (B31) ([#2031](https://github.com/caura-ai/caura/issues/2031)) ([0d2a7a1](https://github.com/caura-ai/caura/commit/0d2a7a17e0506072796d82b4d91403bbf605b91f))

## [2.24.5](https://github.com/caura-ai/caura/compare/plugin-v2.24.4...plugin-v2.24.5) (2026-10-11)


### Bug Fixes

* B26 REST writes answer as their MCP twins ([#2024](https://github.com/caura-ai/caura/issues/2024)) ([750cc4d](https://github.com/caura-ai/caura/commit/750cc4d3111d6a6d49246749d53215693c85103e))
* MCP manifests list the codes tools pass through (L-138) ([#2028](https://github.com/caura-ai/caura/issues/2028)) ([85e21a5](https://github.com/caura-ai/caura/commit/85e21a5820204235cc450c1f0f2aeea601f216d6))

## [2.24.4](https://github.com/caura-ai/caura/compare/plugin-v2.24.3...plugin-v2.24.4) (2026-10-09)


### Bug Fixes

* B41 recheck defects (L-229, L-224, L-223) ([#2017](https://github.com/caura-ai/caura/issues/2017)) ([0779ad3](https://github.com/caura-ai/caura/commit/0779ad30a2f58beed1af7fe8b013646bb936176e))
* **plugin:** plugin batch (B36, L-163, L-199) ([#2018](https://github.com/caura-ai/caura/issues/2018)) ([07e8b0d](https://github.com/caura-ai/caura/commit/07e8b0deabcbaf4ac943993c36a02133e1f40750))

## [2.24.3](https://github.com/caura-ai/caura/compare/plugin-v2.24.2...plugin-v2.24.3) (2026-10-08)


### Dependencies

* **plugin:** bump @types/node from 26.6.1 to 26.6.4 in /plugin in the npm-minor-patch group across 1 directory ([#1748](https://github.com/caura-ai/caura/issues/1748)) ([38305bb](https://github.com/caura-ai/caura/commit/38305bb85b095cd42d2cc2d0d3bcaa75dfbb437d))

## [2.24.2](https://github.com/caura-ai/caura/compare/plugin-v2.24.1...plugin-v2.24.2) (2026-10-07)


### Bug Fixes

* **mcp:** MCP tools answer as their REST twins do ([#1994](https://github.com/caura-ai/caura/issues/1994)) ([f7a7f88](https://github.com/caura-ai/caura/commit/f7a7f88e5c33eae993a71bf2c51f4d4ba38f3970))

## [2.24.1](https://github.com/caura-ai/caura/compare/plugin-v2.24.0...plugin-v2.24.1) (2026-10-07)


### Bug Fixes

* **contradiction:** edits and retraction reach unlinked losers (M-34) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **install:** the manual install runs both services (M-71, M-98) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **plugin:** remember a failed tenant lookup for 30s (M-69) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **plugin:** the default agent writes under the id its heartbeat registers (M-107) ([f2e1b6b](https://github.com/caura-ai/caura/commit/f2e1b6b447a1c13b872d51ade60bba0ab473d19b))
* **scripts:** smoke and gateway scripts call the real API (M-72, M-108) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **storage:** fetch each scored-search memory once (M-112) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))


### Documentation

* **upgrade:** move a v1 volume's role and database to caura (M-67) ([f2e1b6b](https://github.com/caura-ai/caura/commit/f2e1b6b447a1c13b872d51ade60bba0ab473d19b))

## [2.24.0](https://github.com/caura-ai/caura/compare/plugin-v2.23.7...plugin-v2.24.0) (2026-10-06)


### Features

* **plugin:** label requests with the openclaw_plugin audit surface ([#1945](https://github.com/caura-ai/caura/issues/1945)) ([8230464](https://github.com/caura-ai/caura/commit/8230464dbd8e5a3af6d875be0433582df8eb724f))

## [2.23.7](https://github.com/caura-ai/caura/compare/plugin-v2.23.6...plugin-v2.23.7) (2026-10-06)


### Bug Fixes

* thirteen reviewed OSS audit fixes, combined to merge in one CI run ([#1909](https://github.com/caura-ai/caura/issues/1909)) ([675baa5](https://github.com/caura-ai/caura/commit/675baa5596fce9d31d701b5683d9ce261c9883c8))

## [2.23.6](https://github.com/caura-ai/caura/compare/plugin-v2.23.5...plugin-v2.23.6) (2026-10-06)


### Bug Fixes

* **documents:** refuse agents awaiting approval and the interview collections ([#1865](https://github.com/caura-ai/caura/issues/1865)) ([348270d](https://github.com/caura-ai/caura/commit/348270d85ccf6a964143afdd724911de62119f47))
* **plugin:** the memory-flush turn honors the auto-write opt-out ([#1868](https://github.com/caura-ai/caura/issues/1868)) ([ea13ec8](https://github.com/caura-ai/caura/commit/ea13ec8570952375824d09493101587f5e13f1c4))

## [2.23.5](https://github.com/caura-ai/caura/compare/plugin-v2.23.4...plugin-v2.23.5) (2026-10-04)


### Bug Fixes

* **plugin:** accept no server-pushed code or instructions over plain HTTP ([#1808](https://github.com/caura-ai/caura/issues/1808)) ([6c4bc6b](https://github.com/caura-ai/caura/commit/6c4bc6b9addaf06b9cd61a1b7fc5a41b722e0a58))

## [2.23.4](https://github.com/caura-ai/caura/compare/plugin-v2.23.3...plugin-v2.23.4) (2026-10-03)


### Bug Fixes

* apply the same identity, trust, fleet and visibility rules across write paths, lifecycle and audit ([#1775](https://github.com/caura-ai/caura/issues/1775)) ([b58759f](https://github.com/caura-ai/caura/commit/b58759f0da0b2a6921a070723c25f6c353a5a7bf))
* **plugin:** align tool parameters and document requests with REST ([#1779](https://github.com/caura-ai/caura/issues/1779)) ([b3ef98d](https://github.com/caura-ai/caura/commit/b3ef98d40ab931c7bbf5c3b89cab7b3aafedffd6))
* **plugin:** bound credential provisioning and reject API redirects ([#1780](https://github.com/caura-ai/caura/issues/1780)) ([8bf503d](https://github.com/caura-ai/caura/commit/8bf503d13031ea48c2027d228b5f12a66f028c97))
* **plugin:** honor auto-write opt-out for conversation persistence ([#1778](https://github.com/caura-ai/caura/issues/1778)) ([ad8f8c3](https://github.com/caura-ai/caura/commit/ad8f8c3501325a8a908a56fdab800d6a5334c60b))
* **plugin:** preserve keystone truncation and normalize tool results ([#1781](https://github.com/caura-ai/caura/issues/1781)) ([1adae88](https://github.com/caura-ai/caura/commit/1adae8887701723b81e3d570d4ed9eb319aa7a34))
* **plugin:** refuse to send the API key over plain HTTP to non-loopback hosts (oss-0917-m-01) ([#1745](https://github.com/caura-ai/caura/issues/1745)) ([4981f45](https://github.com/caura-ai/caura/commit/4981f45cab1029d1f33009c0529302b9309a093b))
* tighten fleet command validation, installer URL handling and settings storage ([#1769](https://github.com/caura-ai/caura/issues/1769)) ([f96768c](https://github.com/caura-ai/caura/commit/f96768c7fe1fd46c903c130946b841ba5fe07a33))

## [2.23.3](https://github.com/caura-ai/caura/compare/plugin-v2.23.2...plugin-v2.23.3) (2026-09-26)


### Bug Fixes

* **plugin:** stop re-requesting agent keys after the provision route 404s ([#1718](https://github.com/caura-ai/caura/issues/1718)) ([b5fe391](https://github.com/caura-ai/caura/commit/b5fe3911047379cd812373a4e7e47a41e6d8f909))

## [2.23.2](https://github.com/caura-ai/caura/compare/plugin-v2.23.1...plugin-v2.23.2) (2026-09-23)


### Bug Fixes

* **memory:** make caller ownership of summary/tags durable on the row (09/02 L-08) ([#1693](https://github.com/caura-ai/caura/issues/1693)) ([6cce76a](https://github.com/caura-ai/caura/commit/6cce76aad6fc7df4d0c89a1e9e4b0aa85c87e845))

## [2.23.1](https://github.com/caura-ai/caura/compare/plugin-v2.23.0...plugin-v2.23.1) (2026-09-23)


### Dependencies

* **plugin:** bump @types/node from 26.5.1 to 26.6.1 in /plugin in the npm-minor-patch group ([#1658](https://github.com/caura-ai/caura/issues/1658)) ([b4c43f2](https://github.com/caura-ai/caura/commit/b4c43f2620ac9e275630fbe47f5e344e5c911f2d))


### Documentation

* align setup and agent guides with live contracts ([#1643](https://github.com/caura-ai/caura/issues/1643)) ([c52d517](https://github.com/caura-ai/caura/commit/c52d517f52db3a644f7308b5d40d1df60da10143))
* **api:** correct the fleet-less recall claim and name all four scope axes (ax-0917-m-19/m-20) ([#1697](https://github.com/caura-ai/caura/issues/1697)) ([8b235f7](https://github.com/caura-ai/caura/commit/8b235f7459bcedfff81c466e33534ce1145b66ff))
* **documents:** disclose that a doc write mints a memory (ax-0917-m-15) ([#1695](https://github.com/caura-ai/caura/issues/1695)) ([005e607](https://github.com/caura-ai/caura/commit/005e607a4c07ecd3dfe8a795354251c7f106498a))
* **rebrand:** classify skill and migration legacy names ([#1671](https://github.com/caura-ai/caura/issues/1671)) ([87f9bde](https://github.com/caura-ai/caura/commit/87f9bdeba16a5df69b5095efa09e3c1e15cf773a))

## [2.23.0](https://github.com/caura-ai/caura/compare/plugin-v2.22.3...plugin-v2.23.0) (2026-09-19)


### Features

* **plugin:** identify the plugin with a User-Agent header ([#1578](https://github.com/caura-ai/caura/issues/1578)) ([3cdb2f7](https://github.com/caura-ai/caura/commit/3cdb2f73e6a2ead2a2d4de23b70fcb9683d4d734))

## [2.22.3](https://github.com/caura-ai/caura/compare/plugin-v2.22.2...plugin-v2.22.3) (2026-09-18)


### Bug Fixes

* **plugin:** create openclaw.json so a fresh install has callable tools ([#1556](https://github.com/caura-ai/caura/issues/1556)) ([9df2379](https://github.com/caura-ai/caura/commit/9df2379ad41df98ba1b791d3208a7a7056f1dd8a))

## [2.22.2](https://github.com/caura-ai/caura/compare/plugin-v2.22.1...plugin-v2.22.2) (2026-09-14)


### Bug Fixes

* **plugin:** evict the least recently used session, not the oldest one (F1) ([#1507](https://github.com/caura-ai/caura/issues/1507)) ([138b2d9](https://github.com/caura-ai/caura/commit/138b2d9ac452ff54e99c227dd099223ed0da24d8))

## [2.22.1](https://github.com/caura-ai/caura/compare/plugin-v2.22.0...plugin-v2.22.1) (2026-09-14)


### Dependencies

* **plugin:** bump @types/node from 26.4.1 to 26.5.1 in /plugin in the npm-minor-patch group ([#1482](https://github.com/caura-ai/caura/issues/1482)) ([5caf8ef](https://github.com/caura-ai/caura/commit/5caf8ef04cffb10e01a7abe2692f5468ea74eff8))

## [2.22.0](https://github.com/caura-ai/caura/compare/plugin-v2.21.1...plugin-v2.22.0) (2026-09-10)


### Features

* **search:** freshness_reference — As-Of Recall for backfilled corpora ([#1471](https://github.com/caura-ai/caura/issues/1471)) ([c13b720](https://github.com/caura-ai/caura/commit/c13b720336bdcf926d6dc43fb93347693570ec69))

## [2.21.1](https://github.com/caura-ai/caura/compare/plugin-v2.21.0...plugin-v2.21.1) (2026-09-09)


### Bug Fixes

* **search:** budget and label successor injection (D16) ([#1439](https://github.com/caura-ai/caura/issues/1439)) ([b17771f](https://github.com/caura-ai/caura/commit/b17771f5ebf65aaec3fda67533b1301ace31b094))

## [2.21.0](https://github.com/caura-ai/caura/compare/plugin-v2.20.3...plugin-v2.21.0) (2026-09-09)


### Features

* **search:** raise the top_k ceiling to 200 and give it one source of truth ([#1411](https://github.com/caura-ai/caura/issues/1411)) ([1d86102](https://github.com/caura-ai/caura/commit/1d86102e3ca70bb04c8a05fd61e26f35addf0296))

## [2.20.3](https://github.com/caura-ai/caura/compare/plugin-v2.20.2...plugin-v2.20.3) (2026-09-08)


### Bug Fixes

* **plugin:** make a missing op branch a build error, and pin every op's route ([#1379](https://github.com/caura-ai/caura/issues/1379)) ([fbf68d0](https://github.com/caura-ai/caura/commit/fbf68d0dfdba7bc3337b04f0c25e012ddf55d3b6))
* **plugin:** stop an unrecognised op falling through to a write ([#1376](https://github.com/caura-ai/caura/issues/1376)) ([23a9895](https://github.com/caura-ai/caura/commit/23a98953b71575c4744c1991c09ee03975c594f1))


### Performance

* **tools:** stop buying five op roll-calls twice in tools/list ([#1381](https://github.com/caura-ai/caura/issues/1381)) ([05f39e8](https://github.com/caura-ai/caura/commit/05f39e8a4d2812b7ea00ac1ac1b6089187d4187f))

## [2.20.2](https://github.com/caura-ai/caura/compare/plugin-v2.20.1...plugin-v2.20.2) (2026-09-08)


### Bug Fixes

* **tools:** declare the two caura_manage ops the manifest already advertised ([#1373](https://github.com/caura-ai/caura/issues/1373)) ([c14b812](https://github.com/caura-ai/caura/commit/c14b81267961e4af70d12d783f641ba4e4bc2323))

## [2.20.1](https://github.com/caura-ai/caura/compare/plugin-v2.20.0...plugin-v2.20.1) (2026-09-07)


### Dependencies

* **plugin:** bump @types/node from 26.4.0 to 26.4.1 in /plugin in the npm-minor-patch group ([#1327](https://github.com/caura-ai/caura/issues/1327)) ([93d9974](https://github.com/caura-ai/caura/commit/93d9974fb60d9a9168252443ee31dc321a8f0d02))

## [2.20.0](https://github.com/caura-ai/caura/compare/plugin-v2.19.7...plugin-v2.20.0) (2026-09-04)


### Features

* dual-path serve the bundled and standalone skills under caura alongside memclaw ([#1261](https://github.com/caura-ai/caura/issues/1261)) ([43cb230](https://github.com/caura-ai/caura/commit/43cb230ae9f897d2f0009e68d7fc54fdd1c62f9e))
* dual-read alias the six gateway RPC commands from memclaw.* to caura.* ([#1263](https://github.com/caura-ai/caura/issues/1263)) ([a087c7a](https://github.com/caura-ai/caura/commit/a087c7a2ee9017e384b454b13c82e20e58769f73))


### Documentation

* **skills:** stop telling agents to discover permissions by attempting the operation ([#1264](https://github.com/caura-ai/caura/issues/1264)) ([4693c42](https://github.com/caura-ai/caura/commit/4693c42695f36e7ecf26c8eab3ce1473fbdc59d6))

## [2.19.7](https://github.com/caura-ai/caura/compare/plugin-v2.19.6...plugin-v2.19.7) (2026-09-01)


### Dependencies

* **plugin:** bump @types/node from 26.2.0 to 26.4.0 in /plugin in the npm-minor-patch group across 1 directory ([#1130](https://github.com/caura-ai/caura/issues/1130)) ([f354e6b](https://github.com/caura-ai/caura/commit/f354e6b147f955095f1bffdcc9932000b1515856))

## [2.19.6](https://github.com/caura-ai/caura/compare/plugin-v2.19.5...plugin-v2.19.6) (2026-08-31)


### Documentation

* **plugin:** correct legacy floor classifications ([#1128](https://github.com/caura-ai/caura/issues/1128)) ([51c33d9](https://github.com/caura-ai/caura/commit/51c33d9fceafd78880b214498dcae472ed00ac99))

## [2.19.5](https://github.com/caura-ai/caura/compare/plugin-v2.19.4...plugin-v2.19.5) (2026-08-30)


### Documentation

* **plugin:** correct pre-A1 matcher history ([#1113](https://github.com/caura-ai/caura/issues/1113)) ([a750d35](https://github.com/caura-ai/caura/commit/a750d35ea36cc0eb3d742371925e9bc2ed9561fd))

## [2.19.4](https://github.com/caura-ai/caura/compare/plugin-v2.19.3...plugin-v2.19.4) (2026-08-29)


### Code Refactoring

* **plugin:** clean stale legacy-name prose ([#1051](https://github.com/caura-ai/caura/issues/1051)) ([3c346e6](https://github.com/caura-ai/caura/commit/3c346e6a0b4d03b479c59e9cbb8768c7431a49b5))

## [2.19.3](https://github.com/caura-ai/caura/compare/plugin-v2.19.2...plugin-v2.19.3) (2026-08-29)


### Code Refactoring

* **ratchet:** file permanent names under the floor marker ([#1046](https://github.com/caura-ai/caura/issues/1046)) ([b4e4525](https://github.com/caura-ai/caura/commit/b4e452535144d21dfb8cd6823064958a274cb7b1))

## [2.19.2](https://github.com/caura-ai/caura/compare/plugin-v2.19.1...plugin-v2.19.2) (2026-08-27)


### Documentation

* **rebrand:** two comments that use the old brand as the product's name ([#1015](https://github.com/caura-ai/caura/issues/1015)) ([e836d7b](https://github.com/caura-ai/caura/commit/e836d7b948f69338454059f81daeeb6574cde731))


### Code Refactoring

* **plugin:** rename the default export, reword stale comments ([#1013](https://github.com/caura-ai/caura/issues/1013)) ([b2518e6](https://github.com/caura-ai/caura/commit/b2518e6b45ea91ad49ced72d8f3ccae4c24a73da))

## [2.19.1](https://github.com/caura-ai/caura/compare/plugin-v2.19.0...plugin-v2.19.1) (2026-08-26)


### Bug Fixes

* **api:** reject unknown fields on write bodies instead of dropping them (SAFE-01) ([#1005](https://github.com/caura-ai/caura/issues/1005)) ([94cd4f1](https://github.com/caura-ai/caura/commit/94cd4f1d5a2fbfb72dea157a49a5212990bdabf7))
* **keystones:** correct keystone_trust_hint's stored-shape claim ([#1004](https://github.com/caura-ai/caura/issues/1004)) ([92768f4](https://github.com/caura-ai/caura/commit/92768f4459f30a453db8c460f43312c05c3e4cb1))


### Documentation

* **keystones:** the self-author tier needs an explicit agent_id ([#1001](https://github.com/caura-ai/caura/issues/1001)) ([a79a2ea](https://github.com/caura-ai/caura/commit/a79a2eaa1e0c2855c8650f8c786e949bedb0e4f8))

## [2.19.0](https://github.com/caura-ai/caura/compare/plugin-v2.18.0...plugin-v2.19.0) (2026-08-25)


### Features

* **api:** MCP/REST search parity per the ratified wire contract (C31) ([#962](https://github.com/caura-ai/caura/issues/962)) ([d9bf825](https://github.com/caura-ai/caura/commit/d9bf825041d3ffa317ae4c47921d0dade2ff6a1c))


### Bug Fixes

* the four P1 behavior defects from the sunset report ([#964](https://github.com/caura-ai/caura/issues/964)) ([fd756e8](https://github.com/caura-ai/caura/commit/fd756e89f3e960ff94f962947738cc9c79cb616d))

## [2.18.0](https://github.com/caura-ai/caura/compare/plugin-v2.17.0...plugin-v2.18.0) (2026-08-25)


### Features

* **api:** structured errors, safe deletes, and client alias packages ([#950](https://github.com/caura-ai/caura/issues/950)) ([e9ae581](https://github.com/caura-ai/caura/commit/e9ae58141e5c96be6d9146b6dc238bdcde813cab))


### Bug Fixes

* **mcp:** stop the identity surface misdescribing itself ([#951](https://github.com/caura-ai/caura/issues/951)) ([a28938d](https://github.com/caura-ai/caura/commit/a28938d34af3b501ec097dcacadb83f35e307f6f))
* **plugin:** caura_list scope='all' spans fleets instead of narrowing to one ([#904](https://github.com/caura-ai/caura/issues/904)) ([2bdf359](https://github.com/caura-ai/caura/commit/2bdf35933e747cda1f57fb21a30b2d52e8c9b684))
* **plugin:** the strings the plugin emits used the previous brand name ([#902](https://github.com/caura-ai/caura/issues/902)) ([b8450a6](https://github.com/caura-ai/caura/commit/b8450a64c2780206fae5e65d0d40442487e492f0))
* stop minting old-brand strings into new installs and registrations ([#928](https://github.com/caura-ai/caura/issues/928)) ([f877e09](https://github.com/caura-ai/caura/commit/f877e098076eae1d570b03a4c5e0c0c01fed1b2b))


### Documentation

* **mcp:** scope has no single default, so the SoT descriptions stop naming one ([#910](https://github.com/caura-ai/caura/issues/910)) ([754336e](https://github.com/caura-ai/caura/commit/754336e950573ad08ef5f936f0ec8cf904d3e64c))
* **plugin:** an omitted scope is not scope='agent' on caura_list/caura_stats ([#906](https://github.com/caura-ai/caura/issues/906)) ([41ee5a6](https://github.com/caura-ai/caura/commit/41ee5a685fa62ad02c4fae9562cf8066feb4a1a8))
* teach the CAURA_* names everywhere humans read ([#929](https://github.com/caura-ai/caura/issues/929)) ([815221d](https://github.com/caura-ai/caura/commit/815221de4ac44e1db01e8b4c30b5eb53c1be9743))


### Code Refactoring

* **plugin:** collapse the plugin id to one constant and pin both ends ([#941](https://github.com/caura-ai/caura/issues/941)) ([3e62c74](https://github.com/caura-ai/caura/commit/3e62c749afd8280c6c4911191f1cbfd844baa9f6))

## [2.17.0](https://github.com/caura-ai/caura/compare/plugin-v2.16.1...plugin-v2.17.0) (2026-08-23)


### Features

* **env:** read CAURA_* everywhere the old names are read ([#886](https://github.com/caura-ai/caura/issues/886)) ([74b8a07](https://github.com/caura-ai/caura/commit/74b8a07386cbd2338c4816c0a0eeb049c7d2bb6c))

## [2.16.1](https://github.com/caura-ai/caura/compare/plugin-v2.16.0...plugin-v2.16.1) (2026-08-13)


### Dependencies

* **plugin:** bump @types/node from 26.1.1 to 26.2.0 in /plugin in the npm-minor-patch group across 1 directory ([#688](https://github.com/caura-ai/caura/issues/688)) ([a40ca4a](https://github.com/caura-ai/caura/commit/a40ca4ab6b7e8f2b9cf9f9aa7c5e16af0092c232))


### Documentation

* **write:** document embedding_pending and the strong-mode opt-out ([#706](https://github.com/caura-ai/caura/issues/706)) ([187b5b5](https://github.com/caura-ai/caura/commit/187b5b5465d7659624e13f455e662c9fce67c483))
